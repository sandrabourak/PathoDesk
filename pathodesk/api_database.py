"""FastAPI lifecycle, readiness and dependencies for the opt-in PostgreSQL layer."""

import asyncio
from contextlib import asynccontextmanager, suppress
import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .db_config import DatabaseConfigurationError, RuntimeDatabaseSettings, database_enabled
from .db_runtime import DatabaseFailure, DatabaseProblem, DatabaseRuntime
from .temporary_workspaces import TemporaryWorkspaces


async def clean_authentication(store):
    while True:
        try:
            await run_in_threadpool(store.cleanup)
        except DatabaseFailure:
            logging.getLogger("uvicorn.error").warning("Authentication expiry cleanup unavailable")
        await asyncio.sleep(60)


@asynccontextmanager
async def database_lifespan(app: FastAPI):
    from .authentication import Authentication, Settings
    from .permissions import development_override_id
    from urllib.parse import urlsplit

    if development_override_id() and any(
        urlsplit(os.environ.get(key, "")).hostname not in {"127.0.0.1", "localhost", "::1"}
        for key in ("PATHODESK_OIDC_ISSUER", "PATHODESK_WEB_ORIGIN")
    ):
        raise ValueError("The Superadmin override requires loopback identity and web origins")

    app.state.authentication = None
    app.state.temporary = None
    app.state.database = None
    app.state.database_problem = DatabaseProblem.DISABLED
    cleanup = None
    try:
        try:
            if database_enabled():
                app.state.database = DatabaseRuntime(RuntimeDatabaseSettings.from_environment())
                app.state.database_problem = None
        except DatabaseConfigurationError:
            app.state.database_problem = DatabaseProblem.CONFIGURATION
        try:
            settings = Settings.from_environment()
        except ValueError:
            settings = None
        if settings is not None and app.state.database is not None:
            auth = Authentication(settings, app.state.database)
            app.state.authentication = auth
            cleanup = asyncio.create_task(clean_authentication(auth.store))
            if os.environ.get("PATHODESK_TEMPORARY_WORKSPACE") == "1":
                app.state.temporary = await run_in_threadpool(TemporaryWorkspaces, app.state.database)
        yield
    finally:
        if cleanup is not None:
            cleanup.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup
        if app.state.temporary is not None:
            await run_in_threadpool(app.state.temporary.close)
            app.state.temporary = None
        if app.state.database is not None:
            await run_in_threadpool(app.state.database.close)
            app.state.database = None
        app.state.authentication = None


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
