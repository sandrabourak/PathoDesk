import { useId, useLayoutEffect, useRef, useState } from "react";
import { Button, IconButton } from "./actions";
import { calendarDate, dateCandidates, displayPatientDate, maskPatientDate } from "./patientRegistration";
import { Field, Modal } from "./ui";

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

function CalendarPicker({ selected, today, min, max, optional, close, choose }: {
  selected: string | null; today: string; min: string; max: string; optional: boolean;
  close: () => void; choose: (value: string) => void;
}) {
  const clamp = (date: string) => date < min ? min : date > max ? max : date;
  const [active, setActive] = useState(() => clamp(selected ?? today));
  const [yearText, setYearText] = useState<string>();
  const [yearInvalid, setYearInvalid] = useState(false);
  const [year, month, day] = active.split("-").map(Number);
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
  function commitYear() {
    if (yearText !== undefined) {
      if (!/^\d{4}$/.test(yearText) || Number(yearText) < Number(min.slice(0, 4)) ||
          Number(yearText) > Number(max.slice(0, 4))) { setYearInvalid(true); return; }
      moveMonth(Number(yearText), month);
    }
    setYearInvalid(false);
    setYearText(undefined);
  }

  return <Modal title="Choose a date" width="small" close={close} initialFocus={activeButton}>
    <div className="modal-scroll form-stack">
      <div className="calendar-navigation">
        <IconButton label="Previous month" icon="arrow" className="calendar-previous"
          disabled={active.slice(0, 7) === min.slice(0, 7)} onClick={() => moveMonth(year, month - 1)} />
        <Field label="Month"><select value={month} onChange={event => moveMonth(year, Number(event.target.value))}>
          {months.map((label, index) => {
            const key = `${String(year).padStart(4, "0")}-${String(index + 1).padStart(2, "0")}`;
            return <option key={label} value={index + 1} disabled={key < min.slice(0, 7) || key > max.slice(0, 7)}>{label}</option>;
          })}
        </select></Field>
        <Field label="Year" error={yearInvalid ? "Enter a four-digit year within the permitted range." : undefined}>
          <input inputMode="numeric" value={yearText ?? String(year).padStart(4, "0")}
          onChange={event => { setYearText(event.target.value); setYearInvalid(false); }} onBlur={commitYear}
          onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); commitYear(); } }} /></Field>
        <IconButton label="Next month" icon="arrow" disabled={active.slice(0, 7) === max.slice(0, 7)}
          onClick={() => moveMonth(year, month + 1)} />
      </div>
      <p className="calendar-month" id={titleId} role="status">{months[month - 1]} {year}</p>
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
      {optional && <Button onClick={() => choose("")}>Clear date</Button>}
      <Button onClick={close}>Cancel</Button>
    </footer>
  </Modal>;
}

export function CalendarField({ label, pickerLabel = "Open calendar", name, value, today, min = "0001-01-01",
  max = "9999-12-31", required, nativeRequired, error, onChange, onInvalid, validate }: {
  label: string; pickerLabel?: string; name?: string; value: string; today: string; min?: string; max?: string;
  required?: boolean; nativeRequired?: boolean; error?: string; onChange: (value: string) => void;
  onInvalid?: (message: string) => void; validate?: (date: string) => string | undefined;
}) {
  const [open, setOpen] = useState(false);
  const [candidates, setCandidates] = useState<string[]>([]);
  const [localError, setLocalError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const autoValue = useRef<string | undefined>(undefined);

  function commit(date: string) {
    autoValue.current = undefined;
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
    const options = (raw === digits || autoValue.current === raw) ? dateCandidates(digits) : [];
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
  return <div className="calendar-field">
    <Field label={label} required={required} error={error || localError} help="DD.MM.YYYY"
      action={<IconButton icon="calendar" size="compact" label={pickerLabel} onClick={() => setOpen(true)} />}>
      <input ref={inputRef} name={name} inputMode="numeric" required={nativeRequired}
        placeholder="DD.MM.YYYY" value={value}
        onChange={event => {
          const input = event.currentTarget;
          const raw = input.value;
          const edit = event.nativeEvent as InputEvent;
          if (edit.isComposing) { onChange(raw); return; }
          const explicit = /[./]/.test(edit.data ?? "");
          const automatic = !explicit && (/^\d*$/.test(raw) || (value === autoValue.current && /^[\d.]*$/.test(raw)));
          // Keep the ambiguous digit count visibly unsegmented until the user chooses.
          const digits = raw.replace(/\./g, "");
          const pastedIso = /^\d{4}-\d{2}-\d{2}$/.test(raw);
          const text = pastedIso ? displayPatientDate(raw) :
            automatic && digits.length !== 7 ? maskPatientDate(raw) ?? raw : automatic ? digits : raw;
          autoValue.current = automatic ? text : undefined;
          setCandidates([]);
          if (localError) setLocalError(check(text));
          onChange(text);
          if (text !== raw && !edit.isComposing) {
            const before = raw.slice(0, input.selectionStart ?? raw.length).replace(/\D/g, "").length;
            let caret = 0;
            for (let seen = 0; caret < text.length && seen < before; caret++) if (/\d/.test(text[caret])) seen++;
            input.value = text;
            input.setSelectionRange(caret, caret);
          }
        }}
        onKeyDown={event => {
          const input = event.currentTarget;
          const caret = input.selectionStart;
          if (caret === null || caret !== input.selectionEnd || event.nativeEvent.isComposing) return;
          if (event.key === "Enter" && dateCandidates(value).length > 1) {
            event.preventDefault();
            finish();
          }
          if (event.key === "Backspace" && input.value[caret - 1] === ".") input.setSelectionRange(caret - 1, caret - 1);
          if (event.key === "Delete" && input.value[caret] === ".") input.setSelectionRange(caret, caret + 2);
        }} onBlur={finish} />
    </Field>
    {candidates.length > 0 && <div role="group" aria-label="Possible dates">
      {candidates.map(date => <Button key={date} size="compact" onClick={() => {
        if (check(date)) { problem(check(date)); return; }
        commit(date);
        inputRef.current?.focus();
      }}>{displayPatientDate(date)}</Button>)}
    </div>}
    {open && <CalendarPicker selected={calendarDate(value)} today={today} min={min} max={max}
      optional={!required} close={() => setOpen(false)} choose={date => { commit(date); setOpen(false); }} />}
  </div>;
}
