import {
  ClipboardCheck, FilePen, FileCheck, FilePlus, CircleX, SlidersHorizontal, Folder, ArrowRight, CalendarDays, Check, ChevronDown, ChevronRight, CircleAlert, CircleCheck, TriangleAlert, Clipboard, Ellipsis, Eye, FileText,
  History, Info, LoaderCircle, Minus, PanelLeft, PanelRightOpen, PanelRightClose, ArrowUpRight, Pencil, Plus, Printer, Save, Search, UserRound,
  X, House, Users, ClipboardList, Settings, ShieldCheck, LogOut,
  type LucideIcon,
} from "lucide-react";
import { forwardRef } from "react";

const SpecimenContainer: LucideIcon = forwardRef(function SpecimenContainer({ size, strokeWidth, ...props }, ref) {
  return <svg ref={ref} {...props} width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round">
    <path d="M5 8h14l-1.6 12H6.6L5 8Z" />
    <rect x="4" y="4" width="16" height="4" rx="1" />
    <path d="M10 13.5h4m-2-2v4" />
  </svg>;
});

// The runtime registry is also the source of the playground's existing action glyphs.
export const icons = {
  specimen: SpecimenContainer,
  filters: SlidersHorizontal,
  review: ClipboardCheck,
  amendment: FilePen,
  revised: FileCheck,
  addendum: FilePlus,
  cancelled: CircleX,
  cases: Folder,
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
  dropdown: ChevronDown,
  search: Search,
  more: Ellipsis,
  arrow: ArrowRight,
  check: Check,
  success: CircleCheck,
  error: CircleAlert,
  warning: TriangleAlert,
  info: Info,
  user: UserRound,
  loading: LoaderCircle,
  sidebar: PanelLeft,
  openContext: PanelRightOpen,
  closeContext: PanelRightClose,
  openRecord: ArrowUpRight,
  edit: Pencil,
  home: House,
  patients: Users,
  templates: ClipboardList,
  settings: Settings,
  administration: ShieldCheck,
  signOut: LogOut,
} as const satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof icons;
type IconSize = "standard" | "inline" | "small" | number;

export function IconGlyph({ glyph: Glyph, size = "standard" }: { glyph: LucideIcon; size?: IconSize }) {
  const dimension = typeof size === "number" ? `calc(${size / 16}rem + var(--layout-adjust))`
    : `var(--icon-${size})`;
  return <Glyph aria-hidden="true" focusable="false" size={dimension} strokeWidth="var(--icon-stroke)" />;
}

export function Icon({ name, size }: { name: IconName; size?: IconSize }) {
  return <IconGlyph glyph={icons[name]} size={size} />;
}
