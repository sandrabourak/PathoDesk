import { useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Button, IconButton } from "./actions";
import { calendarDate, dateCandidates, displayPatientDate, editPatientDate, pastedPatientDate } from "./patientRegistration";
import { ControlInput } from "./ControlInput";
import { Field, Modal } from "./ui";
import { SearchableField } from "./SpecimenNameField";

type PeriodOption = { name: string; number: number };

function PeriodField({ label, options, value, choose }: {
  label: "Month" | "Year"; options: PeriodOption[]; value: number; choose: (value: number) => void;
}) {
  const [query, setQuery] = useState<string>();
  const [invalid, setInvalid] = useState(false);
  const selected = options.find(option => option.number === value);
  const text = query?.trim().toLowerCase() ?? "";
  const numeric = /^\d+$/.test(text);
  const isYear = label === "Year";
  const filter = (option: PeriodOption) => !text || (isYear
    ? option.name.includes(text)
    : numeric ? option.number === Number(text) : option.name.toLowerCase().startsWith(text));
  function apply(option: PeriodOption) {
    choose(option.number);
    setInvalid(false);
    setQuery(undefined);
  }
  function commitPeriod() {
    if (query === undefined) return;
    const matches = isYear && !/^\d{4}$/.test(text) ? [] : options.filter(filter);
    if (text && matches.length === 1) apply(matches[0]);
    else setInvalid(true);
  }
  return <SearchableField selector label={label} suggestionsLabel={`${label} options`}
    catalog={options} value={query ?? selected?.name ?? ""} selected={selected}
    period={{ filter, commit: commitPeriod, numeric: isYear }}
    onEdit={next => { setInvalid(false); setQuery(next); }} onSelect={apply}
    onFinish={commitPeriod} onCancel={() => { setInvalid(false); setQuery(undefined); }}
    error={invalid ? (isYear ? "Enter a four-digit year within the permitted range." : "Choose an available month.") : undefined} />;
}

export const invalidCalendarDate = "Please enter a valid date.";
const months = Array.from({ length: 12 }, (_, index) =>
  new Intl.DateTimeFormat("en", { month: "long", timeZone: "UTC" }).format(new Date(Date.UTC(2024, index, 1))));
const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function dayAt(year: number, month: number, day: number) {
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  return date;
}

function isoDay(day: Date) {
  return [String(day.getUTCFullYear()).padStart(4, "0"), String(day.getUTCMonth() + 1).padStart(2, "0"),
    String(day.getUTCDate()).padStart(2, "0")].join("-");
}

