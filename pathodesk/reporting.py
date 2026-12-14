"""Render supplied report content in a predictable plain-text layout."""

from uuid import UUID

from .models import PathologyReport, SpecimenFindings
from .report_lifecycle import document_label


def _append_section(lines: list[str], title: str, content: str | None) -> None:
    if content is not None:
        lines.extend(("", title, content))


def _append_specimen_section(
    lines: list[str], report: PathologyReport, findings_by_id: dict[UUID, SpecimenFindings],
    field: str, title: str,
) -> None:
    entries = []
    for specimen in report.case.specimens:
        findings = findings_by_id.get(specimen.id)
        if findings is not None and (text := getattr(findings, field)) is not None:
            entries.append(f"Specimen {specimen.identifier}\n{text}")
    if entries:
        _append_section(lines, title, "\n\n".join(entries))


def render_report(report: PathologyReport) -> str:
    case = report.case
    patient = report.patient
    display_name = " ".join(filter(None, (patient.given_names.strip(), patient.family_name.strip())))
    lines = ["PATHOLOGY REPORT", "", f"Patient: {display_name}"]
    for identifier in patient.identifiers:
        lines.append(f"Patient identifier: {identifier.value} ({identifier.system})")
    if patient.birth_date is not None:
        lines.append(f"Date of birth: {patient.birth_date.isoformat()}")
    if patient.administrative_gender is not None:
        lines.append(f"Administrative gender: {patient.administrative_gender.capitalize()}")
    lines.append(f"Accession number: {case.accession_number}")
    if case.requesting_service is not None:
        lines.append(f"Requesting service: {case.requesting_service}")
    if case.requesting_physician is not None:
        lines.append(f"Requesting physician: {case.requesting_physician}")
    if case.date_received is not None:
        lines.append(f"Date received: {case.date_received.isoformat()}")
    if report.report_date is not None:
        lines.append(f"Report date: {report.report_date.isoformat()}")

    findings_by_id = {entry.specimen_id: entry for entry in report.specimen_findings}
    for specimen in case.specimens:
        lines.extend((
            "",
            f"Specimen {specimen.identifier}",
        ))
        if specimen.specimen_name:
            lines.append(f"Specimen name: {specimen.specimen_name}")
        else:
            lines.extend((f"Type: {specimen.specimen_type}", f"Anatomical source: {specimen.anatomical_source}"))
        if specimen.collection_date is not None:
            lines.append(f"Collection date: {specimen.collection_date.isoformat()}")
        if specimen.fixative_preservation is not None:
            lines.append(f"Fixative / preservation: {specimen.fixative_preservation}")
    _append_section(lines, "Diagnosis", report.diagnosis)
    _append_section(lines, "Clinical information", report.clinical_information)
    _append_specimen_section(lines, report, findings_by_id, "gross_description", "Gross description")
    _append_specimen_section(lines, report, findings_by_id, "microscopic_description", "Microscopic description")
    _append_specimen_section(lines, report, findings_by_id, "immunohistochemistry", "Immunohistochemistry")
    _append_specimen_section(lines, report, findings_by_id, "special_stains", "Special stains")
    _append_specimen_section(lines, report, findings_by_id, "molecular_studies", "Molecular studies")
    _append_section(lines, "Comments", report.comments)
    lines.extend(("", f"Reporting pathologist: {report.reporting_pathologist}"))
    if report.pathologist_title is not None:
        lines.append(f"Professional title: {report.pathologist_title}")
    lines.append(f"Status: {document_label()}")
    if report.finalized_at is not None:
        lines.extend((
            f"Recorded signature (unverified): {report.signature}",
            f"Recorded finalization timestamp (unverified): {report.finalized_at.isoformat()}",
        ))
    return "\n".join(lines)
