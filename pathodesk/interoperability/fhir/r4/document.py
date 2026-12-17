"""Pure historical pathology document construction."""

from html import escape
import json
from uuid import UUID, uuid5

from ....terminology.pathology import Context, pathology_catalogue
from ....terminology.values import CodeableConcept
from ....terminology.catalogue import Outcome
from . import MappingError
from .identity import (Finding, IdentifierKind, Namespaces, Resource, affiliation_id, bundle_id, source_uuid,
                       document_entry_id, document_reference, observation_id)
from .mapping import _name, _present
from .serialization import MAX_BYTES
from .snapshot import Attribution, DocumentContext
from .terminology import concept_fields

_CATALOGUE = pathology_catalogue()
_FINDINGS = {
    Finding.GROSS: ("Gross description", Context.GROSS_GROUPER),
    Finding.MICROSCOPIC: ("Microscopic description", Context.MICROSCOPIC_GROUPER),
    Finding.IMMUNOHISTOCHEMISTRY: ("Immunohistochemistry", None),
    Finding.SPECIAL_STAINS: ("Special stains", None),
    Finding.MOLECULAR: ("Molecular studies", None),
}
MAX_ENTRIES = 2048


def _concept(context: Context, label: str | None = None) -> dict:
    entries = [entry.coding for entry in _CATALOGUE.entries.values() if context in entry.contexts]
    concept = CodeableConcept(tuple(entries), label)
    if _CATALOGUE.validate(context, concept).outcome is not Outcome.VERIFIED:
        raise MappingError("structural_terminology_unverified")
    return concept_fields(concept)


def _narrative(lines: list[str]) -> dict:
    if sum(map(len, lines)) > MAX_BYTES:
        raise MappingError("fhir_payload_limit")
    text = "\n".join(lines)
    if any(ord(char) < 32 and char not in "\t\n\r" or 0xD800 <= ord(char) <= 0xDFFF
           or char in "\ufffe\uffff" for char in text):
        raise MappingError("invalid_clinical_narrative")
    return {"status": "additional",
            "div": '<div xmlns="http://www.w3.org/1999/xhtml"><pre>'
                   + escape(text).replace("\r", "&#13;") + "</pre></div>"}


class _Graph:
    def __init__(self, context: DocumentContext):
        self.version = context.version_id
        self.entries = {}

    def reference(self, kind: Resource, identity: UUID) -> dict:
        return {"reference": document_reference(document_entry_id(self.version, kind, identity))}

    def add(self, kind: Resource, identity: UUID, **fields: object) -> dict:
        reference = self.reference(kind, identity)
        url = reference["reference"]
        resource = {"resourceType": kind.value, "id": str(identity), **fields}
        if url in self.entries and self.entries[url]["resource"] != resource:
            raise MappingError("conflicting_historical_resource")
        if len(self.entries) >= MAX_ENTRIES and url not in self.entries:
            raise MappingError("fhir_resource_limit")
        self.entries[url] = {"fullUrl": url, "resource": resource}
        return reference


def _author(graph: _Graph, actor: Attribution) -> dict:
    reference = document_reference(document_entry_id(graph.version, Resource.PRACTITIONER, actor.actor_id))
    name = _name((), None, display=actor.name, title=actor.title)
    if reference not in graph.entries:
        graph.add(Resource.PRACTITIONER, actor.actor_id, name=[name])
    else:
        names = graph.entries[reference]["resource"]["name"]
        if name not in names:
            names.append(name)
    return {"reference": reference, "display": _author_display(actor)}


