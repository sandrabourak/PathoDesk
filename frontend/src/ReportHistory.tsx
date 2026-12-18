import { useEffect, useRef, useState } from "react";
import { api, errorMessage } from "./api";
import { reportPath } from "./persistence";
import { ErrorText, Field, Modal } from "./ui";

type Change = { field?: string; previous?: unknown; new?: unknown; specimen_id?: string; specimen_identifier?: string;
  template_label?: string; template_fields?: Record<string, { label?: string; unit?: string }> };
type Event = {
  id: string; occurred_at: string; action: string; correlation_id?: string; outcome?: string;
  actor_id?: string; actor_type?: string;
  actor_display_name?: string; actor_name_source?: string; accession_number?: string; version_number?: number;
  specimen_identifier?: string; specimen_identifiers?: Record<string, string>;
  assignment_names?: Record<string, string | null>;
  details?: Record<string, unknown> & { changes?: Change[] };
};
type Page = { events: Event[]; next_cursor: string | null; timezone: string };
type Version = {
  id: string; version_number: number; revision_type: "original" | "amendment" | "addendum"; authorized_at: string;
  authorizer_name?: string; reason?: string; superseded: boolean; document_available: boolean; timezone?: string;
};

const actionLabels: Record<string, string> = {
  "case.assign": "Case reassigned", "case.correct": "Case details corrected", "patient.correct": "Patient record corrected",
  "report.finalize": "Report finalized", "report.addendum": "Addendum authorized", "report.amend": "Amendment authorized",
  "report.authorize": "Report authorized", "report.issue": "Report issued", "report.revision_start": "Revision started",
  "report.notification_attempt": "Clinician notification documented", "report.urgent_concern_resolved": "Urgent concern resolved",
  "report.access": "Report opened", "report.preview": "Report previewed", "report.export": "Report exported",
  "patient.access": "Patient record opened", "case.access": "Case opened", "draft.save": "Draft updated",
  "draft.create": "Draft created", "draft.discard": "Draft discarded", "draft.reset_specimen": "Specimen findings cleared",
  "account.invited": "User invited", "account.edited": "User account updated", "account.activated": "User activated",
  "account.deactivated": "User deactivated", "account.reactivated": "User reactivated", "account.mfa_reset": "MFA reset",
  "auth.login": "Signed in", "auth.logout": "Signed out", "auth.login_failed": "Sign-in failed", "auth.access_denied": "Access denied",
  "laboratory.profile_update": "Laboratory profile updated", "referral.create": "Referral directory entry created",
  "referral.correct": "Referral directory entry corrected",
  "fhir.exchange": "FHIR integration access",
};
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const human = (value: string) => value.replace(/[_.-]+/g, " ").replace(/^./, char => char.toUpperCase());
const fieldLabel = (value: string) => value.startsWith("carried_finding_") ?
  `Supplementary findings from Addendum ${value.split("_").at(-1)}` : human(value);
const actor = (event: Event) => {
  if (event.actor_type === "integration") {
    return `Machine integration · ${event.actor_display_name ?? event.actor_id ?? "Identity unavailable"}`;
  }
  if (event.actor_type === "system") return "System";
  if (event.actor_type === "user" || !event.actor_type) return event.actor_display_name ?? "Name not recorded";
  return "Attribution unavailable";
};
const text = (value: unknown) => typeof value === "string" ? value : undefined;
const object = (value: unknown): Record<string, unknown> | undefined =>
  value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : undefined;

function eventLabel(event: Event) {
  if (event.action === "report.export" && event.details?.operation === "browser_print_requested") return "PDF print requested";
  if (event.action === "report.status_change") {
    if (event.details?.status === "ready_for_review") return "Marked ready for review";
    if (event.details?.status === "draft") return "Returned to Draft";
    return "Report status changed";
  }
  if (event.action === "draft.save") {
    if (event.details?.changes?.some(change => change.field === "diagnosis")) return "Diagnosis modified";
    if (event.details?.changes?.some(change => change.specimen_id)) return "Specimen findings updated";
  }
  return actionLabels[event.action] ?? human(event.action);
}

