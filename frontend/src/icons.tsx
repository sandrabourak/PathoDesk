const icons = {
  plus: <path d="M12 5v14M5 12h14"/>,
  minus: <path d="M5 12h14"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  file: <><path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h7m-7 4h7"/></>,
  user: <><circle cx="12" cy="8" r="3"/><path d="M5 20v-1a7 7 0 0 1 14 0v1"/></>,
  specimen: <><path d="M4 8h16l-2 12H6zM3 4h18v4H3zM10 12h4m-2-2v4"/></>,
  template: <><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 9h16M9 9v11m3-7h4m-4 3h3"/></>,
  eye: <><path d="M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12Z"/><circle cx="12" cy="12" r="2.5"/></>,
  chevron: <path d="m9 6 6 6-6 6"/>,
  check: <path d="m5 12 4 4L19 6"/>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/></>,
  arrow: <path d="M4 12h15m-6-6 6 6-6 6"/>,
  more: <path d="M5 12h.01M12 12h.01M19 12h.01" strokeWidth="3" />,
  calendar: <><rect x="4" y="6" width="16" height="14" rx="2"/><path d="M8 4v4m8-4v4M4 10h16"/></>,
  print: <><path d="M7 8V3h10v5M7 16H4V9h16v7h-3M7 13h10v8H7zM16 11h.01"/></>,
  history: <><path d="M3 11a9 9 0 1 1 2.7 7.4M3 5v6h6m3-4v5l3 2"/></>,
} as const;

export type IconName = keyof typeof icons;
export const iconNames = Object.keys(icons) as IconName[];

export function Icon({ name, size, kind = "action" }: { name: IconName; size?: number; kind?: "action" | "status" }) {
  const dimension = size === undefined ? `var(--${kind === "status" ? "status-" : ""}icon-size)` : `calc(var(--icon-size) * ${size / 18})`;
  return <svg aria-hidden="true" focusable="false" width={dimension} height={dimension} viewBox="0 0 24 24" fill="none"
  stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{icons[name]}</svg>;
}
