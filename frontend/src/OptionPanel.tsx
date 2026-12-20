import { useLayoutEffect, type ComponentPropsWithRef } from "react";
import { Icon } from "./icons";

export function OptionRow({ children, selected, active, onChoose, ...props }:
  Omit<ComponentPropsWithRef<"li">, "onClick"> & { selected: boolean; active: boolean; onChoose: () => void }) {
  return <li {...props} className="selection-option" role="option" aria-selected={selected}
    data-active={active || undefined} onMouseDown={event => event.preventDefault()} onClick={onChoose}>
    <span>{children}</span>
    {selected && <Icon name="check" size="small" />}
  </li>;
}

export function useOptionPanel(panel: HTMLUListElement | null, kind: "ordinary" | "month" | "year") {
  useLayoutEffect(() => {
    const trigger = panel?.parentElement?.querySelector('[role="combobox"]');
    if (!panel || !trigger) return;
    const dialog = trigger.closest("dialog");
    panel.showPopover();
    function fit() {
      if (!panel || !trigger) return;
      const origin = trigger.getBoundingClientRect();
      const bounds = dialog?.getBoundingClientRect();
      const viewport = window.visualViewport;
      const left = Math.max(bounds?.left ?? 0, viewport?.offsetLeft ?? 0) + 4;
      const right = Math.min(bounds?.right ?? Infinity, (viewport?.offsetLeft ?? 0) +
        (viewport?.width ?? document.documentElement.clientWidth)) - 4;
      const top = Math.max(bounds?.top ?? 0, viewport?.offsetTop ?? 0) + 4;
      const bottom = Math.min(bounds?.bottom ?? Infinity, (viewport?.offsetTop ?? 0) +
        (viewport?.height ?? document.documentElement.clientHeight)) - 4;
      const rootSize = Number.parseFloat(getComputedStyle(document.documentElement).fontSize);
      const minimum = kind === "year" ? Math.max(88, 5.5 * rootSize) : kind === "month" ? 0 : 240;
      const width = Math.min(Math.max(origin.width, minimum), Math.max(0, right - left));
      const after = Math.max(0, bottom - origin.bottom - 4);
      const before = Math.max(0, origin.top - top - 4);
      const preferred = Math.min(panel.scrollHeight + 2, (kind === "ordinary" ? 15 : 11) * rootSize);
      const above = after < preferred && before > after;
      panel.style.width = `${width}px`;
      panel.style.left = `${Math.max(left, Math.min(kind === "year" ? origin.right - width : origin.left, right - width))}px`;
      panel.style.setProperty("--list-available", `${above ? before : after}px`);
      panel.style.top = `${above ? origin.top - 4 - panel.offsetHeight : origin.bottom + 4}px`;
    }
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(trigger);
    observer.observe(panel);
    window.addEventListener("resize", fit);
    window.addEventListener("scroll", fit, true);
    window.visualViewport?.addEventListener("resize", fit);
    window.visualViewport?.addEventListener("scroll", fit);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", fit);
      window.removeEventListener("scroll", fit, true);
      window.visualViewport?.removeEventListener("resize", fit);
      window.visualViewport?.removeEventListener("scroll", fit);
      if (panel.matches(":popover-open")) panel.hidePopover();
    };
  }, [panel, kind]);
}

export function scrollOption(panel: HTMLElement | null, option: Element | null) {
  if (!panel || !option) return;
  const bounds = panel.getBoundingClientRect();
  const row = option.getBoundingClientRect();
  if (row.top < bounds.top) panel.scrollTop += row.top - bounds.top;
  else if (row.bottom > bounds.bottom) panel.scrollTop += row.bottom - bounds.bottom;
}
