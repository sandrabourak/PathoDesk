import { useEffect, useState, type FormEvent } from "react";
import { useAccess } from "./access";
import { api, errorMessage, put } from "./api";
import { SensitiveActionError } from "./FreshAuthentication";
import { ReferralField } from "./ReferralFields";
import { DecisionDialog, ErrorText, Field, Modal } from "./ui";

type Entry = { id: string; name: string; modified_at: string; is_active?: boolean;
  organization_id?: string | null; organization_name?: string | null } & Record<string, string | boolean | null | undefined>;
type Directory = "organizations" | "physicians";
export type LaboratorySection = "profile" | "directory" | "preferences";
const identity = [["name", "Official laboratory name", 240], ["affiliated_institution", "Affiliated institution", 240],
  ["director", "Laboratory director", 240]] as const;
const address = [["street_address", "Street address", 240], ["address_line_2", "Additional address line", 240],
  ["postal_code", "Postal code", 40], ["city", "City", 120], ["region", "Region or federal state", 120],
  ["country", "Country", 120]] as const;
const contact = [["telephone", "Telephone", 80], ["email", "Email", 254]] as const;
const physician = [["given_name", "Given name", 240], ["family_name", "Family name", 240],
  ["professional_title", "Professional title", 120]] as const;
const profileContact = [...contact, ["fax", "Fax", 80], ["website", "Website", 500]] as const;
const preferenceLabels = { language: "Supported language", time_zone: "Laboratory time zone (installation)",
  date_format: "Date display", time_format: "Time display", timestamp_storage: "Database timestamps",
  encoding: "Character encoding" };

function EntryEditor({ entry, directory, close, saved }: {
  entry: Entry; directory?: Directory; close: () => void; saved: (entry: Entry) => void;
}) {
  const { available, registerSignOut } = useAccess();
  const [dirty, setDirty] = useState(false);
  const [confirm, setConfirm] = useState<"discard" | "status">();
  const [status, setStatus] = useState(entry.is_active);
  const [pending, setPending] = useState(false);
  const [cause, setCause] = useState<unknown>();
  const [attempted, setAttempted] = useState(false);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    const unregister = registerSignOut?.({ canSave: false, save: async () => false });
    return () => { window.removeEventListener("beforeunload", warn); unregister?.(); };
  }, [dirty, registerSignOut]);
  function dismiss() {
    if (!pending) dirty ? setConfirm("discard") : close();
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || !available) return;
    const path = directory ? "/administration/referrals/" + directory + "/" + entry.id : "/administration/laboratory";
    const values = Object.fromEntries([...new FormData(event.currentTarget)].map(([key, value]) => [key, String(value).trim() || null]));
    setAttempted(!values.name);
    if (!values.name) return;
    setPending(true);
    setCause(undefined);
    try {
      saved(await put<Entry>(path, { ...values, expected_modified_at: entry.modified_at,
        ...(directory ? { is_active: status } : {}) }));
    } catch (error) { setCause(error); }
    finally { setPending(false); }
  }
  function controls(items: readonly (readonly [string, string, number])[]) {
    return <div className="form-grid">{items.map(([name, label, max]) =>
      <Field key={name} label={label} required={name === "name"}
        error={name === "name" && attempted ? "Enter a name." : undefined}>
        <input name={name} maxLength={max} autoFocus={name === "name"} required={name === "name"}
          type={name === "email" ? "email" : name === "website" ? "url" : ["telephone", "fax"].includes(name) ? "tel" : "text"}
          onInput={event => { if (name === "name" && event.currentTarget.value.trim()) setAttempted(false); }}
          defaultValue={String(entry[name] ?? "")} />
      </Field>)}</div>;
  }
  return <>
    <Modal title={directory ? "Edit directory entry" : "Edit laboratory profile"} close={dismiss}>
      <form onSubmit={submit} onChange={() => setDirty(true)}>
        <div className="modal-scroll form-stack">
          <h3>Identity</h3>
          {controls(directory ? [["name", "Name", 240], ...(directory === "physicians" ? physician : [])] : identity)}
          {directory === "physicians" ? <ReferralField kind="organization" allowNew={false} onEdit={() => setDirty(true)}
            initial={entry.organization_id ? { id: entry.organization_id, name: entry.organization_name ?? "Current affiliation" } : undefined} />
            : <><h3>Address</h3>{controls(address)}</>}
          <h3>Contact</h3>{controls(directory ? contact : profileContact)}
          {directory && <div className="workspace-actions"><span>{status ? "Active" : "Inactive"}</span>
            <button type="button" className="button secondary" onClick={() => setConfirm("status")}>
              {status ? "Deactivate" : "Reactivate"}
            </button></div>}
          <SensitiveActionError cause={cause} />
        </div>
        <footer className="modal-footer">
          <button type="button" className="button secondary" onClick={dismiss}>Cancel</button>
          <button className="button primary" disabled={pending || !available}>Save changes</button>
        </footer>
      </form>
    </Modal>
    {confirm && <DecisionDialog decision={confirm === "discard" ? {
      title: "Discard unsaved changes?", message: "Your changes to this entry will be lost.",
      actions: [{ label: "Discard changes", value: "continue", destructive: true }],
    } : {
      title: status ? "Deactivate this directory entry?" : "Reactivate this directory entry?",
      message: status ? "The entry will be hidden from new searches after saving. Existing referrals retain their details."
        : "The entry will be available for new referrals again after saving.",
      actions: [{ label: status ? "Deactivate" : "Reactivate", value: "continue" }],
    }} choose={value => {
      if (value && confirm === "discard") close();
      if (value && confirm === "status") { setStatus(!status); setDirty(true); }
      setConfirm(undefined);
    }} />}
  </>;
}

