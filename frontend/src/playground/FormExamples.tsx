import { useRef, useState, type FormEvent } from "react";
import { Button } from "../actions";
import { CalendarField, invalidCalendarDate } from "../CalendarField";
import { SearchSelect, StandardSelect } from "../FormSelections";
import { ResizableTextarea } from "../ResizableTextarea";
import { automaticPatientName, calendarDate } from "../patientRegistration";
import { DecisionDialog, Field, Modal, RequiredLegend, focusInvalidField } from "../ui";

const today = "2026-12-20";
const options = [
  { id: "s1", name: "Synthetic General Hospital" },
  { id: "s2", name: "Synthetic Community Clinic" },
  { id: "s3", name: "Synthetic University Hospital" },
];

function ExampleForm({ patient = false, onDirty }: { patient?: boolean; onDirty?: () => void }) {
  const [last, setLast] = useState("");
  const [first, setFirst] = useState("");
  const automatic = useRef<Partial<Record<"first" | "last", string>>>({});
  const [date, setDate] = useState("");
  const [service, setService] = useState("");
  const [organization, setOrganization] = useState("");
  const [notes, setNotes] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [saved, setSaved] = useState(false);
  const parsedDate = calendarDate(date);
  const invalidDate = Boolean(date.trim() && (!parsedDate || parsedDate > today));

  function markEdited() {
    onDirty?.();
    setSaved(false);
  }

  function normalizeName(key: "first" | "last") {
    const value = key === "first" ? first : last;
    const next = automaticPatientName(value, automatic.current[key]);
    if (next) {
      automatic.current[key] = value;
      (key === "first" ? setFirst : setLast)(next);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (patient) normalizeName("first");
    normalizeName("last");
    setSubmitted(true);
    if (!last.trim() || !service || invalidDate || (patient && (!date.trim() || !first.trim()))) {
      focusInvalidField(event.currentTarget);
      return;
    }
    setSaved(true);
  }
  const content = <>
    <RequiredLegend />
    {patient && <Field label="First name" required error={submitted && !first.trim() ? "Please enter a first name." : undefined}>
      <input required value={first} onChange={event => setFirst(event.target.value)} onBlur={() => normalizeName("first")} />
    </Field>}
    <Field label="Last name" required error={submitted && !last.trim() ? "Please enter a last name." : undefined}>
      <input required autoFocus={patient} value={last} onChange={event => setLast(event.target.value)}
        onBlur={() => normalizeName("last")} />
    </Field>
    {!patient && <div className="field-pair">
      <Field label="Reference"><input readOnly value="SYN-00217" /></Field>
      <Field label="Finalized value"><input disabled value="Unavailable in this draft" /></Field>
    </div>}
    <CalendarField label={patient ? "Date of birth" : "Collection date"} value={date} today={today}
      compact={!patient} max={today} required={patient} nativeRequired={patient}
      error={submitted && (invalidDate || patient && !date.trim()) ? invalidCalendarDate : undefined}
      validate={value => value > today ? `${patient ? "Date of birth" : "Collection date"} cannot be in the future.` : undefined}
      onChange={setDate} />
    <Field label="Service" required error={submitted && !service ? "Please choose a service." : undefined}>
      <StandardSelect required name="service" value={service} onChange={id => { setService(id); markEdited(); }}
        options={[{ id: "dermatology", name: "Dermatology" }, { id: "surgery", name: "Surgery" }]} />
    </Field>
    <SearchSelect placeholder="Select institution" label="Referring institution" options={options} value={organization} onChange={id => {
      setOrganization(id); onDirty?.();
    }} clearable />
    {!patient && <fieldset className="form-example-choices">
      <legend>Example preferences</legend>
      <label><input type="checkbox" /> Include a copy</label>
      <label><input type="radio" name="delivery" value="routine" /> Routine</label>
      <label><input type="radio" name="delivery" value="review" /> For review</label>
    </fieldset>}
    {!patient && <Field label="Specimen count"><input type="number" min={0} step={1} /></Field>}
    <Field label="Clinical information" help="The field grows as you type. Drag the lower-right corner to choose a height.">
      <ResizableTextarea rows={3} value={notes} onChange={event => setNotes(event.target.value)} />
    </Field>
    {saved && <p role="status">Synthetic form accepted locally.</p>}
  </>;

  return <form className={patient ? "" : "form-stack"} noValidate onChange={markEdited} onSubmit={submit}>
    {patient ? <div className="modal-scroll form-stack">{content}</div> : content}
    <footer className={patient ? "modal-footer" : "playground-actions"}>
      <Button type="submit" variant="primary">Review example</Button>
    </footer>
  </form>;
}

export function FormExamples() {
  const [dialog, setDialog] = useState<"small" | "medium" | "large">();
  const [dirty, setDirty] = useState(false);
  const [confirm, setConfirm] = useState(false);
  function close() { if (dirty) setConfirm(true); else setDialog(undefined); }
  return <section aria-label="Form controls and dialogs" className="form-stack">
    <h2>Form controls and dialogs</h2>
    <div className="playground-actions">
      <Button variant="outlined" onClick={() => setDialog("small")}>Small dialog</Button>
      <Button variant="outlined" onClick={() => setDialog("medium")}>Example patient registration</Button>
      <Button variant="outlined" onClick={() => setDialog("large")}>Large scrolling dialog</Button>
    </div>
    <ExampleForm />
    {dialog && <Modal width={dialog} title={dialog === "medium" ? "Example patient registration" :
      dialog === "large" ? "Large scrolling dialog" : "Small dialog"} close={close}>
      {dialog === "medium" ? <ExampleForm patient onDirty={() => setDirty(true)} /> : <>
        <div className="modal-scroll form-stack">
          {dialog === "small" ? <p>Review the synthetic selection before continuing.</p> :
            Array.from({ length: 16 }, (_, index) =>
              <Field key={index} label={`Example field ${index + 1}`}><input onChange={() => setDirty(true)} /></Field>)}
        </div>
        <footer className="modal-footer">
          <Button onClick={close}>Cancel</Button>
          <Button variant="primary" onClick={() => { setDirty(false); setDialog(undefined); }}>Done</Button>
        </footer>
      </>}
    </Modal>}
    {confirm && <DecisionDialog decision={{ title: "Discard example changes?", message: "Your unconfirmed example changes will be cleared.",
      actions: [{ label: "Discard changes", value: "discard", destructive: true }] }} choose={value => {
      setConfirm(false);
      if (value) { setDirty(false); setDialog(undefined); }
    }} />}
  </section>;
}
