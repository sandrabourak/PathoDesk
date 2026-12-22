import { useState } from "react";
import { Button, IconButton } from "../actions";
import { Icon, IconGlyph } from "../icons";
import { CalendarField, invalidCalendarDate } from "../CalendarField";
import { SearchSelect, StandardSelect } from "../FormSelections";
import { ResizableTextarea } from "../ResizableTextarea";
import { Logo } from "../Logo";
import { calendarDate } from "../patientRegistration";
import { Field, Modal, RequiredLegend, focusInvalidField } from "../ui";
import { iconCatalogue } from "./iconCatalogue";

const navigation = iconCatalogue.Navigation;
const initialSpecimens = ["Ascending colon", "Descending colon"];
const initialPatient = "Anna Example";
const institutions = [{ id: "clinic", name: "Synthetic General Hospital" }, { id: "centre", name: "Synthetic Medical Centre" }];
const exampleDate = "18.12.2026";
const links = [
  ["Home", navigation.home], ["Patients", navigation.patients], ["Cases", navigation.cases],
  ["Reports", iconCatalogue["Clinical workspace and report editor"].file], ["Templates", navigation.templates],
] as const;

export function CaseComposition({ surface }: { surface: "light" | "dark" }) {
  const [patient, setPatient] = useState(initialPatient);
  const [sidebar, setSidebar] = useState(true);
  const [specimens, setSpecimens] = useState(initialSpecimens);
  const [editing, setEditing] = useState<number>();
  const [message, setMessage] = useState("");
  const [date, setDate] = useState(exampleDate);
  const [submitted, setSubmitted] = useState(false);
  const [institution, setInstitution] = useState("");
  const [navigationPreview, setNavigationPreview] = useState("");

  return <section className="case-composition" aria-label="Synthetic case workspace">
    <header className="composition-header">
      <IconButton icon="sidebar" label="Toggle sidebar" size="compact" aria-pressed={!sidebar} onClick={() => setSidebar(!sidebar)} />
      <Logo variant={sidebar ? "horizontal" : "monogram"} surface={surface} />
    </header>
    <div className="composition-shell" data-sidebar={sidebar}>
      {sidebar && <aside className="composition-sidebar">
        <ul aria-label="Navigation example">
          {links.map(([label, glyph]) => <li key={label}>
            {label === "Cases"
              ? <a className="composition-nav-item" href="#playground-case" aria-current="location">
                <IconGlyph glyph={glyph} size="inline" />{label}
              </a>
              : <span className="composition-nav-item"><IconGlyph glyph={glyph} size="inline" />{label}</span>}
          </li>)}
        </ul>
        <p><IconGlyph glyph={navigation.settings} size="inline" />Settings</p>
        <nav className="composition-condensed" aria-label="Case workspace preview navigation">
          {[...links, ["Settings", navigation.settings] as const].map(([label, glyph]) =>
            <IconButton key={label} icon={glyph} iconSize="inline" label={label}
              aria-current={label === "Cases" ? "location" : undefined}
              onClick={() => {
                if (label === "Cases") document.getElementById("playground-case")?.scrollIntoView({ block: "nearest" });
                else setNavigationPreview(`${label}: navigation preview only.`);
              }} />)}
        </nav>
        {navigationPreview && <span className="visually-hidden" role="status">{navigationPreview}</span>}
      </aside>}
      <form id="playground-case" className="composition-content" data-field-density="compact" noValidate
        onSubmit={event => {
          event.preventDefault();
          setSubmitted(true);
          if (!calendarDate(date)) { focusInvalidField(event.currentTarget); return; }
          setMessage("Synthetic case composed for this preview.");
        }}
        onReset={() => { setPatient(initialPatient); setSpecimens(initialSpecimens); setDate(exampleDate); setInstitution(""); setSubmitted(false); setMessage("Example reset."); }}>
        <header className="composition-title">
          <p>Cases › New case</p>
          <h2 className="composition-heading-icon"><IconGlyph glyph={navigation.cases} size="inline" />New case</h2>
        </header>
        <div className="composition-patient">
          <div className="composition-heading-icon"><Icon name="user" size="inline" /><div><strong>{patient}</strong><p>SYN-000124 · 14.03.1972 · Female</p></div></div>
          <Button variant="contextual" size="compact" onClick={() => setPatient(patient === initialPatient ? "Elena Example" : initialPatient)}>Change patient</Button>
        </div>
        <section>
          <header className="composition-information-heading">
            <h3 className="composition-heading-icon"><IconGlyph glyph={navigation.templates} size="inline" />Case information</h3>
            <RequiredLegend />
          </header>
          <div className="composition-fields">
            <CalendarField label="Date received" value={date} today="2026-12-20" max="2026-12-20" required nativeRequired onChange={setDate}
              error={submitted && !calendarDate(date) ? invalidCalendarDate : undefined} />
            <Field label="Referring clinician"><input placeholder="Select clinician" /></Field>
            <SearchSelect label="Referring institution" options={institutions} value={institution} onChange={setInstitution} clearable />
            <Field label="Reporting pathologist"><StandardSelect name="pathologist" placeholder="Select pathologist"
              options={[{ id: "example", name: "Dr. Example" }]} /></Field>
          </div>
          <Field label="Clinical information"><ResizableTextarea rows={3} placeholder="Relevant clinical history…" /></Field>
        </section>
        <section>
          <header className="composition-specimen-heading">
            <h3 className="composition-heading-icon"><Icon name="specimen" size="inline" />Specimens</h3>
            <Button variant="contextual" icon="plus" size="compact" onClick={() => setEditing(specimens.length)}>Add specimen</Button>
          </header>
          <div className="composition-table">
            <table aria-label="Synthetic specimens">
              <thead><tr><th>Specimen</th><th>Material</th><th>Anatomical site</th><th>Fixative / preservation</th>
                <th scope="col" aria-label="Actions" /></tr></thead>
              <tbody>{specimens.map((site, index) => {
                const identifier = index < 26 ? String.fromCharCode(65 + index) : String(index + 1);
                return <tr key={index}>
                  <td><span className="composition-identifier">{identifier}</span></td><td>Colon biopsy</td>
                  <td>{site}</td><td>Formalin</td>
                  <td><IconButton icon="edit" size="compact" label={`Edit specimen ${identifier}`} onClick={() => setEditing(index)} /></td>
                </tr>;
              })}</tbody>
            </table>
          </div>
        </section>
        <footer className="composition-footer">
          <p role="status">{message}</p>
          <Button type="reset">Cancel</Button>
          <Button type="submit" variant="primary">Create case</Button>
        </footer>
      </form>
    </div>
    {editing !== undefined && <Modal title={editing === specimens.length ? "Add specimen" : "Edit specimen"} close={() => setEditing(undefined)}>
      <form onSubmit={event => {
        event.preventDefault();
        const site = String(new FormData(event.currentTarget).get("site") ?? "").trim();
        if (!site) return;
        const next = [...specimens];
        next[editing] = site;
        setSpecimens(next);
        setEditing(undefined);
      }}>
        <div className="modal-scroll"><Field label="Anatomical site"><input name="site" required defaultValue={specimens[editing]} /></Field></div>
        <footer className="modal-footer"><Button type="submit" variant="primary">Apply</Button></footer>
      </form>
    </Modal>}
  </section>;
}
