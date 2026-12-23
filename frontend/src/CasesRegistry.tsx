import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from "react";
import { useAccess } from "./access";
import { Button, IconButton } from "./actions";
import { CalendarField } from "./CalendarField";
import { SearchSelect, type SelectOption } from "./FormSelections";
import { InlineFeedback } from "./feedback";
import { calendarDate, displayPatientDate, todayCalendar } from "./patientRegistration";
import { destinationUrl } from "./navigation";
import { ReportStatusBadge, labels } from "./ReportStatus";
import { RegistryTable } from "./RegistryTable";
import { useRegistry, useChoices, type Criteria, type CaseRow } from "./caseRegistry";
import "./registry.css";

const empty = { materials: [] as string[], statuses: [] as string[], start: "", end: "", doctor: null as SelectOption | null };
const unassigned = { id: "unassigned", name: "Unassigned" };

function Directory({ category, selected, choose }: {
  category: "pathologist" | "material"; selected: SelectOption | null; choose: (option: SelectOption | null) => void;
}) {
  const [term, setTerm] = useState("");
  const { options, failed } = useChoices(category, term);
  const staff = category === "pathologist";
  const choices = [...(staff ? [unassigned] : []), ...options];
  if (selected && !choices.some(option => option.id === selected.id)) choices.push(selected);
  return <SearchSelect label={staff ? "Assigned pathologist" : "Add material"} options={choices}
    error={failed ? "Choices unavailable. Try searching again." : undefined} onSearch={setTerm}
    clearable={staff} value={selected?.id ?? ""} onChange={id => {
      choose(choices.find(option => option.id === id) ?? null);
      setTerm("");
    }} />;
}

type Navigation = { patient: (id: string) => void; report: (id: string) => void; prepare: (id: string) => void };

function follow(event: MouseEvent, open: () => void) {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
  event.preventDefault();
  open();
}

function Entry({ row, navigation }: { row: CaseRow; navigation: Navigation }) {
  const open = () => row.report_id ? navigation.report(row.report_id) : navigation.prepare(row.id);
  const name = [row.first_name, row.middle_names, row.last_name].filter(Boolean).join(" ");
  return <tr onClick={event => {
    if (!(event.target as Element).closest("a,button,details") && !window.getSelection()?.toString()) open();
  }}>
    <td>{row.report_id ? <a href={destinationUrl({ page: "report", id: row.report_id })}
      onClick={event => follow(event, open)}>{row.accession}</a> :
      <button className="case-accession" onClick={open}>{row.accession}</button>}</td>
    <td><a href={destinationUrl({ page: "patient", id: row.patient_id })}
      onClick={event => follow(event, () => navigation.patient(row.patient_id))}>{name || "Patient record"}</a></td>
    <td>{row.received ? displayPatientDate(row.received) : "—"}</td>
    <td>{row.specimen_count > 1 ? <details><summary>{row.materials[0]} +{row.specimen_count - 1}</summary>
      <ol>{row.materials.map((item, index) => <li key={index}>{item}</li>)}</ol></details> : row.materials[0] || "—"}</td>
    <td>{row.assigned_pathologist_id ? row.pathologist || "Assigned" : "Unassigned"}</td>
    <td>{row.status ? <ReportStatusBadge status={row.status} /> : "Unavailable"}</td>
    {["Slides", "Notes"].map(label => <td key={label}><span role="img" aria-label={label + " unavailable"}>—</span></td>)}
  </tr>;
}

