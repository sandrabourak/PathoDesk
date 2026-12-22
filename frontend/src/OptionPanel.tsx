import { useLayoutEffect, type ComponentPropsWithRef } from "react";
import { Icon } from "./icons";

export function OptionRow({ children, selected, active, onChoose, ...props }:
  Omit<ComponentPropsWithRef<"li">, "onClick"> & { selected: boolean; active: boolean; onChoose: () => void }) {
  return <li {...props} className="selection-option" role="option" aria-selected={selected}
    data-active={active && !props["aria-disabled"] || undefined} onMouseDown={event => event.preventDefault()} onClick={onChoose}>
    <span>{children}</span>
    <span className="selection-check" aria-hidden="true">{selected && <Icon name="check" size="small" />}</span>
  </li>;
}

export function useOptionPanel(panel: HTMLUListElement | null, kind: "ordinary" | "month" | "year") {
  useLayoutEffect(() => {
    const trigger = panel?.parentElement?.querySelector('[role="combobox"]');
    if (!panel || !trigger) return;
    const dialog = trigger.closest("dialog");
    panel.dataset.panelKind = kind;
    panel.showPopover();
    const measure = document.createElement("canvas").getContext("2d");
    let frame = 0;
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
      const maximumHeight = kind === "ordinary" ? 15 * rootSize :
        Math.min(11 * rootSize, .42 * (viewport?.height ?? document.documentElement.clientHeight));
      const after = Math.max(0, bottom - origin.bottom - 4);
      const before = Math.max(0, origin.top - top - 4);
      let desiredWidth = kind === "year" ? 5.5 * rootSize : origin.width;
      const row = panel.querySelector<HTMLElement>(".selection-option");
      if (row && measure && kind !== "year") {
        const style = getComputedStyle(row);
        const label = row.firstElementChild;
        const check = row.lastElementChild;
        measure.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
        // Measure a bounded set of mounted labels. Long labels can wrap within the available space.
        const labels = Array.from(panel.children).slice(0, 48).map(option => option.firstElementChild?.textContent ?? "");
        const longest = Math.max(...labels.map(text => measure.measureText(text).width));
        const spacing = [style.paddingLeft, style.paddingRight, style.columnGap]
          .reduce((sum, length) => sum + Number.parseFloat(length), 0);
        const panelGutter = panel.offsetWidth - panel.clientWidth;
        const scrolling = panel.scrollHeight > Math.min(maximumHeight, Math.max(before, after));
        const gutter = scrolling ? Math.max(panelGutter, kind === "month" ? 7 : 17) : 2;
        if (label && check) desiredWidth = Math.max(desiredWidth, Math.ceil(longest + spacing +
          check.getBoundingClientRect().width + 8 + gutter));
      }
      const width = Math.min(Math.max(origin.width, desiredWidth), Math.max(0, right - left));
      panel.style.width = `${width}px`;
      panel.style.left = `${Math.max(left, Math.min(origin.left, right - width))}px`;
      const preferred = Math.min(panel.scrollHeight + 2, maximumHeight);
      const above = after < preferred && before > after;
      panel.style.setProperty("--list-available", `${above ? before : after}px`);
      panel.style.top = `${above ? origin.top - 4 - panel.offsetHeight : origin.bottom + 4}px`;
    }
    function schedule(event?: Event) {
      if (event?.target === panel || frame) return;
      frame = requestAnimationFrame(() => { frame = 0; fit(); });
    }
    fit();
    const observer = new ResizeObserver(() => schedule());
    observer.observe(trigger);
    observer.observe(panel);
    const options = new MutationObserver(() => schedule());
    if (kind !== "year") options.observe(panel, { childList: true, subtree: true, characterData: true });
    window.addEventListener("resize", schedule);
    window.addEventListener("scroll", schedule, true);
    window.visualViewport?.addEventListener("resize", schedule);
    window.visualViewport?.addEventListener("scroll", schedule);
    return () => {
      observer.disconnect();
      options.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", schedule);
      window.removeEventListener("scroll", schedule, true);
      window.visualViewport?.removeEventListener("resize", schedule);
      window.visualViewport?.removeEventListener("scroll", schedule);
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
