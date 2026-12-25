import { OptionRow, scrollOption, useOptionPanel } from "./OptionPanel";
import { useCallback, useId, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import type { SpecimenName } from "./report";
import { ControlInput, type ControlProps } from "./ControlInput";
import { Field, Icon } from "./ui";

function SelectorInput({ periodIcon, ...props }: ControlProps & { periodIcon?: boolean }) {
  if (!periodIcon) return <ControlInput {...props} dropdown />;
  return <span className="selector-input">
    <Icon name="chevron" size="small" />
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

export function SearchableField<T extends { name: string }>({ label, suggestionsLabel, inputName, value, catalog, onEdit, onSelect, onFinish, onCancel,
  selector, error, required, disabled, clear, selected, period, selection }: {
  label: string; suggestionsLabel: string; inputName?: string; value: string; catalog: readonly T[];
  onEdit: (name: string) => void; onSelect: (entry: T) => void;
  onFinish?: () => void; onCancel?: () => void;
  selector?: boolean; error?: string; required?: boolean; disabled?: boolean;
  clear?: () => void; selected?: T;
  selection?: {
    placeholder?: string; remote?: boolean; loading?: boolean; query?: string; clearLabel?: string;
    multiple?: (entry: T) => boolean; selectOnly?: boolean; atLimit?: boolean;
  };
  period?: { filter: (entry: T) => boolean; commit: () => void; numeric?: boolean };
}) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [firstVisible, setFirstVisible] = useState(0);
  const selectorRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const initialPeriod = useRef<number | null>(null);
  const query = (selection ? selection.query ?? "" : value).trim().toLowerCase().replace(/\s+/g, " ");
  const matches = period ? (open ? catalog.filter(period.filter).map(entry => ({ entry, rank: 0 })) : []) : catalog.map(entry => ({ entry, rank: selector
    ? (selection?.remote || entry.name.toLowerCase().includes(query) ? 0 : Infinity) : score(entry.name.toLowerCase(), query) }))
    .filter(item => Number.isFinite(item.rank))
    .sort((a, b) => a.rank - b.rank || (query ? a.entry.name.length - b.entry.name.length : 0)
      || a.entry.name.localeCompare(b.entry.name));
  const visible = open && !disabled && (selector || matches.length > 0);
  const Control = selector ? SelectorInput : "input";
  const virtual = Boolean(period?.numeric) && matches.length > 40;
  const first = virtual ? Math.min(Math.max(0, firstVisible - 5), matches.length - 40) : 0;
  const last = virtual ? first + 40 : matches.length;

  const [panel, setPanel] = useState<HTMLUListElement | null>(null);
  const bindPanel = useCallback((element: HTMLUListElement | null) => { listRef.current = element; setPanel(element); }, []);
  useOptionPanel(panel, period?.numeric ? "year" : period ? "month" : "ordinary");
  useLayoutEffect(() => {
    if (!panel || initialPeriod.current === null) return;
    const index = initialPeriod.current;
    initialPeriod.current = null;
    const option = document.getElementById(`${listId}-${index}`);
    const height = option?.getBoundingClientRect().height;
    if (period?.numeric && height) panel.scrollTop = Math.max(0, index * height - panel.clientHeight / 2);
    else scrollOption(panel, option);
  }, [panel, listId, period?.numeric]);

  function scrollToOption(index: number) {
    requestAnimationFrame(() => {
      const list = listRef.current;
      const option = document.getElementById(`${listId}-${index}`);
      if (option) scrollOption(list, option);
      else if (list) {
        const height = list.querySelector('[role="option"]')?.getBoundingClientRect().height;
        if (height) list.scrollTop = index * height;
      }
    });
  }

  function openSelector(input: HTMLInputElement) {
    input.select();
    setOpen(true);
    if (period) {
      const index = catalog.filter(period.filter).findIndex(entry => entry === selected);
      if (index >= 0) {
        initialPeriod.current = index;
        if (period.numeric) setFirstVisible(index);
      }
    }
  }

  function choose(entry: T) {
    if (selection?.atLimit && !selection.multiple?.(entry)) return;
    onSelect(entry);
    if (selection?.multiple) {
      if (selection.remote) {
        setActive(-1);
        requestAnimationFrame(() => {
          if (selectorRef.current === document.activeElement) selectorRef.current?.select();
        });
      }
      return;
    }
    setOpen(false);
    setActive(-1);
  }

  return <div onBlur={event => {
    if (selection && !event.currentTarget.contains(event.relatedTarget)) onFinish?.();
  }} className={`specimen-name-field${selector ? " strict-selector" : ""}${period?.numeric ? " period-year" : ""}`}>
    <Field label={label} hiddenLabel={Boolean(period)} error={error} required={required}>
      <Control name={inputName} {...(period ? { periodIcon: true } : selector ? {
        ref: selectorRef, searchIcon: !selection?.selectOnly, clear, clearLabel: selection?.clearLabel ?? `Clear ${label}`,
        readOnly: selection?.selectOnly, maxLength: selection?.remote ? 160 : undefined,
      } : {})} role="combobox" aria-autocomplete={selection?.selectOnly ? "none" : "list"} aria-expanded={visible} disabled={disabled}
      aria-required={required} placeholder={selector && !period ? selection?.placeholder ?? "Search…" : undefined} inputMode={period?.numeric ? "numeric" : undefined}
      aria-controls={visible ? listId : undefined}
      aria-activedescendant={visible && active >= first && active < last ? `${listId}-${active}` : undefined}
      autoComplete="off" value={value}
      onFocus={event => { if (selector) openSelector(event.currentTarget); }}
      onChange={event => { onEdit(event.target.value); setActive(-1); setFirstVisible(0); if (listRef.current) listRef.current.scrollTop = 0; setOpen(true); }}
      onClick={event => {
        if (selector && !open) openSelector(event.currentTarget);
        else setOpen(true);
      }}
      onBlur={() => { setOpen(false); setActive(-1); if (!selection) onFinish?.(); }}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return;
        if (event.key === "Escape") {
          if (visible) { event.preventDefault(); event.stopPropagation(); }
          setOpen(false); setActive(-1); onCancel?.();
        }
        if (period && !open && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
          event.preventDefault();
          openSelector(event.currentTarget);
          return;
        }
        const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 :
          period?.numeric && event.key === "PageDown" ? 10 : period?.numeric && event.key === "PageUp" ? -10 : 0;
        if (step && matches.length) {
          event.preventDefault();
          setOpen(true);
          const current = period && active < 0 ? matches.findIndex(item => item.entry === selected) : active;
          const next = current < 0 ? (step > 0 ? 0 : matches.length - 1)
            : Math.min(Math.max(0, current + step), matches.length - 1);
          setActive(next);
          scrollToOption(next);
        }
        if ((event.key === "Enter" || (selection?.selectOnly && event.key === " ")) && visible && matches[active]) {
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
    {visible && <ul ref={bindPanel} id={listId} popover="manual" className="selection-panel" role="listbox" aria-multiselectable={selection?.multiple ? true : undefined} aria-label={suggestionsLabel} onScroll={event => {
      if (!virtual) return;
      const list = event.currentTarget;
      const height = list.querySelector('[role="option"]')?.getBoundingClientRect().height;
      if (height) setFirstVisible(Math.floor(list.scrollTop / height));
    }}>
      {first > 0 && <li role="presentation" className="year-spacer" style={{ "--spacer-rows": first } as CSSProperties} />}
      {matches.slice(first, last).map(({ entry }, position) => {
        const index = first + position;
        return <OptionRow key={index} id={`${listId}-${index}`}
          aria-posinset={virtual ? index + 1 : undefined} aria-setsize={virtual ? matches.length : undefined}
          aria-disabled={selection?.atLimit && !selection.multiple?.(entry) || undefined}
          active={index === active} selected={selection?.multiple?.(entry) ?? selected === entry} onChoose={() => choose(entry)}>{entry.name}</OptionRow>;
      })}
      {last < matches.length && <li role="presentation" className="year-spacer" style={{ "--spacer-rows": matches.length - last } as CSSProperties} />}
    </ul>}
    {selector && visible && !error && (selection?.loading || !matches.length) && <p className="selector-empty" role="status">{selection?.loading ? "Loading choices..." : "No matching options."}</p>}
  </div>;
}
