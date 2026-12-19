import {
  ArrowRight, CalendarDays, Check, ChevronRight, Clipboard, Ellipsis, Eye, FileText,
  History, Info, Minus, Plus, Printer, Save, TestTube, UserRound,
  X,
  type LucideIcon,
} from "lucide-react";

// The runtime registry is also the source of the playground's existing action glyphs.
export const icons = {
  specimen: TestTube,
  file: FileText,
  template: Clipboard,
  eye: Eye,
  print: Printer,
  save: Save,
  history: History,
  plus: Plus,
  minus: Minus,
  close: X,
  calendar: CalendarDays,
  chevron: ChevronRight,
  more: Ellipsis,
  arrow: ArrowRight,
  check: Check,
  info: Info,
  user: UserRound,
} as const satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof icons;
type IconSize = "standard" | "small" | number;

export function IconGlyph({ glyph: Glyph, size = "standard" }: { glyph: LucideIcon; size?: IconSize }) {
  const dimension = typeof size === "number" ? `calc(${size / 16}rem + var(--layout-adjust))`
    : size === "small" ? "var(--icon-small)" : "var(--icon-standard)";
  return <Glyph aria-hidden="true" focusable="false" size={dimension} strokeWidth={2} />;
}

export function Icon({ name, size }: { name: IconName; size?: IconSize }) {
  return <IconGlyph glyph={icons[name]} size={size} />;
}
