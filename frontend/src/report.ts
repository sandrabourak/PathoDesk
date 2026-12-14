export const reportSections = {
  diagnosis: "Diagnosis",
  clinical_information: "Clinical information",
  comments: "Comments",
} as const;
export const specimenSections = {
  gross_description: "Gross description",
  microscopic_description: "Microscopic description",
  immunohistochemistry: "Immunohistochemistry",
  special_stains: "Special stains",
  molecular_studies: "Molecular studies",
} as const;

export type ReportSection = keyof typeof reportSections;
export type SpecimenSection = keyof typeof specimenSections;
export const optionalFindings = ["immunohistochemistry", "special_stains", "molecular_studies"] as const;
export type OptionalFinding = typeof optionalFindings[number];
export type Section = ReportSection | SpecimenSection;
export type TemplateSection = Exclude<Section, "special_stains" | "molecular_studies">;
export const sectionNames = { ...reportSections, ...specimenSections };

export type TemplateMode = "narrative" | "synoptic";
export type ChoiceInput = { choices: (string | null)[]; other: string };
export type TemplateInput = string | string[] | ChoiceInput;
export type TemplateForm = {
  templateId: string;
  templateVersion: string;
  optional: string[];
  inputs: Record<string, TemplateInput>;
  mode: TemplateMode;
  generatedText: string;
  insertedText: string;
};
export type TemplateOwner = { scope: "report" } | { scope: "specimen"; specimenId: string };
export type TemplateContext = {
  specimenId: string;
  specimenIdentifier: string;
  catalogName: string;
  specimenType: string | null;
  anatomicalSource: string | null;
};
export type TemplateContribution = TemplateForm & {
  id: string;
  reportId: string;
  section: TemplateSection;
  owner: TemplateOwner;
  context: TemplateContext;
  location: ContributionLocation;
};
export type TemplateCommit = {
  form: TemplateForm;
  contributionId?: string;
  context: TemplateContext;
  expectedText: string;
  placement: "append" | "replace" | "update" | TextRange;
};

export type Identifier = { system: string; value: string };
const hospitalIdentifierSystem = "https://pathodesk.example/mrn";
export const laboratoryIdentifierSystem = "https://pathodesk.example/laboratory-patient";

function primaryIdentifierIndex(identifiers: Identifier[]): number {
  const laboratory = identifiers.findIndex(item => item.system === laboratoryIdentifierSystem);
  if (laboratory >= 0) return laboratory;
  const preferred = identifiers.findIndex(item => item.system === hospitalIdentifierSystem);
  return preferred >= 0 ? preferred : 0;
}

export function primaryPatientIdentifier(draft: { identifiers: Identifier[] }): Identifier | undefined {
  return draft.identifiers[primaryIdentifierIndex(draft.identifiers)];
}

export function updatePrimaryPatientIdentifier(draft: Draft, value: string): Draft {
  const identifiers = [...draft.identifiers];
  const index = primaryIdentifierIndex(identifiers);
  identifiers[index] = { system: identifiers[index]?.system ?? hospitalIdentifierSystem, value };
  return { ...draft, identifiers };
}
export const administrativeSexLabels = { female: "Female", male: "Male", other: "Other", unknown: "Unknown" } as const;
export type AdministrativeSex = keyof typeof administrativeSexLabels;
export type SpecimenName = { name: string; specimen_type: string | null; anatomical_source: string | null };
export type Specimen = {
  id: string;
  identifier: string;
  collection_date: string;
  specimen_name: string;
  template_specimen_name: string | null;
  specimen_type: string | null;
  anatomical_source: string | null;
  fixative_preservation?: string | null;
  expandedFindings?: OptionalFinding[];
  findingsReviewRequired?: boolean;
  sections: Record<SpecimenSection, string>;
};

export type SpecimenIdentity = Pick<Specimen, "specimen_name" | "template_specimen_name" | "specimen_type" | "anatomical_source">;

export function normalizedSpecimenName(name: string): string {
  return name.trim().replace(/\s+/g, " ").toLowerCase();
}

export function specimenIdentityChanged(previous: SpecimenIdentity, next: SpecimenIdentity): boolean {
  if (previous.template_specimen_name !== next.template_specimen_name ||
      previous.specimen_type !== next.specimen_type || previous.anatomical_source !== next.anatomical_source) return true;
  return !next.template_specimen_name &&
    normalizedSpecimenName(previous.specimen_name) !== normalizedSpecimenName(next.specimen_name);
}

