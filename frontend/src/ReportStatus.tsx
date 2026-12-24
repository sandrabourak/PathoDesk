import { Icon, type IconName } from "./icons";

const presentation: Record<string, { label: string; icon: IconName; tone: string }> = {
  draft: { label: "Draft", icon: "file", tone: "neutral" },
  in_progress: { label: "In progress", icon: "edit", tone: "info" },
  ready_for_review: { label: "Ready for review", icon: "review", tone: "warning" },
  completed: { label: "Completed", icon: "check", tone: "success" },
  finalized: { label: "Finalized", icon: "administration", tone: "success" },
  amendment_in_progress: { label: "Amendment in progress", icon: "amendment", tone: "warning" },
  amended: { label: "Amended", icon: "revised", tone: "revision" },
  addendum_in_progress: { label: "Addendum in progress", icon: "addendum", tone: "warning" },
  appended: { label: "Appended", icon: "revised", tone: "revision" },
  cancelled: { label: "Cancelled", icon: "cancelled", tone: "error" },
};

export const labels = Object.fromEntries(Object.entries(presentation).map(([code, value]) => [code, value.label]));

export function ReportStatusBadge({ status, inline = false }: { status?: string | null; inline?: boolean }) {
  const code = (status ?? (inline ? "" : "draft")).toLowerCase().replaceAll(" ", "_");
  const item = Object.hasOwn(presentation, code) ? presentation[code] : undefined;
  if (inline) return item ? <span className="inline-report-status" data-tone={item.tone}>
    <Icon name={item.icon} size="small" />{item.label}
  </span> : <>Status unavailable</>;
  return <span className="draft-label" data-report-status={code}>{item?.label ?? "Status unavailable"}</span>;
}
