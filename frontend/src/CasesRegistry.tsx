import { useEffect, useId, useLayoutEffect, useRef, useState, type MouseEvent } from "react";
import { useAccess } from "./access";
import { Icon } from "./icons";
import { ControlInput } from "./ControlInput";
import { Button } from "./actions";
import { CalendarField } from "./CalendarField";
import { SearchSelect, type SelectOption } from "./FormSelections";
import { InlineFeedback } from "./feedback";
import { calendarDate, displayPatientDate, todayCalendar } from "./patientRegistration";
import { destinationUrl } from "./navigation";
import { ReportStatusBadge, labels } from "./ReportStatus";
import { RegistryTable } from "./RegistryTable";
import { useRegistry, useRegistryCount, useChoices, type Criteria, type CaseRow } from "./caseRegistry";
import "./registry.css";

type DateMode = "exact" | "range";
const dateModes = [{ id: "exact", name: "Exact date" }, { id: "range", name: "Date range" }] as const;
const futureDateError = "Date received cannot be in the future.";
const empty = { dateMode: "exact" as DateMode, materials: [] as string[], statuses: [] as string[], start: "", end: "", doctor: null as SelectOption | null };
const unassigned = { id: "unassigned", name: "Unassigned" };

const statusesList = Object.entries(labels).map(([id, name]) => ({ id, name }));

