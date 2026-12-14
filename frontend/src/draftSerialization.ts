import type {
  ReportSection, Draft, Identifier, Specimen, TemplateContribution,
} from "./report";

export type SerializedTemplateContribution = Pick<TemplateContribution, "section" | "optional" | "inputs" | "mode" | "location"> & {
  id: string;
  report_id: string;
  template_id: string;
  template_version: string;
  owner: { scope: "report" } | { scope: "specimen"; specimen_id: string };
  context: {
    specimen_id: string; specimen_identifier: string; catalog_name: string;
    specimen_type: string | null; anatomical_source: string | null;
  };
  generated_text: string;
  inserted_text: string;
};

export type SerializedSpecimen = Omit<Specimen, "collection_date" | "expandedFindings" | "findingsReviewRequired"> & {
  collection_date: string | null;
  expanded_findings: NonNullable<Specimen["expandedFindings"]>;
  findings_review_required?: boolean;
};

export type SerializedReportDraft = {
  id: string;
  patient: {
    id: string;
    identifiers: Identifier[];
    given_names: string;
    family_name: string;
    birth_date: string | null;
    administrative_gender: Draft["sex"];
  };
  case: {
    id: string;
    accession_number: string;
    requesting_service: string | null;
    requesting_physician: string | null;
    date_received: string | null;
    specimens: SerializedSpecimen[];
  };
  reporting_pathologist: string;
  pathologist_title: string | null;
  report_date: string | null;
  supplementary_findings?: string;
  carried_findings?: NonNullable<Draft["carriedFindings"]>;
  signature: string | null;
  finalized_at: string | null;
  sections: Record<ReportSection, string>;
  diagnosis_review_required: boolean;
  template_contributions: SerializedTemplateContribution[];
  is_example: boolean;
};

export function serializeDraft(draft: Draft): SerializedReportDraft {
  return {
    id: draft.reportId,
    patient: {
      id: draft.patientId, identifiers: draft.identifiers.map(item => ({ ...item })),
      given_names: draft.givenNames, family_name: draft.familyName, birth_date: draft.birthDate || null,
      administrative_gender: draft.sex,
    },
    case: {
      id: draft.caseId, accession_number: draft.accession,
      requesting_service: draft.requestingService ?? null, requesting_physician: draft.requestingPhysician ?? null,
      date_received: draft.dateReceived || null,
      specimens: draft.specimens.map(({ expandedFindings, findingsReviewRequired, collection_date, sections, ...specimen }) => ({
        ...specimen, fixative_preservation: specimen.fixative_preservation ?? null,
        findings_review_required: findingsReviewRequired ?? false,
        sections: { ...sections }, collection_date: collection_date || null, expanded_findings: [...(expandedFindings ?? [])],
      })),
    },
    reporting_pathologist: draft.pathologist, pathologist_title: draft.pathologistTitle ?? null,
    report_date: draft.reportDate || null, signature: draft.signature ?? null, finalized_at: draft.finalizedAt ?? null,
    ...(draft.supplementaryFindings ? { supplementary_findings: draft.supplementaryFindings } : {}),
    ...(draft.carriedFindings?.length ? { carried_findings: draft.carriedFindings.map(item => ({
      ...item, removal_reason: item.removal_reason ?? null,
    })) } : {}),
    sections: { ...draft.sections },
    diagnosis_review_required: draft.diagnosisReviewRequired ?? false,
    template_contributions: draft.templateContributions.map(({ reportId, templateId, templateVersion, owner, context, generatedText, insertedText, ...form }) => ({
      ...structuredClone(form), report_id: reportId, template_id: templateId, template_version: templateVersion,
      owner: owner.scope === "report" ? { scope: "report" } : { scope: "specimen", specimen_id: owner.specimenId },
      context: { specimen_id: context.specimenId, specimen_identifier: context.specimenIdentifier,
        catalog_name: context.catalogName, specimen_type: context.specimenType, anatomical_source: context.anatomicalSource },
      generated_text: generatedText, inserted_text: insertedText,
    })),
    is_example: draft.example,
  };
}

export function restoreDraft(saved: SerializedReportDraft): Draft {
  for (const specimen of saved.case.specimens) {
    if (specimen.findings_review_required !== undefined && typeof specimen.findings_review_required !== "boolean") {
      throw new Error("Cannot restore an invalid specimen findings review requirement.");
    }
  }
  const contributionIds = new Set<string>();
  for (const contribution of saved.template_contributions) {
    const id = typeof contribution.id === "string" ? contribution.id.toLowerCase() : "";
    if (!id || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id) || contributionIds.has(id)) {
      throw new Error("Cannot restore a draft with missing, malformed or duplicate template contribution IDs.");
    }
    if (typeof contribution.template_version !== "string" || !contribution.template_version.trim()) {
      throw new Error("Cannot restore a template contribution without a recorded version.");
    }
    contributionIds.add(id);
  }
  return {
    reportId: saved.id, patientId: saved.patient.id, identifiers: saved.patient.identifiers.map(item => ({ ...item })),
    givenNames: saved.patient.given_names, familyName: saved.patient.family_name, birthDate: saved.patient.birth_date ?? "",
    sex: saved.patient.administrative_gender, caseId: saved.case.id, accession: saved.case.accession_number,
    requestingService: saved.case.requesting_service ?? undefined,
    requestingPhysician: saved.case.requesting_physician ?? undefined, dateReceived: saved.case.date_received ?? "",
    specimens: saved.case.specimens.map(({ expanded_findings, findings_review_required, collection_date, sections, ...specimen }) => ({
      ...specimen, sections: { ...sections }, collection_date: collection_date ?? "", expandedFindings: [...expanded_findings],
      findingsReviewRequired: findings_review_required ?? false,
    })),
    pathologist: saved.reporting_pathologist, pathologistTitle: saved.pathologist_title,
    reportDate: saved.report_date, signature: saved.signature, finalizedAt: saved.finalized_at,
    supplementaryFindings: saved.supplementary_findings,
    carriedFindings: saved.carried_findings?.map(item => ({ ...item })),
    sections: { ...saved.sections },
    diagnosisReviewRequired: saved.diagnosis_review_required,
    templateContributions: saved.template_contributions.map(({ report_id, template_id, template_version, owner, context, generated_text, inserted_text, ...form }) => ({
      ...structuredClone(form), reportId: report_id, templateId: template_id, templateVersion: template_version,
      owner: owner.scope === "report" ? { scope: "report" } : { scope: "specimen", specimenId: owner.specimen_id },
      context: { specimenId: context.specimen_id, specimenIdentifier: context.specimen_identifier,
        catalogName: context.catalog_name, specimenType: context.specimen_type, anatomicalSource: context.anatomical_source },
      generatedText: generated_text, insertedText: inserted_text,
    })),
    example: saved.is_example,
  };
}
