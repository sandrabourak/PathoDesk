export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly detail: unknown) {
    super(message);
  }
}

let browserIdentity: { id: string; csrf: string } | undefined;
export function setBrowserIdentity(identity?: { id: string; csrf: string }) {
  browserIdentity = identity;
}

export function isBrowserUser(id: string | undefined) {
  return id !== undefined && browserIdentity?.id === id;
}

export async function api<T>(path: string, options?: RequestInit, validateResponse?: (response: Response) => void): Promise<T> {
  let response: Response;
  try {
    const headers = new Headers(options?.headers);
    if (browserIdentity) {
      headers.set("X-PathoDesk-User", browserIdentity.id);
      if (options?.method && options.method !== "GET") headers.set("X-PathoDesk-CSRF", browserIdentity.csrf);
    }
    response = await fetch(`/api${path}`, { ...options, headers, cache: "no-store" });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error("Could not reach the local PathoDesk API. Check that the backend is running.");
  }
  const data = await response.json().catch(() => null);
  if (response.status === 401) window.dispatchEvent(new Event("pathodesk:session-required"));
  if (response.status === 204) return undefined as T;
  if (!response.ok || data === null) {
    if (typeof data?.detail === "string") throw new ApiError(data.detail, response.status, data.detail);
    if (typeof data?.detail?.code === "string") {
      const messages: Record<string, string> = {
        permission_denied: "You do not have permission for this action.",
        fresh_authentication_required: "This action requires fresh identity verification. Your entries are kept here.",
        identity_administration_unavailable: "The dedicated Keycloak administration client is not configured.",
        identity_provider_failed: "Keycloak could not complete the request. Review the provider settings before retrying.",
        provider_account_not_managed: "A realm administrator must approve this existing identity for PathoDesk account management.",
        activation_unavailable: "The activation code is invalid, expired or already used.",
        activation_required: "Complete activation or issue a new recovery code for this account.",
        account_changed: "The account changed. Refresh the directory before editing it.",
        last_administrator: "This action would remove the last active Administrator.",
        report_not_assigned: "This report can only be edited by its assigned pathologist.",
        invalid_report_status_transition: "The report status changed or this action is no longer available. Reopen the report to review its status.",
        report_cannot_be_finalized: "Only an initial report in Draft or Ready for review can be finalized.",
        report_version_already_exists: "This report already has a clinical version. Reopen the report to review it.",
        finalization_content_changed: "Saved information has changed. Reopen and review the current report before finalizing.",
        finalization_registered_specimens_required: "Register every specimen in the report before finalizing.",
        finalization_specimen_name_required: "Provide a specimen name or a complete legacy type and anatomical source.",
        finalization_template_unavailable: "A saved template definition cannot be verified. Review the affected template before finalizing.",
        finalization_template_incomplete: "Complete the required fields in the saved reporting template before finalizing.",
        assignment_not_allowed: "You do not have permission to change this assignment.",
        assignment_changed: "The case assignment has changed. Reopen the case before trying again.",
        pathologist_not_eligible: "The selected pathologist is no longer eligible.",
        identifier_unavailable: "This identifier is unavailable.",
        editing_lease_held: "This report is being edited in another session.",
        invalid_or_expired_lease: "Editing access expired. Your unsaved changes are still in this editor.",
        stale_draft_revision: "A newer draft is saved. Review the saved version before making further changes.",
        stale_case_metadata: "The case details have changed. Reopen the saved record before making further changes.",
        stale_directory_metadata: "This entry changed while you were editing. Keep a copy of your changes, then reopen the entry to review the saved version.",
        matching_referral_exists: "A directory entry with this name already exists. Select it from the suggestions or confirm that this is a separate entry.",
        referral_unavailable: "This referral is no longer available for selection. Search for another entry.",
        referral_creation_conflict: "The referral changed while this form was open. Search again and select the intended entry.",
        recorded_organization_requires_same_referral: "Correct the recorded organization name separately from changing its association.",
        recorded_physician_name_required: "Enter the recorded physician name or remove the association.",
        stale_patient_revision: "The patient record has changed. Reopen it before submitting corrections.",
        canonical_case_changed: "The registered case details have changed. Reopen the saved draft to review them.",
        canonical_patient_changed: "The patient record has changed. Reopen the saved draft to review the current demographics.",
        canonical_specimen_changed: "The registered specimen details have changed. Reopen the saved draft to review them.",
        incompatible_template_association: "Select a compatible specimen name from the catalog or enter the specimen as free text.",
        correct_provisional_identity_before_registration: "Correct and save the provisional specimen name in the editor before registering it.",
        accession_already_registered: "This accession already belongs to a registered case.",
        laboratory_identifier_sequence_exhausted: "The laboratory patient numbering capacity has been reached. Contact the laboratory administrator.",
        laboratory_identifier_reserved: "PathoDesk assigns the laboratory patient number during registration.",
        issuing_authority_not_configured: "The selected issuing authority is no longer configured. Reopen the form to refresh the list.",
        issuing_authorities_unavailable: "The issuing authority directory is unavailable.",
        amendment_workflow_required: "This report requires the separate amendment workflow.",
        template_unavailable: "The archived template version is unavailable. The saved form and report text are preserved.",
        template_incompatible: "The archived template does not apply to the current specimen context. The saved form and report text are preserved.",
      };
      const code: string = data.detail.code;
      if (["invalid_request", "invalid_clinical_data"].includes(code) && Array.isArray(data.detail.issues)) {
        const issues: { code: string; path?: (string | number)[] }[] = data.detail.issues;
        const guidance: Record<string, string> = {
          collection_before_birth: "Enter the reason for the prenatal collection.",
          receipt_before_collection: "The receipt date must be on or after the collection date.",
          future_collection: "The collection date cannot be in the future.",
          future_birth: "The date of birth cannot be in the future.",
          future_receipt: "The receipt date cannot be in the future.",
          demographic_required: "Enter the missing demographic information or record an explicit reason.",
          diagnosis_coverage: "Enter the diagnosis and review that it covers all specimens.",
          review_required: "Resolve the pending diagnosis or specimen findings review.",
        };
        const fields = issues.map(issue => issue.path?.filter(part => part !== "body")
          .map(part => String(part).replaceAll("_", " ")).join(" / ")).filter(Boolean);
        const advice = [...new Set(issues.map(issue => guidance[issue.code]).filter(Boolean))].join(" ");
        throw new ApiError(fields.length ? `Check the following fields: ${fields.join(", ")}.`
          + (advice ? ` ${advice}` : "") : advice || "The request contains incomplete or invalid data.", response.status, data.detail);
      }
      throw new ApiError(messages[code] ?? code.replaceAll("_", " "), response.status, data.detail);
    }
    if (Array.isArray(data?.detail)) {
      throw new ApiError(data.detail.map((issue: { loc: (string | number)[]; msg: string }) => {
        const field = issue.loc.at(-1);
        const labels: Record<string, string> = {
          given_names: "First name", family_name: "Last name", first_name: "First name", last_name: "Last name",
          middle_names: "Middle names", reporting_pathologist: "Reporting pathologist",
          birth_date: "Date of birth", administrative_gender: "Sex",
          accession_number: "Accession number", requesting_service: "Requesting service", specimen_type: "Specimen type",
          requesting_physician: "Requesting physician", date_received: "Date received", fixative_preservation: "Fixative / preservation",
          anatomical_source: "Anatomical source", specimen_name: "Specimen name", collection_date: "Collection date",
          identifier: "Specimen identifier", value: "Patient identifier",
        };
        const message = issue.msg.replace(/^Value error, /, "")
          .replace("String should have at least 1 character", "Enter a value");
        return field && field !== "body" ? `${labels[field] ?? String(field).replaceAll("_", " ")}: ${message}` : message;
      }).join("\n"), response.status, data.detail);
    }
    throw new ApiError("The local API could not complete this request. Check that the backend is running and try again.",
      response.status, data?.detail);
  }
  validateResponse?.(response);
  return data as T;
}

export function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return api<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
}

export function put<T>(path: string, body: unknown): Promise<T> {
  return api<T>(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export const errorMessage = (error: unknown) =>
  error instanceof Error ? error.message : "The request failed.";
