import { useId, type ClipboardEvent, type KeyboardEvent } from "react";

export type LaboratorySearchValue = { sequence: string; checksum: string; malformed?: boolean };

function parseValue(text: string, pasted = false): LaboratorySearchValue | null {
  const clean = text.replace(/\s+/g, "").replace(/^LAB-?/i, "");
  if (!clean) return text.trim() ? null : { sequence: "", checksum: "" };
  if (pasted && /^(?:[0-9]{7}|[0-9]{13})$/.test(clean)) {
    return { sequence: clean.slice(0, -1), checksum: clean.slice(-1) };
  }
  const match = /^([0-9]{1,12})(?:-([0-9])?)?$/.exec(clean);
  return match ? { sequence: match[1], checksum: match[2] ?? "" } : null;
}

export function padLaboratorySequence(value: LaboratorySearchValue): LaboratorySearchValue {
  return value.sequence && !value.malformed ? { ...value, sequence: value.sequence.padStart(6, "0") } : value;
}

export function LaboratorySearchInput({ value, error, onChange }: {
  value: LaboratorySearchValue; error: string; onChange: (value: LaboratorySearchValue) => void;
}) {
  const id = useId();
  const following = value.sequence.length >= 6 || value.checksum ? "-" + value.checksum : "";
  const editable = value.sequence + following;
  const placeholders = following ? (value.checksum ? "" : "X") : "X".repeat(6 - value.sequence.length) + "-X";

  function paste(event: ClipboardEvent<HTMLInputElement>) {
    event.preventDefault();
    const text = event.clipboardData.getData("text");
    const input = event.currentTarget;
    const start = input.selectionStart ?? 0;
    const end = input.selectionEnd ?? start;
    const whole = /^\s*LAB/i.test(text) || /[-\s]/.test(text.trim()) || text.trim().length >= 6;
    const parsed = parseValue(whole ? text : editable.slice(0, start) + text + editable.slice(end), whole);
    onChange(parsed ?? { ...value, malformed: true });
  }

  function editSeparator(event: KeyboardEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const caret = input.selectionStart;
    if (caret === null || caret !== input.selectionEnd) return;
    if (event.key === "Backspace" && editable[caret - 1] === "-") input.setSelectionRange(caret - 2, caret);
    if (event.key === "Delete" && editable[caret] === "-") input.setSelectionRange(caret, caret + 2);
  }

  return <div className="field">
    <label htmlFor={id}>Laboratory patient number</label>
    <div className="laboratory-search-input">
      <span aria-hidden="true">LAB-</span>
      <span className="laboratory-search-digits">
        <span className="laboratory-search-placeholder" aria-hidden="true">
          <span>{editable}</span>{placeholders}
        </span>
        <input id={id} type="text" inputMode="numeric" autoComplete="off" spellCheck={false}
          aria-invalid={Boolean(error)} aria-describedby={error ? id + "-error" : undefined}
          size={Math.max(8, value.sequence.length + 2)} value={editable} onPaste={paste} onKeyDown={editSeparator}
          onBlur={() => {
            if (value.sequence && value.sequence.length < 6 && !value.malformed) onChange(padLaboratorySequence(value));
          }}
          onChange={event => {
            const next = event.target.value;
            const parsed = parseValue(next);
            if (!parsed) return;
            if (/^[0-9]{7}$/.test(next) && value.sequence.length <= 6) {
              onChange({ sequence: next.slice(0, 6), checksum: next.slice(6) });
            } else onChange(parsed);
          }} />
      </span>
    </div>
    {error && <p className="field-error" id={id + "-error"} role="alert">{error}</p>}
  </div>;
}
