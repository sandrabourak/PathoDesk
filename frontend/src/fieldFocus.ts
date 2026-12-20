export function installFieldFocusTracking() {
  const listeners = new AbortController();
  const capture = { capture: true, signal: listeners.signal };
  let pointer: Element | null = null;
  let timer: number | undefined;
  document.addEventListener("pointerdown", event => {
    pointer = event.target instanceof Element ? event.target : null;
    const label = pointer?.closest("label");
    if (label instanceof HTMLLabelElement && label.control) pointer = label.control;
    const current = document.activeElement;
    if (current instanceof HTMLElement && pointer && current.contains(pointer)) current.dataset.fieldFocus = "pointer";
    clearTimeout(timer);
    timer = window.setTimeout(() => { pointer = null; }, 0);
  }, capture);
  document.addEventListener("keydown", () => { pointer = null; }, capture);
  document.addEventListener("focusin", event => {
    if (event.target instanceof HTMLElement) {
      event.target.dataset.fieldFocus = pointer && event.target.contains(pointer) ? "pointer" : "visible";
    }
  }, capture);
  document.addEventListener("focusout", event => {
    if (event.target instanceof HTMLElement) delete event.target.dataset.fieldFocus;
  }, capture);
  return () => {
    listeners.abort();
    clearTimeout(timer);
  };
}

export function focusFieldForValidation(field: HTMLElement | undefined) {
  if (!field) return;
  field.focus();
  field.dataset.fieldFocus = "visible";
}
