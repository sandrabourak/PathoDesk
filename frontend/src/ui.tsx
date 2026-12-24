import { focusFieldForValidation } from "./fieldFocus";
import { cloneElement, createContext, useContext, useEffect, useId, useRef, type ReactElement, type ReactNode, type RefObject } from "react";
import { Button, IconButton } from "./actions";

export type Decision = { title: string; message: string; actions: { label: string; value: string; destructive?: boolean }[] };
export type Decide = (options: Decision) => Promise<string | undefined>;
export const DecisionContext = createContext<Decide>(async () => undefined);
export function useDecision() { return useContext(DecisionContext); }

export function DecisionDialog({ decision, choose }: { decision: Decision; choose: (value?: string) => void }) {
  const cancel = useRef<HTMLButtonElement>(null);
  return <Modal title={decision.title} close={() => choose()} initialFocus={cancel} width="small">
    <div className="modal-scroll"><p>{decision.message}</p></div>
    <footer className="modal-footer">
      <Button ref={cancel} onClick={() => choose()}>Cancel</Button>
      {decision.actions.map(action => <Button key={action.value} variant={action.destructive ? "destructive" : "primary"}
        onClick={() => choose(action.value)}>{action.label}</Button>)}
    </footer>
  </Modal>;
}

export { Icon } from "./icons";

export function Modal({ title, subtitle, close, size = "", width, children, initialFocus, returnFocus, compactAnchor, dismissOnBackdrop }: {
  title: string; subtitle?: string; close: () => void; size?: string; children: ReactNode;
  width?: "small" | "medium" | "large";
  compactAnchor?: RefObject<HTMLElement | null>;
  dismissOnBackdrop?: boolean;
  initialFocus?: RefObject<HTMLElement | null>; returnFocus?: RefObject<HTMLElement | null>;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const backdropPress = useRef<{ id: number; x: number; y: number; released: boolean } | null>(null);
  const titleId = useId();
  const subtitleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog?.showModal();
    function positionCompactDialog() {
      const anchor = compactAnchor?.current;
      if (!dialog || !anchor) return;
      const origin = anchor.getBoundingClientRect();
      const viewport = window.visualViewport;
      const gap = 8;
      const left = (viewport?.offsetLeft ?? 0) + gap;
      const top = (viewport?.offsetTop ?? 0) + gap;
      const right = left + (viewport?.width ?? document.documentElement.clientWidth) - gap * 2;
      const bottom = top + (viewport?.height ?? document.documentElement.clientHeight) - gap * 2;
      const below = Math.max(top, origin.bottom + gap);
      const above = Math.min(bottom, origin.top - gap);
      const after = bottom - below;
      const before = above - top;
      // Measure natural content even when the previous placement constrained the scroller.
      const content = dialog.querySelector<HTMLElement>(".modal-scroll")!;
      const preferred = content.scrollHeight + (dialog.querySelector("footer")?.offsetHeight ?? 0) + 2;
      const upward = preferred > after && before > after;
      const room = upward ? before : after;
      const constrained = room < Math.min(140, preferred);
      dialog.style.maxHeight = `${constrained ? bottom - top : room}px`;
      dialog.style.maxWidth = `${right - left}px`;
      dialog.style.margin = "0";
      const x = Math.max(left, Math.min(origin.left, right - dialog.offsetWidth));
      const y = constrained ? top : upward ? above - dialog.offsetHeight : below;
      dialog.style.inset = `${y}px auto auto ${x}px`;
    }
    const observer = compactAnchor && dialog ? new ResizeObserver(positionCompactDialog) : undefined;
    if (dialog && observer && compactAnchor?.current) {
      observer.observe(dialog);
      observer.observe(compactAnchor.current);
      dialog.querySelectorAll(".calendar-days, .calendar-navigation, footer").forEach(node => observer.observe(node));
      const container = compactAnchor.current.closest("form, .case-registry, .modal-scroll");
      if (container) observer.observe(container);
      window.addEventListener("resize", positionCompactDialog);
      window.addEventListener("scroll", positionCompactDialog, true);
      window.visualViewport?.addEventListener("resize", positionCompactDialog);
      window.visualViewport?.addEventListener("scroll", positionCompactDialog);
    }
    positionCompactDialog();
    initialFocus?.current?.focus(compactAnchor ? { preventScroll: true } : undefined);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", positionCompactDialog);
      window.removeEventListener("scroll", positionCompactDialog, true);
      window.visualViewport?.removeEventListener("resize", positionCompactDialog);
      window.visualViewport?.removeEventListener("scroll", positionCompactDialog);
      dialog?.close();
      if (previous instanceof HTMLElement && previous.isConnected && !previous.matches(":disabled, [inert]")) previous.focus();
      else returnFocus?.current?.focus();
    };
  }, [initialFocus, returnFocus, compactAnchor]);
  function outside(dialog: HTMLDialogElement, target: EventTarget, x: number, y: number) {
    if (target !== dialog) return false;
    const rect = dialog.getBoundingClientRect();
    return x < rect.left || x >= rect.right || y < rect.top || y >= rect.bottom;
  }
  return (
    <dialog ref={ref} className={`modal ${size}`} data-dialog-width={width} aria-labelledby={compactAnchor ? undefined : titleId} aria-label={compactAnchor ? title : undefined}
      aria-describedby={subtitle ? subtitleId : undefined}
      onPointerDown={dismissOnBackdrop ? event => {
        backdropPress.current = event.isPrimary && event.button === 0 &&
          outside(event.currentTarget, event.target, event.clientX, event.clientY)
          ? { id: event.pointerId, x: event.clientX, y: event.clientY, released: false } : null;
      } : undefined}
      onPointerUp={dismissOnBackdrop ? event => {
        const press = backdropPress.current;
        if (press?.id === event.pointerId) {
          press.released = Math.hypot(event.clientX - press.x, event.clientY - press.y) < 10 &&
            outside(event.currentTarget, event.target, event.clientX, event.clientY);
        }
      } : undefined}
      onPointerCancel={dismissOnBackdrop ? () => { backdropPress.current = null; } : undefined}
      onClick={dismissOnBackdrop ? event => {
        const press = backdropPress.current;
        backdropPress.current = null;
        if (press?.released && outside(event.currentTarget, event.target, event.clientX, event.clientY)) {
          event.preventDefault();
          event.stopPropagation();
          close();
        }
      } : undefined}
      onCancel={event => { event.preventDefault(); event.stopPropagation(); close(); }}>
      {!compactAnchor && <header className="modal-header">
        <div><h2 id={titleId}>{title}</h2>{subtitle && <p id={subtitleId}>{subtitle}</p>}</div>
        <IconButton icon="close" label="Close dialog" onClick={close} />
      </header>}
      {children}
    </dialog>
  );
}

