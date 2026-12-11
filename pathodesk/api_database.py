"""FastAPI lifecycle, readiness and dependencies for the opt-in PostgreSQL layer."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .db_config import DatabaseConfigurationError, RuntimeDatabaseSettings, database_enabled
from .db_runtime import DatabaseFailure, DatabaseProblem, DatabaseRuntime


@asynccontextmanager
async def database_lifespan(app: FastAPI):
    from .authentication import Authentication, Settings

    try:
        app.state.authentication = Authentication(Settings.from_environment())
    except ValueError:
        app.state.authentication = None
    app.state.database = None
    app.state.database_problem = DatabaseProblem.DISABLED
    try:
        if database_enabled():
            app.state.database = DatabaseRuntime(RuntimeDatabaseSettings.from_environment())
            app.state.database_problem = None
    except DatabaseConfigurationError:
        app.state.database_problem = DatabaseProblem.CONFIGURATION
    try:
        yield
    finally:
        if app.state.database is not None:
            await run_in_threadpool(app.state.database.close)
            app.state.database = None


def get_database_runtime(request: Request) -> DatabaseRuntime:
    runtime = getattr(request.app.state, "database", None)
    if runtime is None:
        raise DatabaseFailure(getattr(request.app.state, "database_problem", None) or DatabaseProblem.DISABLED)
    return runtime


def get_database_session(request: Request):
    """Request-scoped session. The service owns the explicit session.begin() block."""
    with get_database_runtime(request).session() as session:
        yield session


def database_readiness(request: Request) -> JSONResponse:
    state, connectivity, status_code = "ready", "connected", 200
    try:
        get_database_runtime(request).verify_ready()
    except DatabaseFailure as failure:
        status_code = 503
        if failure.problem in {DatabaseProblem.IDENTITY, DatabaseProblem.SCHEMA}:
            state = "not_ready"
        elif failure.problem in {DatabaseProblem.DISABLED, DatabaseProblem.CONFIGURATION}:
            state, connectivity = failure.problem.value, "not_checked"
        else:
            state, connectivity = "unavailable", "unconfirmed"
    auth = getattr(request.app.state, "authentication", None)
    if auth is None:
        status_code = 503
    return JSONResponse(
        status_code=status_code,
        content={
            "database": state,
            "database_connectivity": connectivity,
            "clinical_storage": "temporary_session",
            "persistent_api_storage": "postgresql" if auth is not None and state == "ready" else "disabled",
            "authentication": "configured" if auth is not None else "unavailable",
        },
    )


def database_error(_: Request, failure: DatabaseFailure) -> JSONResponse:
    if failure.problem is DatabaseProblem.INTEGRITY:
        return JSONResponse(status_code=409, content={"detail": "The data operation conflicts with a database constraint."})
    if failure.problem is DatabaseProblem.TRANSACTION:
        return JSONResponse(status_code=500, content={"detail": "The database transaction failed."})
    return JSONResponse(status_code=503, content={"detail": "Database operation unavailable."})
