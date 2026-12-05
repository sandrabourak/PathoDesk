"""Stable report workflow codes, distinct from version authorization."""

from enum import StrEnum


class ReportStatus(StrEnum):
    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FINALIZED = "finalized"
    AMENDMENT_IN_PROGRESS = "amendment_in_progress"
    AMENDED = "amended"
    CANCELLED = "cancelled"


REPORT_STATUS_LABELS = {
    ReportStatus.DRAFT: "Draft",
    ReportStatus.IN_PROGRESS: "In progress",
    ReportStatus.COMPLETED: "Completed",
    ReportStatus.FINALIZED: "Finalized",
    ReportStatus.AMENDMENT_IN_PROGRESS: "Amendment in progress",
    ReportStatus.AMENDED: "Amended",
    ReportStatus.CANCELLED: "Cancelled",
}
