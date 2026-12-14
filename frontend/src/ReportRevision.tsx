import { useState } from "react";
import { Modal, ErrorText } from "./ui";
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

export function StartReportRevision({ kind, reportId, base, close, started }: {
  kind: RevisionKind; reportId: string; base: string; close: () => void;
  started: (result: PersistentDraft & { lease: Lease }) => void;
}) {
  const [reason, setReason] = useState("");
  const [category, setCategory] = useState("diagnostic");
  const [impact, setImpact] = useState("none");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <Modal title={kind === "amendment" ? "Amend report" : "Add addendum"} close={() => { if (!busy) close(); }}>
    <form className="form-stack" onSubmit={event => {
      event.preventDefault();
      setBusy(true);
      setError("");
      void post<PersistentDraft & { lease: Lease }>(`${reportPath(reportId)}/revisions`, {
        kind, reason, impact, base_version_id: base, ...(kind === "amendment" ? { category } : {}),
      }).then(started).catch(cause => setError(errorMessage(cause))).finally(() => setBusy(false));
    }}>
      {kind === "amendment" && <label>Reason category<select value={category} onChange={event => setCategory(event.target.value)}>
        {Object.entries(categories).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
      </select></label>}
      <label>{kind === "amendment" ? "Reason for amendment" : "Reason for addendum"}
        <textarea required maxLength={4000} value={reason} onChange={event => setReason(event.target.value)} />
      </label>
      <label>Clinical impact<select value={impact} onChange={event => setImpact(event.target.value)}>
        {Object.entries(impacts).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
      </select></label>
      {impact === "urgent" && <p role="alert">An urgent correction warning will remain visible on the affected report until explicitly resolved.</p>}
      <ErrorText message={error} />
      <footer className="modal-footer">
        <button className="button secondary" type="button" disabled={busy} onClick={close}>Cancel</button>
        <button className="button primary" disabled={busy || !reason.trim()}>Start {kind}</button>
      </footer>
    </form>
  </Modal>;
}

export type RevisionFollowup = RevisionMetadata & {
  issued_version_id: string | null; urgent_pending: boolean; notification_outstanding: boolean;
  attempts: { recipient: string; method: string; communicated_at: string; outcome: string; notification_kind: string }[];
};

export type CanonicalRevisionReview = {
  review_token: string; identity_differences: boolean;
  changes: { field: string; previous: unknown; new: unknown }[];
};

export function ReportRevisionFollowup({ reportId, items, refresh, close }: {
  reportId: string; items: RevisionFollowup[]; refresh: () => Promise<void>; close: () => void;
}) {
  const [selected, setSelected] = useState(items[0]?.revision_id ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const item = items.find(row => row.revision_id === selected);
  async function submit(data: FormData, resolve: boolean) {
    setError("");
    setBusy(true);
    try {
      const body = Object.fromEntries(data);
      if (!resolve) body.communicated_at = new Date(String(body.communicated_at)).toISOString();
      await post(`${reportPath(reportId)}/${resolve ? "resolve-urgent-concern" : "revision-notifications"}`,
        { ...body, revision_id: selected });
      await refresh();
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }
  return <Modal title="Revision follow-up" close={close}>
    <div className="modal-scroll form-stack">
      <label>Revision<select value={selected} onChange={event => setSelected(event.target.value)}>
        {items.map(row => <option key={row.revision_id} value={row.revision_id}>{row.revision_type} · {row.reason}</option>)}
      </select></label>
      {item?.notification_outstanding && <p>Notification of the issued revision is outstanding.</p>}
      {item?.urgent_pending && <form className="form-stack" onSubmit={event => {
        event.preventDefault(); void submit(new FormData(event.currentTarget), true);
      }}>
        <p role="alert">Urgent correction pending. Do not rely on the affected report without contacting the pathology laboratory.</p>
        <label>Resolution reason<textarea name="reason" required maxLength={4000} /></label>
        <button className="button secondary" disabled={busy}>Resolve urgent concern</button>
      </form>}
      {item && (item.issued_version_id || item.impact !== "none") && <form key={selected} className="form-stack" onSubmit={event => {
        event.preventDefault(); void submit(new FormData(event.currentTarget), false);
      }}>
        <label>Notification type<select name="notification_kind">
          {item.issued_version_id && <option value="issued_revision">Issued revision</option>}
          {item.impact !== "none" && <option value="error_warning">Warning about affected report</option>}
        </select></label>
        <label>Recipient<input name="recipient" required maxLength={400} /></label>
        <label>Service or organization<input name="organization" required maxLength={400} /></label>
        <label>Communication method<input name="method" required maxLength={200} /></label>
        <label>Actual communication time<input type="datetime-local" name="communicated_at" required /></label>
        <label>Information communicated<textarea name="information" required maxLength={4000} /></label>
        <label>Outcome<select name="outcome"><option value="successful">Successful notification</option>
          <option value="failed_contact">Failed contact</option><option value="acknowledgment_pending">Acknowledgment pending</option>
          <option value="acknowledged">Acknowledged</option></select></label>
        <button className="button primary" disabled={busy}>Record notification attempt</button>
      </form>}
      {!!item?.attempts.length && <ul>{item.attempts.map((attempt, index) => <li key={index}>
        {attempt.recipient} · {attempt.method} · {new Date(attempt.communicated_at).toLocaleString()} · {attempt.outcome.replaceAll("_", " ")}
      </li>)}</ul>}
      <ErrorText message={error} />
    </div>
  </Modal>;
}

export async function revisionDocuments(reportId: string, versionId: string, intent?: "preview" | "export", superseded?: boolean,
  urgentWarning?: boolean) {
  const query = new URLSearchParams({ rendering: "document" });
  if (intent) query.set("intent", intent);
  if (superseded !== undefined) query.set("expected_superseded", String(superseded));
  if (urgentWarning !== undefined) query.set("expected_urgent", String(urgentWarning));
  return api<AuthorizedReportDocument>(`${reportPath(reportId)}/versions/${versionId}?${query}`);
}
