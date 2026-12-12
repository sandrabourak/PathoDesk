import { useState, type FormEvent } from "react";
import { api, errorMessage, post, put } from "./api";
import { ErrorText, Field } from "./ui";

type Impact = { counts: Record<string, number>; fingerprint: string; confirmation: string };
type TemplateSwitch = { id: string; name: string; enabled: boolean };

export function DemoMaintenance() {
  const [impact, setImpact] = useState<Impact>();
  const [templates, setTemplates] = useState<TemplateSwitch[]>([]);
  const [approval, setApproval] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const base = "/administration/demo";

  async function run(action: () => Promise<void>) {
    setError("");
    setBusy(true);
    try { await action(); }
    catch (cause) { setError(errorMessage(cause)); }
    finally { setBusy(false); }
  }
  function preview() {
    setApproval("");
    setImpact(undefined);
    void run(async () => {
      const [next, switches] = await Promise.all([api<Impact>(base + "/impact"), api<TemplateSwitch[]>(base + "/templates")]);
      setImpact(next);
      setTemplates(switches);
    });
  }
  function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!impact) return;
    const values = new FormData(event.currentTarget);
    void run(async () => {
      const response = await post<{ approval_id: string }>(base + "/approvals", {
        operation: values.get("operation"), fingerprint: impact.fingerprint, confirmation: values.get("confirmation"),
      });
      setApproval(response.approval_id);
      setImpact(undefined);
    });
  }
  return <section className="panel patient-panel" aria-labelledby="maintenance-heading">
    <h2 id="maintenance-heading">Disposable demo maintenance</h2>
    <div className="workspace-actions"><button className="button secondary" onClick={preview} disabled={busy}>Preview impact</button>
      <a className="button secondary" href="/api/auth/login?return_to=%2Fadministration%2Fdevelopment">Verify identity again</a></div>
    <ErrorText message={error} />
    {approval && <p role="status">Approval {approval} is valid for 15 minutes. Run the separate demo maintenance command with this ID.</p>}
    {impact && <form className="form-stack" onSubmit={confirm}>
      <p>{impact.counts.patients} patients, {impact.counts.cases} cases, {impact.counts.specimens} specimens and {impact.counts.reports} reports are currently in the active demo.</p>
      <p>Maintenance replaces the active demo schema. The previous dataset stays in a restricted historical schema.</p>
      <Field label="Operation"><select name="operation">
        <option value="remove">Remove active demo records</option>
        <option value="load" disabled={impact.counts.patients > 0}>Load synthetic records into the empty demo</option>
        <option value="reset">Reset and load a clean synthetic dataset</option>
      </select></Field>
      <Field label={`Type ${impact.confirmation} to confirm`}><input name="confirmation" required /></Field>
      <div><button className="button primary" disabled={busy}>Approve demo maintenance</button></div>
    </form>}
    {templates.length > 0 && <><h3>Experimental templates</h3>
      <ul className="patient-results">{templates.map(template => <li key={template.id}>
        <p>{template.name}</p>
        <button className="button secondary" disabled={busy} onClick={() => void run(async () => {
          await put(base + "/templates/" + encodeURIComponent(template.id), { enabled: !template.enabled });
          setTemplates(await api<TemplateSwitch[]>(base + "/templates"));
        })}>{template.enabled ? "Disable in demo" : "Enable in demo"}</button>
      </li>)}</ul>
    </>}
  </section>;
}
