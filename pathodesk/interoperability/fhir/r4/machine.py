"""Machine credentials and database-backed FHIR authorization."""

from dataclasses import dataclass, field
import json
import os
import re
from time import time
from urllib.parse import urlsplit
from uuid import UUID

import httpx2 as httpx
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert

from .... import db_models as db
from ....clinical_repository import ClinicalError
from ....db_config import DEMO_DATABASE, DEMO_SCHEMA
from ....permissions import OPERATING_LAB

_SCOPE = "pathodesk-fhir"
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{1,8192}={0,2}")
HUMAN_CLIENT = "pathodesk-web"


@dataclass(frozen=True)
class IntegrationSettings:
    base: str
    issuer: str
    audience: str
    introspection_client: str
    introspection_secret: str = field(repr=False)
    cursor_key: bytes = field(repr=False)

    @classmethod
    def load(cls, runtime):
        if (os.getenv("PATHODESK_FHIR_ENABLED") != "1" or os.getenv("PATHODESK_ENVIRONMENT") != "development"
            or runtime is None or runtime.settings.url.database == DEMO_DATABASE or runtime.settings.schema == DEMO_SCHEMA
            or runtime.settings.url.host not in ("127.0.0.1", "::1", "localhost")):
            raise ClinicalError(404, "not_found")
        try:
            base, issuer, audience, client, secret = (
                os.environ["PATHODESK_FHIR_" + name] for name in
                ("BASE_URL", "ISSUER", "AUDIENCE", "INTROSPECTION_CLIENT", "INTROSPECTION_SECRET")
            )
            key = bytes.fromhex(os.environ["PATHODESK_FHIR_CURSOR_KEY"])
            for value in (base, issuer):
                parsed = urlsplit(value)
                if (parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "::1", "localhost")
                    or parsed.username or parsed.password or parsed.query or parsed.fragment or "\\" in value
                    or any(char.isspace() for char in value) or value.endswith("/") or not parsed.port):
                    raise ValueError
            if (urlsplit(base).path != "/fhir/R4" or not base.isascii() or "/realms/" not in urlsplit(issuer).path
                or len(key) != 32 or client in ("", HUMAN_CLIENT) or audience in ("", HUMAN_CLIENT) or not secret):
                raise ValueError
        except (KeyError, ValueError):
            raise ClinicalError(503, "configuration_unavailable") from None
        return cls(base, issuer, audience, client, secret, key)


@dataclass(frozen=True)
class MachinePrincipal:
    issuer: str
    client: str
    subject: str
    expires_at: int


def _claims(settings: IntegrationSettings, token: str) -> dict:
    url = settings.issuer + "/protocol/openid-connect/token/introspect"
    try:
        # Trust only the configured endpoint, with platform TLS verification.
        with httpx.Client(timeout=httpx.Timeout(4, connect=2), trust_env=False) as client:
            with client.stream("POST", url, auth=(settings.introspection_client, settings.introspection_secret),
                               data={"token": token, "token_type_hint": "access_token"},
                               headers={"Accept": "application/json", "Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                raw = bytearray()
                for block in response.iter_bytes(chunk_size=4096):
                    raw.extend(block)
                    if len(raw) > 32768:
                        raise ValueError
        def unique_claims(pairs):
            claims = dict(pairs)
            if len(claims) != len(pairs):
                raise ValueError
            return claims

        result = json.loads(raw, object_pairs_hook=unique_claims)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (httpx.HTTPError, ValueError, RecursionError):
        raise ClinicalError(503, "identity_provider_unavailable") from None


def authenticate_machine(settings: IntegrationSettings, authorization: str) -> MachinePrincipal:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not _TOKEN.fullmatch(token):
        raise ClinicalError(401, "invalid_token")
    claims = _claims(settings, token)
    client, subject, expires = claims.get("client_id"), claims.get("sub"), claims.get("exp")
    audience = claims.get("aud")
    audiences = [audience] if isinstance(audience, str) else audience
    scope = claims.get("scope")
    not_before = claims.get("nbf", 0)
    if (claims.get("active") is not True or claims.get("iss") != settings.issuer
        or claims.get("typ") != "Bearer" or not isinstance(audiences, list) or settings.audience not in audiences
        or not isinstance(client, str) or not 1 <= len(client) <= 160 or client in (HUMAN_CLIENT, settings.introspection_client)
        or claims.get("azp", client) != client or not isinstance(subject, str) or not 1 <= len(subject) <= 160
        or type(expires) is not int or not time() < expires <= time() + 300
        or type(not_before) is not int or not_before > time()
        or not isinstance(scope, str) or _SCOPE not in scope.split()):
        raise ClinicalError(401, "invalid_token")
    return MachinePrincipal(settings.issuer, client, subject, expires)


def integration_query(principal: MachinePrincipal, permission: str | None = None):
    row = db.FhirIntegration
    query = select(row).where(row.issuer == principal.issuer, row.client_id == principal.client,
                              row.subject == principal.subject, row.laboratory_id == OPERATING_LAB,
                              row.active.is_(True), row.synthetic_access.is_(True),
                              func.statement_timestamp() < func.to_timestamp(principal.expires_at))
    return query.where(row.permissions.contains([permission])) if permission else query


def integration(session, principal: MachinePrincipal, permission: str, *, identity: UUID | None = None):
    query = integration_query(principal, permission)
    result = session.scalar(query if identity is None else query.where(db.FhirIntegration.id == identity),
                            execution_options={"populate_existing": True})
    if result is None:
        raise ClinicalError(403, "exchange_forbidden")
    return result


def throttle(runtime, bucket: str, maximum: int) -> None:
    """A fixed-size set of shared minute counters, committed before clinical work."""
    with runtime.transaction() as session:
        counter = db.FhirRateWindow
        minute = func.floor(func.extract("epoch", func.statement_timestamp()) / 60).cast(counter.minute.type)
        upsert = insert(counter).values(bucket=bucket, minute=minute, attempts=1)
        result = session.scalar(upsert.on_conflict_do_update(
            index_elements=[counter.bucket],
            set_={"minute": minute, "attempts": case((counter.minute == minute, counter.attempts + 1), else_=1)},
            where=(counter.minute != minute) | (counter.attempts < maximum),
        ).returning(counter.attempts))
    if result is None:
        raise ClinicalError(429, "rate_limit")