export function LaboratoryAdministration({ section }: { section: LaboratorySection }) {
  const { can } = useAccess();
  const [directory, setDirectory] = useState<Directory>("organizations");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [profile, setProfile] = useState<Entry>();
  const [preferences, setPreferences] = useState<Record<string, string>>();
  const [editing, setEditing] = useState<Entry>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(true);
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const permitted = can(section === "directory" ? "referral.manage" : "laboratory.read");
  useEffect(() => {
    if (!permitted) return;
    const controller = new AbortController();
    setPending(true);
    setError("");
    const options = { signal: controller.signal };
    const params = new URLSearchParams({ q: query, limit: "26", offset: String(offset) });
    const request = section === "profile" ? api<Entry>("/administration/laboratory", options).then(value => {
      if (!controller.signal.aborted) setProfile(value);
    }) : section === "preferences" ? api<Record<string, string>>("/administration/laboratory/preferences", options).then(value => {
      if (!controller.signal.aborted) setPreferences(value);
    }) : api<Entry[]>("/administration/referrals/" + directory + "?" + params, options).then(value => {
      if (!controller.signal.aborted) setEntries(value);
    });
    request.catch(error => { if (!controller.signal.aborted) setError(errorMessage(error)); })
      .finally(() => { if (!controller.signal.aborted) setPending(false); });
    return () => controller.abort();
  }, [section, directory, query, offset, refresh, permitted]);
  if (!permitted) return <p>You do not have permission to access this section.</p>;
  return <section className="panel patient-panel form-stack">
    <h2>{section === "profile" ? "Laboratory profile" : section === "directory" ? "Referral directory" : "Laboratory preferences"}</h2>
    {section === "directory" && <form className="form-stack" onSubmit={event => {
      event.preventDefault();
      setQuery(String(new FormData(event.currentTarget).get("query")));
      setOffset(0);
    }}>
      <div className="form-grid">
        <Field label="Directory"><select value={directory} onChange={event => {
          setDirectory(event.target.value as Directory); setOffset(0); setNotice("");
        }}><option value="organizations">Institutions</option><option value="physicians">Physicians</option></select></Field>
        <Field label="Name"><input type="search" name="query" maxLength={240} /></Field>
      </div>
      <div><button className="button primary">Search directory</button></div>
    </form>}
    <ErrorText message={error} />
    {notice && <p role="status">{notice}</p>}
    {pending ? <p role="status">Loading</p> : !error && <>
      {section === "profile" && profile && <>
        <dl>{[...identity, ...address, ...profileContact].map(([key, label]) => <div key={key}>
          <dt>{label}</dt><dd>{String(profile[key] ?? "Unspecified")}</dd></div>)}</dl>
        {can("laboratory.manage") && <div><button type="button" className="button primary" onClick={() => setEditing(profile)}>
          Edit laboratory profile</button></div>}
      </>}
      {section === "preferences" && preferences && <dl>
        {Object.entries(preferenceLabels).map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{preferences[key]}</dd></div>)}
      </dl>}
      {section === "directory" && <>
        {!entries.length && <p>No matching directory entries.</p>}
        <ul className="patient-results admin-account-list">{entries.slice(0, 25).map(entry => <li key={entry.id}>
          <strong>{entry.name}</strong> <span className="status-tag">{entry.is_active ? "Active" : "Inactive"}</span>
          {(entry.organization_name || entry.city) && <p>{entry.organization_name ?? entry.city}</p>}
          <button type="button" className="button secondary" onClick={() => setEditing(entry)}>View or edit details</button>
        </li>)}</ul>
        {(offset > 0 || entries.length > 25) && <div className="workspace-actions">
          <button type="button" className="button secondary" disabled={!offset} onClick={() => setOffset(offset - 25)}>Previous</button>
          <button type="button" className="button secondary" disabled={entries.length <= 25} onClick={() => setOffset(offset + 25)}>Next</button>
        </div>}
      </>}
    </>}
    {editing && <EntryEditor entry={editing} directory={section === "directory" ? directory : undefined}
      close={() => setEditing(undefined)} saved={() => {
        setEditing(undefined); setNotice("Changes saved."); setRefresh(value => value + 1);
      }} />}
  </section>;
}
