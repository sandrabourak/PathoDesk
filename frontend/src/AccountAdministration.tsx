import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, errorMessage, post, put } from "./api";
import { ErrorText, Field, Modal } from "./ui";
import { Logo } from "./Logo";
import { SensitiveActionError } from "./FreshAuthentication";

export type Account = {
  id: string;
  first_name: string;
  last_name: string;
  email: string | null;
  professional_title: string | null;
  organization_id?: string | null;
  modified_at: string;
  active: boolean;
  roles: string[];
};
type Invitation = { activation_code: string; expires_at: string; username: string };

export function AccountForm({ account, administratorRoles, done, close }: {
  account?: Account; administratorRoles: boolean; done: () => void; close: () => void;
}) {
  const invitation = useRef(crypto.randomUUID());
  const [error, setError] = useState<unknown>();
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<Invitation>();
  const [organizations, setOrganizations] = useState<{ id: string; name: string }[]>([]);
  const [organizationError, setOrganizationError] = useState("");
  const roles = ["Accessioning Staff", "Pathologist", "External Clinician", ...(administratorRoles ? ["Administrator"] : [])];
  useEffect(() => {
    const request = new AbortController();
    api<{ id: string; name: string }[]>("/persistent/organizations?limit=100", { signal: request.signal }).then(
      data => { if (!request.signal.aborted) setOrganizations(data); },
      () => { if (!request.signal.aborted) setOrganizationError("The organization directory is unavailable."); },
    );
    return () => request.abort();
  }, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const command = {
      first_name: values.get("first_name"), last_name: values.get("last_name"), email: values.get("email"),
      professional_title: values.get("professional_title") || null, organization_id: values.get("organization_id") || null,
      roles: values.getAll("roles"),
    };
    setPending(true);
    setError("");
    try {
      if (account) {
        await put("/administration/users/" + account.id, { ...command, expected_modified_at: account.modified_at });
        done();
      } else {
        setResult(await post<Invitation>("/administration/invitations", { ...command, invitation_id: invitation.current }));
      }
    } catch (cause) {
      setError(cause);
    } finally { setPending(false); }
  }
  return <Modal title={account ? "Edit user account" : "Invite user"} close={() => {
    if (!pending) (result ? done : close)();
  }} size="small-modal">
    {result ? <ActivationHandoff result={result} done={done} /> : <form onSubmit={submit}>
      <div className="modal-scroll form-stack">
        <Field label="First name"><input name="first_name" defaultValue={account?.first_name} required maxLength={100} /></Field>
        <Field label="Last name"><input name="last_name" defaultValue={account?.last_name} required maxLength={100} /></Field>
        <Field label="Email"><input name="email" type="email" defaultValue={account?.email ?? ""} required maxLength={254} /></Field>
        <Field label="Professional title"><input name="professional_title" defaultValue={account?.professional_title ?? ""} maxLength={100} /></Field>
        <Field label="Organization"><select name="organization_id" defaultValue={account?.organization_id ?? ""}>
          <option value="">None</option>
          {account?.organization_id && !organizations.some(item => item.id === account.organization_id) &&
            <option value={account.organization_id}>Current organization</option>}
          {organizations.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></Field>
        {organizationError && <p className="fine-print">{organizationError}</p>}
        <fieldset><legend>Roles</legend>{roles.map(role => <label key={role} className="check-row">
          <input type="checkbox" name="roles" value={role} defaultChecked={account?.roles.includes(role)} /> {role}
        </label>)}</fieldset>
        <SensitiveActionError cause={error} />
      </div>
      <footer className="modal-footer">
        <button type="button" className="button secondary" onClick={close} disabled={pending}>Cancel</button>
        <button className="button primary" disabled={pending}>{account ? "Save account" : "Create invitation"}</button>
      </footer>
    </form>}
  </Modal>;
}

function ActivationHandoff({ result, done }: { result: Invitation; done: () => void }) {
  return <>
    <div className="modal-scroll form-stack">
      <p>Verify the recipient's identity before handing over this code privately. It expires at {new Date(result.expires_at).toLocaleString()}.</p>
      <Field label="Activation code"><input readOnly value={result.activation_code} /></Field>
      <Field label="Keycloak username"><input readOnly value={result.username} /></Field>
      <p>Ask the recipient to open <a href="/activate" target="_blank" rel="noopener noreferrer">the account activation page</a> and choose their own password.</p>
    </div>
    <footer className="modal-footer"><button className="button primary" onClick={done}>Done</button></footer>
  </>;
}

export function AccountAction({ account, recovery, done, close }: {
  account: Account; recovery: boolean; done: () => void; close: () => void;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>();
  const [result, setResult] = useState<Invitation>();
  const title = recovery ? "Recover account" : account.active ? "Deactivate account" : "Reactivate account";
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const command = { reason: values.get("reason"), identity_verified: values.has("verified") };
    const path = "/administration/users/" + account.id;
    setError("");
    setPending(true);
    try {
      if (recovery) {
        setResult(await post<Invitation>(path + "/recovery", { ...command, reset_mfa: values.has("reset_mfa") }));
      } else {
        await post(path + "/status/" + !account.active, command);
        done();
      }
    } catch (cause) { setError(cause); }
    finally { setPending(false); }
  }
  return <Modal title={title} subtitle={account.first_name + " " + account.last_name}
    close={() => { if (!pending) (result ? done : close)(); }} size="small-modal">
    {result ? <ActivationHandoff result={result} done={done} /> : <form onSubmit={submit}>
      <div className="modal-scroll form-stack">
        <Field label="Reason"><input name="reason" required maxLength={500} /></Field>
        <label><input name="verified" type="checkbox" required /> I verified the person's identity.</label>
        {recovery && <label><input name="reset_mfa" type="checkbox" /> Require new MFA enrollment</label>}
        <SensitiveActionError cause={error} />
      </div>
      <footer className="modal-footer">
        <button type="button" className="button secondary" onClick={close} disabled={pending}>Cancel</button>
        <button className="button primary" disabled={pending}>{title}</button>
      </footer>
    </form>}
  </Modal>;
}

export function ActivateAccount() {
  const [pending, setPending] = useState(false);
  const [complete, setComplete] = useState(false);
  const [error, setError] = useState("");
  async function activate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setError("");
    if (values.get("password") !== values.get("repeat")) {
      setError("Enter the same password in both fields.");
      return;
    }
    setPending(true);
    try {
      await post("/administration/activate", { token: values.get("code"), password: values.get("password") });
      setComplete(true);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setPending(false); }
  }
  return <main className="auth-page"><div className="auth-column">
    <header className="auth-brand"><Logo /></header>
    <section className="auth-card">
      <h1>Activate your account</h1>
      {complete ? <a className="button primary" href="/api/auth/login">Continue to sign in</a> :
        <form className="form-stack" onSubmit={activate}>
          <Field label="Activation code"><input name="code" autoComplete="off" required minLength={43} maxLength={43} /></Field>
          <Field label="New password"><input name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={256} /></Field>
          <Field label="Repeat new password"><input name="repeat" type="password" autoComplete="new-password" required /></Field>
          <ErrorText message={error} />
          <button className="button primary" disabled={pending}>Activate account</button>
        </form>}
    </section>
  </div></main>;
}
