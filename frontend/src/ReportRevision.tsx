import { useState } from "react";
import { Modal, ErrorText, Field } from "./ui";
import { api, errorMessage, post } from "./api";
import { reportPath, type AuthorizedReportDocument, type Lease, type PersistentDraft, type RevisionKind, type RevisionMetadata } from "./persistence";

const categories = {
  diagnostic: "Diagnostic correction",
  prognostic_predictive: "Prognostic or predictive correction",
  identification: "Identification correction",
  documentation: "Documentation correction",
  other: "Other",
};
const impacts = {
  none: "No significant impact on patient management",
  potential: "Potential impact on patient management",
  urgent: "Urgent patient safety concern",
};
const suggestions: Record<string, string[]> = {
  diagnostic: ["Diagnosis revised following histological review.", "Diagnosis revised following additional investigations.", "Diagnostic interpretation corrected."],
  prognostic_predictive: ["Tumour grade corrected.", "Pathological stage corrected.", "Resection margin status corrected.", "Biomarker interpretation corrected."],
  identification: ["Laterality documentation corrected.", "Anatomical site documentation corrected.", "Specimen designation corrected."],
  documentation: ["Transcription error corrected.", "Report wording clarified.", "Documentation discrepancy corrected."],
  other: ["Other reason — specify below."],
  addendum: ["Additional immunohistochemical findings.", "Additional special stain results.", "Additional molecular pathology results.",
    "Additional ancillary investigation results.", "Supplementary findings following further review.",
    "Additional clinical information received.", "Other reason — specify below."],
};

