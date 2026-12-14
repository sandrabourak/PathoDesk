"""Stable report workflow codes, distinct from version authorization."""

from enum import StrEnum


class ReportStatus(StrEnum):
    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    READY_FOR_REVIEW = "ready_for_review"
    COMPLETED = "completed"
    FINALIZED = "finalized"
    AMENDMENT_IN_PROGRESS = "amendment_in_progress"
    AMENDED = "amended"
    ADDENDUM_IN_PROGRESS = "addendum_in_progress"
    APPENDED = "appended"
    CANCELLED = "cancelled"


REPORT_STATUS_LABELS = {
    ReportStatus.DRAFT: "Draft",
    ReportStatus.IN_PROGRESS: "In progress",
    ReportStatus.READY_FOR_REVIEW: "Ready for review",
    ReportStatus.COMPLETED: "Completed",
    ReportStatus.FINALIZED: "Finalized",
    ReportStatus.AMENDMENT_IN_PROGRESS: "Amendment in progress",
    ReportStatus.AMENDED: "Amended",
    ReportStatus.ADDENDUM_IN_PROGRESS: "Addendum in progress",
    ReportStatus.APPENDED: "Appended",
    ReportStatus.CANCELLED: "Cancelled",
}

PREPARATION_STATUSES = frozenset({ReportStatus.DRAFT, ReportStatus.IN_PROGRESS, ReportStatus.READY_FOR_REVIEW})
REVISION_STATUSES = frozenset({ReportStatus.AMENDMENT_IN_PROGRESS, ReportStatus.ADDENDUM_IN_PROGRESS})
ISSUED_STATUSES = frozenset({ReportStatus.FINALIZED, ReportStatus.AMENDED, ReportStatus.APPENDED})
WORKING_STATUSES = PREPARATION_STATUSES | REVISION_STATUSES
REVIEW_TRANSITIONS = {
    ReportStatus.DRAFT: ReportStatus.READY_FOR_REVIEW,
    ReportStatus.IN_PROGRESS: ReportStatus.READY_FOR_REVIEW,
    ReportStatus.READY_FOR_REVIEW: ReportStatus.DRAFT,
}
AUTHORIZATION_STATUSES = frozenset({ReportStatus.DRAFT, ReportStatus.READY_FOR_REVIEW})


def document_label(*, sealed=False, authorized=False, amendment=False):
    if not (sealed and authorized):
        return "NON-FINAL"
    return "AMENDED" if amendment else None
