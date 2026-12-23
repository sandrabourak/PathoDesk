"""Keycloak browser authentication. Provider credentials and tokens stay server-side."""

from base64 import b64decode
from hmac import digest
from dataclasses import dataclass, field, replace
import json
import logging
import os
import re
from secrets import compare_digest, token_bytes, token_urlsafe
from time import time
from urllib.parse import urlencode, urlsplit
from uuid import UUID

from authlib.integrations.httpx_client import OAuth2Client
from authlib.integrations.base_client.errors import OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
import httpx2
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .auth_store import AuthStore
from .api_database import get_database_runtime
from .audit import security_event
from .db_models import User
from .db_config import _bounded_integer
from .db_runtime import DatabaseFailure
from .permissions import OPERATING_LAB, ROLE_DEFAULTS, active_roles, effective_permissions, has_development_override

# Use the server diagnostic log without enabling request URL logging.
log = logging.getLogger("uvicorn.error").getChild("pathodesk.authentication")
router = APIRouter(prefix="/api/auth")
COOKIE = "__Host-pathodesk"
FLOW = "__Host-pathodesk-flow"
ACR = "2"
LOCAL = {"127.0.0.1", "localhost", "::1"}
ROLES = tuple(ROLE_DEFAULTS)
_REQUEST_ASSERTION_KEY = token_bytes(32)
DESTINATION = re.compile(r"/cases|/(?:reports|patients)(?:/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?", re.I)


def local_destination(value: str) -> str:
    path, _, query = value.partition("?")
    if path not in {"/", "/administration", "/administration/development"} and not DESTINATION.fullmatch(path):
        return "/"
    return path + ("?storage=temporary" if query == "storage=temporary" else "")


