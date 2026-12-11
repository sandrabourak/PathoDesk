"""Keycloak browser authentication. Provider credentials and tokens stay server-side."""

from dataclasses import dataclass, field
import json
import logging
import os
import re
from secrets import compare_digest, token_urlsafe
from threading import RLock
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

from .api_database import get_database_runtime
from .db_models import Role, User, UserRole
from .db_runtime import DatabaseFailure
from .patients import PatientSession

# Use the server diagnostic log without enabling request URL logging.
log = logging.getLogger("uvicorn.error").getChild("pathodesk.authentication")
router = APIRouter(prefix="/api/auth")
COOKIE = "__Host-pathodesk"
FLOW = "__Host-pathodesk-flow"
ACR = "2"
ROLES = ("Development Superadmin", "Administrator", "Accessioning Staff", "Pathologist", "External Clinician")
LOCAL = {"127.0.0.1", "localhost", "::1"}
DESTINATION = re.compile(r"/(?:reports|patients)(?:/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?", re.I)


def local_destination(value: str) -> str:
    path, _, query = value.partition("?")
    if path != "/" and not DESTINATION.fullmatch(path):
        return "/"
    return path + ("?storage=temporary" if query == "storage=temporary" else "")


@dataclass(frozen=True)
class Settings:
    issuer: str
    origin: str
    client_id: str
    secret: str = field(repr=False)

    @classmethod
    def from_environment(cls):
        keys = ("OIDC_ISSUER", "WEB_ORIGIN", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET")
        settings = cls(*(os.environ.get("PATHODESK_" + key, "").strip() for key in keys))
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


@dataclass
class Session:
    principal: Principal
    subject: str
    access_token: str = field(repr=False)
    csrf: str = field(repr=False)
    expires: float
    idle_until: float


@dataclass(frozen=True)
class PendingLogin:
    state: str
    nonce: str
    verifier: str = field(repr=False)
    destination: str
    expires: float


class Authentication:
    """One local worker owns browser sessions and temporary repositories."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.lock = RLock()
        self.pending: dict[str, PendingLogin] = {}
        self.sessions: dict[str, Session] = {}
        self.temporary: dict[UUID, PatientSession] = {}

    def repository(self, principal: Principal):
        with self.lock:
            if principal.id not in self.temporary:
                self.temporary[principal.id] = PatientSession()
            return self.temporary[principal.id]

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

    def active(self, session: Session):
        metadata = self.metadata()
        with self.client() as client:
            response = client.introspect_token(metadata["introspection_endpoint"], token=session.access_token)
            response.raise_for_status()
            claims = response.json()
        return claims.get("active") is True and claims.get("sub") == session.subject


def configured(request: Request) -> Authentication:
    auth = getattr(request.app.state, "authentication", None)
    if auth is None:
        raise HTTPException(503, "Authentication is not configured.")
    return auth


def provisioned(request: Request, issuer: str, subject: str) -> Principal | None:
    with get_database_runtime(request).session() as db:
        user = db.scalar(select(User).where(User.oidc_issuer == issuer, User.oidc_subject == subject,
                                           User.is_active.is_(True), User.synthetic_access.is_(True)))
        if not user:
            return None
        roles = tuple(db.scalars(select(Role.name).join(UserRole).where(
            UserRole.user_id == user.id, Role.is_active.is_(True), Role.name.in_(ROLES)).order_by(Role.name)))
        return Principal(user.id, f"{user.first_name} {user.last_name}", roles) if roles else None


def browser_session(request: Request, auth: Authentication) -> Session:
    key = request.cookies.get(COOKIE, "")
    now = time()
    with auth.lock:
        session = auth.sessions.get(key)
        if session is None or min(session.expires, session.idle_until) <= now:
            auth.sessions.pop(key, None)
            raise HTTPException(401, "Sign in to PathoDesk.")
    if request.headers.get("x-pathodesk-user", str(session.principal.id)) != str(session.principal.id):
        raise HTTPException(401, "The signed-in user changed.")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and (
        request.headers.get("origin") != auth.settings.origin or
        not compare_digest(request.headers.get("x-pathodesk-csrf", "").encode(), session.csrf.encode())
    ):
        raise HTTPException(403, "The request could not be verified.")
    return session


def authenticated(request: Request, auth: Authentication = Depends(configured)) -> Principal:
    session = browser_session(request, auth)
    key = request.cookies.get(COOKIE, "")
    try:
        active = auth.active(session)
        principal = provisioned(request, auth.settings.issuer, session.subject) if active else None
    except (httpx2.HTTPError, OAuthError, ValueError, SQLAlchemyError, DatabaseFailure):
        raise HTTPException(503, "Identity verification is temporarily unavailable.") from None
    with auth.lock:
        if not principal or principal.id != session.principal.id:
            auth.sessions.pop(key, None)
            log.info("Authentication session invalidated")
            raise HTTPException(401, "Sign in to PathoDesk.")
        if auth.sessions.get(key) is not session or min(session.expires, session.idle_until) <= time():
            raise HTTPException(401, "Sign in to PathoDesk.")
        lease_heartbeat = request.method == "PUT" and request.url.path.endswith("/lease")
        if request.url.path != "/api/auth/session" and not lease_heartbeat:
            session.idle_until = time() + 900
    request.state.csrf = session.csrf
    return principal


def cookie(response: Response, key: str, value: str, age: int):
    response.set_cookie(key, value, max_age=age, secure=True, httponly=True, samesite="lax", path="/")


def redirect(url: str):
    return RedirectResponse(url, status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/login")
def login(return_to: str = "/", auth: Authentication = Depends(configured)):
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
    with auth.lock:
        now = time()
        auth.pending = {key: entry for key, entry in auth.pending.items() if entry.expires > now}
        if len(auth.pending) >= 500:
            raise HTTPException(503, "Sign in temporarily unavailable.")
        auth.pending[key] = PendingLogin(state, nonce, verifier, local_destination(return_to), now + 300)
    response = redirect(url)
    cookie(response, FLOW, key, 300)
    return response


@router.get("/callback")
def callback(request: Request, state: str = "", code: str = "", auth: Authentication = Depends(configured)):
    with auth.lock:
        pending = auth.pending.pop(request.cookies.get(FLOW, ""), None)
    try:
        if not pending or pending.expires <= time() or not compare_digest(pending.state.encode(), state.encode()) or not code:
            raise ValueError("Invalid callback")
        metadata = auth.metadata()
        with auth.client() as client:
            tokens = client.fetch_token(metadata["token_endpoint"], grant_type="authorization_code",
                                        code=code, code_verifier=pending.verifier)
        keys = httpx2.get(metadata["jwks_uri"], timeout=5, trust_env=False)
        keys.raise_for_status()
        claims = auth.verify_token(tokens["id_token"], keys.json(), pending.nonce)
        principal = provisioned(request, auth.settings.issuer, claims["sub"])
        expires = min(time() + 3600, float(claims["exp"]), time() + int(tokens["expires_in"]))
        if not principal or expires <= time() or not tokens["access_token"]:
            raise ValueError("Account is not provisioned")
        key = token_urlsafe(32)
        with auth.lock:
            now = time()
            auth.sessions = {key: item for key, item in auth.sessions.items() if min(item.expires, item.idle_until) > now}
            if len(auth.sessions) >= 500:
                raise ValueError("Session capacity reached")
            auth.sessions.pop(request.cookies.get(COOKIE, ""), None)
            auth.sessions[key] = Session(principal, claims["sub"], tokens["access_token"], token_urlsafe(32), expires, now + 900)
        response = redirect(auth.settings.origin + pending.destination)
        cookie(response, COOKIE, key, int(expires - now))
        log.info("Authentication login accepted")
    except (httpx2.HTTPError, OAuthError, JoseError, ValueError, KeyError, TypeError, SQLAlchemyError, DatabaseFailure):
        log.warning("Authentication login rejected")
        response = redirect(auth.settings.origin + "/?authentication=failed")
    cookie(response, FLOW, "", 0)
    return response


@router.get("/session")
def current_session(request: Request, principal: Principal = Depends(authenticated)):
    return JSONResponse({"id": str(principal.id), "name": principal.name, "roles": principal.roles,
                         "csrf": request.state.csrf}, headers={"Cache-Control": "no-store"})


@router.post("/logout")
def logout(request: Request, auth: Authentication = Depends(configured)):
    browser_session(request, auth)
    with auth.lock:
        auth.sessions.pop(request.cookies.get(COOKIE, ""), None)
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
