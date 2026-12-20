import { useState, type ComponentPropsWithRef } from "react";
import { SearchableField } from "./SpecimenNameField";
import { Icon } from "./icons";

export function StandardSelect({ placeholder = "Choose…", children, value, defaultValue, ...props }:
  ComponentPropsWithRef<"select"> & { placeholder?: string }) {
  return <span className="standard-select">
    <select {...props} {...(value === undefined ? { defaultValue: defaultValue ?? "" } : { value })}>
      <option value="" disabled>{placeholder}</option>{children}
    </select>
    <Icon name="dropdown" size="small" />
  </span>;
}

export type SelectOption = { id: string; name: string };

export function SearchSelect({ label, options, value, onChange, required, disabled, clearable, error }: {
  label: string; options: readonly SelectOption[]; value: string; onChange: (id: string) => void;
  required?: boolean; disabled?: boolean; clearable?: boolean; error?: string;
}) {
  const [query, setQuery] = useState<string>();
  const selected = options.find(option => option.id === value);
  return <SearchableField selector label={label} suggestionsLabel={`${label} options`}
    catalog={options} selected={selected} value={query ?? selected?.name ?? ""} onEdit={setQuery}
    onFinish={() => setQuery(undefined)} onCancel={() => setQuery(undefined)}
    onSelect={option => { onChange(option.id); setQuery(undefined); }}
    required={required} disabled={disabled} error={error}
    clear={clearable ? () => { onChange(""); setQuery(undefined); } : undefined} />;
}