function Directory({ category, filters, change }: {
  category: "pathologist" | "material"; filters: typeof empty; change: (part: Partial<typeof empty>) => void;
}) {
  const [term, setTerm] = useState("");
  const { options, failed, loading } = useChoices(category, term);
  const { doctor, materials } = filters;
  const shared = { loading, onSearch: setTerm, clearable: true,
    error: failed ? "Choices unavailable. Try searching again." : undefined };
  // Retain committed labels separately from the bounded remote result set.
  if (category === "material") {
    const choices = [...options];
    if (!term.trim()) for (const id of materials) {
      if (!choices.some(option => option.id === id)) choices.unshift({ id, name: id });
    }
    return <SearchSelect {...shared} multiple limit={30} label="Material" placeholder="Select material"
      clearLabel="Clear material filter" options={choices} value={materials} onChange={values => change({ materials: values })} />;
  }
  const choices = unassigned.name.toLowerCase().includes(term.trim().toLowerCase()) ? [unassigned, ...options] : [...options];
  if (!term.trim() && doctor && !choices.some(option => option.id === doctor.id)) choices.push(doctor);
  return <SearchSelect {...shared} label="Assigned pathologist" placeholder="Select pathologist"
    options={choices} value={doctor?.id ?? ""} onChange={id => change({ doctor: choices.find(item => item.id === id) ?? null })} />;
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
    <td>{row.specimen_count > 1 ? <details><summary><Icon name="chevron" size="small" />{row.materials[0]} +{row.specimen_count - 1}</summary>
      <ol>{row.materials.map((item, index) => <li key={index}>{item}</li>)}</ol></details> : row.materials[0] || "—"}</td>
    <td>{row.assigned_pathologist_id ? row.pathologist || "Assigned" : "Unassigned"}</td>
    <td><ReportStatusBadge inline status={row.status} /></td>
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
  const [reset, setReset] = useState(0);
  const [filters, update] = useState(empty);
  const [order, sort] = useState<Pick<Criteria, "sort" | "descending">>({ sort: "received", descending: true });
  const dateModeId = useId();
  const { doctor, materials, statuses, dateMode } = filters;
  const start = calendarDate(filters.start);
  const end = dateMode === "exact" ? start : calendarDate(filters.end);
  const incomplete = (filters.start && !start) || (dateMode === "range" && filters.end && !end);
  const invalid =
    start && end && start > end ? "From must be on or before Until." :
    doctor && ((view === "mine" && doctor.id !== access.id) || (view === "unassigned" && doctor.id !== "unassigned"))
      ? "The assigned pathologist conflicts with this view. Change the view or remove the filter." :
    search.trim().split(/\s+/).length > 10 ? "Use up to ten search terms." : "";
  const [laboratoryTimezone, setLaboratoryTimezone] = useState<string>();
  const today = todayCalendar(true, laboratoryTimezone);
  const future = !!((start && start > today) || (end && end > today));
  const enabled = active && !incomplete && !invalid && !composing && !future;
  const criteria = { view, search, materials, statuses, start, end, assignee: doctor?.id ?? null };
  const { batch, error, accessDenied, loading, sentinel, earlier, back, load } =
    useRegistry({ ...criteria, ...order }, enabled, delay, refresh, setLaboratoryTimezone);
  const total = useRegistryCount(criteria, enabled, delay, refresh);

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
  function switchDateMode(mode: DateMode) {
    if (mode === dateMode) return;
    const retained = start && start <= today && (mode === "range" || start === end)
      ? displayPatientDate(start) : "";
    target.current = 0;
    update({ ...filters, dateMode: mode, start: retained, end: mode === "range" ? retained : "" });
  }
  function toggle(code: string) {
    change({ statuses: statuses.includes(code) ? statuses.filter(item => item !== code) : [...statuses, code] });
  }
  const dateFields: ("start" | "end")[] = dateMode === "exact" ? ["start"] : ["start", "end"];
  const chips = [
    ...(doctor ? [{ label: doctor.name, remove: () => change({ doctor: null }) }] : []),
    ...statuses.map(code => ({ label: labels[code], remove: () => toggle(code) })),
    ...materials.map(name => ({ label: name, remove: () => change({ materials: materials.filter(item => item !== name) }) })),
    ...dateFields.flatMap(key => {
      const date = key === "start" ? start : end;
      if (!date || date > today || (start && end && start > end)) return [];
      const prefix = dateMode === "exact" ? "Date received: " : key === "start" ? "From " : "Until ";
      return [{ label: prefix + displayPatientDate(date), remove: () => change({ [key]: "" }) }];
    }),
  ];
  const clearAll = <Button variant="outlined" size="compact" icon="close" disabled={!chips.length && !filters.start && !filters.end && dateMode === "exact"}
    onClick={() => { change(empty); setReset(reset + 1); }}>Clear all filters</Button>;
  const matching = !!search.trim() || chips.length > 0;
  const filtered = matching || view !== "all";
  return <section className="case-registry" aria-label="Case registry">
    <div className="case-controls" role="group" aria-label="Case view">
      {(["mine", "all", "unassigned"] as const).map(item => item === "mine" && !access.personalCases ? null :
        <Button key={item} variant="ghost" aria-pressed={view === item} onClick={() => { defer(false); setView(item); }}>
          {{ mine: "My cases", all: "All cases", unassigned: "Unassigned" }[item]}</Button>)}
    </div>
    <form className="case-controls" role="search" autoComplete="off" onSubmit={event => {
      event.preventDefault();
      if (!composing) { defer(false); reload(refresh + 1); }
    }}>
      <div className="field"><ControlInput searchIcon type="search" aria-label="Search cases" placeholder="Search cases..."
        maxLength={160} value={search} clearLabel="Clear search"
        clear={search ? () => { compose(false); defer(false); setSearch(""); } : undefined}
        onCompositionStart={() => compose(true)} onCompositionEnd={() => compose(false)}
        onChange={event => { defer(true); setSearch(event.target.value); }} /></div>
      <Button type="button" variant="outlined" icon="filters" aria-expanded={expanded} aria-controls="case-filters"
        onClick={() => expand(!expanded)}>
        Filters{chips.length ? " (" + chips.length + ")" : ""}<Icon name="dropdown" size="small" /></Button>
    </form>
    <div id="case-filters" hidden={!expanded}>
      {expanded && <div key={reset} className="case-filters">
        <Directory category="pathologist" filters={filters} change={change} />
        <Directory category="material" filters={filters} change={change} />
        {clinical && <SearchSelect label="Report status" multiple selectOnly clearable placeholder="Select status"
          options={statusesList} value={statuses} onChange={values => change({ statuses: values })} />}
        <div className="registry-date-row">
          <div className="registry-date-filters">
            <div className="registry-date-heading">
              <span id={dateModeId}>Date received</span>
              <div className="registry-date-mode" role="radiogroup" aria-labelledby={dateModeId}>
                {dateModes.map(({ id, name }) => <label key={id}>
                  <input className="visually-hidden" type="radio" name={dateModeId}
                    checked={dateMode === id} onChange={() => switchDateMode(id)} />
                  <span>{name}</span>
                </label>)}
              </div>
            </div>
            {dateFields.map(key => {
              const label = dateMode === "exact" ? "Date" : key === "start" ? "From" : "Until";
              return <CalendarField compact key={label} label={label} pickerLabel={`Open ${label} calendar`}
                pickerRange={dateMode === "exact" ? undefined : key === "end"
                  ? { min: start && start <= today ? start : undefined }
                  : { max: end && end <= today ? end : today }}
                max={today} today={today} validate={date => date > today ? futureDateError : undefined}
                value={filters[key]} onChange={value => change({ [key]: value })} />;
            })}
          </div>
          {clearAll}
        </div>
      </div>}
    </div>
    {chips.length > 0 && <div className="case-controls">
      {chips.map(({ label, remove }, i) => <Button key={i} variant="secondary" size="compact" icon="close"
        aria-label={"Remove " + label} onClick={remove}>{label}</Button>)}
      {!expanded && clearAll}
    </div>}
    <span className="registry-count" role="status">
      {accessDenied && typeof total === "number" ? "Case count unavailable." : typeof total === "number"
        ? `${total.toLocaleString()} ${matching || total === 0 ? "matching " : ""}${total === 1 ? "case" : "cases"}`
        : total}
    </span>
    {invalid && <InlineFeedback meaning="warning" title={invalid} />}
    {batch?.earlier && <div ref={earlier}><Button variant="contextual" disabled={loading} onClick={back}>
      Load earlier cases</Button></div>}
    {!!batch?.rows.length && <RegistryTable label="Cases" columns={[
      { label: "Case ID", key: "accession" }, { label: "Patient", key: "patient" },
      { label: "Date received", key: "received" }, { label: "Material", key: "material" },
      { label: "Pathologist", key: "pathologist" }, { label: "Status", key: clinical ? "status" : undefined },
      { label: "Slides" }, { label: "Notes" },
    ]} {...order} change={key => {
      sort({ sort: key, descending: order.sort === key && !order.descending });
    }}>
      <tbody>{batch.rows.map(row => <Entry key={row.id} row={row} navigation={navigation} />)}</tbody>
    </RegistryTable>}
    <div ref={sentinel} className="case-controls">
      {error ? <InlineFeedback meaning="error" title={error}><Button onClick={load}>Retry</Button></InlineFeedback> :
        <span role="status">{loading ? batch ? "Loading more cases…" : filtered ? "Searching cases…" : "Loading cases…" :
          batch ? batch.rows.length ? batch.cursor ? "" : "End of results" :
            filtered ? "No matching cases." : "No accessible registered cases." : ""}</span>}
      {!error && batch?.cursor && <Button variant="contextual" disabled={loading} onClick={load}>Load more</Button>}
    </div>
  </section>;
}
