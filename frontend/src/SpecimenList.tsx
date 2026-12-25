import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { Specimen } from "./report";
import { Button, IconButton } from "./actions";

export type SpecimenAction = "reset" | "remove";
export function specimenLabel(specimen: Specimen): string {
  return `Specimen ${specimen.identifier || "(unlabelled)"}`;
}

export function SpecimenActions({ specimen, onAction }: {
  specimen: Specimen; onAction: (action: SpecimenAction) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  const label = `Actions for specimen ${specimen.identifier.trim() || "(unlabelled)"}`;

  useEffect(() => {
    if (!open) return;
    document.getElementById(id)?.scrollIntoView({ block: "nearest" });
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [id, open]);

  function choose(action: SpecimenAction) {
    trigger.current?.focus();
    setOpen(false);
    onAction(action);
  }

  return <div className="specimen-actions" ref={root}
    onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
    }}
    onKeyDown={event => {
      if (open && event.key === "Escape") {
        event.preventDefault();
        trigger.current?.focus();
        setOpen(false);
      }
    }}>
    <IconButton ref={trigger} icon="more" size="compact" label={label}
      aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(!open)} />
    {open && <div className="specimen-actions-options" id={id} role="group" aria-label={label}>
      <button type="button" className="button secondary" onClick={() => choose("reset")}>Reset specimen</button>
      <button type="button" className="button secondary specimen-remove" onClick={() => choose("remove")}>Remove specimen</button>
    </div>}
  </div>;
}

export function SpecimenList({ specimens, selectedId, select, add, readOnly }: {
  specimens: Specimen[]; selectedId?: string; select: (id: string) => void;
  add: () => void; readOnly: boolean;
}) {
  const list = useRef<HTMLUListElement>(null);
  const position = specimens.findIndex(item => item.id === selectedId);
  useLayoutEffect(() => {
    const strip = list.current;
    const active = strip?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!strip || !active) return;
    // Scroll only the strip. Keep the report's vertical writing position intact.
    function reveal() {
      if (!strip || !active) return;
      const start = active.offsetLeft - strip.scrollLeft;
      const end = start + active.offsetWidth - strip.clientWidth;
      if (start < 0 || end > 0) strip.scrollLeft += start < 0 ? start : end;
    }
    reveal();
    const observer = new ResizeObserver(reveal);
    observer.observe(strip);
    observer.observe(active);
    return () => observer.disconnect();
  }, [selectedId, position, specimens.length]);

  return <div className="specimen-navigation">
    {specimens.length ? <ul ref={list} className="specimen-list" aria-label="Case specimens">
      {specimens.map((specimen, index) => {
        const active = specimen.id === selectedId;
        const name = specimen.specimen_name.trim();
        const label = [name, specimenLabel(specimen)].filter(Boolean).join(" ");
        return <li key={specimen.id}>
          <Button id={`select-specimen-${specimen.id}`} className="specimen-select" variant="ghost"
            aria-label={label} tooltipContext={label} aria-pressed={active}
            aria-controls={active ? "active-specimen-canvas" : undefined}
            onKeyDown={event => {
              const last = specimens.length - 1;
              const next = event.key === "ArrowRight" ? (index + 1) % specimens.length :
                event.key === "ArrowLeft" ? (index + last) % specimens.length :
                event.key === "Home" ? 0 : event.key === "End" ? last : undefined;
              if (next === undefined) return;
              event.preventDefault();
              const id = specimens[next].id;
              select(id);
              document.getElementById(`select-specimen-${id}`)?.focus({ preventScroll: true });
            }} onClick={() => select(specimen.id)}>
            <strong>{specimen.identifier.trim() || "—"}</strong>
            {name && <span className="specimen-tab-name">{name}</span>}
          </Button>
        </li>;
      })}
    </ul> : <p className="empty-note">No specimens in this draft.</p>}
    <Button id="add-specimen" variant="contextual" icon="plus" size="compact" onClick={add}
      aria-label="Add specimen" tooltipContext="Add specimen" disabled={readOnly}>Add specimen</Button>
  </div>;
}
