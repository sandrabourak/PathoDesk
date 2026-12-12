"""Keycloak browser authentication. Provider credentials and tokens stay server-side."""

from base64 import b64decode
from dataclasses import dataclass, field
import json
import logging
import os
import re
from secrets import compare_digest, token_urlsafe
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
from .db_models import Role, User, UserRole
from .db_runtime import DatabaseFailure
from .permissions import OPERATING_LAB, ROLE_DEFAULTS, effective_permissions

# Use the server diagnostic log without enabling request URL logging.
log = logging.getLogger("uvicorn.error").getChild("pathodesk.authentication")
router = APIRouter(prefix="/api/auth")
COOKIE = "__Host-pathodesk"
FLOW = "__Host-pathodesk-flow"
ACR = "2"
ROLES = tuple(ROLE_DEFAULTS)
LOCAL = {"127.0.0.1", "localhost", "::1"}
DESTINATION = re.compile(r"/(?:reports|patients)(?:/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?", re.I)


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

    @classmethod
    def from_environment(cls):
        keys = ("OIDC_ISSUER", "WEB_ORIGIN", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET")
        encryption_key = b64decode(os.environ.get("PATHODESK_SESSION_KEY", ""), altchars=b"-_", validate=True)
        if len(encryption_key) != 32:
            raise ValueError("A 32-byte authentication encryption key is required")
        settings = cls(*(os.environ.get("PATHODESK_" + key, "").strip() for key in keys), encryption_key)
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


class Authentication:
    def __init__(self, settings: Settings, runtime):
        self.settings = settings
        self.store = AuthStore(runtime, settings.session_key, settings.issuer, settings.client_id, settings.origin)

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
        roles = tuple(db.scalars(select(Role.name).join(UserRole).where(
            UserRole.user_id == user.id, Role.is_active.is_(True), Role.name.in_(ROLES)).order_by(Role.name)))
        return Principal(user.id, f"{user.first_name} {user.last_name}", roles,
                         effective_permissions(db, user.id), user.session_generation) if roles else None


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
        raise HTTPException(403, "The request could not be verified.")
    return session


def authenticated(request: Request, auth: Authentication = Depends(configured)) -> Principal:
    session = browser_session(request, auth)
    key = request.cookies.get(COOKIE, "")
    try:
        active = auth.active(session["access_token"], session["subject"])
        principal = provisioned(request, auth.settings.issuer, session["subject"]) if active else None
    except (httpx2.HTTPError, OAuthError, ValueError, SQLAlchemyError, DatabaseFailure):
        raise HTTPException(503, "Identity verification is temporarily unavailable.") from None
    if (not principal or str(principal.id) != session["user_id"]
            or principal.session_generation != session.get("generation", 0)):
        auth.store.revoke(key)
        log.info("Authentication session invalidated")
        raise HTTPException(401, "Sign in to PathoDesk.")
    lease_heartbeat = request.method == "PUT" and request.url.path.endswith("/lease")
    activity = request.url.path != "/api/auth/session" and not lease_heartbeat
    if not auth.store.confirm(key, activity=activity):
        raise HTTPException(401, "Sign in to PathoDesk.")
    request.state.csrf = session["csrf"]
    request.state.auth_time = session.get("auth_time")
    return principal


def cookie(response: Response, key: str, value: str, age: int):
    response.set_cookie(key, value, max_age=age, secure=True, httponly=True, samesite="lax", path="/")


def redirect(url: str):
    return RedirectResponse(url, status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/login")
def login(request: Request, return_to: str = "/", auth: Authentication = Depends(configured)):
    state, nonce, verifier, key = (token_urlsafe(32) for _ in range(4))
    try:
        meta = auth.metadata()
        with auth.client() as client:
            url, _ = client.create_authorization_url(
                meta["authorization_endpoint"], state=state, nonce=nonce, code_verifier=verifier, prompt="login",
                claims=json.dumps({"id_token": {"acr": {"essential": True, "values": [ACR]}}}),
            )
    except (httpx2.HTTPError, OAuthError, ValueError):
        raise HTTPException(503, "Login provider unavailable.") from None
    auth.store.put("login", key, {"state": state, "nonce": nonce, "verifier": verifier,
                                  "destination": local_destination(return_to)}, time() + 300,
                   replace=request.cookies.get(FLOW, ""))
    response = redirect(url)
    cookie(response, FLOW, key, 300)
    return response


@router.get("/callback")
def callback(request: Request, state: str = "", code: str = "", auth: Authentication = Depends(configured)):
    pending = auth.store.read("login", request.cookies.get(FLOW, ""), consume=True)
    try:
        if not pending or not compare_digest(pending["state"].encode(), state.encode()) or not code:
            raise ValueError("Invalid callback")
        metadata = auth.metadata()
        with auth.client() as client:
            tokens = client.fetch_token(metadata["token_endpoint"], grant_type="authorization_code",
                                        code=code, code_verifier=pending["verifier"])
        keys = httpx2.get(metadata["jwks_uri"], timeout=5, trust_env=False)
        keys.raise_for_status()
        claims = auth.verify_token(tokens["id_token"], keys.json(), pending["nonce"])
        principal = provisioned(request, auth.settings.issuer, claims["sub"])
        expires = min(time() + 3600, float(claims["exp"]), time() + int(tokens["expires_in"]))
        if not principal or expires <= time() or not tokens["access_token"]:
            raise ValueError("Account is not provisioned")
        key = token_urlsafe(32)
        auth.store.put("session", key, {"user_id": str(principal.id), "subject": claims["sub"],
                                       "access_token": tokens["access_token"], "csrf": token_urlsafe(32),
                                       "generation": principal.session_generation, "auth_time": claims.get("auth_time")},
                       expires,
                       replace=request.cookies.get(COOKIE, ""))
        response = redirect(auth.settings.origin + pending["destination"])
        cookie(response, COOKIE, key, max(0, int(expires - time())))
        log.info("Authentication login accepted")
    except (httpx2.HTTPError, OAuthError, JoseError, ValueError, KeyError, TypeError, SQLAlchemyError, DatabaseFailure):
        log.warning("Authentication login rejected")
        response = redirect(auth.settings.origin + "/?authentication=failed")
    cookie(response, FLOW, "", 0)
    return response


@router.get("/session")
def current_session(request: Request, principal: Principal = Depends(authenticated)):
    auth = getattr(request.app.state, "authentication", None)
    security_url = auth.settings.issuer + "/account/" if auth else None
    return JSONResponse({"id": str(principal.id), "name": principal.name, "roles": principal.roles,
                         "csrf": request.state.csrf, "permissions": sorted(principal.permissions),
                         "security_url": security_url, "workspace_preferences": auth is not None},
                        headers={"Cache-Control": "no-store"})


@router.post("/logout")
def logout(request: Request, auth: Authentication = Depends(configured)):
    browser_session(request, auth)
    auth.store.revoke(request.cookies.get(COOKIE, ""))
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
