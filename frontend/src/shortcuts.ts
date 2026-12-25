import { useLayoutEffect, useRef, type RefObject } from "react";

export type Shortcut = Readonly<{ id: string; label: string; key: Uppercase<string> }>;

export const shortcuts = {
  saveDraft: { id: "save-draft", label: "Save draft", key: "S" },
} as const satisfies Record<string, Shortcut>;

type Registration = {
  shortcut: Shortcut;
  scope: HTMLElement;
  extraScope?: RefObject<HTMLElement | null>;
  available: () => boolean;
  run: () => void;
};

function isMac() { return /Mac|iPhone|iPad/.test(navigator.platform); }

export function shortcutLabel(shortcut: Shortcut) {
  return `${isMac() ? "Cmd" : "Ctrl"}+${shortcut.key}`;
}

export function ariaShortcut(shortcut: Shortcut) {
  return `${isMac() ? "Meta" : "Control"}+${shortcut.key}`;
}

const registrations = new Set<Registration>();
let handled: Registration | undefined;

function dispatch(event: KeyboardEvent) {
  if (!event.repeat) handled = undefined;
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 ||
      event.altKey || event.shiftKey || event.getModifierState("AltGraph") ||
      (isMac() ? !event.metaKey || event.ctrlKey : !event.ctrlKey || event.metaKey)) return;
  const modalOpen = Boolean(document.querySelector("dialog:modal"));
  const focusedModal = event.target instanceof Element ? event.target.closest("dialog:modal") : null;
  for (const action of registrations) {
    const extraScope = action.extraScope?.current;
    if (event.key.toUpperCase() !== action.shortcut.key ||
        action.scope.closest("[inert], [hidden]") || (modalOpen && !focusedModal?.contains(action.scope)) ||
        !(event.target === document.body || (event.target instanceof Node && (action.scope.contains(event.target) ||
          (extraScope && !extraScope.closest("[inert], [hidden]") && extraScope.contains(event.target)))))) continue;
    if (event.repeat ? handled === action : action.available()) {
      event.preventDefault();
      if (!event.repeat) {
        handled = action;
        action.run();
      }
      return;
    }
  }
}

export function useShortcut(shortcut: Shortcut, scope: RefObject<HTMLElement | null>,
  available: () => boolean, run: () => void, enabled = true, extraScope?: RefObject<HTMLElement | null>) {
  const current = useRef({ available, run });
  useLayoutEffect(() => { current.current = { available, run }; }, [available, run]);
  // The host can appear after data loads, so register against the current committed element.
  useLayoutEffect(() => {
    if (!enabled || !scope.current) return;
    const action = { shortcut, scope: scope.current, extraScope, available: () => current.current.available(),
      run: () => current.current.run() };
    if (!registrations.size) document.addEventListener("keydown", dispatch);
    registrations.add(action);
    return () => {
      registrations.delete(action);
      if (handled === action) handled = undefined;
      if (!registrations.size) document.removeEventListener("keydown", dispatch);
    };
  }, [shortcut, scope, enabled, extraScope]);
}