export function matchesTemplateContext(specimen: Specimen | undefined, context: TemplateContext): boolean {
  return specimen?.id === context.specimenId && specimen.template_specimen_name === context.catalogName
    && specimen.specimen_type === context.specimenType && specimen.anatomical_source === context.anatomicalSource;
}

export function hasSpecimenFindings(draft: Draft, specimen: Specimen): boolean {
  return Object.values(specimen.sections).some(text => Boolean(text.trim())) ||
    draft.templateContributions.some(item => item.owner.scope === "specimen" && item.owner.specimenId === specimen.id);
}
export type Draft = {
  diagnosisReviewRequired?: boolean;
  reportId: string;
  patientId: string;
  identifiers: Identifier[];
  givenNames: string;
  familyName: string;
  birthDate: string;
  sex: AdministrativeSex | null;
  caseId: string;
  accession: string;
  requestingService?: string;
  requestingPhysician?: string;
  dateReceived?: string;
  specimens: Specimen[];
  sections: Record<ReportSection, string>;
  templateContributions: TemplateContribution[];
  pathologist: string;
  pathologistTitle?: string | null;
  reportDate?: string | null;
  supplementaryFindings?: string;
  carriedFindings?: { number: number; text: string; removal_reason?: string | null }[];
  signature?: string | null;
  finalizedAt?: string | null;
  example: boolean;
};
export type NewDraft = {
  report_id: string;
  patient_id: string;
  patient_identifier: Identifier;
  case_id: string;
  accession_number: string;
  specimen_id: string;
  specimen_identifier: string;
};

export function blankSpecimen(id: string, identifier: string): Specimen {
  return {
    id, identifier, collection_date: "", specimen_name: "", template_specimen_name: null,
    specimen_type: null, anatomical_source: null,
    sections: { gross_description: "", microscopic_description: "", immunohistochemistry: "",
      special_stains: "", molecular_studies: "" },
  };
}

export function changeDraftSpecimen(draft: Draft, specimenId: string, action: "reset" | "remove"): Draft {
  const specimen = draft.specimens.find(item => item.id === specimenId);
  if (!specimen) return draft;
  return {
    ...draft,
    diagnosisReviewRequired: reportTextOrNull(draft.sections.diagnosis) !== null &&
      (Boolean(draft.diagnosisReviewRequired) || action === "remove" || hasSpecimenFindings(draft, specimen)),
    specimens: action === "remove"
      ? draft.specimens.filter(item => item.id !== specimenId)
      : draft.specimens.map(item => item.id === specimenId
        ? { ...item, expandedFindings: [], findingsReviewRequired: false,
          sections: blankSpecimen(item.id, item.identifier).sections } : item),
    templateContributions: draft.templateContributions.filter(item =>
      item.owner.scope === "report" || item.owner.specimenId !== specimenId),
  };
}

export function emptyDraft(data: NewDraft): Draft {
  return {
    reportId: data.report_id, patientId: data.patient_id, identifiers: [data.patient_identifier],
    givenNames: "", familyName: "", birthDate: "", sex: null,
    caseId: data.case_id, accession: data.accession_number,
    specimens: [blankSpecimen(data.specimen_id, data.specimen_identifier)],
    sections: { diagnosis: "", clinical_information: "", comments: "" },
    templateContributions: [],
    pathologist: "", example: false,
  };
}

export type ReportSnapshot = {
  id: string;
  patient: {
    id: string; identifiers: Identifier[]; given_names: string; family_name: string; birth_date: string | null;
    administrative_gender: AdministrativeSex | null;
    cases: { id: string; accession_number: string; requesting_service?: string | null;
      requesting_physician?: string | null; date_received?: string | null;
      specimens: (Omit<Specimen, "sections" | "expandedFindings" | "findingsReviewRequired" | "collection_date" | "specimen_name"> &
        { collection_date: string | null; specimen_name: string | null })[];
    }[];
  };
  case_id: string;
  reporting_pathologist: string;
  pathologist_title?: string | null;
  report_date?: string | null;
  signature?: string | null;
  finalized_at?: string | null;
  specimen_findings: ({ specimen_id: string } & Partial<Record<OptionalFinding, string | null>>
    & Record<Exclude<SpecimenSection, OptionalFinding>, string | null>)[];
} & Record<ReportSection, string | null>;

const omittedIfBlank = (value: string) => value.trim() ? value : null;

// Match Python's whitespace set and the browser's standalone BOM handling.
export function reportTextOrNull(value?: string | null): string | null {
  return value == null || /^[\p{White_Space}\x1c-\x1f\uFEFF]*$/u.test(value) ? null : value;
}

