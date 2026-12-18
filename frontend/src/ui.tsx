import { cloneElement, createContext, useContext, useEffect, useId, useRef, type ReactElement, type ReactNode, type RefObject } from "react";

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

type IconName = "plus" | "minus" | "close" | "file" | "user" | "specimen" | "template" | "eye" |
  "chevron" | "check" | "info" | "arrow" | "more" | "calendar" | "history";

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  const paths: Record<IconName, ReactNode> = {
    plus: <path d="M12 5v14M5 12h14"/>,
    minus: <path d="M5 12h14"/>,
    close: <path d="m6 6 12 12M18 6 6 18"/>,
    file: <><path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h7m-7 4h7"/></>,
    user: <><circle cx="12" cy="8" r="3"/><path d="M5 20v-1a7 7 0 0 1 14 0v1"/></>,
    specimen: <><path d="M4 8h16l-2 12H6zM3 4h18v4H3zM10 12h4m-2-2v4"/></>,
    template: <><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 9h16M9 9v11m3-7h4m-4 3h3"/></>,
    eye: <><path d="M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12Z"/><circle cx="12" cy="12" r="2.5"/></>,
    chevron: <path d="m9 6 6 6-6 6"/>,
    check: <path d="m5 12 4 4L19 6"/>,
    info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/></>,
    arrow: <path d="M4 12h15m-6-6 6 6-6 6"/>,
    more: <path d="M5 12h.01M12 12h.01M19 12h.01" strokeWidth="3" />,
    calendar: <><rect x="4" y="6" width="16" height="14" rx="2"/><path d="M8 4v4m8-4v4M4 10h16"/></>,
    history: <><path d="M3 11a9 9 0 1 1 2.7 7.4M3 5v6h6m3-4v5l3 2"/></>,
  };
  const dimension = `calc(var(--icon-size) * ${size / 18})`;
  return <svg aria-hidden="true" width={dimension} height={dimension} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>;
}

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
        <button className="icon-button" aria-label="Close dialog" type="button" onClick={close}><Icon name="close" /></button>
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