@dataclass(frozen=True)
class Settings:
    issuer: str
    origin: str
    client_id: str
    secret: str = field(repr=False)
    session_key: bytes = field(repr=False)
    max_seconds: int = 12 * 3600
    idle_seconds: int = 15 * 60

    @classmethod
    def from_environment(cls):
        keys = ("OIDC_ISSUER", "WEB_ORIGIN", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET")
        encryption_key = b64decode(os.environ.get("PATHODESK_SESSION_KEY", ""), altchars=b"-_", validate=True)
        if len(encryption_key) != 32:
            raise ValueError("A 32-byte authentication encryption key is required")
        settings = cls(
            *(os.environ.get("PATHODESK_" + key, "").strip() for key in keys), encryption_key,
            max_seconds=3600 * _bounded_integer("PATHODESK_SESSION_MAX_HOURS", 12, 1, 24),
            idle_seconds=60 * _bounded_integer("PATHODESK_SESSION_IDLE_MINUTES", 15, 1, 60),
        )
        for value in (settings.issuer, settings.origin):
            url = urlsplit(value)
            if (not url.hostname or url.username or url.password or url.query or url.fragment or "\\" in value
                or url.scheme not in {"http", "https"} or (url.scheme == "http" and url.hostname not in LOCAL)):
                raise ValueError("Invalid authentication URL")
            _ = url.port
        if urlsplit(settings.origin).path or not urlsplit(settings.issuer).path or settings.issuer.endswith("/"):
            raise ValueError("Invalid authentication URL")
        if not settings.client_id or not settings.secret:
            raise ValueError("Missing OIDC client configuration")
        return settings

    @property
    def redirect_uri(self):
        return self.origin + "/api/auth/callback"


@dataclass(frozen=True)
class Principal:
    id: UUID
    name: str
    roles: tuple[str, ...]
    permissions: frozenset[str] = frozenset()
    session_generation: int = 0
    session_digest: bytes | None = field(default=None, repr=False)
    request_assertion: bytes | None = field(default=None, repr=False)

    def has_role(self, role: str) -> bool:
        return role in self.roles or has_development_override(self.id, self.roles)


def _request_assertion(principal: Principal) -> bytes:
    message = principal.id.bytes + str(principal.session_generation).encode("ascii") + b":" + principal.session_digest
    return digest(_REQUEST_ASSERTION_KEY, message, "sha256")


def verified_browser_principal(principal: Principal) -> bool:
    """Bind the account, generation and session to this worker's request authentication."""
    return (isinstance(principal, Principal) and isinstance(principal.session_digest, bytes)
            and len(principal.session_digest) == 32 and isinstance(principal.request_assertion, bytes)
            and compare_digest(principal.request_assertion, _request_assertion(principal)))


class Authentication:
    def __init__(self, settings: Settings, runtime):
        self.settings = settings
        self.store = AuthStore(runtime, settings.session_key, settings.issuer, settings.client_id, settings.origin,
                               idle_seconds=settings.idle_seconds)

    def metadata(self):
        response = httpx2.get(self.settings.issuer + "/.well-known/openid-configuration", timeout=5, trust_env=False)
        response.raise_for_status()
        data = response.json()
        if data.get("issuer") != self.settings.issuer or "S256" not in data.get("code_challenge_methods_supported", []):
            raise ValueError("OIDC discovery mismatch")
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri", "introspection_endpoint",
                    "end_session_endpoint"):
            endpoint = data.get(key, "")
            url = urlsplit(endpoint)
            if not endpoint.startswith(self.settings.issuer + "/") or url.query or url.fragment or "\\" in endpoint:
                raise ValueError("Invalid provider endpoint")
        return data

    def client(self):
        return OAuth2Client(self.settings.client_id, self.settings.secret, scope="openid",
                            redirect_uri=self.settings.redirect_uri, code_challenge_method="S256",
                            timeout=5, trust_env=False)

    def verify_token(self, encoded: str, keys: dict, nonce: str):
        token = jwt.decode(encoded, KeySet.import_key_set(keys), algorithms=["RS256"])
        registry = jwt.JWTClaimsRegistry(
            iss={"essential": True, "value": self.settings.issuer},
            aud={"essential": True, "value": self.settings.client_id},
            sub={"essential": True}, exp={"essential": True}, iat={"essential": True},
            nonce={"essential": True, "value": nonce}, acr={"essential": True, "value": ACR},
        )
        registry.validate(token.claims)
        claims = token.claims
        audience = claims["aud"]
        if (isinstance(audience, list) and len(audience) > 1 and claims.get("azp") != self.settings.client_id
            or "azp" in claims and claims["azp"] != self.settings.client_id
            or not isinstance(claims["sub"], str) or not claims["sub"]):
            raise ValueError("Invalid token binding")
        return claims

    def active(self, access_token: str, subject: str):
        metadata = self.metadata()
        with self.client() as client:
            response = client.introspect_token(metadata["introspection_endpoint"], token=access_token)
            response.raise_for_status()
            claims = response.json()
        return claims.get("active") is True and claims.get("sub") == subject

    @staticmethod
    def token_fields(tokens, issued_at, previous_refresh=None):
        access = tokens.get("access_token")
        refresh = tokens.get("refresh_token", previous_refresh)
        lifetime = int(tokens["expires_in"])
        if (not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh
                or not 1 <= lifetime <= 86400):
            raise ValueError("Invalid provider token response")
        return {"access_token": access, "refresh_token": refresh, "access_expires_at": issued_at + lifetime}

    def renew(self, key, session):
        def due(value):
            return value.get("access_expires_at", float("inf")) <= time()

        if not due(session):
            return session

        def rotate(current):
            if not due(current):
                return current
            refresh = current.get("refresh_token")
            if not refresh:
                return None
            endpoint = self.metadata()["token_endpoint"]
            issued_at = time()
            try:
                with self.client() as client:
                    tokens = client.refresh_token(endpoint, refresh_token=refresh)
            except OAuthError as error:
                if error.error == "invalid_grant":
                    return None
                raise
            return {**current, **self.token_fields(tokens, issued_at, refresh)}

        return self.store.change_session(key, rotate)


def configured(request: Request) -> Authentication:
    auth = getattr(request.app.state, "authentication", None)
    if auth is None:
        raise HTTPException(503, "Authentication is not configured.")
    return auth


def provisioned(request: Request, issuer: str, subject: str) -> Principal | None:
    with get_database_runtime(request).session() as db:
        user = db.scalar(select(User).where(User.oidc_issuer == issuer, User.oidc_subject == subject,
                                           User.is_active.is_(True), User.synthetic_access.is_(True),
                                           User.laboratory_id == OPERATING_LAB))
        if not user:
            return None
        roles = active_roles(db, user.id)
        return Principal(user.id, f"{user.first_name} {user.last_name}", roles,
                         effective_permissions(db, user.id, roles), user.session_generation) if roles else None