function CalendarPicker({ selected, today, min, max, clear, close, choose, anchor }: {
  anchor: React.RefObject<HTMLElement | null>; selected: string | null; today: string; min: string; max: string;
  close: () => void; clear?: () => void; choose: (value: string) => void;
}) {
  const clamp = (date: string) => date < min ? min : date > max ? max : date;
  const [active, setActive] = useState(() => clamp(selected ?? today));
  const [year, month, day] = active.split("-").map(Number);
  const years = useMemo(() => {
    const start = Number(min.slice(0, 4));
    return Array.from({ length: Number(max.slice(0, 4)) - start + 1 }, (_, index) =>
      ({ number: start + index, name: String(start + index).padStart(4, "0") }));
  }, [min, max]);
  const availableMonths = months.map((name, index) => ({ name, number: index + 1 })).filter(({ number }) => {
    const key = `${String(year).padStart(4, "0")}-${String(number).padStart(2, "0")}`;
    return key >= min.slice(0, 7) && key <= max.slice(0, 7);
  });
  const first = dayAt(year, month, 1);
  const offset = (first.getUTCDay() + 6) % 7;
  const count = dayAt(year, month + 1, 0).getUTCDate();
  const activeButton = useRef<HTMLButtonElement>(null);
  const focusDay = useRef(false);
  const titleId = useId();
  useLayoutEffect(() => {
    if (focusDay.current) {
      focusDay.current = false;
      activeButton.current?.focus();
    }
  }, [active]);

  function moveMonth(nextYear: number, nextMonth: number) {
    const target = dayAt(nextYear, nextMonth, 1);
    if (target.getUTCFullYear() < 1 || target.getUTCFullYear() > 9999) return;
    setActive(clamp(isoDay(dayAt(target.getUTCFullYear(), target.getUTCMonth() + 1,
      Math.min(day, dayAt(target.getUTCFullYear(), target.getUTCMonth() + 2, 0).getUTCDate())))));
  }
  return <Modal title="Choose a date" compactAnchor={anchor} dismissOnBackdrop size="calendar-modal" close={close} initialFocus={activeButton}>
    <div className="modal-scroll form-stack">
      <div className="calendar-navigation">
        <IconButton label="Previous month" icon="arrow" size="compact" className="calendar-previous"
          disabled={active.slice(0, 7) === min.slice(0, 7)} onClick={() => moveMonth(year, month - 1)} />
        <PeriodField label="Month" options={availableMonths} value={month} choose={next => moveMonth(year, next)} />
        <PeriodField label="Year" options={years} value={year} choose={next => moveMonth(next, month)} />
        <IconButton label="Next month" icon="arrow" size="compact" disabled={active.slice(0, 7) === max.slice(0, 7)}
          onClick={() => moveMonth(year, month + 1)} />
      </div>
      <p className="visually-hidden" id={titleId} role="status">{months[month - 1]} {year}</p>
      <div className="calendar-days" role="group" aria-labelledby={titleId}>
        {weekdays.map(label => <span key={label} aria-hidden="true">{label}</span>)}
        {Array.from({ length: offset }, (_, i) => <span key={`space-${i}`} />)}
        {Array.from({ length: count }, (_, i) => {
          const date = isoDay(dayAt(year, month, i + 1));
          return <Button key={date} size="compact" ref={date === active ? activeButton : undefined}
            tabIndex={date === active ? 0 : -1} aria-label={displayPatientDate(date)} aria-pressed={date === selected}
            aria-current={date === today ? "date" : undefined} disabled={date < min || date > max}
            onFocus={() => setActive(date)} onClick={() => choose(date)} onKeyDown={event => {
              const steps: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
              const step = steps[event.key];
              if (!step) return;
              event.preventDefault();
              const next = dayAt(year, month, i + 1 + step);
              if (next.getUTCFullYear() < 1 || next.getUTCFullYear() > 9999) return;
              const target = clamp(isoDay(next));
              if (target !== date) { focusDay.current = true; setActive(target); }
            }}>{i + 1}</Button>;
        })}
      </div>
    </div>
    <footer className="modal-footer">
      {clear && <Button size="compact" onClick={clear}>Clear date</Button>}
      <Button size="compact" onClick={close}>Close</Button>
    </footer>
  </Modal>;
}

