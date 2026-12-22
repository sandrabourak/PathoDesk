import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError, errorMessage, post, put } from "./api";
import { useAccess } from "./access";
import { persistentPath, type Assignment, type PersistentCase } from "./persistence";
import { ErrorText, Field, Modal } from "./ui";
import { ReportStatusBadge } from "./ReportStatus";

export function CaseAssignment({ record, close, saved }: { record: PersistentCase; close: () => void; saved: (assignment: Assignment) => void }) {
  const [selected, setSelected] = useState(record.assigned_pathologist_id ?? "");
  const [list, setList] = useState<{ id: string; name: string }[]>([]);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    api<{ id: string; name: string }[]>(persistentPath("/pathologists"), { signal: controller.signal })
      .then(setList).catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); })
      .finally(() => { if (!controller.signal.aborted) setPending(false); });
    return () => controller.abort();
  }, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      const assignment = await put<Assignment>(persistentPath(`/cases/${record.id}/assignment`), {
        expected_pathologist_id: record.assigned_pathologist_id ?? null,
        pathologist_id: values.get("pathologist") || null,
        reason: values.get("reason") ?? "",
      });
      saved(assignment);
    } catch (cause) {
      setError(errorMessage(cause));
      setPending(false);
    }
  }
  return <Modal title="Case assignment" subtitle={record.accession_number} close={close} size="small-modal">
    <form onSubmit={submit}>
      <div className="modal-scroll form-stack">
        <p>Handover releases the previous assignee’s lease if they hold it. A collaborator can finish editing. Saved findings are retained.</p>
        <Field label="Assigned pathologist"><select name="pathologist" value={selected}
          onChange={event => setSelected(event.target.value)}>
          <option value="">Unassigned</option>
          {record.assigned_pathologist_id && !list.some(item => item.id === record.assigned_pathologist_id) &&
            <option value={record.assigned_pathologist_id}>{record.assigned_pathologist_name ?? "Current assignment"}</option>}
          {list.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></Field>
        {record.assigned_pathologist_id && <Field label="Reason"><input name="reason" maxLength={500} required /></Field>}
        <ErrorText message={error} />
      </div>
      <footer className="modal-footer"><button type="button" className="button secondary" onClick={close}>Cancel</button>
        <button className="button primary" disabled={pending}>Save assignment</button></footer>
    </form>
  </Modal>;
}

type Issued = { id: string; report_id: string; report_date: string | null; issued_at: string };
type IssuedReport = { report: Record<string, unknown>; specimens: Record<string, unknown>[]; issued_at: string; document_status?: string | null;
  urgent_warning?: string | null; correction_issued?: boolean; carried_findings?: { number: number; text: string }[];
  addenda?: { number: number; text: string; reason: string; name: string; title?: string; authorized_at: string }[] };

