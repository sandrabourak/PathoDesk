import { api, ApiError, post, put } from "./api";
import type { PatientRecord, ReportSummary, StoredReport } from "./Patients";
import type { Identifier } from "./report";
import { laboratoryIdentifierSystem } from "./report";

export type StorageMode = "checking" | "temporary" | "persistent" | "unavailable";
export type Lease = { lease_id: string; expires_at: string };
export type PersistentDraft = StoredReport & {
  report_status?: string;
  last_save_id?: string | null;
  revision_metadata?: RevisionMetadata | null;
  templates: Record<string, { state: "available" | "unavailable" | "incompatible"; archive_id: string | null }>;
};
export type ReportAccess = {
  case_id: string; status?: string; assigned_pathologist_id?: string | null; can_edit?: boolean; can_claim?: boolean;
  assigned_pathologist_name?: string | null; can_assign?: boolean; can_manage_review?: boolean;
  has_authorized_snapshot?: boolean; can_finalize?: boolean; authorizer_name?: string | null;
  can_start_revision?: boolean; working_revision_active?: boolean; current_issued_version_id?: string | null;
  urgent_warning?: string | null;
};
export type RevisionKind = "amendment" | "addendum";
export type RevisionMetadata = {
  revision_id: string; base_version_id: string; revision_type: RevisionKind;
  reason: string; category?: string | null; impact: "none" | "potential" | "urgent";
  concern_id?: string;
};
export type ClinicalAuthorization = { name: string; title?: string | null; authorized_at: string };
export type AuthorizedReportDocument = {
  referring_organization_name?: string | null;
  draft: StoredReport["draft"]; version_id: string; authorized_at: string; issued_at: string;
  version_number?: number; previous_version_number?: number | null; superseded?: boolean;
  revision_metadata?: RevisionMetadata | null; urgent_warning?: string | null;
  correction_issued?: boolean;
  carried_findings?: (ClinicalAuthorization & { number: number; text: string; reason: string })[];
  original_authorization?: ClinicalAuthorization | null; clinical_authorization?: ClinicalAuthorization | null;
  addenda?: (ClinicalAuthorization & { number: number; text: string; reason: string })[];
  letterhead: { name: string; institute?: string | null; address: string[]; telephone?: string | null;
    fax?: string | null; email?: string | null; timezone: string };
};
export type Assignment = { assigned_pathologist_id: string | null; assigned_pathologist_name?: string | null };
export type PersistentCase = {
  id: string; report_id: string; assigned_pathologist_id?: string | null; accession_number: string; created_at: string; modified_at: string;
  date_received: string; requesting_service: string | null; requesting_physician: string | null;
  organization_id: string | null; specimens: { id: string; specimen_name: string }[];
  requesting_physician_id?: string | null; referring_organization_name?: string | null;
  report_status?: string;
  assigned_pathologist_name?: string | null;
};
type PersistentPatient = Omit<PatientRecord, "external_identifiers" | "laboratory_identifier"> & { identifiers: Identifier[] };

export async function storageMode(signal: AbortSignal): Promise<StorageMode> {
  const requested = new URLSearchParams(location.search).get("storage");
  try {
    if (requested === "temporary") {
      const status = await api<{ available: boolean }>("/temporary/status", { signal });
      return status.available ? "temporary" : "unavailable";
    }
    const response = await fetch("/api/health/ready", { signal });
    const status = await response.json();
    if (response.ok && status.database === "ready" && status.persistent_api_storage === "postgresql") return "persistent";
  } catch (error) {
    if (signal.aborted) throw error;
  }
  return "unavailable";
}

export const persistentPath = (path: string) => `/persistent${path}`;
export const reportPath = (id: string) => persistentPath(`/reports/${id}`);

export function patientRecord(record: PersistentPatient): PatientRecord {
  return { ...record, first_name: record.first_name ?? "", last_name: record.last_name ?? "",
    birth_date: record.birth_date ?? "",
    laboratory_identifier: record.identifiers.find(item => item.system === laboratoryIdentifierSystem)?.value ?? "",
    external_identifiers: record.identifiers.filter(item => item.system !== laboratoryIdentifierSystem) };
}

export async function persistentPatients(query: URLSearchParams, signal: AbortSignal) {
  const records = await api<PersistentPatient[]>(persistentPath(`/patients?${query}`), { signal }, response => {
    if (query.has("laboratory_identifier") && response.headers.get("X-PathoDesk-Laboratory-Search") !== "applied") {
      throw new ApiError("The running backend did not confirm the laboratory filter. Restart PathoDesk and retry the search.",
        response.status, null);
    }
  });
  return records.map(patientRecord);
}

export async function persistentPatient(id: string, explicit = false) {
  return patientRecord(await api<PersistentPatient>(persistentPath(`/patients/${id}${explicit ? "?intent=open" : ""}`)));
}

export const casePageSize = 25;

export async function patientCases(id: string, offset = 0): Promise<ReportSummary[]> {
  const query = offset ? `?limit=${casePageSize}&offset=${offset}` : "";
  const cases = await api<PersistentCase[]>(persistentPath(`/patients/${id}/cases${query}`));
  return cases.map(item => ({ id: item.report_id, case_id: item.id, accession_number: item.accession_number,
    report_date: null, created_at: item.created_at, reporting_pathologist: "", status: item.report_status,
    assigned_pathologist_id: item.assigned_pathologist_id, assigned_pathologist_name: item.assigned_pathologist_name,
    specimen_names: item.specimens.map(specimen => specimen.specimen_name) }));
}

export function uncertainWrite(cause: unknown) {
  return cause instanceof ApiError ? cause.status >= 500
    : cause instanceof Error && cause.message.startsWith("Could not reach");
}

export const acquireLease = (id: string) => post<Lease>(`${reportPath(id)}/lease`, {});
export const renewLease = (id: string, lease: Lease) => put<Lease>(`${reportPath(id)}/lease`, { lease_id: lease.lease_id });

export async function releaseLease(id: string, lease: Lease) {
  await api<void>(`${reportPath(id)}/lease`, {
    method: "DELETE", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lease_id: lease.lease_id }), keepalive: true,
  });
}

export async function readDraft(id: string): Promise<PersistentDraft | null> {
  try {
    return await api<PersistentDraft>(`${reportPath(id)}/draft`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
