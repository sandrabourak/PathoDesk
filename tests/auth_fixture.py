"""Explicit synthetic identity fixtures for application regression tests only."""

from base64 import b64encode
from contextlib import contextmanager
import os
from unittest.mock import patch
from uuid import UUID

from fastapi import Request

from pathodesk.api import app, temporary_repository
from pathodesk.api_persistent import clinical_session
from pathodesk.api_database import get_database_session
from fastapi import Depends
from sqlalchemy.orm import Session
from pathodesk.authentication import Principal, authenticated
from pathodesk.patients import PatientSession
from pathodesk.permissions import PERMISSIONS

TEST_AUTH = {
    "PATHODESK_OIDC_ISSUER": "http://127.0.0.1:8080/realms/disposable-fixture",
    "PATHODESK_WEB_ORIGIN": "http://127.0.0.1:15173",
    "PATHODESK_OIDC_CLIENT_ID": "disposable-fixture",
    "PATHODESK_OIDC_CLIENT_SECRET": "synthetic-fixture-only",
    "PATHODESK_SESSION_KEY": b64encode(bytes(32)).decode(),
}


@contextmanager
def authenticated_fixture(actor=UUID(int=1), repository=None, roles=("Development Superadmin",)):
    repository = repository if repository is not None else PatientSession()

    def principal(request: Request):
        request.state.csrf = "fixture"
        return Principal(actor, "Synthetic fixture", roles, PERMISSIONS)

    def database(session: Session = Depends(get_database_session)):
        return session

    overrides = {authenticated: principal, temporary_repository: lambda: repository, clinical_session: database}
    with patch.dict(app.dependency_overrides, overrides), patch.dict(os.environ, TEST_AUTH):
        yield app


def browser_app():
    global fixture
    fixture = authenticated_fixture()
    fixture.__enter__()
    # This factory lives in tests and is never imported by the normal launcher.
    return app
