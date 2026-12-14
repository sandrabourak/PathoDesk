# Immutable audit and collaborative editing

Phase 11.2 separates the responsible pathologist, editing authorization and the exclusive editing lease. An authorized pathologist can edit a non-final report within the operating laboratory without claiming or reassigning it. For another pathologist's report, the editor asks before acquiring a lease. The choice is kept for that report, user and responsible pathologist in the current browser-tab session. The existing active lease and revision checks apply to every editor and status change.

## Event vocabulary and details

The [audit writer](../pathodesk/audit.py) uses the existing append-only `audit_events` table. It registers namespaced clinical, administrative, and security actions, including `draft.save`, `case.assign`, `patient.correct`, `report.status_change`, `report.preview` and `report.export`. [Revision events](report-revisions.md) correlate initiation, amendment or addendum authorization, issuance and status changes. Follow-up appends notification attempts and explicit urgent-concern resolutions. Historical exports identify the exact issued version UUID. Existing event rows retain their historical shape.

A clinical change has `field`, `previous` and `new` in the `details.changes` array. Specimen entries identify the permanent `specimen_id`, while template entries carry the contribution UUID and clinical selections. A correlated status reset shares the save's correlation UUID. The separate draft revision history continues to preserve the canonical versioned payload. Visual expansion changes, unchanged saves, heartbeat requests and routine token renewal produce no clinical modification events.

Amendment draft saves audit supplementary findings by their original addendum number, including the previous and new text and any explicit removal reason. A resumed urgent correction records the original concern UUID. Its linked amendment authorization fulfills the correction obligation. Warning communication and issued-revision notification retain separate append-only histories.

Explicit patient, case and report opens use `intent=open`. Ordinary API retrieval and heartbeat requests are silent. Draft preview records successful validation. Print / Save PDF records that a validated draft was sent to the browser's print workflow. The browser does not disclose whether the user saved a file or cancelled. Historical exports and viewing retain the existing issued-version access requirements.

Successful clinical and administrative mutations commit with their audit rows. Relevant denied requests and observable identity-provider outcomes use a separate transaction. When the database is unavailable, the security logger records the audit failure without recording credentials or arbitrary exception contents. The runtime has insert and read privileges on audit rows. PostgreSQL retention protections and the existing grants prohibit mutation or truncation.

## Retrieval and deployment

- `GET /api/audit/clinical` requires `audit.clinical`, patient and report read capabilities, and laboratory ownership of each returned event.
- `GET /api/audit/administrative` requires `audit.administrative`. It returns only registered administrative or security actions with no patient or report reference, scoped to operating-laboratory actors or explicit system events.
- Both accept `patient_id`, `report_id`, `resource_type`, `resource_id`, `actor_id`, `action`, `outcome`, `since`, `until`, `limit` and `offset`. Time bounds require an offset. Results are ordered newest first with UUID as a tie-breaker.

Migration `0012_audit_access` adds history indexes and grants the capabilities through the existing role catalogue. It leaves historical event rows intact. Use the [Windows updater](gui.md#update-and-restart) to back up, migrate and reconcile grants. The configured local Development Superadmin can use both audit endpoints. Ordinary Administrators receive administrative and security history. External clinicians cannot retrieve internal history.
