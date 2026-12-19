import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Button, IconButton } from "../actions";
import { Icon, iconNames } from "../icons";
import { Logo } from "../Logo";
import { useShortcut, type Shortcut } from "../shortcuts";
import { Field, Modal } from "../ui";
import "../appearance.css";
import "../styles.css";
import "../actions.css";
import "./playground.css";

const appearances = [
  ["hematoxylin-light", "Hematoxylin Light"], ["hematoxylin-dark", "Hematoxylin Dark"],
  ["eosin-light", "Eosin Light"], ["eosin-dark", "Eosin Dark"],
];
const sizes = [["compact", "Compact"], ["comfortable", "Comfortable"], ["large", "Large"], ["extra-large", "Extra large"]];
const exampleSave = { id: "save-example", label: "Save example", key: "S" } as const satisfies Shortcut;

function Playground() {
  const [appearance, setAppearance] = useState("hematoxylin-light");
  const [size, setSize] = useState("comfortable");
  const [narrow, setNarrow] = useState(false);
  const [selected, setSelected] = useState(false);
  const [modal, setModal] = useState(false);
  const [pending, setPending] = useState(false);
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
    setPending(true);
    setMessage("Saving example…");
    timer.current = window.setTimeout(() => {
      timer.current = undefined;
      setPending(false);
      setMessage("Example saved in this preview.");
    }, 850);
  }
  useShortcut(exampleSave, scope, () => !pending && !modal, save);

  return <main className="workspace playground" ref={scope}>
    <header>
      <Logo />
      <h1>Component playground</h1>
      <p>Synthetic demonstrations for local review. Actions affect this preview only.</p>
    </header>
    <div className="playground-controls">
      <Field label="Appearance"><select value={appearance} onChange={event => setAppearance(event.target.value)}>
        {appearances.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select></Field>
      <Field label="Reading size"><select value={size} onChange={event => setSize(event.target.value)}>
        {sizes.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select></Field>
      <Button variant="outlined" aria-pressed={narrow} onClick={() => setNarrow(!narrow)}>Narrow preview</Button>
    </div>
    <div className="playground-example" data-narrow={narrow}>
      <section>
        <h2>Typography and spacing</h2>
        <p>General reading text · 1.25 mm · α β γ</p>
        <p className="playground-secondary">Secondary information</p>
        <p className="playground-narrative">Synthetic narrative. The preview uses the workspace reading scale.</p>
      </section>
      <section>
        <h2>Buttons and shortcuts</h2>
        <div className="playground-actions">
          <Button variant="primary" icon="check" pending={pending} tooltip={exampleSave.label} shortcut={exampleSave}
            onClick={save}>{exampleSave.label}</Button>
          <Button icon="eye" tooltip="Preview example" onClick={() => setMessage("Example preview selected.")}>Preview example</Button>
          <Button variant="ghost" size="compact" icon="history" onClick={() => setMessage("Example history selected.")}>Example history</Button>
          <Button variant="outlined" onClick={() => setModal(true)}>Open example dialog</Button>
          <Button variant="destructive" onClick={() => setMessage("Synthetic item removed from this preview.")}>Remove example</Button>
        </div>
        <div className="playground-actions">
          <Button variant="outlined" icon={selected ? "check" : "plus"} aria-pressed={selected} onClick={() => setSelected(!selected)}>
            Select example
          </Button>
          <Button disabled tooltip="Unavailable example" aria-describedby="example-unavailable">Unavailable example</Button>
          <IconButton icon="print" label="Print example" tooltip="Show example print feedback"
            onClick={() => setMessage("Print feedback shown. No document was exported.")} />
        </div>
        <p className="playground-secondary" id="example-unavailable">Unavailable example requires a selected item.</p>
        <p className="playground-feedback" role="status">{message}</p>
      </section>
      <section>
        <h2>Native buttons in a form</h2>
        <form className="playground-actions" onSubmit={event => { event.preventDefault(); setMessage("Example form submitted."); }}
          onReset={() => setMessage("Example form reset.")}>
          <Button onClick={() => setMessage("Example action without submitting.")}>Ordinary action</Button>
          <Button type="submit" variant="primary">Submit example</Button>
          <Button type="reset" variant="outlined">Reset example</Button>
        </form>
      </section>
      <section>
        <h2>Icon registry</h2>
        <ul className="playground-icons">
          {iconNames.map(name => <li key={name}>
            <span className="playground-icon-name"><Icon name={name} /><code>{name}</code></span>
            <Icon name={name} kind="status" />
            <IconButton icon={name} size="compact" label={`Try ${name} icon`}
              onClick={() => setMessage(`Example icon: ${name}.`)} />
          </li>)}
        </ul>
      </section>
    </div>
    {modal && <Modal title="Example dialog" close={() => setModal(false)}>
      <div className="modal-scroll">
        <p>Hover over or focus the close button to review the modal tooltip.</p>
      </div>
      <footer className="modal-footer"><Button variant="outlined" onClick={() => setModal(false)}>Done</Button></footer>
    </Modal>}
  </main>;
}

createRoot(document.getElementById("root")!).render(<Playground />);
