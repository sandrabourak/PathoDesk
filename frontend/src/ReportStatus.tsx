export const labels: Record<string, string> = {
  draft: "Draft",
  in_progress: "In progress",
  ready_for_review: "Ready for review",
  completed: "Completed",
  finalized: "Finalized",
  amendment_in_progress: "Amendment in progress",
  amended: "Amended",
  addendum_in_progress: "Addendum in progress",
  appended: "Appended",
  cancelled: "Cancelled",
};

export function ReportStatusBadge({ status = "draft" }: { status?: string }) {
  const code = status.toLowerCase().replaceAll(" ", "_");
  return <span className="draft-label" data-report-status={code}>{labels[code] ?? "Status unavailable"}</span>;
}
