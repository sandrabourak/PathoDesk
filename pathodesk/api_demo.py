"""Guarded demo approvals and active catalog controls."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert

from . import db_models as db
from .api_accounts import administrative_context
from .api_database import get_database_runtime
from .api_persistent import Database, PersistentRoute
from .authentication import Principal, authenticated
from .authorization import guard
from .clinical_repository import ClinicalError, audit
from .db_config import DEMO_DATABASE, DEMO_MARKER, DEMO_ROLE, DEMO_SCHEMA

router = APIRouter(prefix="/api/administration/demo", route_class=PersistentRoute)
DEMO_PERMISSION = "demo.manage"
Operation = Literal["remove", "load", "reset"]
CLINICAL_TABLES = (
    "patients", "patient_identifiers", "cases", "specimens", "reports", "report_drafts",
    "report_versions", "specimen_findings", "report_version_authorizations", "draft_changes",
    "issued_report_access", "deletion_requests", "accession_counters",
)


def demo_configuration(request):
    runtime = getattr(request.app.state, "database", None)
    if runtime is None or os.environ.get("PATHODESK_DISPOSABLE_DEMO") != "1":
        return False
    settings = runtime.settings
    return (settings.url.database, settings.url.username, settings.schema) == (DEMO_DATABASE, DEMO_ROLE, DEMO_SCHEMA)


def verify_marker(connection):
    if not connection.scalar(text("SELECT datname = :name AND shobj_description(oid, 'pg_database') = :marker "
                                  "FROM pg_database WHERE datname = current_database()"),
                             {"name": DEMO_DATABASE, "marker": DEMO_MARKER}):
        raise ClinicalError(403, "demo_environment_required")


def impact(connection):
    connection.execute(text("SET LOCAL TIME ZONE 'UTC'"))
    connection.execute(text("SET LOCAL DateStyle TO 'ISO, YMD'"))
    query = " UNION ALL ".join(f"""
            SELECT '{table}', count(*),
            encode(sha256(convert_to(coalesce(string_agg(digest, '' ORDER BY digest), ''), 'UTF8')), 'hex')
            FROM (SELECT encode(sha256(convert_to(to_jsonb(record)::text, 'UTF8')), 'hex') AS digest FROM {table} AS record) AS rows
        """ for table in CLINICAL_TABLES)
    rows = connection.execute(text(query)).all()
    counts = {table: count for table, count, _ in rows}
    digests = [digest for _, _, digest in sorted(rows)]
    return counts, sha256("".join(digests).encode()).hexdigest()


def eligible_templates():
    return set(filter(None, (key.strip() for key in os.environ.get("PATHODESK_DEMO_EXPERIMENTAL_TEMPLATES", "").split(","))))


def disabled_templates(request):
    if not demo_configuration(request):
        return set()
    with get_database_runtime(request).session() as session:
        return set(session.scalars(select(db.DisabledDemoTemplate.template_key)))


def require_demo(request, session):
    if not demo_configuration(request):
        raise ClinicalError(403, "demo_environment_required")
    verify_marker(session)


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Operation
    fingerprint: str
    confirmation: str


class TemplateSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.get("/impact", dependencies=[guard(DEMO_PERMISSION)])
def demo_impact(request: Request, session: Database):
    require_demo(request, session)
    # One snapshot covers counts and the associated confirmation fingerprint.
    counts, fingerprint = impact(session)
    return {"counts": counts, "fingerprint": fingerprint, "confirmation": DEMO_DATABASE}


@router.post("/approvals", dependencies=[guard(DEMO_PERMISSION)])
def approve(command: Approval, request: Request, session: Database, principal: Principal = Depends(authenticated)):
    if command.confirmation != DEMO_DATABASE:
        raise ClinicalError(422, "demo_confirmation_required")
    approval = uuid4()
    with session.begin():
        require_demo(request, session)
        permissions = administrative_context(request, session, principal)
        if DEMO_PERMISSION not in permissions:
            raise ClinicalError(403, "permission_denied")
        counts, fingerprint = impact(session)
        if command.fingerprint != fingerprint:
            raise ClinicalError(409, "demo_impact_changed")
        if command.operation == "load" and counts["patients"]:
            raise ClinicalError(409, "demo_load_requires_empty_dataset")
        session.add(db.DemoMaintenanceApproval(id=approval, actor_id=principal.id, operation=command.operation,
                                               fingerprint=fingerprint,
                                               expires_at=datetime.now(timezone.utc) + timedelta(minutes=15)))
        audit(session, principal.id, "demo.maintenance_approved", "demo", approval,
              details={"operation": command.operation, "counts": counts})
    return {"approval_id": approval}


@router.get("/templates", dependencies=[guard(DEMO_PERMISSION)])
def template_switches(request: Request, session: Database):
    from .api import library

    require_demo(request, session)
    disabled = set(session.scalars(select(db.DisabledDemoTemplate.template_key)))
    return [{"id": template_id, "name": library[template_id].label, "enabled": template_id not in disabled}
            for template_id in sorted(eligible_templates() & library.keys())]


@router.put("/templates/{template_id}", status_code=204, dependencies=[guard(DEMO_PERMISSION)])
def switch_template(template_id: str, command: TemplateSwitch, request: Request, session: Database,
                    principal: Principal = Depends(authenticated)):
    from .api import library

    with session.begin():
        require_demo(request, session)
        permissions = administrative_context(request, session, principal)
        if DEMO_PERMISSION not in permissions:
            raise ClinicalError(403, "permission_denied")
        if template_id not in eligible_templates() or template_id not in library:
            raise ClinicalError(404, "demo_template_not_eligible")
        if command.enabled:
            session.execute(delete(db.DisabledDemoTemplate).where(db.DisabledDemoTemplate.template_key == template_id))
        else:
            session.execute(insert(db.DisabledDemoTemplate).values(
                template_key=template_id, disabled_by=principal.id,
            ).on_conflict_do_nothing())
        audit(session, principal.id, "demo.template_catalog_changed", "template", None,
              details={"template_key": template_id, "enabled": command.enabled})