export function reportSnapshot(draft: Draft): ReportSnapshot {
  return {
    id: draft.reportId,
    patient: {
      id: draft.patientId,
      identifiers: draft.identifiers.map(item => ({ ...item })),
      given_names: draft.givenNames,
      family_name: draft.familyName,
      birth_date: draft.birthDate || null,
      administrative_gender: draft.sex,
      cases: [{
        id: draft.caseId, accession_number: draft.accession,
        requesting_service: omittedIfBlank(draft.requestingService ?? ""),
        requesting_physician: omittedIfBlank(draft.requestingPhysician ?? ""),
        date_received: draft.dateReceived || null,
        specimens: draft.specimens.map(({ sections, expandedFindings, findingsReviewRequired, ...specimen }) => ({
          ...specimen, specimen_name: omittedIfBlank(specimen.specimen_name),
          fixative_preservation: omittedIfBlank(specimen.fixative_preservation ?? ""),
          collection_date: specimen.collection_date || null,
        })),
      }],
    },
    case_id: draft.caseId,
    diagnosis: reportTextOrNull(draft.sections.diagnosis),
    clinical_information: reportTextOrNull(draft.sections.clinical_information),
    comments: reportTextOrNull(draft.sections.comments),
    reporting_pathologist: draft.pathologist,
    pathologist_title: draft.pathologistTitle,
    report_date: draft.reportDate,
    signature: draft.signature,
    finalized_at: draft.finalizedAt,
    specimen_findings: draft.specimens.map(({ id, sections }) => ({
      specimen_id: id,
      gross_description: reportTextOrNull(sections.gross_description),
      microscopic_description: reportTextOrNull(sections.microscopic_description),
      immunohistochemistry: reportTextOrNull(sections.immunohistochemistry),
      special_stains: reportTextOrNull(sections.special_stains),
      molecular_studies: reportTextOrNull(sections.molecular_studies),
    })),
  };
}

export function exampleDraft(report: ReportSnapshot): Draft {
  const selectedCase = report.patient.cases.find(item => item.id === report.case_id);
  if (!selectedCase) throw new Error("The synthetic example is missing its case.");
  return {
    reportId: report.id, patientId: report.patient.id, identifiers: report.patient.identifiers.map(item => ({ ...item })),
    givenNames: report.patient.given_names, familyName: report.patient.family_name, birthDate: report.patient.birth_date ?? "",
    sex: report.patient.administrative_gender ?? null, pathologist: report.reporting_pathologist,
    caseId: selectedCase.id, accession: selectedCase.accession_number, example: true,
    requestingService: selectedCase.requesting_service ?? "",
    requestingPhysician: selectedCase.requesting_physician ?? "",
    dateReceived: selectedCase.date_received ?? "",
    pathologistTitle: report.pathologist_title, reportDate: report.report_date,
    signature: report.signature, finalizedAt: report.finalized_at,
    templateContributions: [],
    sections: {
      diagnosis: report.diagnosis ?? "",
      clinical_information: report.clinical_information ?? "", comments: report.comments ?? "",
    },
    specimens: selectedCase.specimens.map(specimen => {
      const findings = report.specimen_findings.find(item => item.specimen_id === specimen.id);
      return {
        ...specimen, collection_date: specimen.collection_date ?? "",
        specimen_name: specimen.specimen_name ??
          [specimen.specimen_type, specimen.anatomical_source].filter(Boolean).join(" · "),
        sections: {
          gross_description: findings?.gross_description ?? "",
          microscopic_description: findings?.microscopic_description ?? "",
          immunohistochemistry: findings?.immunohistochemistry ?? "",
          special_stains: findings?.special_stains ?? "",
          molecular_studies: findings?.molecular_studies ?? "",
        },
      };
    }),
  };
}

export function sectionText(draft: Draft, specimenId: string, section: Section): string {
  if (section in reportSections) return draft.sections[section as ReportSection];
  return draft.specimens.find(item => item.id === specimenId)?.sections[section as SpecimenSection] ?? "";
}

function writeSection(draft: Draft, specimenId: string, section: Section, value: string): Draft {
  if (section in reportSections) return {
    ...draft, sections: { ...draft.sections, [section]: value },
    ...(section === "diagnosis" && reportTextOrNull(value) === null ? { diagnosisReviewRequired: false } : {}),
  };
  return {
    ...draft, specimens: draft.specimens.map(item => item.id === specimenId
      ? { ...item, sections: { ...item.sections, [section]: value } } : item),
  };
}
import { intersects, trackContribution, type ContributionLocation, type TextRange } from "./templateText";