export function Field({ label, children, required, error, help, action, fieldId, hiddenLabel }: {
  label: string; children: ReactElement<{ id?: string; required?: boolean; "aria-invalid"?: boolean; "aria-describedby"?: string }>;
  required?: boolean; error?: string; help?: ReactNode; action?: ReactNode; fieldId?: string; hiddenLabel?: boolean;
}) {
  const generated = useId();
  const id = fieldId ?? children.props.id ?? generated;
  const markedRequired = required ?? children.props.required;
  const description = [children.props["aria-describedby"], help && id + "-hint", error && id + "-error"].filter(Boolean).join(" ");
  const control = cloneElement(children, { id,
    "aria-invalid": error ? true : children.props["aria-invalid"], "aria-describedby": description || undefined });
  const caption = <label className={hiddenLabel ? "visually-hidden" : undefined} htmlFor={id}>{label}</label>;
  return <div className={markedRequired ? "field field-required" : "field"}>
    {markedRequired ? <div className="field-label">{caption}<span className="required-marker" aria-hidden="true"> *</span></div> : caption}
    {action ? <div className="field-control">{control}{action}</div> : control}
    {help && <p className="field-help" id={id + "-hint"}>{help}</p>}
    {error && <p className="field-error" id={id + "-error"} role="alert">{error}</p>}
  </div>;
}

export function RequiredLegend({ children = "Required fields" }: { children?: ReactNode }) {
  return <p className="field-help"><span className="required-marker" aria-hidden="true">*</span> {children}</p>;
}

export function focusInvalidField(form: HTMLFormElement) {
  requestAnimationFrame(() => {
    const invalid = [...form.querySelectorAll<HTMLElement>('[aria-invalid="true"], input:invalid, select:invalid, textarea:invalid')]
      .find(control => control.getClientRects().length > 0 && !control.matches(':disabled, [aria-hidden="true"]'));
    focusFieldForValidation(invalid);
  });
}

export function ErrorText({ message }: { message: string }) {
  return message ? <p className="error-text" role="alert">{message}</p> : null;
}
