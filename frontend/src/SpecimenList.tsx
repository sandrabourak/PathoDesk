import { useEffect, useId, useRef, useState } from "react";
import type { Specimen } from "./report";
import { Icon } from "./ui";

export type SpecimenAction = "reset" | "remove";
const accents = ["powder", "blush", "mint", "apricot", "lilac"] as const;
export function specimenAccent(position: number) {
  return accents[Math.max(position, 0) % accents.length];
}

export function specimenLabel(specimen: Specimen): string {
  return `Specimen ${specimen.identifier || "(unlabelled)"}`;
}

function SpecimenActions({ specimen, onAction }: {
  specimen: Specimen; onAction: (action: SpecimenAction) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  const label = `Actions for specimen ${specimen.identifier || "(unlabelled)"}`;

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
    <button ref={trigger} className="icon-button specimen-actions-trigger" type="button" aria-label={label}
      title={label} aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(!open)}>
      <Icon name="more" size={18} />
    </button>
    {open && <div className="specimen-actions-options" id={id} role="group" aria-label={label}>
      <button type="button" className="button secondary" onClick={() => choose("reset")}>Reset specimen</button>
      <button type="button" className="button secondary specimen-remove" onClick={() => choose("remove")}>Remove specimen</button>
    </div>}
  </div>;
}

export function SpecimenList({ specimens, selectedId, select, onAction }: {
  specimens: Specimen[]; selectedId?: string; select: (id: string) => void;
  onAction?: (id: string, action: SpecimenAction) => void;
}) {
  return <ul className="specimen-list" aria-label="Case specimens">
    {specimens.map((specimen, index) => {
      const active = specimen.id === selectedId;
      const name = specimen.specimen_name.trim();
      return <li key={specimen.id} className="specimen-row" data-specimen-accent={specimenAccent(index)}>
        <button id={`select-specimen-${specimen.id}`} className="specimen-select" type="button"
          aria-pressed={active} aria-controls={active ? "active-specimen-canvas" : undefined}
          onKeyDown={event => {
            const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
            if (!step) return;
            event.preventDefault();
            const next = specimens[(index + step + specimens.length) % specimens.length];
            select(next.id);
            document.getElementById(`select-specimen-${next.id}`)?.focus();
          }} onClick={() => select(specimen.id)}>
          <span className="specimen-id" aria-hidden="true">{specimen.identifier || "—"}</span>
          <span className="specimen-row-label">
            <strong title={name || undefined}>{name || specimenLabel(specimen)}</strong>
            <small>{name ? specimenLabel(specimen) : "Details pending"}</small>
          </span>
          {active && <span className="specimen-selected-mark"><Icon name="check" size={14} /></span>}
        </button>
        {onAction && <SpecimenActions specimen={specimen} onAction={action => onAction(specimen.id, action)} />}
      </li>;
    })}
  </ul>;
}