def _specimens(graph: _Graph, context: DocumentContext, namespaces: Namespaces, subject: dict, request: dict | None):
    specimens, results, sections = [], [], []
    for row in context.specimens:
        lines = [f"Specimen {row.identifier}: {row.name}"]
        lines.extend(f"{label}: {value}" for label, value in (
            ("Specimen type", row.specimen_type), ("Anatomical source", row.anatomical_source),
            ("Collection date", row.collection_date), ("Preservation", row.preservation),
        ) if value)
        collection = _present(collectedDateTime=row.collection_date.isoformat() if row.collection_date else None,
                              bodySite={"text": row.anatomical_source} if row.anatomical_source else None)
        display = row.specimen_type or row.name
        specimen = graph.add(Resource.SPECIMEN, row.id, subject=subject, text=_narrative(lines),
                             accessionIdentifier=namespaces.specimen_identifier(context.case.accession_number, row.identifier),
                             **_present(type={"text": display} if display else None, collection=collection or None,
                                        request=[request] if request else None))
        specimens.append(specimen)
        entries = [specimen]
        for finding, value in row.findings:
            if value and value.strip():
                label, binding = _FINDINGS[finding]
                reference = graph.add(Resource.OBSERVATION, observation_id(context.version_id, row.id, finding),
                                      status=context.statuses.observation, subject=subject, specimen=specimen,
                                      code=_concept(binding, label) if binding else {"text": label}, valueString=value)
                results.append(reference)
                entries.append(reference)
                lines.append(f"{label}: {value}")
        sections.append({"title": f"Specimen {row.identifier}", "text": _narrative(lines), "entry": entries})
    return specimens, results, sections


def _author_display(actor: Attribution) -> str:
    return " ".join(part for part in (actor.title, actor.name) if part)


def _patient_narrative(context: DocumentContext) -> dict:
    patient = context.patient
    name = " ".join(part for part in (patient.given_names, patient.family_name) if part)
    lines = ["Patient" + (f": {name}" if name else "")]
    lines.extend(f"Identifier ({item.system}): {item.value}" for item in patient.identifiers)
    if patient.birth_date:
        lines.append(f"Date of birth: {patient.birth_date}")
    if patient.administrative_gender:
        lines.append(f"Administrative gender: {patient.administrative_gender}")
    return _narrative(lines)


