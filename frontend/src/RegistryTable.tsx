import { useLayoutEffect, useRef, type ReactNode } from "react";

export type Column<K extends string> = { label: string; key?: K };

export function RegistryTable<K extends string>({ columns, sort, descending, change, children, label }: {
  columns: Column<K>[]; sort: K; descending: boolean; change: (key: K) => void; children: ReactNode; label: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const table = box.current!;
    const workspace = table.closest(".shell-workspace");
    if (!workspace) return;
    // The local horizontal overflow container otherwise captures sticky positioning.
    function pin() {
      const offset = workspace!.getBoundingClientRect().top - table.getBoundingClientRect().top;
      table.style.setProperty("--header-offset", Math.max(0, offset) + "px");
    }
    const size = new ResizeObserver(pin);
    size.observe(table);
    workspace.addEventListener("scroll", pin);
    pin();
    return () => { size.disconnect(); workspace.removeEventListener("scroll", pin); };
  }, []);
  return <div ref={box} className="registry-table">
    <table aria-label={label}>
      <thead><tr>{columns.map(column => <th scope="col" key={column.label}
        aria-sort={column.key === sort ? descending ? "descending" : "ascending" : undefined}>
        {column.key ? <button type="button" onClick={() => change(column.key!)}>
          {column.label}<span aria-hidden="true">{column.key === sort ? descending ? "↓" : "↑" : ""}</span>
        </button> : column.label}
      </th>)}</tr></thead>
      {children}
    </table>
  </div>;
}
