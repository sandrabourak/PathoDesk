"""Laboratory-scoped, read-only case index. No draft or version joins."""
import base64
import hashlib
import hmac
import json
import os
import time
from datetime import date
from typing import Annotated, Literal
from unicodedata import normalize
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, case, func, literal, or_, select, tuple_
from sqlalchemy.orm import Session

from . import db_models as db
from .authentication import Principal
from .clinical_repository import ClinicalError
from .drafts import CalendarDate
from .numbering import laboratory_search_candidates
from .patients import LAB_SYSTEM
from .permissions import OPERATING_LAB
from .report_lifecycle import REPORT_STATUS_LABELS, ReportStatus

C, P, R, S, U, I = db.Case, db.Patient, db.Report, db.Specimen, db.User, db.PatientIdentifier
Material = Annotated[str, Field(min_length=1, max_length=1024)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegistryCriteria(Contract):
    view: Literal["mine", "all", "unassigned"] = "all"
    search: str = Field("", max_length=160)
    statuses: list[ReportStatus] = Field(default_factory=list, max_length=10)
    materials: list[Material] = Field(default_factory=list, max_length=30)
    assignee: UUID | Literal["unassigned"] | None = None
    start: CalendarDate | None = None
    end: CalendarDate | None = None

    @model_validator(mode="after")
    def bounds(self):
        if len(self.search.split()) > 10 or (self.start and self.end and self.start > self.end):
            raise ValueError("Invalid registry criteria")
        return self


class RegistryQuery(RegistryCriteria):
    sort: Literal["accession", "patient", "received", "material", "pathologist", "status"] = "received"
    descending: bool = Field(True, strict=True)
    cursor: str | None = Field(None, max_length=16384, min_length=1)


class Total(Contract):
    count: int


class Summary(Contract):
    id: UUID
    patient_id: UUID
    report_id: UUID | None
    accession: str
    first_name: str | None
    middle_names: str | None
    last_name: str | None
    received: date | None
    materials: list[str]
    specimen_count: int
    assigned_pathologist_id: UUID | None
    pathologist: str | None
    status: ReportStatus | None


class Batch(Contract):
    rows: list[Summary]
    cursor: str | None
    laboratory_timezone: str | None = None


class Choices(Contract):
    category: Literal["material", "pathologist"]
    search: str = Field("", max_length=160)


class Option(Contract):
    id: str
    name: str


material = func.coalesce(S.specimen_name, func.concat_ws(" \u00b7 ", S.specimen_type, S.anatomical_source))
doctor = func.nullif(func.concat_ws(" ", U.first_name, U.last_name), "")
status_label = case(REPORT_STATUS_LABELS, value=R.status)
patient = func.concat_ws(" ", P.last_name, P.first_name, P.middle_names)


def scope(statement):
    return (statement.select_from(C).join(P, P.id == C.patient_id).join(R, R.case_id == C.id)
            .outerjoin(U, and_(U.id == R.assigned_pathologist_id, U.laboratory_id == OPERATING_LAB))
            .where(P.laboratory_id == OPERATING_LAB))


def contains(column, term):
    return func.lower(func.normalize(column)).contains(normalize("NFC", term).lower(), autoescape=True)


def options(session: Session, query: Choices):
    key, label = (material, material) if query.category == "material" else (U.id, doctor)
    statement = scope(select(key, label))
    if query.category == "material":
        statement = statement.join(S, S.case_id == C.id).where(S.removed_at.is_(None))
    rows = session.execute(statement.where(label != "", contains(label, query.search.strip()))
                           .distinct().order_by(label, key).limit(100))
    return [Option(id=str(identity), name=name) for identity, name in rows]


def matches(term, clinical):
    identifiers = or_(and_(I.system == LAB_SYSTEM, I.value.in_(laboratory_search_candidates(term))),
                      and_(I.system != LAB_SYSTEM, func.lower(I.value) == func.lower(term)))
    fields = [contains(column, term) for column in (C.accession_number, patient,
              case((R.assigned_pathologist_id.is_(None), "Unassigned"), else_=doctor))]
    for column in (P.birth_date, C.date_received):
        fields.extend(func.to_char(column, fmt) == term for fmt in ("DD.MM.YYYY", "YYYY-MM-DD"))
    if clinical:
        fields.append(contains(status_label, term))
    return or_(*fields, select(I.id).where(I.patient_id == P.id, identifiers).exists(),
               select(S.id).where(S.case_id == C.id, S.removed_at.is_(None), contains(material, term)).exists())


class Continuation:
    """Bind the encrypted sort position to this principal, scope and exact query."""
    def __init__(self, key, actor, query):
        self.cipher = AESGCM(hmac.digest(key, b"pathodesk/registry/v1", hashlib.sha256))
        self.context = json.dumps([str(OPERATING_LAB), str(actor.id), sorted(actor.permissions),
                                   query.model_dump(mode="json", exclude={"cursor"})]).encode()

    def encode(self, row):
        nonce = os.urandom(12)
        payload = json.dumps([time.time() + 1800, row.missing, row.order_key, row.id], default=str)
        return base64.urlsafe_b64encode(nonce + self.cipher.encrypt(nonce, payload.encode(), self.context)).decode()

    def decode(self, token, dated):
        try:
            raw = base64.b64decode(token, altchars=b"-_", validate=True)
            if base64.urlsafe_b64encode(raw).decode() != token:
                raise ValueError
            expires, missing, key, identity = json.loads(self.cipher.decrypt(raw[:12], raw[12:], self.context))
            if expires <= time.time():
                raise ValueError
            return missing, date.fromisoformat(key) if dated else key, UUID(identity)
        except (ValueError, InvalidTag):
            raise ClinicalError(422, "invalid_registry_cursor") from None


def matching(statement, actor: Principal, query: RegistryCriteria):
    clinical = "report.read" in actor.permissions
    if (query.view == "mine" and not actor.has_role("Pathologist")) or (not clinical and query.statuses):
        raise ClinicalError(403, "permission_denied")
    statement = scope(statement)
    if query.view == "mine":
        statement = statement.where(R.assigned_pathologist_id == actor.id)
    if query.view == "unassigned" or query.assignee == "unassigned":
        statement = statement.where(R.assigned_pathologist_id.is_(None))
    if isinstance(query.assignee, UUID):
        statement = statement.where(U.id == query.assignee)
    if query.statuses:
        statement = statement.where(R.status.in_(query.statuses))
    if query.materials:
        statement = statement.where(select(S.id).where(S.case_id == C.id, S.removed_at.is_(None), material.in_(query.materials)).exists())
    if query.start:
        statement = statement.where(C.date_received >= query.start)
    if query.end:
        statement = statement.where(C.date_received <= query.end)
    for term in query.search.split():
        statement = statement.where(matches(term, clinical))

    return statement


def count(session: Session, actor: Principal, criteria: RegistryCriteria) -> Total:
    # One report per case and specimen EXISTS predicates keep one row per case.
    statement = matching(select(func.count(C.id)), actor, criteria)
    return Total(count=session.scalar(statement))


def search(session: Session, actor: Principal, query: RegistryQuery, key: bytes) -> Batch:
    clinical = "report.read" in actor.permissions
    if not clinical and query.sort == "status":
        raise ClinicalError(403, "permission_denied")
    first = (select(material).where(S.case_id == C.id, S.removed_at.is_(None)).order_by(S.position, S.id)
             .limit(1).correlate(C).scalar_subquery())
    column = dict(accession=C.accession_number, patient=func.lower(patient), received=C.date_received,
                  material=func.lower(first), pathologist=func.lower(doctor), status=status_label)[query.sort]
    dated = query.sort == "received"
    missing = column.is_(None)
    order_key = func.coalesce(column, date.min if dated else "")
    statement = select(
        C.id, P.id.label("patient_id"), (R.id if clinical else literal(None)).label("report_id"),
        C.accession_number.label("accession"), P.first_name, P.middle_names, P.last_name,
        C.date_received.label("received"), R.assigned_pathologist_id, doctor.label("pathologist"),
        (R.status if clinical else literal(None)).label("status"),
        missing.label("missing"), order_key.label("order_key"))
    statement = matching(statement, actor, query)
    cursor = Continuation(key, actor, query)
    if query.cursor:
        absent, value, identity = cursor.decode(query.cursor, dated)
        position = tuple_(order_key, C.id)
        after = position < (value, identity) if query.descending else position > (value, identity)
        statement = statement.where(or_(and_(missing == absent, after), missing if not absent else False))
    ordering = [item.desc() if query.descending else item.asc() for item in (order_key, C.id)]
    rows = session.execute(statement.order_by(missing, *ordering).limit(51)).all()
    page = rows[:50]
    names = {row.id: [] for row in page}
    if names:
        specimens = (select(S.case_id, material).join(C, C.id == S.case_id).join(P, P.id == C.patient_id)
                     .where(P.laboratory_id == OPERATING_LAB, S.case_id.in_(names), S.removed_at.is_(None))
                     .order_by(S.case_id, S.position, S.id))
        for identity, name in session.execute(specimens):
            names[identity].append(name)
    results = []
    for row in page:
        values = row._asdict()
        del values["missing"], values["order_key"]
        results.append(Summary(**values, materials=names[row.id], specimen_count=len(names[row.id])))
    return Batch(rows=results, cursor=cursor.encode(page[-1]) if len(rows) > 50 else None)