def _build_document(context: DocumentContext, namespaces: Namespaces, representation_version: str | None = None) -> dict:
    graph = _Graph(context)
    patient = context.patient_fields()
    patient.pop("id")
    subject = graph.add(Resource.PATIENT, context.patient.id, text=_patient_narrative(context), **patient)
    request = None
    request_lines = []
    if context.examination_request_json:
        fields = json.loads(context.examination_request_json)
        request_id = source_uuid(fields.pop("id"))
        request = graph.add(Resource.REQUEST, request_id, subject=subject, **fields)
        order_identifier = fields["identifier"][0]
        request_lines.append(f"Examination request ({order_identifier['system']}): {order_identifier['value']}")
        if fields["code"].get("text"):
            request_lines.append(f"Requested examination: {fields['code']['text']}")
        if fields.get("authoredOn"):
            request_lines.append(f"Request authored: {fields['authoredOn']}")
        if fields.get("requester"):
            request_lines.append(f"Recorded requester: {fields['requester']['display']}")
        request_lines.extend(f"Request information: {note['text']}" for note in fields.get("note", ()))
    author = _author(graph, context.clinical_author)
    signer = _author(graph, context.revision_author)
    issued = context.issuance.issued_at.isoformat()
    authorized = context.revision_author.authorized_at.isoformat()
    lab = context.letterhead
    lab_lines = [value for value in (lab.get("name"), lab.get("institute"), *lab.get("address", ()),
                                    lab.get("telephone"), lab.get("fax"), lab.get("email")) if value]
    lab_name = lab.get("name") or lab.get("institute")
    laboratory = None
    if lab_name:
        laboratory = (graph.add(Resource.ORGANIZATION, context.laboratory_id, name=lab_name,
                                **_present(address=[{"line": list(lab["address"])}] if lab.get("address") else None))
                      if context.laboratory_id else {"display": lab_name})
    accession = context.case.accession_number
    header = [f"Accession: {accession}", *lab_lines,
              f"Clinical version: {context.version_number} ({context.issuance.revision.value})",
              f"Report findings authorized by {_author_display(context.clinical_author)} "
              f"at {context.clinical_author.authorized_at.isoformat()}",
              f"Issued: {issued}"]
    if context.original_author != context.clinical_author:
        header.append(f"Original report authorized by {_author_display(context.original_author)} "
                      f"at {context.original_author.authorized_at.isoformat()}")
    header.extend(f"{label}: {value}" for label, value in (
        ("Report date", context.report_date), ("Received", context.case.date_received),
        ("Requesting physician", context.case.requesting_physician), ("Requesting service", context.case.requesting_service),
        ("Referring organization", context.referring_organization_name),
    ) if value)
    header.extend(request_lines)
    referral = []
    if context.referring_organization_id and context.referring_organization_name:
        organization = graph.reference(Resource.ORGANIZATION, context.referring_organization_id)
        if organization["reference"] not in graph.entries:
            graph.add(Resource.ORGANIZATION, context.referring_organization_id, name=context.referring_organization_name)
        referral.append({**organization, "display": context.referring_organization_name})
    if context.requesting_physician_id and context.case.requesting_physician:
        referral.append(graph.add(Resource.PRACTITIONER, context.requesting_physician_id,
                                  name=[_name((), None, display=context.case.requesting_physician)]))
    if context.recorded_referral_affiliation:
        referral.append(graph.add(Resource.PRACTITIONER_ROLE,
                                  affiliation_id(context.requesting_physician_id, context.referring_organization_id),
                                  practitioner=referral[1], organization=referral[0]))
    clinical = [{"title": title, "text": _narrative([value])} for title, value in (
        ("Diagnosis", context.diagnosis), ("Clinical information", context.clinical_information),
        ("Comments", context.comments), ("Revision reason", context.revision_reason),
    ) if value and value.strip()]
    specimens, results, sections = _specimens(graph, context, namespaces, subject, request)
    supplements = []
    for item in sorted((*context.carried_findings, *context.addenda), key=lambda row: row.number):
        title = f"Supplementary findings {item.number}"
        lines = [item.text, f"Original attribution: {item.author.title or ''} {item.author.name}".strip(),
                 f"Authorized: {item.author.authorized_at.isoformat()}", f"Issued: {item.issued_at.isoformat()}"]
        if item.reason:
            lines.append(f"Reason: {item.reason}")
        supplements.append({"title": title, "text": _narrative(lines), "author": [_author(graph, item.author)]})
    report = graph.add(Resource.REPORT, context.report_id, status=context.statuses.diagnostic_report,
                       code=_concept(Context.REPORT_CODE), subject=subject, issued=issued, specimen=specimens,
                       identifier=[namespaces.business_identifier(IdentifierKind.REPORT, accession)],
                       resultsInterpreter=[author],
                       **_present(result=results or None, conclusion=context.diagnosis,
                                  performer=[laboratory] if laboratory else None, basedOn=[request] if request else None))
    identity = bundle_id(context.version_id, representation_version)
    predecessor = context.issuance.predecessor_id
    relationships = [{"code": "appends" if context.statuses.diagnostic_report == "appended" else "replaces",
                      "targetIdentifier": namespaces.business_identifier(IdentifierKind.DOCUMENT, str(bundle_id(predecessor, representation_version)))}
                     ] if predecessor else None
    appended = context.statuses.diagnostic_report == "appended"
    composition = graph.add(
        Resource.COMPOSITION, context.composition_id, status=context.statuses.composition,
        type=_concept(Context.REPORT_CODE), subject=subject, date=authorized, author=[author],
        title="Pathology report", text=_narrative(header),
        section=[{"title": "Pathology report", "code": _concept(Context.COMPOSITION_REPORT_SECTION),
                  "entry": [report, *referral], "section": [*clinical, *sections, *supplements]}],
        **_present(relatesTo=relationships, custodian=laboratory,
                   attester=None if appended else [{"mode": "professional", "time": authorized, "party": signer}]),
    )
    if context.issuance.issued_by == context.revision_author.actor_id:
        issuance_actor = signer
    else:
        issuance_actor = graph.reference(Resource.PRACTITIONER, context.issuance.issued_by)
        if issuance_actor["reference"] not in graph.entries:
            graph.add(Resource.PRACTITIONER, context.issuance.issued_by)
    activities = [("Issuance", issued, issuance_actor)]
    if not appended:
        activities.append(("Clinical authorization", authorized, signer))
    for event, time, actor in activities:
        graph.add(Resource.PROVENANCE, uuid5(context.composition_id, event),
                  target=[composition, report], recorded=time, activity={"text": event}, agent=[{"who": actor}])
    first = graph.entries.pop(composition["reference"])
    return {"resourceType": "Bundle", "id": str(identity), "type": "document", "meta": {"lastUpdated": issued},
            "identifier": namespaces.business_identifier(IdentifierKind.DOCUMENT, str(identity)),
            "timestamp": issued, "entry": [first, *graph.entries.values()]}
