import { useRef, useState } from "react";
import { calendarDate, displayPatientDate, maskPatientDate } from "./patientRegistration";
import { Field, Icon } from "./ui";

export function PatientBirthDate({ value, today, required, nativeRequired, error, onChange, onInvalid }: {
  value: string; today: string; required?: boolean; nativeRequired?: boolean; error?: string;
  onChange: (value: string) => void; onInvalid: (error: string) => void;
}) {
  const [showCalendar, setShowCalendar] = useState(false);
  const calendar = useRef<HTMLInputElement>(null);

  function openCalendar() {
    try {
      if (calendar.current?.showPicker) { calendar.current.showPicker(); return; }
    } catch { /* The native input remains keyboard-accessible when revealed. */ }
    setShowCalendar(true);
    requestAnimationFrame(() => calendar.current?.focus());
  }

  return <div className="patient-date">
    <Field label="Date of birth" required={required} error={error}
      action={<button className="icon-button patient-calendar-button" type="button" aria-label="Open birth date calendar"
        onClick={openCalendar}><Icon name="calendar" size={18} /></button>}>
      <input name="birth_date" inputMode="numeric" required={nativeRequired} placeholder="DD.MM.YYYY" value={value}
        onKeyDown={event => {
          const input = event.currentTarget;
          const caret = input.selectionStart;
          if (caret === null || caret !== input.selectionEnd) return;
          if (event.key === "Backspace" && input.value[caret - 1] === ".") input.setSelectionRange(caret - 1, caret - 1);
          if (event.key === "Delete" && input.value[caret] === ".") input.setSelectionRange(caret, caret + 2);
        }}
        onPaste={event => {
          const text = event.clipboardData.getData("text").trim();
          if (!/^(?:\d+|\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})$/.test(text)) event.preventDefault();
        }}
        onChange={event => {
          const input = event.currentTarget;
          const raw = input.value;
          const date = maskPatientDate(raw);
          if (date === null) {
            const caret = input.selectionStart ?? 0;
            const inserted = (event.nativeEvent as InputEvent).data?.length ?? 0;
            input.value = value;
            input.setSelectionRange(Math.max(0, caret - inserted), Math.max(0, caret - inserted));
            return;
          }
          const digitsBeforeCaret = raw.slice(0, input.selectionStart ?? raw.length).replace(/\D/g, "").length;
          let caret = 0;
          for (let digits = 0; caret < date.length && digits < digitsBeforeCaret; caret++) {
            if (date[caret] !== ".") digits++;
          }
          if (input.value !== date) {
            input.value = date;
            input.setSelectionRange(caret, caret);
          }
          onChange(date);
        }} onBlur={() => {
          const date = calendarDate(value);
          if (value.trim() && (!date || date > today)) {
            onInvalid(date
              ? "Date of birth cannot be in the future." : "Enter a valid Date of birth in DD.MM.YYYY format.");
          }
        }} />
    </Field>
    <input ref={calendar} type="date" className={showCalendar ? "" : "patient-calendar"}
      tabIndex={showCalendar ? 0 : -1} aria-hidden={!showCalendar}
      aria-label="Choose a birth date" max={today} value={calendarDate(value) ?? ""}
      onChange={event => onChange(displayPatientDate(event.target.value))} />
  </div>;
}
