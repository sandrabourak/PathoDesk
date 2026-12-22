import { InlineFeedback, NotificationProvider, OperationStatus, useSuccessNotification } from "../feedback";
import { installFieldFocusTracking } from "../fieldFocus";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Button, IconButton } from "../actions";
import { Icon, IconGlyph } from "../icons";
import { iconCatalogue } from "./iconCatalogue";
import { CaseComposition } from "./CaseComposition";
import { FormExamples } from "./FormExamples";
import { Logo } from "../Logo";
import { appearanceSurface, type Theme } from "../WorkspaceAppearance";
import { useShortcut, type Shortcut } from "../shortcuts";
import { DecisionDialog, Field, Modal } from "../ui";
import "../appearance.css";
import "../styles.css";
import "../actions.css";
import "./playground.css";

const appearances = [
  ["hematoxylin-light", "Hematoxylin Light"], ["hematoxylin-dark", "Hematoxylin Dark"],
  ["eosin-light", "Eosin Light"], ["eosin-dark", "Eosin Dark"],
] as const;
const sizes = [["compact", "Compact"], ["comfortable", "Comfortable"], ["large", "Large"], ["extra-large", "Extra large"]];
const exampleSave = { id: "save-example", label: "Save example", key: "S" } as const satisfies Shortcut;

