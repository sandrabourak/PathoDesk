import { useRef, type ComponentPropsWithRef } from "react";
import { IconButton } from "./actions";
import { Icon } from "./icons";

export type ControlProps = ComponentPropsWithRef<"input"> & {
  searchIcon?: boolean;
  dropdown?: boolean;
  clearLabel?: string;
  clear?: () => void;
};

export function ControlInput({ searchIcon, dropdown, clearLabel, clear, ...props }: ControlProps) {
  const clearing = useRef(false);
  return <span className="control-input" data-search={searchIcon} data-dropdown={dropdown}>
    {searchIcon && <Icon name="search" size="small" />}
    <input {...props} autoComplete="off" onFocus={event => { if (!clearing.current) props.onFocus?.(event); }} />
    {clear && clearLabel && <IconButton className="control-clear" size="compact" icon="close" type="button"
      disabled={props.disabled} label={clearLabel} onMouseDown={event => event.preventDefault()}
      onClick={event => {
        const input = event.currentTarget.parentElement?.querySelector("input");
        clear();
        clearing.current = true;
        input?.focus({ preventScroll: true });
        clearing.current = false;
      }} />}
    {dropdown && <span className="control-chevron"><Icon name="dropdown" size="small" /></span>}
  </span>;
}
