import { useEffect, useId, useRef, useState } from "react";
import { SearchableField } from "./SpecimenNameField";
import { Icon } from "./icons";
import { OptionRow, scrollOption, useOptionPanel } from "./OptionPanel";
import { focusFieldForValidation } from "./fieldFocus";

type StandardOption = SelectOption & { disabled?: boolean };
type StandardSelectProps = {
  options: readonly StandardOption[];
  placeholder?: string;
  value?: string;
  defaultValue?: string;
  onChange?: (id: string) => void;
  id?: string;
  name?: string;
  form?: string;
  required?: boolean;
  disabled?: boolean;
  "aria-invalid"?: boolean;
  "aria-describedby"?: string;
};

export function StandardSelect({ placeholder = "Choose…", options, value, defaultValue = "", onChange,
  id, name, form, required, disabled, "aria-invalid": invalid, "aria-describedby": describedBy }: StandardSelectProps) {
  const listId = useId();
  const proxy = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [uncontrolled, setUncontrolled] = useState(defaultValue);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [missing, setMissing] = useState(false);
  const [panel, setPanel] = useState<HTMLUListElement | null>(null);
  const search = useRef({ text: "", at: 0 });
  const selected = options.find(option => option.id === (value ?? uncontrolled));
  const enabled = options.flatMap((option, index) => option.disabled ? [] : [index]);
  const visible = open && !disabled;
  useOptionPanel(panel, "ordinary");

  useEffect(() => {
    const owner = proxy.current?.form;
    const reset = (event: Event) => queueMicrotask(() => {
      if (event.defaultPrevented) return;
      setUncontrolled(defaultValue);
      setMissing(false);
      setOpen(false);
      setActive(-1);
      const input = proxy.current;
      if (input) input.value = value ?? defaultValue;
    });
    owner?.addEventListener("reset", reset);
    return () => owner?.removeEventListener("reset", reset);
  }, [defaultValue, form, value]);

  useEffect(() => {
    if (visible && active >= 0) scrollOption(panel, document.getElementById(`${listId}-${active}`));
  }, [visible, active, panel, listId]);

  function close() {
    setOpen(false);
    setActive(-1);
    search.current = { text: "", at: 0 };
  }

  function choose(option: StandardOption | undefined) {
    if (!option || option.disabled) return;
    if (value === undefined) setUncontrolled(option.id);
    setMissing(false);
    close();
    if (option.id !== selected?.id) onChange?.(option.id);
  }

  function openAt(index: number) {
    setOpen(true);
    setActive(index);
  }

  const selectedIndex = selected && !selected.disabled ? options.indexOf(selected) : -1;
  return <div className="standard-select">
    <button ref={trigger} type="button" className="select-only" id={id} role="combobox"
      aria-expanded={visible} aria-controls={visible ? listId : undefined}
      aria-activedescendant={visible && options[active] && !options[active].disabled ? `${listId}-${active}` : undefined}
      aria-required={required} aria-invalid={invalid || missing && !selected || undefined}
      aria-describedby={[describedBy, missing && !selected && `${listId}-required`].filter(Boolean).join(" ") || undefined}
      disabled={disabled}
      onClick={() => visible ? close() : openAt(-1)}
      onBlur={close}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing || event.ctrlKey || event.metaKey || event.altKey) return;
        const key = event.key;
        if (key === "Escape" && visible) {
          event.preventDefault();
          event.stopPropagation();
          close();
        } else if (key === "Enter" || key === " ") {
          event.preventDefault();
          if (visible) choose(options[active]);
          else openAt(selectedIndex >= 0 ? selectedIndex : enabled[0] ?? -1);
        } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(key)) {
          event.preventDefault();
          const current = enabled.indexOf(active >= 0 ? active : selectedIndex);
          const last = enabled.length - 1;
          const next = key === "Home" ? 0 : key === "End" ? last :
            !visible ? (selectedIndex >= 0 ? enabled.indexOf(selectedIndex) : key === "ArrowDown" ? 0 : last) :
            key === "ArrowDown" ? Math.min(last, current + 1) : current < 0 ? last : Math.max(0, current - 1);
          openAt(enabled[next] ?? -1);
        } else if (key.length === 1 && key.trim()) {
          const now = performance.now();
          const previous = now - search.current.at < 650 ? search.current.text : "";
          const text = previous + key.toLocaleLowerCase();
          search.current = { text, at: now };
          const prefix = [...text].every(letter => letter === text[0]) ? text[0] : text;
          const position = enabled.indexOf(active);
          const indices = prefix.length === 1 ? [...enabled.slice(position + 1), ...enabled.slice(0, position + 1)] : enabled;
          const next = indices.find(index => options[index].name.toLocaleLowerCase().startsWith(prefix));
          if (next !== undefined) openAt(next);
        }
      }}>
      <span data-placeholder={!selected || undefined}>{selected?.name ?? placeholder}</span>
      <Icon name="dropdown" size="small" />
    </button>
    <input ref={proxy} className="visually-hidden select-proxy" aria-hidden="true" tabIndex={-1}
      name={name} form={form} value={selected?.id ?? ""} onChange={() => {}}
      required={required} disabled={disabled}
      onInvalid={event => { event.preventDefault(); setMissing(true); focusFieldForValidation(trigger.current ?? undefined); }} />
    {missing && !selected && <p className="field-error" id={`${listId}-required`}>Choose an option.</p>}
    {visible && <ul ref={setPanel} id={listId} role="listbox" aria-labelledby={id}
      className="selection-panel" popover="manual">
      {options.map((option, index) => <OptionRow key={option.id} id={`${listId}-${index}`}
        selected={option === selected} active={index === active} aria-disabled={option.disabled || undefined}
        onChoose={() => choose(option)}>{option.name}</OptionRow>)}
    </ul>}
  </div>;
}