export function sectionContributions(draft: Draft, specimenId: string, section: Section): TemplateContribution[] {
  return draft.templateContributions.filter(item =>
    item.reportId === draft.reportId && item.section === section
    && (item.owner.scope === "report" || item.owner.specimenId === specimenId));
}

export function updateSection(draft: Draft, specimenId: string, section: Section, value: string): Draft {
  const before = sectionText(draft, specimenId, section);
  if (before === value) return draft;
  const contributions = new Set(sectionContributions(draft, specimenId, section));
  return {
    ...writeSection(draft, specimenId, section, value),
    templateContributions: draft.templateContributions.map(item => contributions.has(item)
      ? { ...item, location: trackContribution(before, value, item.location, item.insertedText) }
      : item),
  };
}

export function commitTemplate(draft: Draft, specimenId: string, section: Section, commit: TemplateCommit): Draft {
  const before = sectionText(draft, specimenId, section);
  if (before !== commit.expectedText || section === "special_stains" || section === "molecular_studies") {
    throw new Error("The report changed. Reopen this template before applying the update.");
  }
  const { form, placement, context, contributionId } = commit;
  const sectionForms = sectionContributions(draft, specimenId, section);
  const previous = sectionForms.find(item => item.id === contributionId);
  const specimen = draft.specimens.find(item => item.id === specimenId);
  if (contributionId) {
    if (!previous || previous.templateId !== form.templateId || previous.templateVersion !== form.templateVersion) {
      throw new Error("The confirmed template or its version has changed. Reopen the template.");
    }
    if (previous.owner.scope === "specimen" && !matchesTemplateContext(specimen, previous.context)) {
      throw new Error("The saved template belongs to a different specimen context. Review the report text manually.");
    }
  } else {
    if (!matchesTemplateContext(specimen, context)) {
      throw new Error("The specimen context changed. Reopen the template before inserting.");
    }
    if (sectionForms.some(item => item.context.specimenId === specimenId && item.templateId === form.templateId)) {
      throw new Error("Update the saved contribution instead of inserting a duplicate.");
    }
  }
  const otherForms = new Set(sectionForms.filter(item => item !== previous));
  let range: TextRange;
  let prefix = "";
  if (placement === "update") {
    if (previous?.location.kind !== "intact" ||
        before.slice(previous.location.start, previous.location.end) !== previous.insertedText) {
      throw new Error("The previous contribution cannot be located reliably. Select where to apply the update.");
    }
    range = previous.location;
  } else if (placement === "replace") {
    if (previous || [...otherForms].some(item => item.location.kind !== "deleted")) {
      throw new Error("Replacing the whole section would affect existing template content.");
    }
    range = { start: 0, end: before.length };
  } else if (placement === "append") {
    if (previous) throw new Error("Update the saved contribution instead of appending a duplicate.");
    range = { start: before.length, end: before.length };
    prefix = before && form.insertedText ? (before.endsWith("\n\n") ? "" : before.endsWith("\n") ? "\n" : "\n\n") : "";
  } else {
    if (!previous || !Number.isInteger(placement.start) || !Number.isInteger(placement.end) ||
        placement.start < 0 || placement.end < placement.start || placement.end > before.length) {
      throw new Error("Select the text to replace or place the cursor where the updated text should go.");
    }
    range = placement;
  }
  for (const item of otherForms) {
    if (item.location.kind === "intact" && intersects(range, item.location)) {
      throw new Error("Your selection overlaps another template contribution. Select a different range.");
    }
  }
  const insert = prefix + form.insertedText;
  const after = before.slice(0, range.start) + insert + before.slice(range.end);
  const shift = insert.length - (range.end - range.start);
  const templateContributions = draft.templateContributions.filter(item => item !== previous).map(item => {
    if (!otherForms.has(item) || item.location.kind !== "intact" || item.location.start < range.end) return item;
    return { ...item, location: { kind: "intact" as const, start: item.location.start + shift,
      end: item.location.end + shift } };
  });
  const owner: TemplateOwner = section in reportSections ? { scope: "report" } : { scope: "specimen", specimenId };
  templateContributions.push({ ...form, id: previous?.id ?? crypto.randomUUID(), reportId: draft.reportId,
    owner: previous?.owner ?? owner, context: previous?.context ?? context, section, location: form.insertedText
    ? { kind: "intact", start: range.start + prefix.length, end: range.start + insert.length }
    : { kind: "deleted" } });
  return { ...writeSection(draft, specimenId, section, after), templateContributions };
}
