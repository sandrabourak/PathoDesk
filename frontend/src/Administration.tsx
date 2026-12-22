import { useEffect, useState } from "react";
import { api, errorMessage } from "./api";
import { PageHeader } from "./ApplicationShell";
import { ErrorText, Field } from "./ui";
import { AccountAction, AccountForm, type Account } from "./AccountAdministration";
import { DemoMaintenance } from "./DemoMaintenance";
import { useAccess } from "./access";
import { LaboratoryAdministration, type LaboratorySection } from "./LaboratoryAdministration";
import { ReportHistory } from "./ReportHistory";
type DevelopmentCounts = { patients: number; cases: number; specimens: number; reports: number; maintenance: boolean };

export function DevelopmentOverview({ allowed }: { allowed: boolean }) {
  const [counts, setCounts] = useState<DevelopmentCounts>();
  const [error, setError] = useState("");
  useEffect(() => {
    if (!allowed) return;
    const controller = new AbortController();
    api<DevelopmentCounts>("/administration/development", { signal: controller.signal }).then(
      result => { if (!controller.signal.aborted) setCounts(result); },
      cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); },
    );
    return () => controller.abort();
  }, [allowed]);
  return <main className="workspace" id="workspace" tabIndex={-1}>
    <PageHeader title="Synthetic development" icon="administration" parent={{ label: "Administration", href: "/administration" }} />
    {!allowed ? <p>You do not have permission to access the development console.</p> :
      <section className="panel patient-panel" aria-labelledby="development-heading">
        <h2 id="development-heading">Synthetic records in this laboratory</h2>
        <ErrorText message={error} />
        {counts ? <dl>
          <dt>Patients</dt><dd>{counts.patients}</dd>
          <dt>Cases</dt><dd>{counts.cases}</dd>
          <dt>Specimens</dt><dd>{counts.specimens}</dd>
          <dt>Reports</dt><dd>{counts.reports}</dd>
        </dl> : !error && <p role="status">Loading record counts</p>}
      </section>}
    {allowed && counts?.maintenance && <DemoMaintenance />}
  </main>;
}