export function CasesRegistry({ active, navigation, restore }: {
  active: boolean; navigation: Navigation; restore: number;
}) {
  const access = useAccess();
  const clinical = access.can("report.read");
  const [view, setView] = useState<Criteria["view"]>(access.personalCases ? "mine" : "all");
  const [search, setSearch] = useState("");
  const [composing, compose] = useState(false);
  const [delay, defer] = useState(false);
  const [refresh, reload] = useState(0);
  const [expanded, expand] = useState(false);
  const [filters, update] = useState(empty);
  const [order, sort] = useState<Pick<Criteria, "sort" | "descending">>({ sort: "received", descending: true });
  const { doctor, materials, statuses } = filters;
  const start = calendarDate(filters.start);
  const end = calendarDate(filters.end);
  const invalid = materials.length > 30 ? "Select up to 30 materials." :
    (filters.start && !start) || (filters.end && !end) ? "Enter complete valid dates." :
    start && end && start > end ? "From must be on or before Until." :
    doctor && ((view === "mine" && doctor.id !== access.id) || (view === "unassigned" && doctor.id !== "unassigned"))
      ? "The assigned pathologist conflicts with this view. Change the view or remove the filter." :
    search.trim().split(/\s+/).length > 10 ? "Use up to ten search terms." : "";
  const { batch, error, loading, sentinel, earlier, back, load } = useRegistry({
    ...order, view, search, materials, statuses, start, end, assignee: doctor?.id ?? null,
  }, active && !invalid && !composing, delay, refresh);

  const target = useRef(0);
  useLayoutEffect(() => {
    if (active) target.current = restore;
  }, [active, restore]);
  useEffect(() => {
    if (!active || !target.current || !batch || loading || error) return;
    const workspace = sentinel.current?.closest(".shell-workspace");
    if (!workspace) return;
    workspace.scrollTop = target.current;
    if (workspace.scrollTop + 1 < target.current && batch.cursor) load();
    else target.current = 0;
  }, [active, batch, loading, error, load, sentinel]);

  if (!active) return null;
  function change(part: Partial<typeof empty>) {
    target.current = 0;
    defer(false);
    update({ ...filters, ...part });
  }
  function toggle(code: string) {
    change({ statuses: statuses.includes(code) ? statuses.filter(item => item !== code) : [...statuses, code] });
  }
  const chips = [
    ...(doctor ? [{ label: doctor.name, remove: () => change({ doctor: null }) }] : []),
    ...statuses.map(code => ({ label: labels[code], remove: () => toggle(code) })),
    ...materials.map(name => ({ label: name, remove: () => change({ materials: materials.filter(item => item !== name) }) })),
    ...(["start", "end"] as const).filter(key => filters[key]).map(key => ({
      label: (key === "start" ? "From " : "Until ") + filters[key], remove: () => change({ [key]: "" }),
    })),
  ];
  const filtered = search.trim() || chips.length || view !== "all";
  return <section className="case-registry" aria-label="Case registry">
    <div className="case-controls" role="group" aria-label="Case view">
      {(["mine", "all", "unassigned"] as const).map(item => item === "mine" && !access.personalCases ? null :
        <Button key={item} variant="ghost" aria-pressed={view === item} onClick={() => { defer(false); setView(item); }}>
          {{ mine: "My cases", all: "All cases", unassigned: "Unassigned" }[item]}</Button>)}
    </div>
    <form className="case-controls" role="search" onSubmit={event => {
      event.preventDefault();
      if (!composing) { defer(false); reload(refresh + 1); }
    }}>
      <div className="field"><input type="search" autoComplete="off" aria-label="Search cases" placeholder="Search cases..." maxLength={160} value={search}
        onCompositionStart={() => compose(true)} onCompositionEnd={() => compose(false)}
        onChange={event => { defer(true); setSearch(event.target.value); }} /></div>
      {search && <IconButton label="Clear search" type="button" icon="close" onClick={() => { defer(false); setSearch(""); }} />}
      <Button type="button" variant="outlined" aria-expanded={expanded} onClick={() => expand(!expanded)}>
        Filters{chips.length ? " (" + chips.length + ")" : ""}</Button>
    </form>
    {expanded && <div className="case-filters">
      <Directory category="pathologist" selected={doctor} choose={doctor => change({ doctor })} />
      <Directory category="material" selected={null} choose={item => {
        if (item && !materials.includes(item.id)) change({ materials: [...materials, item.id] });
      }} />
      {(["start", "end"] as const).map(key => <CalendarField key={key} label={key === "start" ? "From" : "Until"}
        value={filters[key]} today={todayCalendar(true)} onChange={text => change({ [key]: text })} />)}
      {clinical && <fieldset className="case-controls"><legend>Report status</legend>
        {Object.entries(labels).map(([code, label]) => <label key={code}><input type="checkbox"
          checked={statuses.includes(code)} onChange={() => toggle(code)} /> {label}</label>)}</fieldset>}
    </div>}
    {(expanded || chips.length > 0) && <div className="case-controls">
      {chips.map(({ label, remove }, i) => <Button key={i} variant="secondary" size="compact" icon="close"
        aria-label={"Remove " + label} onClick={remove}>{label}</Button>)}
      <Button variant="contextual" disabled={!chips.length} onClick={() => change(empty)}>Clear all filters</Button>
    </div>}
    {invalid && <InlineFeedback meaning="warning" title={invalid} />}
    {batch?.earlier && <div ref={earlier}><Button variant="contextual" disabled={loading} onClick={back}>
      Load earlier cases</Button></div>}
    {!!batch?.rows.length && <RegistryTable label="Cases" columns={[
      { label: "Case ID", key: "accession" }, { label: "Patient", key: "patient" },
      { label: "Date received", key: "received" }, { label: "Material", key: "material" },
      { label: "Pathologist", key: "pathologist" }, { label: "Status", key: clinical ? "status" : undefined },
      { label: "Slides" }, { label: "Notes" },
    ]} {...order} change={key => {
      defer(false);
      sort({ sort: key, descending: order.sort === key && !order.descending });
    }}>
      <tbody>{batch.rows.map(row => <Entry key={row.id} row={row} navigation={navigation} />)}</tbody>
    </RegistryTable>}
    <div ref={sentinel} className="case-controls">
      {error ? <InlineFeedback meaning="error" title={error}><Button onClick={load}>Retry</Button></InlineFeedback> :
        <span role="status">{loading ? batch ? "Loading more cases…" : filtered ? "Searching cases…" : "Loading cases…" :
          batch ? batch.rows.length ? batch.rows.length + " loaded" + (batch.cursor ? "" : " · End of results") :
            filtered ? "No matching cases." : "No accessible registered cases." : ""}</span>}
      {!error && batch?.cursor && <Button variant="contextual" disabled={loading} onClick={load}>Load more</Button>}
    </div>
  </section>;
}