def browser_session(request: Request, auth: Authentication) -> dict:
    key = request.cookies.get(COOKIE, "")
    session = auth.store.read("session", key)
    if session is None:
        raise HTTPException(401, "Sign in to PathoDesk.")
    if request.headers.get("x-pathodesk-user", session["user_id"]) != session["user_id"]:
        raise HTTPException(401, "The signed-in user changed.")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and (
        request.headers.get("origin") != auth.settings.origin or
        not compare_digest(request.headers.get("x-pathodesk-csrf", "").encode(), session["csrf"].encode())
    ):
        security_event(request, UUID(session["user_id"]), "auth.access_denied", outcome="denied", operation="csrf")
        raise HTTPException(403, "The request could not be verified.")
    return session


def authenticated(request: Request, auth: Authentication = Depends(configured)) -> Principal:
    session = browser_session(request, auth)
    key = request.cookies.get(COOKIE, "")
    try:
        session = auth.renew(key, session)
        active = session is not None and auth.active(session["access_token"], session["subject"])
        if session is not None and not active and session.get("access_expires_at", float("inf")) <= time():
            # The access token may have expired while introspection was in flight.
            session = auth.renew(key, session)
            active = session is not None and auth.active(session["access_token"], session["subject"])
        principal = provisioned(request, auth.settings.issuer, session["subject"]) if active else None
    except (httpx2.HTTPError, OAuthError, ValueError, TypeError, KeyError, SQLAlchemyError, DatabaseFailure):
        raise HTTPException(503, "Identity verification is temporarily unavailable.") from None
    if (not principal or str(principal.id) != session["user_id"]
            or principal.session_generation != session.get("generation", 0)):
        auth.store.revoke(key)
        log.info("Authentication session invalidated")
        raise HTTPException(401, "Sign in to PathoDesk.")
    activity = request.method == "POST" and request.url.path == "/api/auth/activity"
    deadlines = auth.store.confirm(key, activity=activity)
    if not deadlines:
        raise HTTPException(401, "Sign in to PathoDesk.")
    request.state.session_deadlines = deadlines
    request.state.csrf = session["csrf"]
    request.state.auth_time = session.get("auth_time")
    principal = replace(principal, session_digest=auth.store.session_digest(key))
    return replace(principal, request_assertion=_request_assertion(principal))


def cookie(response: Response, key: str, value: str, age: int):
    response.set_cookie(key, value, max_age=age, secure=True, httponly=True, samesite="lax", path="/")


