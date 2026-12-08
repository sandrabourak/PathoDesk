import { useId, useRef, type ClipboardEvent } from "react";

export type LaboratorySearchValue = { sequence: string; checksum: string; malformed?: boolean };

export function LaboratorySearchInput({ value, error, onChange }: {
  value: LaboratorySearchValue; error: string; onChange: (value: LaboratorySearchValue) => void;
}) {
  const sequenceInput = useRef<HTMLInputElement>(null);
  const checksumInput = useRef<HTMLInputElement>(null);
  const advancing = useRef(false);
  const errorId = useId();
  const maxDigits = value.sequence.length > 6 ? 12 : 6;

  function advance() {
    advancing.current = true;
    checksumInput.current?.focus();
    checksumInput.current?.select();
    advancing.current = false;
  }

  function pasteIdentifier(event: ClipboardEvent<HTMLInputElement>) {
    const text = event.clipboardData.getData("text").replace(/\s+/g, "");
    if (/^[0-9]$/.test(text)) return;
    event.preventDefault();
    const parsed = /^(?:LAB-?)?([0-9]{1,12})-?([0-9])$/i.exec(text);
    if (!parsed) {
      onChange({ ...value, malformed: true });
      return;
    }
    onChange({ sequence: parsed[1].padStart(6, "0"), checksum: parsed[2] });
    advance();
  }

  return <fieldset className="patient-fields field">
    <legend>Laboratory patient number</legend>
    <div className="laboratory-search-input">
      <span aria-hidden="true">LAB-</span>
      <input ref={sequenceInput} aria-label="Laboratory sequence" aria-invalid={Boolean(error)}
        aria-describedby={error ? errorId : undefined} inputMode="numeric"
        size={maxDigits} placeholder="······" value={value.sequence}
        onChange={event => {
          const sequence = event.target.value;
          if (!/^[0-9]*$/.test(sequence) || sequence.length > maxDigits) return;
          onChange({ sequence, checksum: value.checksum });
          if (sequence.length === 6 && value.sequence.length < 6) advance();
        }}
        onBlur={() => {
          if (!advancing.current && value.sequence && value.sequence.length < 6 && !value.malformed) {
            onChange({ ...value, sequence: value.sequence.padStart(6, "0") });
          }
        }}
        onPaste={pasteIdentifier} />
      <span aria-hidden="true">-</span>
      <input ref={checksumInput} aria-label="Laboratory checksum" aria-invalid={Boolean(error)}
        aria-describedby={error ? errorId : undefined} inputMode="numeric"
        size={1} placeholder="·" value={value.checksum}
        onChange={event => {
          const checksum = event.target.value;
          if (/^[0-9]?$/.test(checksum)) onChange({ sequence: value.sequence, checksum });
        }}
        onKeyDown={event => {
          if (event.key === "Backspace" && !value.checksum) sequenceInput.current?.focus();
        }}
        onPaste={pasteIdentifier} />
    </div>
    {error && <p className="field-error" id={errorId} role="alert">{error}</p>}
  </fieldset>;
}
