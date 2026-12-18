"""Strict, allowlisted inbound FHIR R4 contracts."""

from datetime import date, datetime
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, StringConstraints, model_validator

from ....clinical_repository import ClinicalError
from ....clinical_commands import RegisterPersistentPatient
from ....terminology.pathology import Context, pathology_catalogue
from ....terminology.values import Coding, CodeableConcept
from .identity import identifier, source_uuid
from .terminology import concept_fields

Text = Annotated[StrictStr, StringConstraints(min_length=1, max_length=4000)]
Short = Annotated[StrictStr, StringConstraints(min_length=1, max_length=256)]
_CATALOGUE = pathology_catalogue()


def exact_identifier(system: str, value: str):
    """Validate the shared import and exact-search subset without changing stored identifiers."""
    if (len(system) > 512 or len(value) > 256 or value.strip() != value
        or any(char in "|\\$," or ord(char) == 127 for char in system + value)):
        raise ValueError("Unsupported identifier token")
    return identifier(system, value)


class Inbound(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IdentifierInput(Inbound):
    system: Annotated[StrictStr, StringConstraints(min_length=1, max_length=512)]
    value: Short

    @model_validator(mode="after")
    def validate_token(self):
        exact_identifier(self.system, self.value)
        return self


class HumanNameInput(Inbound):
    family: Short
    given: Annotated[list[Short], Field(min_length=1, max_length=5)]


class PatientInput(Inbound):
    resourceType: Literal["Patient"]
    identifier: Annotated[list[IdentifierInput], Field(min_length=1, max_length=8)]
    name: Annotated[list[HumanNameInput], Field(min_length=1, max_length=1)]
    birthDate: Annotated[StrictStr, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    gender: Literal["male", "female", "other", "unknown"] | None = None

    def command(self):
        names = self.name[0]
        identifiers = [identifier(item.system, item.value) for item in self.identifier]
        if len({(pair["system"], pair["value"]) for pair in identifiers}) != len(identifiers):
            raise ClinicalError(422, "invalid_resource")
        return RegisterPersistentPatient(first_name=names.given[0],
                                         middle_names=" ".join(names.given[1:]) or None, last_name=names.family,
                                         birth_date=date.fromisoformat(self.birthDate), administrative_gender=self.gender,
                                         external_identifiers=identifiers)


class ReferenceInput(Inbound):
    reference: Short


class CodingInput(Inbound):
    system: Short
    code: Short
    version: Short | None = None
    display: Short | None = None
    userSelected: bool | None = Field(default=None, strict=True)


class ExaminationConcept(Inbound):
    text: Text | None = None
    coding: list[CodingInput] = Field(default_factory=list, max_length=8)

    def fields(self):
        concept = CodeableConcept(tuple(Coding(item.system, item.code, item.version, item.display, item.userSelected)
                                        for item in self.coding), self.text)
        if concept.codings:
            result = _CATALOGUE.validate(Context.REQUEST_CODE, concept)
            if result.allowed is not True:
                raise ClinicalError(422, "examination_terminology_unverified")
        if not concept.codings and not concept.text:
            raise ClinicalError(422, "invalid_resource")
        return concept_fields(concept)


class NoteInput(Inbound):
    text: Text


class RequestInput(Inbound):
    resourceType: Literal["ServiceRequest"]
    identifier: Annotated[list[IdentifierInput], Field(min_length=1, max_length=1)]
    subject: ReferenceInput
    status: Literal["active"]
    intent: Literal["order"]
    code: ExaminationConcept
    authoredOn: Annotated[StrictStr, StringConstraints(min_length=10, max_length=35)] | None = None
    requester: ReferenceInput | None = None
    note: list[NoteInput] = Field(default_factory=list, max_length=8)

    def patient_id(self):
        kind, _, value = self.subject.reference.partition("/")
        if kind != "Patient":
            raise ClinicalError(422, "invalid_reference")
        return source_uuid(value)

    def fields(self):
        output = {"status": self.status, "intent": self.intent, "code": self.code.fields()}
        authored = self.authoredOn
        if authored is not None:
            if re_date(authored):
                date.fromisoformat(authored)
            elif ("T" not in authored or datetime.fromisoformat(authored).utcoffset() is None
                  or not _instant.fullmatch(authored)):
                raise ClinicalError(422, "invalid_resource")
            output["authoredOn"] = authored
        if self.note:
            output["note"] = [note.model_dump() for note in self.note]
        return output


_date = re.compile(r"\d{4}-\d{2}-\d{2}")
_instant = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:\.[0-9]+)?(?:Z|[+-](?:(?:0[0-9]|1[0-3]):[0-5][0-9]|14:00))"
)


def re_date(value: str) -> bool:
    return _date.fullmatch(value) is not None