def redirect(url: str):
    return RedirectResponse(url, status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/login")
def login(request: Request, return_to: str = "/", step_up: bool = False, close_after: bool = False,
          resume_user: UUID | None = None,
          auth: Authentication = Depends(configured)):
    state, nonce, verifier, key = (token_urlsafe(32) for _ in range(4))
    opened = time()
    existing_cookie = request.cookies.get(COOKIE, "") if step_up else ""
    existing = browser_session(request, auth) if step_up else None
    try:
        meta = auth.metadata()
        with auth.client() as client:
            url, _ = client.create_authorization_url(
                meta["authorization_endpoint"], state=state, nonce=nonce, code_verifier=verifier, prompt="login",
                **({"max_age": 0} if step_up else {}),
                claims=json.dumps({"id_token": {"acr": {"essential": True, "values": [ACR]}}}),
            )
    except (httpx2.HTTPError, OAuthError, ValueError):
        raise HTTPException(503, "Login provider unavailable.") from None
    pending = {"state": state, "nonce": nonce, "verifier": verifier, "destination": local_destination(return_to)}
    if resume_user is not None and not step_up:
        pending["resume_user"] = str(resume_user)
    if existing is not None:
        pending["step_up"] = {"user_id": existing["user_id"], "cookie": existing_cookie, "opened": opened,
                              "close_after": close_after}
    auth.store.put("login", key, pending, opened + 300,
                   replace=request.cookies.get(FLOW, ""))
    response = redirect(url)
    cookie(response, FLOW, key, 300)
    return response


@router.get("/callback")
def callback(request: Request, state: str = "", code: str = "", auth: Authentication = Depends(configured)):
    pending = auth.store.read("login", request.cookies.get(FLOW, ""), consume=True)
    step_up = pending.get("step_up") if pending else None
    try:
        if not pending or not compare_digest(pending["state"].encode(), state.encode()) or not code:
            raise ValueError("Invalid callback")
        metadata = auth.metadata()
        issued_at = time()
        with auth.client() as client:
            tokens = client.fetch_token(metadata["token_endpoint"], grant_type="authorization_code",
                                        code=code, code_verifier=pending["verifier"])
        keys = httpx2.get(metadata["jwks_uri"], timeout=5, trust_env=False)
        keys.raise_for_status()
        claims = auth.verify_token(tokens["id_token"], keys.json(), pending["nonce"])
        principal = provisioned(request, auth.settings.issuer, claims["sub"])
        if not principal or (pending.get("resume_user") and pending["resume_user"] != str(principal.id)):
            raise ValueError("Account is not provisioned")
        fields = auth.token_fields(tokens, issued_at)
        auth_time = claims.get("auth_time")
        if step_up:
            existing_cookie = request.cookies.get(COOKIE, "")
            if (not compare_digest(existing_cookie, step_up["cookie"]) or str(principal.id) != step_up["user_id"]
                    or type(auth_time) not in (int, float) or not step_up["opened"] - 5 <= auth_time <= time() + 5):
                raise ValueError("Fresh authentication could not be verified")

            def reauthenticate(current):
                if (current["user_id"] != str(principal.id) or current["subject"] != claims["sub"]
                        or current.get("generation", 0) != principal.session_generation):
                    raise ValueError("Session changed during fresh authentication")
                return {**current, **fields, "auth_time": auth_time}

            if auth.store.change_session(existing_cookie, reauthenticate) is None:
                raise ValueError("Session expired during fresh authentication")
            return_page = "/authentication-verified" + ("?close=1" if step_up.get("close_after") else "")
            response = redirect(auth.settings.origin + return_page)
        else:
            expires = issued_at + auth.settings.max_seconds
            key = token_urlsafe(32)
            auth.store.put("session", key, {"user_id": str(principal.id), "subject": claims["sub"], **fields,
                                           "csrf": token_urlsafe(32), "generation": principal.session_generation,
                                           "auth_time": auth_time}, expires, replace=request.cookies.get(COOKIE, ""))
            destination = "/authentication-verified?resume=1" if pending.get("resume_user") else pending["destination"]
            response = redirect(auth.settings.origin + destination)
            cookie(response, COOKIE, key, max(0, int(expires - time())))
        security_event(request, principal.id, "auth.login", operation="fresh_verification" if step_up else "oidc_callback")
        log.info("Authentication login accepted")
    except (httpx2.HTTPError, OAuthError, JoseError, ValueError, KeyError, TypeError, SQLAlchemyError, DatabaseFailure):
        security_event(request, None, "auth.login_failed", outcome="failure", operation="oidc_callback")
        log.warning("Authentication login rejected")
        failure = "/authentication-verified?authentication=failed" if step_up or (
            pending and pending.get("resume_user")
        ) else "/?authentication=failed"
        response = redirect(auth.settings.origin + failure)
    cookie(response, FLOW, "", 0)
    return response


@router.get("/session")
@router.post("/activity")
def current_session(request: Request, principal: Principal = Depends(authenticated)):
    auth = getattr(request.app.state, "authentication", None)
    security_url = auth.settings.issuer + "/account/" if auth else None
    deadlines = getattr(request.state, "session_deadlines", None)
    timing = {"idle_expires_at": int(deadlines[0].timestamp() * 1000),
              "expires_at": int(deadlines[1].timestamp() * 1000),
              "server_time": int(time() * 1000), "idle_timeout": auth.settings.idle_seconds} if deadlines else {}
    return JSONResponse({"id": str(principal.id), "name": principal.name, "roles": principal.roles, **timing,
                         "can_have_cases": principal.has_role("Pathologist"),
                         "csrf": request.state.csrf, "permissions": sorted(principal.permissions),
                         "security_url": security_url, "workspace_preferences": auth is not None},
                        headers={"Cache-Control": "no-store"})


@router.post("/logout")
def logout(request: Request, auth: Authentication = Depends(configured)):
    session = browser_session(request, auth)
    auth.store.revoke(request.cookies.get(COOKIE, ""))
    security_event(request, UUID(session["user_id"]), "auth.logout")
    log.info("Authentication logout")
    url = auth.settings.origin + "/"
    try:
        metadata = auth.metadata()
        url = metadata["end_session_endpoint"] + "?" + urlencode({
            "client_id": auth.settings.client_id, "post_logout_redirect_uri": url,
        })
    except (httpx2.HTTPError, ValueError):
        log.warning("Provider sign-out unavailable")
    response = JSONResponse({"redirect": url}, headers={"Cache-Control": "no-store"})
    cookie(response, COOKIE, "", 0)
    return response