function Playground() {
  const notifySuccess = useSuccessNotification();
  const [feedbackDemo, setFeedbackDemo] = useState(false);
  const [showSaveFailure, setShowSaveFailure] = useState(false);
  const [note, setNote] = useState("Synthetic working text.");
  const [savedNote, setSavedNote] = useState<string>();
  const [result, setResult] = useState<"empty" | "loading" | "unavailable">("empty");
  const [decision, setDecision] = useState(false);
  const [appearance, setAppearance] = useState<Theme>("hematoxylin-light");
  const brandingSurface = appearanceSurface(appearance);
  const [size, setSize] = useState("comfortable");
  const [narrow, setNarrow] = useState(false);
  const [workspace, setWorkspace] = useState(false);
  const [forms, setForms] = useState(false);
  const [selected, setSelected] = useState(false);
  const [removed, setRemoved] = useState(false);
  const [modal, setModal] = useState(false);
  const [saveState, setSaveState] = useState<"ready" | "pending" | "confirmed" | "failed">("ready");
  const [failSave, setFailSave] = useState(false);
  const pending = saveState === "pending";
  const confirmed = saveState === "confirmed";
  const feedbackSaved = !pending && !showSaveFailure && note === savedNote;
  const [message, setMessage] = useState("");
  const scope = useRef<HTMLElement>(null);
  const timer = useRef<number | undefined>(undefined);

  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.appearance = appearance;
    root.dataset.reportReadingSize = size;
    return () => {
      delete root.dataset.appearance;
      delete root.dataset.reportReadingSize;
    };
  }, [appearance, size]);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  function save() {
    if (timer.current !== undefined) return;
    const submittedNote = feedbackDemo ? note : undefined;
    setSaveState("pending");
    setMessage("Saving example…");
    timer.current = window.setTimeout(() => {
      if (failSave) {
        timer.current = undefined;
        setSaveState("failed");
        setShowSaveFailure(true);
        setMessage("The example could not be saved. Turn off Simulate save failure and try again.");
      } else {
        setShowSaveFailure(false);
        setMessage("Example saved in this preview.");
        if (submittedNote !== undefined) {
          setSavedNote(submittedNote);
          setSaveState("ready");
          timer.current = undefined;
        } else {
          setSaveState("confirmed");
          timer.current = window.setTimeout(() => {
            timer.current = undefined;
            setSaveState("ready");
          }, 1800);
        }
      }
    }, 850);
  }
  useShortcut(exampleSave, scope, () => !workspace && !forms && !feedbackDemo && !pending && !confirmed && !modal, save);

  return <main className="workspace playground" data-composition={workspace} ref={scope}>
    <header>
      <Logo surface={brandingSurface} />
      <h1>Component playground</h1>
      <p>Synthetic demonstrations for local review. Actions affect this preview only.</p>
    </header>
    <div className="playground-controls">
      <Field label="Appearance"><select value={appearance} onChange={event => {
        const selected = appearances.find(([value]) => value === event.target.value);
        if (selected) setAppearance(selected[0]);
      }}>
        {appearances.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select></Field>
      <Field label="Reading size"><select value={size} onChange={event => setSize(event.target.value)}>
        {sizes.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select></Field>
      <Button variant="outlined" aria-pressed={narrow} onClick={() => setNarrow(!narrow)}>Narrow preview</Button>
      <Button variant="outlined" aria-pressed={workspace} onClick={() => { setWorkspace(!workspace); setForms(false); setFeedbackDemo(false); }}>Case workspace</Button>
      <Button variant="outlined" aria-pressed={forms} onClick={() => { setForms(!forms); setWorkspace(false); setFeedbackDemo(false); }}>Form controls</Button>
      <Button variant="outlined" aria-pressed={feedbackDemo} onClick={() => {
        setFeedbackDemo(!feedbackDemo); setWorkspace(false); setForms(false);
      }}>Feedback examples</Button>
    </div>
    <div className="playground-example" data-narrow={narrow}>
      {workspace ? <CaseComposition surface={brandingSurface} /> : forms ? <FormExamples /> : feedbackDemo ? <section className="form-stack" aria-label="Synthetic feedback examples">
      <h2>Feedback examples</h2>
      <div className="playground-actions">
        <Button onClick={() => notifySuccess({ id: "synthetic-registration", title: "Patient registered successfully." })}>Confirm sample registration</Button>
        <Button onClick={() => notifySuccess({ id: crypto.randomUUID(), title: "Task completed successfully." })}>Complete sample task</Button>
      </div>
      <InlineFeedback meaning="warning" title="Review specimen context">Confirm that the findings still apply before continuing.</InlineFeedback>
      <InlineFeedback meaning="info" title="Synthetic workspace">These operations affect only this preview.</InlineFeedback>
      <Field label="Example working text"><textarea value={note} onChange={event => setNote(event.target.value)} /></Field>
      {showSaveFailure && <InlineFeedback meaning="error" title="Changes could not be saved">
        Your edits remain in this preview. Turn off Simulate save failure and try again.
      </InlineFeedback>}
      <label><input type="checkbox" checked={failSave} onChange={event => setFailSave(event.target.checked)} /> Simulate save failure</label>
      <div className="composition-footer">
        <OperationStatus meaning={pending ? "pending" : showSaveFailure ? "error" : feedbackSaved ? "success" : "neutral"}
          announce={!showSaveFailure}>{pending ? "Saving…" : showSaveFailure ? "Save failed" : feedbackSaved ? "All changes saved" : "Unsaved changes"}</OperationStatus>
        <Button variant="primary" pending={pending} aria-disabled={feedbackSaved} onClick={save}>Save example</Button>
      </div>
      <div className="playground-actions">
        <Button onClick={() => setResult("loading")}>Show loading</Button>
        <Button onClick={() => setResult("empty")}>Show empty results</Button>
        <Button onClick={() => setResult("unavailable")}>Show unavailable results</Button>
        <Button onClick={() => setDecision(true)}>Review example decision</Button>
      </div>
      {result === "loading" ? <OperationStatus meaning="pending">Searching examples…</OperationStatus> :
        result === "empty" ? <p role="status">No examples match the search.</p> :
          <InlineFeedback meaning="error" title="Example results unavailable">Use Show loading to retry the demonstration.</InlineFeedback>}
      {decision && <DecisionDialog decision={{ title: "Discard sample edits?", message: "Only the preview text will be reset.",
        actions: [{ label: "Discard", value: "discard" }] }} choose={value => {
        if (value) {
          window.clearTimeout(timer.current);
          timer.current = undefined;
          setNote("Synthetic working text.");
          setSavedNote(undefined);
          setSaveState("ready");
          setShowSaveFailure(false);
        }
        setDecision(false);
      }} />}
      </section> : <>
      <section>
        <h2>Typography and spacing</h2>
        <p>General reading text · 1.25 mm · α β γ</p>
        <p className="playground-secondary">Secondary information</p>
        <p className="playground-narrative">Synthetic narrative. The preview uses the workspace reading scale.</p>
      </section>
      <section>
        <h2>Buttons and shortcuts</h2>
        <div className="playground-actions">
          <Button variant="primary" icon="save" aria-label={exampleSave.label} pending={pending} shortcut={exampleSave}
            feedback={{ confirmed, pendingLabel: "Saving…", confirmedLabel: "Saved" }}
            aria-disabled={confirmed} onClick={save}>Save example</Button>
          <Button icon="eye" onClick={() => setMessage("Example preview selected.")}>Preview example</Button>
          <Button variant="ghost" icon="history" onClick={() => setMessage("Example history selected.")}>Example history</Button>
          <Button variant="outlined" onClick={() => setModal(true)}>Open example dialog</Button>
          <Button variant="destructive" disabled={removed} onClick={() => {
            setRemoved(true);
            setSelected(false);
            setMessage("Synthetic item removed. Reset example to restore it.");
          }}>Remove example</Button>
        </div>
        <div className="playground-actions">
          <Button variant="outlined" icon={selected ? "check" : "plus"} aria-pressed={selected} disabled={removed}
            onClick={() => setSelected(!selected)}>
            Select example
          </Button>
          <Button disabled aria-describedby="example-unavailable">Unavailable example</Button>
          <IconButton icon="print" label="Print"
            onClick={() => setMessage("Print feedback shown. No document was exported.")} />
          <IconButton icon="save" label="Save" pending={pending} shortcut={exampleSave} aria-disabled={confirmed}
            feedback={{ confirmed }} onClick={save} />
        </div>
        <p className="playground-secondary" id="example-unavailable">This sample action is unavailable.</p>
        <div className="playground-actions playground-context">
          <Button size="compact" variant="ghost" icon="history" onClick={() => setMessage("Compact example history selected.")}>
            Compact action example
          </Button>
          <label><input type="checkbox" checked={failSave} onChange={event => setFailSave(event.target.checked)} /> Simulate save failure</label>
        </div>
        <p className="playground-feedback" role="status">{message}</p>
      </section>
      <section>
        <h2>Native buttons in a form</h2>
        <form className="playground-actions" onSubmit={event => { event.preventDefault(); setMessage("Example form submitted."); }}
          onReset={() => { setRemoved(false); setSelected(false); setMessage("Example form reset."); }}>
          <Button onClick={() => setMessage("Example action without submitting.")}>Ordinary action</Button>
          <Button type="submit" variant="primary">Submit example</Button>
          <Button type="reset" variant="outlined">Reset example</Button>
        </form>
      </section>
      <section>
        <h2>Report lifecycle</h2>
        <ul className="playground-status">
          <li><IconGlyph glyph={iconCatalogue["Status and feedback"].finalized} /> Finalized</li>
          <li><IconGlyph glyph={iconCatalogue["Status and feedback"].readyForReview} /> Ready for review</li>
          <li><Icon name="file" /> Draft</li>
        </ul>
      </section>
      <section aria-labelledby="gallery-title">
        <h2 id="gallery-title">Icon registry</h2>
        {Object.entries(iconCatalogue).map(([category, entries]) => <div className="playground-icon-group" key={category}>
          <h3>{category}</h3>
          <ul className="playground-icons" aria-label={category}>
            {Object.entries(entries).map(([name, glyph]) => <li key={name} data-icon={name}>
              <IconGlyph glyph={glyph} />
              <IconGlyph glyph={glyph} size="small" />
              <code>{name}</code>
            </li>)}
          </ul>
        </div>)}
      </section>
      </>}
    </div>
    {modal && <Modal title="Example dialog" close={() => setModal(false)}>
      <div className="modal-scroll">
        <p>Hover over or focus the close button to review the modal tooltip.</p>
      </div>
      <footer className="modal-footer"><Button variant="outlined" onClick={() => setModal(false)}>Done</Button></footer>
    </Modal>}
  </main>;
}

const stopFieldFocusTracking = installFieldFocusTracking();
if (import.meta.hot) import.meta.hot.dispose(stopFieldFocusTracking);
createRoot(document.getElementById("root")!).render(<NotificationProvider scope="synthetic-preview"><Playground /></NotificationProvider>);
