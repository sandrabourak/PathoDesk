"""FHIR-specific HTTP transport, discovery and sanitized errors."""

from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest, digest
import base64
import json
import logging
from time import time
from urllib.parse import parse_qsl, urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from fastapi.routing import APIRoute
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from ....authorization import require_declared_policy
from ....clinical_repository import ClinicalError
from ....db_runtime import DatabaseFailure, DatabaseProblem
from ....terminology.values import TerminologyError
from . import FHIR_VERSION, MappingError
from . import exchange
from .export import ExportOutcome, ExportPurpose, Representation, VersionSelection, export_document
from .identity import identifier, source_uuid
from .inbound import PatientInput, RequestInput
from .machine import IntegrationSettings, MachinePrincipal, authenticate_machine, integration_query, throttle
from .serialization import fhir_json

_MEDIA = "application/fhir+json"
_MAX_BODY = 65_536
_MAX_QUERY = 4_096
_DEFAULT_COUNT = 10
_MAX_COUNT = 20
_DOCUMENT_CANONICAL = "https://pathodesk.example/fhir/OperationDefinition/pathology-document"
_RESOURCES = {
    "Patient": ("identifier", "token", True),
    "ServiceRequest": ("identifier", "token", True),
    "DiagnosticReport": ("patient", "reference", False),
}
_OPERATION_TYPES = {
    400: ("invalid", "The request is invalid."),
    401: ("login", "The bearer credential is invalid or absent."),
    403: ("forbidden", "The operation is not permitted."),
    404: ("not-found", "The resource is unavailable."),
    405: ("not-supported", "The interaction is unsupported."),
    406: ("not-supported", "The requested response format is unsupported."),
    409: ("conflict", "The request conflicts with clinical or exchange state."),
    412: ("conflict", "The conditional request could not be satisfied."),
    413: ("too-long", "The request exceeds its size limit."),
    415: ("not-supported", "Use a supported FHIR JSON media type."),
    422: ("invalid", "The clinical resource is invalid or unsupported."),
    429: ("throttled", "The request limit was reached."),
    500: ("exception", "The operation could not be completed."),
    503: ("transient", "The operation is temporarily unavailable."),
}


@dataclass(frozen=True)
class RequestContext:
    runtime: object
    settings: IntegrationSettings
    principal: MachinePrincipal


