import { useEffect, useRef, useState } from "react";
import { api, errorMessage } from "./api";
import { persistentPath, type PersistentCase } from "./persistence";
import { ErrorText, Field } from "./ui";

type Suggestion = { id: string; name: string; city?: string | null; organization_name?: string | null;
  professional_title?: string | null };
type ReferralKind = "organization" | "physician";

export function ReferralField({ kind, initial, allowNew = true, onEdit }: {
  kind: ReferralKind; initial?: Suggestion; allowNew?: boolean; onEdit?: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [selected, setSelected] = useState(initial?.id ?? "");
  const [results, setResults] = useState<Suggestion[]>([]);
  const [error, setError] = useState("");
  const [active, setActive] = useState(false);
  const [distinct, setDistinct] = useState(false);
  const [changed, setChanged] = useState(false);
  const creationId = useRef(crypto.randomUUID());
  const field = kind === "organization" ? "organization_id" : "requesting_physician_id";
  const canCreate = changed && name.trim() && !selected;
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
  return <div onBlur={event => {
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
          setDistinct(false);
          creationId.current = crypto.randomUUID();
        }} />
    </Field>
    <input type="hidden" name={field} value={selected} />
    {kind === "physician" && <input type="hidden" name="requesting_physician" value={name} />}
    {allowNew && canCreate && <input type="hidden" name={kind === "organization" ? "new_referring_organization" : "new_requesting_physician"}
      value={JSON.stringify({ id: creationId.current, name, distinct })} />}
    {active && results.length > 0 && <ul className="patient-results" aria-label="Matching referrals">
      {results.map(item => <li key={item.id}>
        <button type="button" className="button secondary compact" onClick={() => {
          setName(item.name); setSelected(item.id); setDistinct(false); setActive(false);
          onEdit?.();
        }}>{[item.name, item.city, item.organization_name, item.professional_title].filter(Boolean).join(" · ")}</button>
      </li>)}
    </ul>}
    {allowNew && canCreate && <label><input type="checkbox" checked={distinct}
      onChange={event => setDistinct(event.target.checked)} /> Create a separate entry if this name already exists</label>}
    <ErrorText message={error} />
  </div>;
}

export function ReferralFields({ current }: { current?: PersistentCase }) {
  if (current) return <>
    <CorrectReferral kind="organization" id={current.organization_id} name={current.referring_organization_name} />
    <CorrectReferral kind="physician" id={current.requesting_physician_id} name={current.requesting_physician} />
  </>;
  return <>
    <ReferralField kind="organization" />
    <ReferralField kind="physician" />
  </>;
}

function CorrectReferral({ kind, id, name }: { kind: ReferralKind; id?: string | null; name?: string | null }) {
  const [choose, setChoose] = useState(false);
  const [recorded, setRecorded] = useState(name ?? "");
  const organization = kind === "organization";
  if (!id && !name) return <ReferralField kind={kind} />;
  const label = organization ? "Referring organization" : "Requesting physician";
  const association = organization ? "organization" : "physician";
  const field = organization ? "referring_organization_name" : "requesting_physician";
  return <div className="form-stack">
    {choose ? <ReferralField kind={kind} initial={{ id: id ?? "", name: name ?? "" }} /> :
      <Field label={label}>
        <input value={recorded} maxLength={240} required={Boolean(id && name)}
          name={recorded !== (name ?? "") ? field : undefined}
          onChange={event => setRecorded(event.target.value)} />
      </Field>}
    <div><button type="button" className="button secondary compact" onClick={() => setChoose(!choose)}>
      {choose ? "Keep current " + association : "Change " + association + " association"}
    </button></div>
  </div>;
}

export function caseFormValues(form: HTMLFormElement) {
  return Object.fromEntries([...new FormData(form)].map(([key, value]) => [
    key, key.startsWith("new_") ? JSON.parse(String(value)) : value || null,
  ]));
}
