import { useId, useState, type ComponentPropsWithRef } from "react";
import type { SpecimenName } from "./report";
import { IconButton } from "./actions";
import { Field, Icon } from "./ui";

function SelectorInput(props: ComponentPropsWithRef<"input">) {
  return <span className="selector-input">
    <Icon name="search" size="small" />
    <input {...props} />
  </span>;
}

function distance(first: string, second: string): number {
  const rows = Array.from({ length: first.length + 1 }, (_, row) =>
    Array.from({ length: second.length + 1 }, (_, column) => row === 0 ? column : column === 0 ? row : 0));
  for (let row = 1; row <= first.length; row++) {
    for (let column = 1; column <= second.length; column++) {
      rows[row][column] = Math.min(rows[row - 1][column] + 1, rows[row][column - 1] + 1,
        rows[row - 1][column - 1] + Number(first[row - 1] !== second[column - 1]));
      if (row > 1 && column > 1 && first[row - 1] === second[column - 2] && first[row - 2] === second[column - 1]) {
        rows[row][column] = Math.min(rows[row][column], rows[row - 2][column - 2] + 1);
      }
    }
  }
  return rows[first.length][second.length];
}

function score(name: string, query: string): number {
  if (!query || name === query) return 0;
  if (name.startsWith(query)) return 1;
  if (name.includes(query)) return 2;
  const words = name.split(/[\s-]+/);
  const scores = query.split(/[\s-]+/).filter(Boolean).map(token => {
    if (words.some(word => word.startsWith(token))) return 0;
    if (words.some(word => word.includes(token))) return 1;
    const tolerance = token.length >= 7 ? 2 : token.length >= 3 ? 1 : 0;
    return Math.min(...words.map(word => {
      if (!tolerance || Math.abs(word.length - token.length) > tolerance) return Infinity;
      const edits = distance(token, word);
      return edits <= tolerance ? 3 + edits : Infinity;
    }));
  });
  return scores.length ? 3 + scores.reduce((sum, item) => sum + item, 0) : Infinity;
}

export function SpecimenNameField({ value, catalog, onEdit, onSelect }: {
  value: string; catalog: SpecimenName[]; onEdit: (name: string) => void; onSelect: (entry: SpecimenName) => void;
}) {
  const [pending, setPending] = useState<string | null>(null);
  return <SearchableField label="Specimen name" suggestionsLabel="Specimen suggestions"
    value={pending ?? value} catalog={catalog} onEdit={setPending}
    onSelect={entry => { setPending(null); onSelect(entry); }}
    onFinish={() => {
      if (pending !== null && pending !== value) onEdit(pending);
      setPending(null);
    }}
    onCancel={() => setPending(null)} />;
}

export function SearchableField<T extends { name: string }>({ label, suggestionsLabel, value, catalog, onEdit, onSelect, onFinish, onCancel,
  selector, error, required, disabled, clear, selected, period }: {
  label: string; suggestionsLabel: string; value: string; catalog: readonly T[];
  onEdit: (name: string) => void; onSelect: (entry: T) => void;
  onFinish?: () => void; onCancel?: () => void;
  selector?: boolean; error?: string; required?: boolean; disabled?: boolean;
  clear?: () => void; selected?: T;
  period?: { filter: (entry: T) => boolean; commit: () => void; numeric?: boolean };
}) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const query = value.trim().toLowerCase().replace(/\s+/g, " ");
  const matches = period ? (open ? catalog.filter(period.filter).map(entry => ({ entry, rank: 0 })) : []) : catalog.map(entry => ({ entry, rank: selector
    ? (entry.name.toLowerCase().includes(query) ? 0 : Infinity) : score(entry.name.toLowerCase(), query) }))
    .filter(item => Number.isFinite(item.rank))
    .sort((a, b) => a.rank - b.rank || (query ? a.entry.name.length - b.entry.name.length : 0)
      || a.entry.name.localeCompare(b.entry.name));
  const visible = open && !disabled && (selector || matches.length > 0);
  const Control = selector ? SelectorInput : "input";

  function openSelector(input: HTMLInputElement) {
    input.select();
    setOpen(true);
    if (period) requestAnimationFrame(() => scrollOption(listId, document.getElementById(listId)?.querySelector('[aria-selected="true"]')));
  }

  function choose(entry: T) {
    onSelect(entry);
    setOpen(false);
    setActive(-1);
  }

  return <div className={`specimen-name-field${selector ? " strict-selector" : ""}`}>
    <Field label={label} hiddenLabel={Boolean(period)} error={error} required={required}
      action={clear && selected ? <IconButton icon="close" size="compact" label={`Clear ${label}`} disabled={disabled} onClick={clear} /> : undefined}>
      <Control role="combobox" aria-autocomplete="list" aria-expanded={visible} disabled={disabled}
      aria-required={required} placeholder={selector && !period ? "Search…" : undefined} inputMode={period?.numeric ? "numeric" : undefined}
      aria-controls={visible ? listId : undefined}
      aria-activedescendant={visible && matches[active] ? `${listId}-${active}` : undefined}
      autoComplete="off" value={value}
      onFocus={event => { if (selector) openSelector(event.currentTarget); }}
      onChange={event => { onEdit(event.target.value); setActive(-1); setOpen(true); }}
      onClick={event => {
        if (selector && !open) openSelector(event.currentTarget);
        else setOpen(true);
      }}
      onBlur={() => { setOpen(false); setActive(-1); onFinish?.(); }}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return;
        if (event.key === "Escape") {
          if (selector && visible) { event.preventDefault(); event.stopPropagation(); }
          setOpen(false); setActive(-1); onCancel?.();
        }
        if (period && !open && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
          event.preventDefault();
          openSelector(event.currentTarget);
          return;
        }
        if ((event.key === "ArrowDown" || event.key === "ArrowUp") && matches.length) {
          event.preventDefault();
          setOpen(true);
          const current = period && active < 0 ? matches.findIndex(item => item.entry === selected) : active;
          const next = event.key === "ArrowDown" ? Math.min(current + 1, matches.length - 1)
            : current < 0 ? matches.length - 1 : Math.max(current - 1, 0);
          setActive(next);
          requestAnimationFrame(() => scrollOption(listId, document.getElementById(`${listId}-${next}`)));
        }
        if (event.key === "Enter" && visible && matches[active]) {
          event.preventDefault();
          choose(matches[active].entry);
        } else if (event.key === "Enter" && (period || onFinish && !selector || selector && visible)) {
          event.preventDefault();
          setOpen(false);
          setActive(-1);
          if (period) period.commit();
          else if (!selector) onFinish?.();
        }
      }} /></Field>
    {visible && <ul id={listId} role="listbox" aria-label={suggestionsLabel}>
      {matches.map(({ entry }, index) => <li key={index} id={`${listId}-${index}`} role="option"
        data-active={index === active || undefined} aria-selected={selector ? selected === entry : index === active} onMouseDown={event => event.preventDefault()}
        onClick={() => choose(entry)}>{entry.name}</li>)}
    </ul>}
    {selector && visible && matches.length === 0 && <p className="selector-empty" role="status">No matching options.</p>}
  </div>;
}

function scrollOption(listId: string, option: Element | null | undefined) {
  const list = document.getElementById(listId);
  if (!list || !option) return;
  const panel = list.getBoundingClientRect();
  const row = option.getBoundingClientRect();
  if (row.top < panel.top) list.scrollTop += row.top - panel.top;
  else if (row.bottom > panel.bottom) list.scrollTop += row.bottom - panel.bottom;
}
