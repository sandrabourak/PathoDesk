import { cloneElement, createContext, useContext, useEffect, useId, useRef, type ReactElement, type ReactNode, type RefObject } from "react";
import { IconButton } from "./actions";

export type Decision = { title: string; message: string; actions: { label: string; value: string; destructive?: boolean }[] };
export type Decide = (options: Decision) => Promise<string | undefined>;
export const DecisionContext = createContext<Decide>(async () => undefined);
export function useDecision() { return useContext(DecisionContext); }

export function DecisionDialog({ decision, choose }: { decision: Decision; choose: (value?: string) => void }) {
  const cancel = useRef<HTMLButtonElement>(null);
  return <Modal title={decision.title} close={() => choose()} initialFocus={cancel}>
    <div className="modal-scroll"><p>{decision.message}</p></div>
    <footer className="modal-footer">
      <button ref={cancel} type="button" className="button secondary" onClick={() => choose()}>Cancel</button>
      {decision.actions.map(action => <button key={action.value} type="button"
        className={`button ${action.destructive ? "destructive" : "secondary"}`}
        onClick={() => choose(action.value)}>{action.label}</button>)}
    </footer>
  </Modal>;
}

export { Icon } from "./icons";

export function Modal({ title, subtitle, close, size = "", children, initialFocus }: {
  title: string; subtitle?: string; close: () => void; size?: string; children: ReactNode;
  initialFocus?: RefObject<HTMLElement | null>;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const subtitleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog?.showModal();
    initialFocus?.current?.focus();
    return () => {
      dialog?.close();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, [initialFocus]);
  return (
    <dialog ref={ref} className={`modal ${size}`} aria-labelledby={titleId}
      aria-describedby={subtitle ? subtitleId : undefined}
      onCancel={event => { event.preventDefault(); close(); }}>
      <header className="modal-header">
        <div><h2 id={titleId}>{title}</h2>{subtitle && <p id={subtitleId}>{subtitle}</p>}</div>
        <IconButton icon="close" label="Close dialog" onClick={close} />
      </header>
      {children}
    </dialog>
  );
}

export function Field({ label, children, required, error, action, fieldId }: {
  label: string; children: ReactElement<{ id?: string; "aria-invalid"?: boolean; "aria-describedby"?: string }>;
  required?: boolean; error?: string; action?: ReactNode; fieldId?: string;
}) {
  const generated = useId();
  const id = fieldId ?? generated;
  const control = error
    ? cloneElement(children, { id, "aria-invalid": true, "aria-describedby": [children.props["aria-describedby"], id + "-error"].filter(Boolean).join(" ") })
    : cloneElement(children, { id });
  const caption = <label htmlFor={id}>{label}</label>;
  return <div className={required ? "field field-required" : "field"}>
    {required ? <div className="field-label">{caption}<span aria-hidden="true"> *</span></div> : caption}
    {action ? <div className="field-control">{control}{action}</div> : control}
    {error && <p className="field-error" id={id + "-error"} role="alert">{error}</p>}
  </div>;
}

export function ErrorText({ message }: { message: string }) {
  return message ? <p className="error-text" role="alert">{message}</p> : null;
}