def response(payload: dict | bytes, status: int = 200, **headers: str) -> Response:
    return Response(payload if isinstance(payload, bytes) else fhir_json(payload), status_code=status,
                    media_type=_MEDIA, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", **headers})


def outcome(status: int) -> Response:
    code, message = _OPERATION_TYPES.get(status, _OPERATION_TYPES[500])
    headers = {"WWW-Authenticate": 'Bearer realm="PathoDesk FHIR"'} if status == 401 else {}
    if status == 429:
        headers["Retry-After"] = "60"
    return response({"resourceType": "OperationOutcome", "issue": [
        {"severity": "error", "code": code, "details": {"text": message}},
    ]}, status, **headers)


def _negotiate(request: Request) -> None:
    accept = request.headers.get("Accept", "*/*")
    if len(accept) > 1024:
        raise ClinicalError(406, "accept_unsupported")
    for option in accept.split(","):
        media, *parameters = (part.strip().lower() for part in option.split(";"))
        if media not in (_MEDIA, "application/json", "application/*", "*/*"):
            continue
        try:
            values = dict(parameter.split("=", 1) for parameter in parameters)
            if (float(values.get("q", "1")) > 0 and
                values.get("fhirversion", "4.0").strip('"') in ("4.0", "4.0.1")):
                return
        except ValueError:
            continue
    raise ClinicalError(406, "accept_unsupported")


def _safe_request(request):
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        raise ClinicalError(404, "not_found")
    if any(key in request.headers for key in ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto")):
        raise ClinicalError(400, "forwarded_headers_unsupported")
    if len(request.scope["query_string"]) > _MAX_QUERY:
        raise ClinicalError(413, "query_limit")
    _negotiate(request)


def _pairs(text: str):
    try:
        pairs = parse_qsl(text, strict_parsing=True, errors="strict", max_num_fields=4)
    except ValueError:
        raise ClinicalError(400, "invalid_search") from None
    result = dict(pairs)
    if len(result) != len(pairs) or any(not value or len(value) > 2048 for value in result.values()):
        raise ClinicalError(400, "invalid_search")
    return result


def _token(value: str):
    system, bar, token = value.partition("|")
    if (not bar or not token or len(system) > 512 or len(token) > 256 or token.strip() != token
        or any(char in value for char in "\\,$") or "|" in token):
        raise ClinicalError(400, "invalid_identifier_token")
    parsed = identifier(system, token)
    return parsed["system"], parsed["value"]


def _condition(request: Request):
    value = request.headers.get("If-None-Exist")
    if value is None:
        return None
    if len(value) > _MAX_QUERY:
        raise ClinicalError(413, "query_limit")
    pairs = _pairs(value)
    if set(pairs) != {"identifier"}:
        raise ClinicalError(400, "conditional_search_unsupported")
    return _token(pairs["identifier"])


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs) or len(result) > 64:
        raise ValueError
    return result


async def _body(request: Request) -> dict:
    media, *parameters = (part.strip().lower() for part in request.headers.get("Content-Type", "").split(";"))
    if media not in (_MEDIA, "application/json") or any(
        item not in ("charset=utf-8", "charset=\"utf-8\"", "fhirversion=4.0", "fhirversion=4.0.1") for item in parameters
    ) or request.headers.get("Content-Encoding", "identity") != "identity":
        raise ClinicalError(415, "media_type")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > _MAX_BODY:
            raise ClinicalError(413, "body_limit")
        data.extend(chunk)
    try:
        def reject_constant(_):
            raise ValueError
        resource = json.loads(data.decode("utf-8"), object_pairs_hook=_object,
                              parse_constant=reject_constant, parse_float=reject_constant)
        if not isinstance(resource, dict):
            raise ValueError
        stack = [(resource, 0)]
        while stack:
            item, depth = stack.pop()
            if depth > 16:
                raise ValueError
            if isinstance(item, dict):
                stack.extend((child, depth + 1) for child in item.values())
            elif isinstance(item, list):
                if len(item) > 64:
                    raise ValueError
                stack.extend((child, depth + 1) for child in item)
            elif isinstance(item, str) and any(
                ord(char) < 32 and char not in "\r\n\t" or 0xD800 <= ord(char) <= 0xDFFF for char in item
            ):
                raise ValueError
        return resource
    except (ValueError, RecursionError):
        raise ClinicalError(400, "invalid_json") from None


def _cursor(key: bytes, principal: MachinePrincipal, criteria: str, position: UUID | None = None, token: str | None = None):
    scope = sha256(f"{principal.issuer}\0{principal.client}\0{principal.subject}\0DiagnosticReport\0{criteria}".encode()).digest()
    if token is None:
        data = position.bytes + (int(time()) + 300).to_bytes(8, "big")
        return base64.urlsafe_b64encode(data + digest(key, scope + data, "sha256")).decode().rstrip("=")
    try:
        raw = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        data, signature = raw[:24], raw[24:]
        if len(raw) != 56 or not compare_digest(signature, digest(key, scope + data, "sha256")):
            raise ValueError
        if int.from_bytes(data[16:], "big") <= time():
            raise ValueError
        return UUID(bytes=data[:16])
    except ValueError:
        raise ClinicalError(400, "invalid_page_cursor") from None


def _search_bundle(base, kind, query, resources, next_cursor=None):
    url = f"{base}/{kind}"
    link = [{"relation": "self", "url": f"{url}?{urlencode(query)}"}]
    if next_cursor:
        link.append({"relation": "next", "url": f"{url}?{urlencode(query | {'_cursor': next_cursor})}"})
    result = {"resourceType": "Bundle", "type": "searchset", "link": link}
    if resources:
        result["entry"] = [{"fullUrl": f"{url}/{resource['id']}", "resource": resource,
                            "search": {"mode": "match"}} for resource in resources]
    return result


def capability():
    resources = []
    for kind, (search, search_type, writable) in _RESOURCES.items():
        item = {"type": kind, "interaction": [{"code": value} for value in
                (("read", "search-type", "create") if writable else ("read", "search-type"))],
                "searchParam": [{"name": search, "type": search_type},
                                {"name": "_count", "type": "number"}]}
        if writable:
            item["conditionalCreate"] = True
        else:
            item["operation"] = [{"name": "document", "definition": _DOCUMENT_CANONICAL}]
        resources.append(item)
    return {"resourceType": "CapabilityStatement", "status": "active", "date": "2026-12-17",
            "kind": "instance", "fhirVersion": FHIR_VERSION, "format": ["json"],
            "implementation": {"description": "PathoDesk synthetic pathology exchange"},
            "rest": [{"mode": "server", "security": {"cors": False,
                      "description": "OAuth 2.0 Client Credentials with introspection and local grants."},
                      "resource": resources}]}


def operation_definition():
    return {"resourceType": "OperationDefinition", "id": "pathology-document", "url": _DOCUMENT_CANONICAL,
            "name": "PathologyDocument", "status": "active", "kind": "operation", "code": "document",
            "system": False, "type": False, "instance": True, "affectsState": False, "resource": ["DiagnosticReport"],
            "description": "Return the current, granted and exchange-eligible pathology document.",
            "parameter": [{"name": "return", "use": "out", "min": 1, "max": "1", "type": "Bundle"}]}


class _SuppressFhirAccessLog(logging.Filter):
    def filter(self, record):
        args = record.args
        return not (isinstance(args, tuple) and len(args) >= 3 and str(args[2]).startswith("/fhir/R4"))


_SCOPED_ERRORS = (ClinicalError, HTTPException, RequestValidationError, DatabaseFailure,
                  ValidationError, MappingError, TerminologyError, ValueError)


class _FhirRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def sanitized(request):
            try:
                return await handler(request)
            except _SCOPED_ERRORS:
                raise
            except Exception as error:
                logging.getLogger("uvicorn.error").error("FHIR request failed (%s)", type(error).__name__)
                return outcome(500)

        return sanitized


def mount_fhir(parent: FastAPI) -> None:
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)
    logging.getLogger("uvicorn.access").addFilter(_SuppressFhirAccessLog())
    app.router.route_class = _FhirRoute
    clinical = APIRouter(route_class=_FhirRoute)

    def configured(request: Request):
        _safe_request(request)
        runtime = getattr(parent.state, "database", None)
        return runtime, IntegrationSettings.load(runtime)

    def authenticated(request: Request):
        runtime, settings = configured(request)
        throttle(runtime, "unauthenticated", 240)
        if request.cookies or len(request.headers.getlist("Authorization")) != 1:
            raise ClinicalError(401, "invalid_token")
        principal = authenticate_machine(settings, request.headers["Authorization"])
        with runtime.session(read_only=True) as session:
            actor = session.scalar(integration_query(principal))
            if actor is None:
                raise ClinicalError(403, "exchange_forbidden")
            actor_id = actor.id
        expensive = request.url.path.endswith("/$document") or request.url.path.endswith("/DiagnosticReport")
        request.state.fhir_actor = actor_id
        throttle(runtime, "expensive:" + str(actor_id) if expensive else "general:" + str(actor_id), 12 if expensive else 90)
        return RequestContext(runtime, settings, principal)

    authenticated.clinical_policy = True
    policy = [Depends(authenticated)]

    @app.get("/metadata")
    def metadata(request: Request):
        configured(request)
        if request.query_params:
            raise ClinicalError(400, "unsupported_parameters")
        return response(capability())

    @app.get("/OperationDefinition/pathology-document")
    def discover_operation(request: Request):
        configured(request)
        if request.query_params:
            raise ClinicalError(400, "unsupported_parameters")
        return response(operation_definition())

    @clinical.get("/DiagnosticReport/{identity}/$document", dependencies=policy)
    def document(request: Request, identity: str, ctx=Depends(authenticated)):
        if request.query_params:
            raise ClinicalError(400, "unsupported_parameters")
        result = export_document(ctx.runtime, ctx.principal, source_uuid(identity), VersionSelection.LATEST_ISSUED,
                                 purpose=ExportPurpose.SYNTHETIC_INTEROPERABILITY, representation=Representation.BASE_R4)
        if result.payload is None:
            code = {ExportOutcome.UNSAFE: 409, ExportOutcome.UNAUTHORIZED: 404,
                    ExportOutcome.UNAVAILABLE: 503}.get(result.outcome, 422)
            return outcome(code)
        return response(result.payload)

    @clinical.get("/{kind}/{identity}", dependencies=policy)
    def read(request: Request, kind: str, identity: str, ctx=Depends(authenticated)):
        if kind not in _RESOURCES:
            raise ClinicalError(404, "not_found")
        if request.query_params:
            raise ClinicalError(400, "unsupported_parameters")
        identity = source_uuid(identity)
        if kind == "DiagnosticReport":
            return response(exchange.reports(ctx.runtime, ctx.principal, identity=identity))
        return response(exchange.read_resource(ctx.runtime, ctx.principal, kind, identity))

    @clinical.get("/{kind}", dependencies=policy)
    def search(request: Request, kind: str, ctx=Depends(authenticated)):
        if kind not in _RESOURCES:
            raise ClinicalError(404, "not_found")
        query = _pairs(request.scope["query_string"].decode("ascii"))
        field = _RESOURCES[kind][0]
        if field not in query or set(query) - {field, "_count", *({"_cursor"} if kind == "DiagnosticReport" else set())}:
            raise ClinicalError(400, "unsupported_parameters")
        raw_count = query.get("_count", str(_DEFAULT_COUNT))
        if not raw_count.isascii() or not raw_count.isdigit() or len(raw_count) > 2 or not 1 <= int(raw_count) <= _MAX_COUNT:
            raise ClinicalError(400, "unsupported_count")
        count = int(raw_count)
        if kind == "DiagnosticReport":
            patient = source_uuid(query[field].removeprefix("Patient/"))
            criteria = f"{patient}:{count}"
            after = (_cursor(ctx.settings.cursor_key, ctx.principal, criteria, token=query["_cursor"])
                     if "_cursor" in query else None)
            def prepare(resources, following):
                cursor = (_cursor(ctx.settings.cursor_key, ctx.principal, criteria, position=following)
                          if following else None)
                return fhir_json(_search_bundle(ctx.settings.base, kind, query, resources, cursor))

            return response(exchange.reports(ctx.runtime, ctx.principal, patient=patient, after=after,
                                             count=count, prepare=prepare))
        return response(exchange.search_identifier(
            ctx.runtime, ctx.principal, kind, _token(query[field]),
            prepare=lambda resources: fhir_json(_search_bundle(ctx.settings.base, kind, query, resources))))

    @clinical.post("/{kind}", dependencies=policy)
    def create(request: Request, kind: str, ctx=Depends(authenticated), body=Depends(_body)):
        if kind not in _RESOURCES or not _RESOURCES[kind][2]:
            raise ClinicalError(405, "unsupported_interaction")
        if (request.query_params or request.headers.get("Prefer") not in (None, "return=representation")
            or any(key in request.headers for key in ("if-match", "if-none-match", "if-modified-since"))):
            raise ClinicalError(400, "unsupported_parameters")
        condition = _condition(request)
        if kind == "Patient":
            resource, created, identity = exchange.import_patient(ctx.runtime, ctx.principal, PatientInput.model_validate(body), condition)
        else:
            resource, created, identity = exchange.import_request(ctx.runtime, ctx.principal, RequestInput.model_validate(body), condition)
        return response(resource, 201 if created else 200, Location=f"{ctx.settings.base}/{kind}/{identity}")

    async def transport_error(request, error):
        if isinstance(error, (ClinicalError, HTTPException)):
            status = error.status if isinstance(error, ClinicalError) else error.status_code
        elif isinstance(error, DatabaseFailure):
            status = 409 if error.problem in (DatabaseProblem.INTEGRITY, DatabaseProblem.SERIALIZATION,
                                              DatabaseProblem.DEADLOCK) else 503
        elif isinstance(error, MappingError) and str(error).startswith("exchange_safety_"):
            status = 409
        else:
            status = 422 if request.method == "POST" else 400
        # The failure audit has no unverified clinical identity or submitted data.
        runtime = getattr(parent.state, "database", None)
        if runtime is not None and (status != 429 and (status in (401, 403) or hasattr(request.state, "fhir_actor"))):
            try:
                from starlette.concurrency import run_in_threadpool
                def audit_failure():
                    with runtime.transaction() as session:
                        exchange.operation_audit(session, getattr(request.state, "fhir_actor", None),
                                                 "request", "fhir", status="denied", classification=str(status), action="fhir.security")
                await run_in_threadpool(audit_failure)
            except DatabaseFailure:
                logging.getLogger(__name__).error("Could not persist a FHIR security audit event")
        return outcome(status)

    for error_type in _SCOPED_ERRORS:
        app.add_exception_handler(error_type, transport_error)
    require_declared_policy(clinical)
    app.include_router(clinical)
    parent.mount("/fhir/R4", app)
