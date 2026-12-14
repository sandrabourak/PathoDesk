import { useEffect, useRef, useState } from "react";
import { api, errorMessage } from "./api";
import { persistentPath, type PersistentCase } from "./persistence";
import { ErrorText, Field } from "./ui";

type Suggestion = { id: string; name: string; city?: string | null; organization_name?: string | null;
  professional_title?: string | null };
type ReferralKind = "organization" | "physician";

export function ReferralField({ kind, initial, allowNew = true, onEdit, editRecorded = false }: {
  kind: ReferralKind; initial?: Suggestion; allowNew?: boolean; onEdit?: () => void; editRecorded?: boolean;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [selected, setSelected] = useState(initial?.id ?? "");
  const [results, setResults] = useState<Suggestion[]>([]);
  const [error, setError] = useState("");
  const [active, setActive] = useState(false);
  const [distinct, setDistinct] = useState(false);
  const [changed, setChanged] = useState(false);
  const [createNew, setCreateNew] = useState(false);
  const creationId = useRef(crypto.randomUUID());
  const field = kind === "organization" ? "organization_id" : "requesting_physician_id";
  const typed = changed && name.trim() && !selected;
  const creating = allowNew && typed && (!editRecorded || createNew);
  const recordedField = kind === "organization" ? "referring_organization_name" : "requesting_physician";
  const recordedEdit = editRecorded && typed && !creating && name !== initial?.name;
  const sendAssociation = !editRecorded || Boolean(changed && (selected || !name.trim()));
  useEffect(() => {
    setResults([]);
    setError("");
    if (!active || selected || !name.trim()) return;
    const request = new AbortController();
    const endpoint = kind === "organization" ? "/organizations?directory=true&" : "/referrals/physicians?";
    const params = new URLSearchParams({ q: name, limit: "10" });
    const timer = window.setTimeout(() => {
      api<Suggestion[]>(persistentPath(endpoint + params), { signal: request.signal })
        .then(rows => { if (!request.signal.aborted) setResults(rows); })
        .catch(cause => { if (!request.signal.aborted) setError(errorMessage(cause)); });
    }, 180);
    return () => { window.clearTimeout(timer); request.abort(); };
  }, [active, kind, name, selected]);
  return <div className={editRecorded ? "referral-correction" : undefined} onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) setActive(false);
  }}>
    <Field label={kind === "organization" ? "Referring organization" : "Requesting physician"}>
      <input value={name} maxLength={240} autoComplete="off" onFocus={() => setActive(true)}
        ref={input => { input?.setCustomValidity(!allowNew && changed && name.trim() && !selected
          ? "Select an institution from the results or clear this field." : ""); }}
        onChange={event => {
          setName(event.target.value);
          setSelected("");
          setChanged(true);
          setCreateNew(false);
          setDistinct(false);
          creationId.current = crypto.randomUUID();
        }} />
    </Field>
    {sendAssociation && <input type="hidden" name={field} value={selected} />}
    {(recordedEdit || (kind === "physician" && sendAssociation)) &&
      <input type="hidden" name={recordedField} value={name.trim() ? name : ""} />}
    {creating && <input type="hidden" name={kind === "organization" ? "new_referring_organization" : "new_requesting_physician"}
      value={JSON.stringify({ id: creationId.current, name, distinct })} />}
    {active && (results.length > 0 || (editRecorded && allowNew && typed && !creating)) &&
      <ul className={editRecorded ? "patient-results referral-suggestions" : "patient-results"} aria-label="Matching referrals">
      {results.map(item => <li key={item.id}>
        <button type="button" className="button secondary compact" onClick={() => {
          setName(item.name); setSelected(item.id); setDistinct(false); setActive(false);
          setChanged(true); setCreateNew(false);
          onEdit?.();
        }}>{[item.name, item.city, item.organization_name, item.professional_title].filter(Boolean).join(" · ")}</button>
      </li>)}
      {editRecorded && allowNew && typed && !creating && <li>
        <button type="button" className="button secondary compact" onClick={() => {
          setCreateNew(true); setActive(false);
        }}>Create new {kind}: {name.trim()}</button>
      </li>}
    </ul>}
    {editRecorded && changed && <small role="status">{creating ? "A new directory entry will be created on save." :
      selected ? "The selected directory entry will be used on save." :
      !name.trim() ? "The referral will be cleared on save." :
      recordedEdit ? "Only the name recorded on this case will change." : ""}</small>}
    {creating && <label><input type="checkbox" checked={distinct}
      onChange={event => setDistinct(event.target.checked)} /> Create a separate entry if this name already exists</label>}
    <ErrorText message={error} />
  </div>;
}

export function ReferralFields({ current }: { current?: PersistentCase }) {
  return <>
    <ReferralField kind="organization" editRecorded={Boolean(current?.organization_id)}
      initial={current?.organization_id ? { id: current.organization_id, name: current.referring_organization_name ?? "" } : undefined} />
    <ReferralField kind="physician" editRecorded={Boolean(current?.requesting_physician_id || current?.requesting_physician)}
      initial={current?.requesting_physician_id || current?.requesting_physician
        ? { id: current.requesting_physician_id ?? "", name: current.requesting_physician ?? "" } : undefined} />
  </>;
}

export function caseFormValues(form: HTMLFormElement) {
  return Object.fromEntries([...new FormData(form)].map(([key, value]) => [
    key, key.startsWith("new_") ? JSON.parse(String(value)) : value || null,
  ]));
}