export function StartReportRevision({ kind, reportId, base, concern, close, started }: {
  kind: RevisionKind; reportId: string; base: string; close: () => void;
  concern?: RevisionFollowup;
  started: (result: PersistentDraft & { lease: Lease }) => void;
}) {
  const [reason, setReason] = useState(concern?.reason ?? "");
  const [category, setCategory] = useState("diagnostic");
  const [impact, setImpact] = useState(concern ? "urgent" : "");
  const [suggestion, setSuggestion] = useState("");
  const [appliedSuggestion, setAppliedSuggestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <Modal title={kind === "amendment" ? "Amend report" : "Add addendum"} close={() => { if (!busy) close(); }}>
    <form onSubmit={event => {
      event.preventDefault();
      setBusy(true);
      setError("");
      void post<PersistentDraft & { lease: Lease }>(`${reportPath(reportId)}/revisions`, {
        kind, reason, impact, base_version_id: base, ...(kind === "amendment" ? { category } : {}),
        ...(concern ? { concern_id: concern.revision_id } : {}),
      }).then(started).catch(cause => setError(errorMessage(cause))).finally(() => setBusy(false));
    }}>
      <div className="modal-scroll form-stack">
      {kind === "amendment" && <Field label="Reason category"><select value={category} onChange={event => {
        setCategory(event.target.value); setSuggestion("");
      }}>
        {Object.entries(categories).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
      </select></Field>}
      <Field label="Suggested reason"><select value={suggestion} onChange={event => {
        const next = event.target.value;
        setSuggestion(next);
        if (next && (!reason.trim() || reason === appliedSuggestion)) {
          setReason(next.startsWith("Other reason") ? "" : next); setAppliedSuggestion(next);
        }
      }}><option value="">Select a suggestion</option>
        {suggestions[kind === "addendum" ? kind : category].map(value => <option key={value}>{value}</option>)}
      </select></Field>
      {suggestion && !suggestion.startsWith("Other reason") && reason && reason !== suggestion && <button type="button"
        className="button secondary" onClick={() => { setReason(suggestion); setAppliedSuggestion(suggestion); }}>Use selected reason</button>}
      <Field required label={kind === "amendment" ? "Reason for amendment" : "Reason for addendum"}>
        <textarea required maxLength={4000} value={reason} onChange={event => setReason(event.target.value)} aria-describedby="revision-reason-help" />
      </Field>
      <p id="revision-reason-help" className="field-note">This reason appears in the issued report.</p>
      <Field label="Clinical impact" required><select required value={impact} disabled={!!concern} onChange={event => setImpact(event.target.value)}>
        <option value="">Select clinical impact</option>
        {Object.entries(impacts).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
      </select></Field>
      {impact === "urgent" && <p role="alert">The affected report will carry an urgent warning while the correction is outstanding.</p>}
      <ErrorText message={error} />
      </div>
      <footer className="modal-footer">
        <button className="button secondary" type="button" disabled={busy} onClick={close}>Cancel</button>
        <button className="button primary" disabled={busy || !reason.trim() || !impact}>Start {kind}</button>
      </footer>
    </form>
  </Modal>;
}

type Attempt = {
  recipient: string; organization: string; method: string; communicated_at: string; outcome: string;
  notification_kind: string; recorded_by?: string; information: string;
};
export type RevisionFollowup = RevisionMetadata & {
  issued_version_id: string | null; urgent_pending: boolean; notification_outstanding: boolean;
  correction_in_progress?: boolean; correction_version_id?: string; warning_outstanding?: boolean;
  resolution_reason?: string; resolved_at?: string;
  attempts: Attempt[]; occurred_at?: string; version_number?: number; physician?: string; service?: string;
  organization?: string; timezone?: string; supplementary_text?: string;
};

export type CanonicalRevisionReview = {
  review_token: string; identity_differences: boolean;
  changes: { field: string; previous: unknown; new: unknown }[];
};

const outcomes = {
  successful: "Successfully notified", failed_contact: "Unable to reach recipient",
  acknowledgment_pending: "Awaiting acknowledgment", acknowledged: "Acknowledged",
};
const communicationKinds = { error_warning: "Warning about affected report", issued_revision: "Issued revision" };
const methods = ["Telephone", "Email", "In person", "Electronic delivery", "Letter", "Other"];

function dateTime(value: Date, zone: string) {
  const values = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {
    timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit",
    minute: "2-digit", hourCycle: "h23",
  }).formatToParts(value).map(part => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}T${values.hour}:${values.minute}`;
}

function communicationInstant(value: string, zone: string) {
  const wall = Date.parse(value + "Z");
  let instant = wall;
  for (let attempt = 0; attempt < 3; attempt++) {
    const rendered = Date.parse(dateTime(new Date(instant), zone) + "Z");
    if (rendered === wall) return new Date(instant).toISOString();
    instant += wall - rendered;
  }
  throw new Error("Enter a valid communication time in the laboratory timezone.");
}

function revisionLabel(item: RevisionFollowup) {
  return [item.revision_type === "amendment" ? "Amendment" : "Addendum",
    item.version_number ? `Version ${item.version_number}` : null, item.occurred_at?.slice(0, 10), item.reason].filter(Boolean).join(" · ");
}

export type FollowupMode = "history" | keyof typeof communicationKinds;

export function ReportRevisionFollowup({ reportId, items, preferred, mode = "history", refresh, close }: {
  reportId: string; items: RevisionFollowup[]; preferred?: string; mode?: FollowupMode;
  refresh: () => Promise<void>; close: () => void;
}) {
  const [selected, setSelected] = useState(preferred ?? [...items].reverse().find(item => item.urgent_pending)?.revision_id ??
    [...items].reverse().find(item => item.notification_outstanding)?.revision_id ?? items.at(-1)?.revision_id);
  const item = items.find(row => row.revision_id === selected) ?? (mode === "history" ? items.at(-1) : undefined);
  const title = mode === "issued_revision" ? "Document notification" :
    mode === "error_warning" ? "Record urgent safety communication" : "Revision follow-up";
  return <Modal title={title} close={close}>
    <div className="modal-scroll form-stack">
      {mode === "history" && items.length > 1 && <Field label="Revision"><select value={item?.revision_id} onChange={event => setSelected(event.target.value)}>
        {[...items].reverse().map(row => <option key={row.revision_id} value={row.revision_id}>{revisionLabel(row)}</option>)}
      </select></Field>}
      {item ? <FollowupForm key={item.revision_id} item={item} items={items} reportId={reportId} refresh={refresh} kind={mode} /> :
        <p>Communication details are unavailable. Close this dialog and reopen the report to retry.</p>}
    </div>
    <footer className="modal-footer"><button className="button secondary" onClick={close}>Close</button></footer>
  </Modal>;
}

function FollowupForm({ item, items, reportId, refresh, kind }: {
  item: RevisionFollowup; items: RevisionFollowup[]; reportId: string; refresh: () => Promise<void>; kind: FollowupMode;
}) {
  const [outcome, setOutcome] = useState("");
  const [method, setMethod] = useState("");
  const [information, setInformation] = useState("");
  const [resolving, setResolving] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const history = items.flatMap(row => row.attempts);
  const latest = history.at(-1);
  const organizations = [item.service, item.organization].filter(Boolean).join(" · ");
  const [organization, setOrganization] = useState(organizations || latest?.organization || "");
  const [organizationEdited, setOrganizationEdited] = useState(false);
  const [recipient, setRecipient] = useState(item.physician || latest?.recipient || "");
  const zone = item.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone;
  const [time, setTime] = useState(() => dateTime(new Date(), zone));
  const suggested = outcome === "failed_contact" ? "Attempted to contact the requesting clinician about the report." :
    kind === "error_warning" ? item.impact === "urgent" ?
      "Requesting clinician informed that an urgent correction is pending." :
      "Requesting clinician informed that review of the affected report is underway." :
      item.revision_type === "addendum" ? `Requesting clinician informed of the additional findings: ${item.reason} ${item.supplementary_text ?? ""}`.trim() :
        `Requesting clinician informed of the amended report and the following correction: ${item.reason}`;

  async function submit(data: FormData, resolve = false) {
    setError("");
    setBusy(true);
    try {
      const body = resolve ? { reason: data.get("reason") } : {
        recipient, organization, method: method === "Other" ? data.get("method_details") : method,
        notification_kind: kind, outcome, communicated_at: communicationInstant(time, zone), information,
      };
      await post(`${reportPath(reportId)}/${resolve ? "resolve-urgent-concern" : "revision-notifications"}`,
        { ...body, revision_id: item.revision_id });
      await refresh();
      if (resolve) setResolving(false);
      else { setInformation(""); setOutcome(""); }
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }
  return <div className="form-stack">
    <strong>{revisionLabel(item)}</strong>
    {item.urgent_pending && <p role="status">Urgent correction outstanding.
      {item.warning_outstanding === false && " Urgent safety communication documented."}</p>}
    {item.correction_version_id && <p>A corrected report was issued for this concern.</p>}
    {item.resolution_reason && <p>Correction no longer required · {item.resolution_reason}</p>}
    {item.notification_outstanding && <p role="status">Notification of the issued revision is outstanding.</p>}
    {kind === "history" && item.urgent_pending && (resolving ? <form className="form-stack" onSubmit={event => {
      event.preventDefault(); void submit(new FormData(event.currentTarget), true);
    }}>
      <p>Confirm that clinical review established that this correction is no longer required.</p>
      <Field label="Documented explanation" required><textarea name="reason" required maxLength={4000} /></Field>
      <div className="workspace-actions"><button type="button" className="button secondary" onClick={() => setResolving(false)}>Cancel</button>
        <button className="button secondary" disabled={busy}>Confirm no correction required</button></div>
    </form> : <div><button className="button secondary compact" onClick={() => setResolving(true)}>Correction no longer required</button></div>)}
    {((kind === "issued_revision" && item.issued_version_id) || (kind === "error_warning" && item.urgent_pending)) && <form className="form-stack" onSubmit={event => {
      event.preventDefault(); void submit(new FormData(event.currentTarget));
    }}>
      <div className="field-pair">
        <Field label="Recipient" required><input list="revision-contacts" value={recipient} required maxLength={400}
          onChange={event => {
            const next = event.target.value, match = [...history].reverse().find(entry => entry.recipient === next);
            setRecipient(next);
            if (!organizationEdited && match) setOrganization(match.organization);
          }} /></Field>
        <Field label="Service or organization" required><input list="revision-organizations" value={organization} required maxLength={400}
          onChange={event => { setOrganizationEdited(true); setOrganization(event.target.value); }} /></Field>
      </div>
      <datalist id="revision-contacts">{[...new Set([item.physician, ...history.map(entry => entry.recipient)])]
        .filter(Boolean).map(value => <option key={value} value={value} />)}</datalist>
      <datalist id="revision-organizations">{[...new Set([item.service, item.organization, ...history.map(entry => entry.organization)])]
        .filter(Boolean).map(value => <option key={value} value={value} />)}</datalist>
      <div className="field-pair">
        <Field label="Communication method" required><select required value={method} onChange={event => setMethod(event.target.value)}>
          <option value="">Select a method</option>{methods.map(value => <option key={value}>{value}</option>)}
        </select></Field>
        <Field label={`Communication time (${zone})`} required><input type="datetime-local" value={time} onChange={event => setTime(event.target.value)} required /></Field>
      </div>
      {method === "Other" && <Field label="Method details" required><input name="method_details" required maxLength={200} /></Field>}
      <Field label="Outcome" required><select required value={outcome} onChange={event => setOutcome(event.target.value)}>
        <option value="">Select the actual outcome</option>{Object.entries(outcomes).map(([code, label]) => <option value={code} key={code}>{label}</option>)}
      </select></Field>
      <Field label="Information communicated or attempted" required><textarea required value={information} maxLength={4000}
        onChange={event => setInformation(event.target.value)} /></Field>
      <div className="workspace-actions">
        <button type="button" className="button secondary" onClick={() => setInformation(suggested)}>Use suggested wording</button>
        <button className="button primary" disabled={busy || !outcome || !information.trim()}>Record communication</button>
      </div>
    </form>}
    <ErrorText message={error} />
    <h3>Communication history</h3>
    {!item.attempts.length && <p>No communication attempts have been recorded.</p>}
    {[...item.attempts].reverse().map((attempt, index) => <article className="panel revision-attempt" key={index}>
      <strong>{attempt.recipient} · {attempt.organization}</strong>
      <p>{attempt.method} · {dateTime(new Date(attempt.communicated_at), zone).replace("T", " ")} ({zone})</p>
      <p>{communicationKinds[attempt.notification_kind as keyof typeof communicationKinds]} · {outcomes[attempt.outcome as keyof typeof outcomes]}</p>
      <p>Recorded by {attempt.recorded_by || "Unrecorded name"}</p><p>{attempt.information}</p>
    </article>)}
  </div>;
}

export async function revisionDocuments(reportId: string, versionId: string, intent?: "preview" | "export", superseded?: boolean,
  urgentWarning?: boolean) {
  const query = new URLSearchParams({ rendering: "document" });
  if (intent) query.set("intent", intent);
  if (superseded !== undefined) query.set("expected_superseded", String(superseded));
  if (urgentWarning !== undefined) query.set("expected_urgent", String(urgentWarning));
  return api<AuthorizedReportDocument>(`${reportPath(reportId)}/versions/${versionId}?${query}`);
}