function ClinicalValue({ value }: { value: unknown }) {
  if (value === undefined) return <em>Not recorded</em>;
  if (value === null) return <em>No value</em>;
  if (typeof value === "string") {
    if (!value) return <em>Empty text</em>;
    if (uuid.test(value)) return <span>Recorded reference</span>;
    return value.length > 420 ? <details><summary>Show full value</summary><p className="history-text">{value}</p></details> :
      <p className="history-text">{value}</p>;
  }
  if (typeof value === "boolean") return <span>{value ? "Yes" : "No"}</span>;
  if (Array.isArray(value)) return value.length ? <ul>{value.map((item, index) => <li key={index}><ClinicalValue value={item} /></li>)}</ul> : <em>No entries</em>;
  const entry = object(value);
  if (entry) return <dl>{Object.entries(entry).filter(([key]) => !key.endsWith("_id") && key !== "number").map(([key, item]) =>
    <div key={key}><dt>{human(key)}</dt><dd><ClinicalValue value={item} /></dd></div>)}</dl>;
  return <span>{String(value)}</span>;
}

function TemplateChange({ label, fields, previous, next }: {
  label?: string; fields?: Change["template_fields"]; previous: unknown; next: unknown;
}) {
  const before = object(previous), after = object(next);
  const template = text(after?.template_id ?? before?.template_id);
  const oldInputs = object(before?.inputs) ?? {};
  const newInputs = object(after?.inputs) ?? {};
  const keys = [...new Set([...Object.keys(oldInputs), ...Object.keys(newInputs)])]
    .filter(key => JSON.stringify(oldInputs[key]) !== JSON.stringify(newInputs[key]));
  return <>
    <h4>{label || (template && !uuid.test(template) ? human(template) : "Template name not recorded")}</h4>
    {!before && <p>Template added</p>}{!after && <p>Template removed</p>}
    {keys.map(key => <Comparison key={key} label={(fields?.[key]?.label || human(key)) +
      (fields?.[key]?.unit ? ` (${fields[key].unit})` : "")} previous={oldInputs[key]} next={newInputs[key]} />)}
    {before?.generated_text !== after?.generated_text && <Comparison label="Generated text" previous={before?.generated_text} next={after?.generated_text} />}
    {before?.inserted_text !== after?.inserted_text && <Comparison label="Inserted text" previous={before?.inserted_text} next={after?.inserted_text} />}
  </>;
}

function Comparison({ label, previous, next }: { label: string; previous: unknown; next: unknown }) {
  return <section className="history-change">
    <h4>{label}</h4>
    <div className="history-comparison"><div><strong>Previous</strong><ClinicalValue value={previous} /></div>
      <div><strong>New</strong><ClinicalValue value={next} /></div></div>
  </section>;
}

function EventDetail({ event, instant }: { event: Event; instant: (value: string) => string }) {
  const detail = event.details ?? {};
  const communication = event.action === "report.notification_attempt";
  const items = communication ? ["recipient", "organization", "method", "communicated_at", "notification_kind", "outcome", "information"] :
    ["reason", "previous_roles", "roles"];
  return <div className="form-stack">
    <h3>{eventLabel(event)}</h3>
    <dl className="history-metadata">
      <div><dt>Recorded by</dt><dd>{actor(event)}{event.actor_name_source === "current_profile" && " (current profile name)"}</dd></div>
      <div><dt>Recorded at</dt><dd>{instant(event.occurred_at)}</dd></div>
      {event.accession_number && <div><dt>Accession</dt><dd>{event.accession_number}</dd></div>}
      {event.version_number && <div><dt>Report version</dt><dd>{event.version_number}</dd></div>}
      {event.specimen_identifier && <div><dt>Specimen</dt><dd>{event.specimen_identifier}</dd></div>}
      {event.outcome && event.outcome !== "success" && <div><dt>Event outcome</dt><dd>{human(event.outcome)}</dd></div>}
      {items.filter(key => communication || detail[key] !== undefined).map(key => {
        const value = detail[key];
        const shown = key === "communicated_at" && typeof value === "string" ? instant(value) :
          ["notification_kind", "outcome"].includes(key) && typeof value === "string" ? human(value) : value;
        return <div key={key}><dt>{fieldLabel(key)}</dt><dd><ClinicalValue value={shown} /></dd></div>;
      })}
    </dl>
    {event.action === "case.assign" && <Comparison label="Assigned pathologist"
      previous={detail.from === null ? "Unassigned" : event.assignment_names?.from ? `${event.assignment_names.from} (current profile name)` : undefined}
      next={detail.to === null ? "Unassigned" : event.assignment_names?.to ? `${event.assignment_names.to} (current profile name)` : undefined} />}
    {detail.changes?.map((change, index) => {
      const specimen = change.specimen_identifier || (change.specimen_id && event.specimen_identifiers?.[change.specimen_id]);
      return <div key={index}>
        {specimen && <p>Specimen {specimen}</p>}
        {change.field === "template_contribution" ? <TemplateChange label={change.template_label} fields={change.template_fields}
          previous={change.previous} next={change.new} /> :
          <Comparison label={fieldLabel(change.field ?? "Field")} previous={change.previous} next={change.new} />}
      </div>;
    })}
  </div>;
}