export function CalendarField({ label, pickerLabel = "Open calendar", name, value, today, min = "0001-01-01",
  max = "9999-12-31", required, nativeRequired, error, onChange, onInvalid, validate, compact, pickerRange, hiddenLabel }: {
  pickerRange?: { min?: string; max?: string }; compact?: boolean; label: string; pickerLabel?: string; name?: string; value: string; today: string; min?: string; max?: string;
  required?: boolean; nativeRequired?: boolean; hiddenLabel?: boolean; error?: string; onChange: (value: string) => void;
  onInvalid?: (message: string) => void; validate?: (date: string) => string | undefined;
}) {
  const [open, setOpen] = useState(false);
  const [candidates, setCandidates] = useState<string[]>([]);
  const [localError, setLocalError] = useState("");
  const [composition, setComposition] = useState<string>();
  const inputRef = useRef<HTMLInputElement>(null);
  const rejectedSeparator = useRef<string | undefined>(undefined);

  useLayoutEffect(() => {
    if (!value) {
      setLocalError("");
      setCandidates([]);
      rejectedSeparator.current = undefined;
    }
  }, [value]);

  function commit(date: string) {
    rejectedSeparator.current = undefined;
    setComposition(undefined);
    setCandidates([]);
    setLocalError("");
    onChange(date ? displayPatientDate(date) : "");
  }
  function problem(message: string) {
    setLocalError(message);
    onInvalid?.(message);
  }
  function check(text: string) {
    const date = calendarDate(text);
    return date ? validate?.(date) ?? (date >= min && date <= max ? "" : invalidCalendarDate)
      : text.trim() ? invalidCalendarDate : "";
  }
  function finish() {
    const raw = value.trim();
    const digits = raw.replace(/\./g, "");
    const options = raw === digits ? dateCandidates(digits) : [];
    if (options.length > 1) {
      setCandidates(options);
      problem("Choose the intended date.");
      return;
    }
    const valid = calendarDate(raw) ?? options[0];
    if (valid && !check(valid)) commit(valid);
    else if (raw) problem(check(valid ?? raw));
    else setLocalError("");
  }
  function edit(text: string) {
    rejectedSeparator.current = undefined;
    setComposition(undefined);
    setCandidates([]);
    setLocalError(/^\d{1,2}\.\d{1,2}\.\d{4}$/.test(text) ? check(text) : "");
    onChange(text);
  }
  function applyKey(input: HTMLInputElement, start: number, end: number, key: string) {
    if (rejectedSeparator.current === value && start === value.length && end === start && /^\d$/.test(key)) {
      input.value = value;
      input.setSelectionRange(start, start);
      return;
    }
    const result = editPatientDate(value, start, end, key);
    input.value = result.text;
    input.setSelectionRange(result.caret, result.caret);
    if (result.invalidSeparator) {
      rejectedSeparator.current = value;
      problem(invalidCalendarDate);
    } else {
      edit(result.text);
    }
  }
  return <div className="calendar-field">
    <Field label={label} hiddenLabel={hiddenLabel} required={required} error={error || localError} help={compact ? <span className="visually-hidden">DD.MM.YYYY</span> : "DD.MM.YYYY"}
      action={<IconButton icon="calendar" size="compact" label={pickerLabel} onClick={() => setOpen(true)} />}>
      <ControlInput ref={inputRef} name={name} clearLabel={`Clear ${label} date`}
        clear={compact && !required && !nativeRequired && (value || composition || localError) ? () => commit("") : undefined} inputMode="numeric" required={nativeRequired}
        placeholder="DD.MM.YYYY" value={composition ?? value}
        onChange={event => {
          const input = event.currentTarget;
          const native = event.nativeEvent as InputEvent;
          if (native.isComposing) { setComposition(input.value); return; }
          const raw = input.value;
          const caret = input.selectionStart ?? raw.length;
          const inserting = native.inputType === "insertText" && /^[0-9./]$/.test(native.data ?? "");
          const deleting = native.inputType?.startsWith("delete");
          if (inserting || deleting) {
            const start = inserting ? caret - 1 : caret;
            const key = inserting ? native.data! : "Delete";
            applyKey(input, start, value.length - (raw.length - caret), key);
            return;
          }
          const text = pastedPatientDate(raw);
          if (text !== null) edit(text);
          else problem(invalidCalendarDate);
        }}
        onCompositionStart={() => setComposition(value)}
        onCompositionEnd={event => {
          setComposition(undefined);
          const text = pastedPatientDate(event.currentTarget.value.normalize("NFKC"));
          if (text !== null) edit(text);
          else problem(invalidCalendarDate);
        }}
        onKeyDown={event => {
          if (event.nativeEvent.isComposing || event.ctrlKey || event.metaKey || event.altKey) return;
          if (event.key === "Enter" && (check(value) || dateCandidates(value).length > 1)) {
            event.preventDefault();
            finish();
            return;
          }
          if (!/^(?:[0-9./]|Backspace|Delete)$/.test(event.key)) return;
          const input = event.currentTarget;
          if (input.selectionStart === null || input.selectionEnd === null) return;
          event.preventDefault();
          applyKey(input, input.selectionStart, input.selectionEnd, event.key);
        }} onBlur={finish} />
    </Field>
    {candidates.length > 0 && <div role="group" aria-label="Possible dates">
      {candidates.map(date => <Button key={date} size="compact" onClick={() => {
        if (check(date)) { problem(check(date)); return; }
        commit(date);
        inputRef.current?.focus();
      }}>{displayPatientDate(date)}</Button>)}
    </div>}
    {open && <CalendarPicker anchor={inputRef} selected={calendarDate(value)} today={today}
      min={pickerRange?.min ?? min} max={pickerRange?.max ?? max}
      clear={required || nativeRequired ? undefined : () => commit("")}
      close={() => setOpen(false)} choose={date => { if (!check(date)) { commit(date); setOpen(false); } }} />}
  </div>;
}