export function RestrictedWorkspace() {
  const { can } = useAccess();
  const [cases, setCases] = useState<PersistentCase[]>([]);
  const [issued, setIssued] = useState<Issued[]>([]);
  const [assignment, setAssignment] = useState<PersistentCase>();
  const [selected, setSelected] = useState<Issued>();
  const [report, setReport] = useState<IssuedReport>();
  const [error, setError] = useState("");
  const [accession, setAccession] = useState("");
  const [offset, setOffset] = useState(0);
  async function search() {
    setError("");
    try { setCases(await api<PersistentCase[]>(persistentPath("/cases?") + new URLSearchParams({ accession }))); }
    catch (cause) { setCases([]); setError(errorMessage(cause)); }
  }
  useEffect(() => {
    if (!can("issued.read")) return;
    const controller = new AbortController();
    api<Issued[]>(persistentPath(`/issued-reports?offset=${offset}`), { signal: controller.signal })
      .then(setIssued).catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); });
    return () => controller.abort();
  }, [offset]);
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    let checking = false;
    async function recheck() {
      if (checking) return;
      checking = true;
      try {
        await api(persistentPath(`/reports/${selected!.report_id}/versions/${selected!.id}`),
          { method: "HEAD", signal: controller.signal });
      } catch (cause) {
        if (!controller.signal.aborted) {
          setSelected(undefined);
          setReport(undefined);
          if (cause instanceof ApiError && [403, 404].includes(cause.status)) {
            setIssued(previous => previous.filter(item => item.id !== selected!.id));
            setError("Access to this issued report is no longer available.");
          } else setError("Access to this issued report could not be verified.");
        }
      } finally {
        checking = false;
      }
    }
    const timer = window.setInterval(recheck, 5000);
    window.addEventListener("focus", recheck);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      window.removeEventListener("focus", recheck);
    };
  }, [selected]);
  async function read(item: Issued, checking = false) {
    try {
      const current = await api<IssuedReport>(persistentPath(
        `/reports/${item.report_id}/versions/${item.id}?intent=${checking ? "export" : "open"}`));
      if (checking) {
        const url = URL.createObjectURL(new Blob([JSON.stringify(current, null, 2)], { type: "application/json" }));
        const link = document.createElement("a");
        link.href = url;
        link.download = "issued-report.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } else {
        setSelected(item);
        setReport(current);
      }
    } catch (cause) {
      setSelected(undefined);
      setReport(undefined);
      setError(errorMessage(cause));
    }
  }
  async function release(item: PersistentCase) {
    try {
      const lease = await api<{ lease_id: string } | null>(persistentPath(`/reports/${item.report_id}/administrative-lease`));
      if (lease) setReleaseTarget({ case: item, lease: lease.lease_id });
      else setError("This report has no editing lease.");
    } catch (cause) { setError(errorMessage(cause)); }
  }
  const [releaseTarget, setReleaseTarget] = useState<{ case: PersistentCase; lease: string }>();
  return <main className="workspace" id="workspace" tabIndex={-1}>
    {can("case.read") && <section className="panel form-stack">
      <h1>Case administration</h1>
      <form className="workspace-actions" onSubmit={event => { event.preventDefault(); void search(); }}>
        <Field label="Accession number"><input value={accession} onChange={event => setAccession(event.target.value)} /></Field>
        <button className="button primary">Find cases</button>
      </form>
      <ul className="patient-results">{cases.map(item => <li key={item.id}>
        <strong>{item.accession_number}</strong>
        <ReportStatusBadge status={item.report_status} />
        {can("case.assign") && <button className="button secondary" onClick={() => setAssignment(item)}>Case assignment</button>}
        {can("lease.force") && <button className="button secondary" onClick={() => void release(item)}>Release editing lease</button>}
      </li>)}</ul>
    </section>}
    {can("issued.read") && <section className="panel form-stack">
      <h1>Issued reports</h1>
      {!issued.length && <p>No authorized issued reports.</p>}
      <ul className="patient-results">{issued.map(item => <li key={item.id}>
        <button className="button secondary" onClick={() => void read(item)}>Open issued report · {item.issued_at.slice(0, 10)}</button>
      </li>)}</ul>
      {offset > 0 && <button className="button secondary" onClick={() => setOffset(offset - 25)}>Previous page</button>}
      {issued.length === 25 && <button className="button secondary" onClick={() => setOffset(offset + 25)}>Next page</button>}
    </section>}
    {!can("case.read") && !can("issued.read") && <h1>No workspace access</h1>}
    <ErrorText message={error} />
    {assignment && <CaseAssignment record={assignment} close={() => setAssignment(undefined)}
      saved={() => { setAssignment(undefined); void search(); }} />}
    {releaseTarget && <Modal title="Release editing lease" close={() => setReleaseTarget(undefined)} size="small-modal">
      <form onSubmit={event => {
        event.preventDefault();
        const reason = new FormData(event.currentTarget).get("reason");
        void post(persistentPath(`/reports/${releaseTarget.case.report_id}/administrative-lease/release`),
          { lease_id: releaseTarget.lease, reason }).then(() => setReleaseTarget(undefined))
          .catch(cause => { setReleaseTarget(undefined); setError(errorMessage(cause)); });
      }}>
        <div className="modal-scroll"><Field label="Reason"><input name="reason" required maxLength={500} /></Field></div>
        <footer className="modal-footer"><button className="button primary">Release lease</button></footer>
      </form>
    </Modal>}
    {can("issued.read") && selected && report && <Modal title="Issued report" close={() => { setSelected(undefined); setReport(undefined); }}>
      <div className="modal-scroll form-stack">
        {report.document_status && <p>{report.document_status}</p>}
        {report.urgent_warning && <p role="alert">{report.urgent_warning}</p>}
        {report.correction_issued && <p>Superseded. A corrected report has been issued.</p>}
        {report.carried_findings?.map(item => <section key={item.number}>
          <h3>Supplementary findings (from Addendum {item.number})</h3><p>{item.text}</p>
        </section>)}
        {report.addenda?.map(item => <section key={item.number}><h3>Addendum {item.number}</h3>
          <p>{item.text}</p><p>{item.reason}</p><p>{item.name} {item.title} · {new Date(item.authorized_at).toLocaleString()}</p>
        </section>)}
        {Object.entries(report.report).map(([field, value]) => value != null && <section key={field}>
          <h3>{field.replaceAll("_", " ")}</h3>
          <p>{typeof value === "object" ? JSON.stringify(value) : String(value)}</p>
        </section>)}
        {report.specimens.map((specimen, index) => <section key={index}>{Object.entries(specimen).map(([field, value]) =>
          value != null && <p key={field}><strong>{field.replaceAll("_", " ")}</strong> {String(value)}</p>)}</section>)}
      </div>
      <footer className="modal-footer"><button className="button primary" onClick={() => void read(selected, true)}>Export issued report</button></footer>
    </Modal>}
  </main>;
}