const versionLabel = (version: Version) => `Version ${version.version_number} · ${version.revision_type === "original" ? "Original report" : human(version.revision_type)}`;

export function ReportHistory({ reportId, accession, close, openVersion }: {
  reportId?: string; accession?: string; close: () => void; openVersion?: (id: string) => void;
}) {
  const [mode, setMode] = useState<"activity" | "versions">("activity");
  const [category, setCategory] = useState("");
  const [events, setEvents] = useState<Event[]>([]);
  const [versions, setVersions] = useState<Version[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [timezone, setTimezone] = useState("UTC");
  const [active, setActive] = useState<string>();
  const [expanded, setExpanded] = useState<string>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const request = useRef<AbortController | null>(null);

  function load(boundary?: string) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setError("");
    setLoading(true);
    const query = new URLSearchParams({ pagination: "cursor", limit: "30" });
    if (category) query.set("category", category);
    if (reportId) query.set("report_id", reportId);
    if (boundary) query.set("cursor", boundary);
    const result = mode === "versions" && reportId ?
      api<Version[]>(`${reportPath(reportId)}/issued-versions?history=true`, { signal: controller.signal }).then(rows => {
        if (controller.signal.aborted) return;
        setVersions(rows);
        setActive(current => rows.some(row => row.id === current) ? current : rows[0]?.id);
      }) : api<Page>(`/audit/${reportId ? "clinical" : "administrative"}?${query}`, { signal: controller.signal }).then(page => {
        if (controller.signal.aborted) return;
        setEvents(current => boundary ? [...new Map([...current, ...page.events].map(event => [event.id, event])).values()] : page.events);
        setCursor(page.next_cursor);
        setTimezone(page.timezone);
        if (!boundary) setActive(current => page.events.some(event => event.id === current) ? current : page.events[0]?.id);
      });
    void result.catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
  }

  useEffect(() => {
    load();
    return () => request.current?.abort();
  }, [reportId, mode, category, refresh]);

  const day = new Intl.DateTimeFormat("en-GB", { timeZone: timezone, dateStyle: "long" });
  const time = new Intl.DateTimeFormat("en-GB", { timeZone: timezone, timeStyle: "medium" });
  const instant = (value: string, zone = timezone) => {
    const date = new Date(value);
    if (Number.isNaN(date.valueOf())) return "Not recorded";
    const formatted = new Intl.DateTimeFormat("en-GB", { timeZone: zone, dateStyle: "long", timeStyle: "medium" }).format(date);
    const offset = new Intl.DateTimeFormat("en-GB", { timeZone: zone, timeZoneName: "shortOffset" })
      .formatToParts(date).find(part => part.type === "timeZoneName")?.value;
    const fraction = value.match(/:\d{2}(\.\d+)/)?.[1] ?? "";
    return `${formatted}${fraction} (${zone}${offset ? ` · ${offset}` : ""})`;
  };
  const groups = new Map<string, Event[]>();
  for (const event of events) {
    const key = event.correlation_id ?? event.id;
    const group = groups.get(key);
    if (group) group.push(event); else groups.set(key, [event]);
  }
  const dates = new Map<string, [string, Event[]][]>();
  for (const [key, group] of groups) {
    const date = day.format(new Date(group[0].occurred_at));
    const entries = dates.get(date) ?? [];
    entries.push([key, group]); dates.set(date, entries);
  }
  const event = events.find(item => item.id === active);
  const version = versions.find(item => item.id === active);
  const eventButton = (item: Event) => <button type="button" className="history-entry" key={item.id}
    aria-pressed={active === item.id} onClick={() => setActive(item.id)}>
    <strong>{eventLabel(item)}{item.version_number ? ` · Version ${item.version_number}` : ""}</strong>
    <span>{time.format(new Date(item.occurred_at))} · {actor(item)}
      {item.actor_name_source === "current_profile" && " (current profile)"}</span>
  </button>;
  return <Modal title={reportId ? "Report history" : "Audit log"} subtitle={accession} close={close} size="history-modal">
    <div className="history-controls workspace-actions">
      {reportId && <div className="workspace-actions" role="group" aria-label="History view">
        <button className="button secondary compact" aria-pressed={mode === "activity"} onClick={() => setMode("activity")}>Activity</button>
        <button className="button secondary compact" aria-pressed={mode === "versions"} onClick={() => setMode("versions")}>Issued versions</button>
      </div>}
      {mode === "activity" && reportId && <Field label="Activity filter"><select value={category} onChange={event => {
        setEvents([]); setCursor(null); setCategory(event.target.value);
      }}><option value="">All activity</option><option value="clinical">Clinical changes</option>
        <option value="authorization">Authorization and revisions</option><option value="access">Access and exports</option>
        <option value="communication">Communication</option></select></Field>}
      <button className="button secondary compact" disabled={loading} onClick={() => setRefresh(value => value + 1)}>Refresh</button>
    </div>
    <ErrorText message={error} />
    <div className="history-layout">
      <section className="modal-scroll history-detail" aria-label="Selected history details">
        {mode === "activity" ? event && <EventDetail event={event} instant={instant} /> : version && <div className="form-stack">
          <h3>{versionLabel(version)}</h3><span>{version.superseded ? "Superseded" : "Current"}</span>
          <p>Authorized by {version.authorizer_name ?? "name not recorded"}</p><p>{instant(version.authorized_at, version.timezone)}</p>
          {version.reason && <ClinicalValue value={version.reason} />}
          {version.document_available && openVersion ? <div><button className="button primary"
            onClick={() => openVersion(version.id)}>Open report</button></div> : <p>A document snapshot is unavailable for this version.</p>}
        </div>}
        {!(mode === "activity" ? event : version) && <p>{loading ? "Loading history…" : "No history entries to display."}</p>}
      </section>
      <aside className="modal-scroll history-timeline" aria-label="History timeline">
        {mode === "activity" ? [...dates].map(([date, entries]) => <section key={date}>
          <h3>{date}</h3>
          {entries.map(([key, group]) => {
            const primary = group.find(item => ["report.finalize", "report.amend", "report.addendum", "draft.save"].includes(item.action)) ?? group[0];
            return <div key={key} className="history-group">
              {eventButton(primary)}
              {group.length > 1 && <button className="button secondary compact" aria-expanded={expanded === key}
                onClick={() => setExpanded(current => current === key ? undefined : key)}>
                {expanded === key ? "Hide related events" : `Show related events (${group.length - 1})`}</button>}
              {expanded === key && group.filter(item => item !== primary).map(eventButton)}
            </div>;
          })}
        </section>) : versions.map(item => <button key={item.id} className="history-entry" aria-pressed={item.id === active}
          onClick={() => setActive(item.id)}><strong>{versionLabel(item)}</strong>
          <span>{instant(item.authorized_at, item.timezone)} · {item.authorizer_name ?? "Name not recorded"}</span>
          <span>{item.superseded ? "Superseded" : "Current"}{item.reason ? ` · ${item.reason}` : ""}</span></button>)}
        {mode === "activity" && cursor && <button className="button secondary compact" disabled={loading}
          onClick={() => load(cursor)}>Load more</button>}
      </aside>
    </div>
  </Modal>;
}
