import { useId, useState } from "react";
import type { SpecimenName } from "./report";
import { Field } from "./ui";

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

export function SearchableField<T extends { name: string }>({ label, suggestionsLabel, value, catalog, onEdit, onSelect, onFinish, onCancel }: {
  label: string; suggestionsLabel: string; value: string; catalog: readonly T[];
  onEdit: (name: string) => void; onSelect: (entry: T) => void;
  onFinish?: () => void; onCancel?: () => void;
}) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const query = value.trim().toLowerCase().replace(/\s+/g, " ");
  const matches = catalog.map(entry => ({ entry, rank: score(entry.name.toLowerCase(), query) }))
    .filter(item => Number.isFinite(item.rank))
    .sort((a, b) => a.rank - b.rank || (query ? a.entry.name.length - b.entry.name.length : 0)
      || a.entry.name.localeCompare(b.entry.name));
  const visible = open && matches.length > 0;

  function choose(entry: T) {
    onSelect(entry);
    setOpen(false);
    setActive(-1);
  }

  return <div className="specimen-name-field">
    <Field label={label}><input role="combobox" aria-autocomplete="list" aria-expanded={visible}
      aria-controls={visible ? listId : undefined}
      aria-activedescendant={visible && matches[active] ? `${listId}-${active}` : undefined}
      autoComplete="off" value={value}
      onChange={event => { onEdit(event.target.value); setActive(-1); setOpen(true); }}
      onClick={() => setOpen(true)}
      onBlur={() => { setOpen(false); setActive(-1); onFinish?.(); }}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return;
        if (event.key === "Escape") { setOpen(false); setActive(-1); onCancel?.(); }
        if ((event.key === "ArrowDown" || event.key === "ArrowUp") && matches.length) {
          event.preventDefault();
          setOpen(true);
          const next = event.key === "ArrowDown" ? Math.min(active + 1, matches.length - 1)
            : active < 0 ? matches.length - 1 : Math.max(active - 1, 0);
          setActive(next);
          requestAnimationFrame(() => document.getElementById(`${listId}-${next}`)?.scrollIntoView({ block: "nearest" }));
        }
        if (event.key === "Enter" && visible && matches[active]) {
          event.preventDefault();
          choose(matches[active].entry);
        } else if (event.key === "Enter" && onFinish) {
          event.preventDefault();
          setOpen(false);
          setActive(-1);
          onFinish();
        }
      }} /></Field>
    {visible && <ul id={listId} role="listbox" aria-label={suggestionsLabel}>
      {matches.map(({ entry }, index) => <li key={entry.name} id={`${listId}-${index}`} role="option"
        aria-selected={index === active} onMouseDown={event => event.preventDefault()}
        onClick={() => choose(entry)}>{entry.name}</li>)}
    </ul>}
  </div>;
}