export function Administration({ allowed, development, manage, administratorRoles, currentUser }: {
  allowed: boolean; development: boolean; manage: boolean; administratorRoles: boolean; currentUser: string;
}) {
  const { can, managed } = useAccess();
  const canReadAudit = managed && can("audit.administrative");
  const requestedSection = new URLSearchParams(location.search).get("section");
  const section = requestedSection === "profile" || requestedSection === "directory" || requestedSection === "preferences"
    ? requestedSection : allowed ? "accounts" : "profile";
  const links: { key: LaboratorySection | "accounts"; label: string; visible: boolean }[] = [
    { key: "accounts", label: "User accounts", visible: allowed },
    { key: "profile", label: "Laboratory profile", visible: can("laboratory.read") },
    { key: "directory", label: "Referral directory", visible: can("referral.manage") },
    { key: "preferences", label: "Laboratory preferences", visible: can("laboratory.read") },
  ];
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(true);
  const [dialog, setDialog] = useState<{ kind: "invite" } |
    { kind: "edit" | "status" | "recovery"; account: Account }>();
  const [refresh, setRefresh] = useState(0);
  const [auditOpen, setAuditOpen] = useState(false);
  function finish() { setDialog(undefined); setRefresh(value => value + 1); }
  useEffect(() => {
    if (!allowed || section !== "accounts") return;
    const controller = new AbortController();
    const params = new URLSearchParams(query);
    params.set("offset", String(offset));
    setPending(true);
    setAccounts([]);
    setError("");
    api<Account[]>("/administration/users?" + params, { signal: controller.signal }).then(
      result => { if (!controller.signal.aborted) setAccounts(result); },
      cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); },
    ).finally(() => { if (!controller.signal.aborted) setPending(false); });
    return () => controller.abort();
  }, [allowed, query, offset, refresh, section]);
  return <main className="workspace" id="workspace" tabIndex={-1}>
    <PageHeader title="Administration" icon="administration" actions={
      <div className="workspace-actions">{allowed && development &&
        <a className="button secondary" href="/administration/development">Synthetic development</a>}
        {canReadAudit && <button className="button secondary" onClick={() => setAuditOpen(true)}>Audit log</button>}
        {(can("patient.read") || can("issued.read")) && <a className="button secondary" href="/reports">Back to workspace</a>}</div>
    } />
    {links.some(link => link.visible) && <nav aria-label="Administration sections" className="workspace-actions">
      {links.filter(link => link.visible).map(link => <a key={link.key}
        className={link.key === section ? "button primary" : "button secondary"}
        aria-current={link.key === section ? "page" : undefined}
        href={link.key === "accounts" ? "/administration" : "/administration?section=" + link.key}>{link.label}</a>)}
    </nav>}
    {!links.some(link => link.visible) ? <p>{canReadAudit ? "Open the audit log to view administrative activity." :
      "You do not have permission to access Administration."}</p> :
      section !== "accounts" ? <LaboratoryAdministration key={section} section={section} /> : !allowed ?
        <p>You do not have permission to access Administration.</p> :
      <section className="panel patient-panel" aria-labelledby="accounts-heading">
        <h2 id="accounts-heading">User accounts</h2>
        {manage && <div className="workspace-actions">
          <button type="button" className="button primary" onClick={() => setDialog({ kind: "invite" })}>Invite user</button>
        </div>}
        <form className="form-stack" onSubmit={event => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          const params = new URLSearchParams();
          for (const [key, value] of values) if (value) params.set(key, String(value));
          setOffset(0);
          setQuery(params.toString());
        }}>
          <div className="form-grid">
            <Field label="Name"><input type="search" name="name" maxLength={200} /></Field>
            <Field label="Role"><select name="role"><option value="">All roles</option>
              {["Administrator", "Accessioning Staff", "Pathologist", "External Clinician", "Development Superadmin"]
                .map(role => <option key={role}>{role}</option>)}
            </select></Field>
            <Field label="Account status"><select name="status"><option value="">All statuses</option>
              <option value="active">Active</option><option value="suspended">Administratively suspended</option>
              <option value="invitation">Awaiting activation</option><option value="recovery">Pending recovery</option>
            </select></Field>
          </div>
          <div><button className="button primary">Search accounts</button></div>
        </form>
        <ErrorText message={error} />
        {pending ? <p role="status">Loading accounts</p> : !error && !accounts.length ? <p>No matching accounts.</p> :
          <ul className="patient-results admin-account-list">{accounts.map(account => <li key={account.id} className="form-stack">
            <h3>{account.first_name} {account.last_name}</h3>
            <p>{account.professional_title} {account.email}</p>
            <div className="workspace-actions">
              <span className="account-status">{account.suspended ? "Administratively suspended" : account.active ? "Active" :
                account.credential_state === "invitation" ? "Awaiting activation" : "Pending recovery"}</span>
              {account.suspended && account.credential_state && <span className="account-status">
                {account.credential_state === "invitation" ? "Awaiting activation" : "Pending recovery"}
              </span>}
            </div>
            <p className="fine-print">{account.roles.join(", ")}</p>
            {manage && account.id !== currentUser && !account.roles.includes("Development Superadmin") &&
              (administratorRoles || !account.roles.includes("Administrator")) && <div className="workspace-actions">
                <button className="button secondary" onClick={() => setDialog({ kind: "edit", account })}>Edit account</button>
                <button className="button secondary" onClick={() => setDialog({ kind: "status", account })}>
                  {account.suspended ? "Reactivate" : "Suspend"}
                </button>
                <button className="button secondary" onClick={() => setDialog({ kind: "recovery", account })}>
                  {account.credential_state === "invitation" ? "Reissue invitation" : account.credential_state === "recovery" ?
                    "Reissue recovery code" : "Recover account"}
                </button>
              </div>}
          </li>)}</ul>}
        <div className="workspace-actions">
          {offset > 0 && <button className="button secondary" disabled={pending}
            onClick={() => setOffset(offset - 30)}>Previous</button>}
          {accounts.length === 30 && <button className="button secondary" disabled={pending}
            onClick={() => setOffset(offset + 30)}>Next</button>}
        </div>
      </section>}
    {allowed && manage && dialog && (dialog.kind === "invite" || dialog.kind === "edit" ?
      <AccountForm account={dialog.kind === "edit" ? dialog.account : undefined} administratorRoles={administratorRoles}
        done={finish} close={() => setDialog(undefined)} /> :
      <AccountAction account={dialog.account} recovery={dialog.kind === "recovery"}
        done={finish} close={() => setDialog(undefined)} />)}
    {auditOpen && canReadAudit && <ReportHistory close={() => setAuditOpen(false)} />}
  </main>;
}
