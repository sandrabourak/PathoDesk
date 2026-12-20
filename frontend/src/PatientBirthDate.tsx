import { CalendarField } from "./CalendarField";

export function PatientBirthDate({ value, today, required, nativeRequired, error, onChange, onInvalid }: {
  value: string; today: string; required?: boolean; nativeRequired?: boolean; error?: string;
  onChange: (value: string) => void; onInvalid: (error: string) => void;
}) {
  return <CalendarField label="Date of birth" pickerLabel="Open birth date calendar" name="birth_date"
    value={value} today={today} max={today} required={required} nativeRequired={nativeRequired}
    error={error} onChange={onChange} onInvalid={onInvalid}
    validate={date => date > today ? "Date of birth cannot be in the future." : undefined} />;
}