export type SelectOption = { id: string; name: string };

type SelectionProps = {
  label: string; options: readonly SelectOption[]; required?: boolean; disabled?: boolean;
  clearable?: boolean; error?: string; placeholder?: string; clearLabel?: string;
  onSearch?: (text: string) => void; loading?: boolean;
} & ({ value: string; onChange: (id: string) => void; multiple?: false } |
  { multiple: true; value: string[]; onChange: (ids: string[]) => void; limit?: number; selectOnly?: boolean });

export function SearchSelect(props: SelectionProps) {
  const { label, options, onSearch, loading, required, disabled, clearable, error, placeholder, clearLabel } = props;
  const [query, setQuery] = useState<string>();
  const values = props.multiple ? props.value : props.value ? [props.value] : [];
  const selected = options.find(option => option.id === values[0]);
  const summary = values.length > 1 ? `${values.length} selected` : selected?.name ?? "";
  function reset() {
    setQuery(undefined);
    onSearch?.("");
  }
  return <SearchableField selector label={label} suggestionsLabel={`${label} options`}
    catalog={options} selected={selected} value={query ?? summary}
    selection={{ query, placeholder, remote: !!onSearch, loading, clearLabel,
      selectOnly: props.multiple && props.selectOnly,
      atLimit: props.multiple && !!props.limit && values.length >= props.limit,
      multiple: props.multiple ? option => values.includes(option.id) : undefined }}
    onEdit={text => { setQuery(text); onSearch?.(text); }}
    onFinish={reset} onCancel={reset}
    onSelect={({ id }) => {
      if (props.multiple) props.onChange(values.includes(id) ? values.filter(value => value !== id) : [...values, id]);
      else props.onChange(id);
      reset();
    }}
    required={required} disabled={disabled} error={error}
    clear={clearable && (values.length || query) ? () => {
      reset();
      if (props.multiple) props.onChange([]);
      else props.onChange("");
    } : undefined} />;
}
