import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, errorMessage, post, put } from "./api";
import { ErrorText, Field, Modal } from "./ui";
import { horizontalLogo, Logo } from "./Logo";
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
  suspended: boolean;
  credential_state: "invitation" | "recovery" | null;
  roles: string[];
};
type Invitation = { activation_code: string; expires_at: string; username: string; recipient: string;
  roles: string[]; activation_url: string; suspended: boolean };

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
  const [feedback, setFeedback] = useState("");
  const printFrame = useRef<HTMLIFrameElement | null>(null);
  useEffect(() => () => printFrame.current?.remove(), []);
  const url = result.activation_url ?? new URL("/activate", location.origin).href;
  const instructions = result.suspended
    ? "Open the activation page, enter the code and choose a password. Contact your administrator before signing in. Your account is suspended."
    : "Open the activation page, enter the code and choose a password. Then sign in with the username and complete any required authenticator setup.";
  const lines = [
    "Recipient: " + (result.recipient ?? ""),
    "Username: " + result.username,
    "Assigned roles: " + (result.roles ?? []).join(", "),
    "Activation code: " + result.activation_code,
    "Activation URL: " + url,
    "Expires: " + new Date(result.expires_at).toLocaleString(undefined, { dateStyle: "long", timeStyle: "short" })
      + " (" + new Date(result.expires_at).toISOString() + ")",
    instructions, "This code is confidential and can be used once.",
  ];
  async function copy(value: string) {
    try { await navigator.clipboard.writeText(value); setFeedback("Copied. Share it privately."); }
    catch { setFeedback("Clipboard unavailable. Select the text to copy it."); }
  }
  function printInvitation() {
    printFrame.current?.remove();
    const frame = document.createElement("iframe");
    printFrame.current = frame;
    frame.title = "Printable PathoDesk invitation";
    frame.style.cssText = "position:fixed;width:0;height:0;border:0";
    document.body.append(frame);
    const printWindow = frame.contentWindow;
    const printDocument = frame.contentDocument;
    if (!printWindow || !printDocument) { frame.remove(); return; }
    printDocument.title = "PathoDesk account invitation";
    const style = printDocument.createElement("style");
    style.textContent = "@page { size:A4; margin:22mm } body {font:12pt system-ui;color:#1b2d52} img {width:52mm} p {overflow-wrap:anywhere;line-height:1.55}";
    printDocument.head.append(style);
    const image = printDocument.createElement("img");
    image.alt = "PathoDesk";
    image.src = new URL(horizontalLogo, location.origin).href;
    printDocument.body.append(image);
    const heading = printDocument.createElement("h1");
    heading.textContent = "Account activation";
    printDocument.body.append(heading);
    for (const line of lines) {
      const paragraph = printDocument.createElement("p");
      paragraph.textContent = line;
      printDocument.body.append(paragraph);
    }
    const print = () => {
      printWindow.addEventListener("afterprint", () => frame.remove(), { once: true });
      printWindow.print();
    };
    if (image.complete) print();
    else { image.onload = print; image.onerror = print; }
  }
  return <>
    <div className="modal-scroll form-stack">
      <p>Verify the recipient's identity before handing over this code privately. It expires at {new Date(result.expires_at).toLocaleString()}.</p>
      <Field label="Activation code"><input readOnly value={result.activation_code} /></Field>
      <button className="button secondary" onClick={() => void copy(result.activation_code)}>Copy activation code</button>
      <Field label="Keycloak username"><input readOnly value={result.username} /></Field>
      <button className="button secondary" onClick={() => void copy(result.username)}>Copy username</button>
      <p>{instructions}</p>
      <div className="workspace-actions">
        <button className="button secondary" onClick={() => void copy(["PathoDesk account activation", ...lines].join("\n\n"))}>Copy invitation</button>
        <button className="button secondary" onClick={printInvitation}>Print / Save invitation as PDF</button>
      </div>
      {feedback && <p role="status">{feedback}</p>}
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
  const title = recovery ? account.credential_state === "invitation" ? "Reissue invitation" : "Recover account"
    : account.suspended ? "Reactivate account" : "Suspend account";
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
        await post(path + "/status/" + !!account.suspended, command);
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
        {recovery && account.credential_state !== "invitation" && <label><input name="reset_mfa" type="checkbox" /> Require new MFA enrollment</label>}
        {recovery && account.suspended && <p>Recovery keeps this account suspended.</p>}
        {!recovery && account.suspended && account.credential_state &&
          <p>Reactivation lifts the suspension. The recipient still needs to complete credential setup.</p>}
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
  const [suspended, setSuspended] = useState(false);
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
      const result = await post<{ can_sign_in: boolean } | undefined>("/administration/activate", {
        token: values.get("code"), password: values.get("password"),
      });
      setSuspended(result?.can_sign_in === false);
      setComplete(true);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setPending(false); }
  }
  return <main className="auth-page"><div className="auth-column">
    <header className="auth-brand"><Logo surface="light" /></header>
    <section className="auth-card">
      <h1>Activate your account</h1>
      {complete ? suspended ? <p>Your password is set. Contact your administrator to reactivate your account.</p>
        : <a className="button primary" href="/api/auth/login">Continue to sign in</a> :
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
