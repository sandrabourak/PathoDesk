# Immutable audit and collaborative editing

Phase 11.2 separates the responsible pathologist, editing authorization and the exclusive editing lease. An authorized pathologist can edit a non-final report within the operating laboratory without claiming or reassigning it. For another pathologist's report, the editor asks before acquiring a lease. The choice is kept for that report, user and responsible pathologist in the current browser-tab session. The existing active lease and revision checks apply to every editor and status change.

## Event vocabulary and details

The [audit writer](../pathodesk/audit.py) uses the existing append-only `audit_events` table. It registers namespaced clinical, administrative, and security actions, including `draft.save`, `case.assign`, `patient.correct`, `report.status_change`, `report.preview` and `report.export`. [Revision events](report-revisions.md) correlate initiation, amendment or addendum authorization, issuance and status changes. Follow-up appends notification attempts and explicit urgent-concern resolutions. Historical exports identify the exact issued version UUID. Existing event rows retain their historical shape.

A clinical change has `field`, `previous` and `new` in the `details.changes` array. Specimen entries identify the permanent `specimen_id`, while template entries carry the contribution UUID and clinical selections. A correlated status reset shares the save's correlation UUID. The separate draft revision history continues to preserve the canonical versioned payload. Visual expansion changes, unchanged saves, heartbeat requests and routine token renewal produce no clinical modification events.

Amendment draft saves audit supplementary findings by their original addendum number, including the previous and new text and any explicit removal reason. A resumed urgent correction records the original concern UUID. Its linked amendment authorization fulfills the correction obligation. Warning communication and issued-revision notification retain separate append-only histories.

Explicit patient, case and report opens use `intent=open`. Ordinary API retrieval and heartbeat requests are silent. Draft preview records successful validation. Print / Save PDF records that a validated draft was sent to the browser's print workflow. The browser does not disclose whether the user saved a file or cancelled. Historical exports and viewing retain the existing issued-version access requirements.

Successful clinical and administrative mutations commit with their audit rows. Relevant denied requests and observable identity-provider outcomes use a separate transaction. When the database is unavailable, the security logger records the audit failure without recording credentials or arbitrary exception contents. The runtime has insert and read privileges on audit rows. PostgreSQL retention protections and the existing grants prohibit mutation or truncation.

## Retrieval and deployment

Open **History** in the persistent report editor to inspect activity or issued versions. Report activity is scoped to the report UUID. It excludes patient-record events without a report link and events for other reports. Search filters apply on the server. Related events share their original correlation UUID and remain individually inspectable. Opening history keeps the editor and its lease in place. Autosave resumes when the history dialog closes.

The issued-version timeline links to the existing immutable document preview. Closing that preview returns to the selected history entry. Printing is pinned to the selected version and uses the existing export audit and supersession checks. Versions without a compatible document snapshot still show available version metadata.

Open **Audit log** in Administration to view administrative and security events. This separate view excludes clinical content. Actor names resolved from user records are labelled as current profile names, including for deactivated accounts. Missing names are shown as unrecorded. System events retain their system attribution. Event details use the configured laboratory timezone.

- `GET /api/audit/clinical` requires `audit.clinical`, patient and report read capabilities, and laboratory ownership of each returned event.
- `GET /api/audit/administrative` requires `audit.administrative`. It returns only registered administrative or security actions with no patient or report reference, scoped to operating-laboratory actors or explicit system events.
- Both accept `patient_id`, `report_id`, `resource_type`, `resource_id`, `actor_id`, `action`, `outcome`, `since`, `until`, `limit` and `offset`. Time bounds require an offset. Results are ordered newest first with UUID as a tie-breaker.
- The history interfaces request `pagination=cursor` with a page size of 30. The response provides `events`, `timezone` and `next_cursor`. Use the returned cursor to continue strictly before the prior page's last timestamp and UUID. New events appear on refresh without shifting continuation pages. Existing offset consumers still receive arrays. The clinical view supports the `clinical`, `authorization`, `access` and `communication` categories.

Migration `0012_audit_access` adds history indexes and grants the capabilities through the existing role catalogue. It leaves historical event rows intact. Use the [Windows updater](gui.md#update-and-restart) to back up, migrate and reconcile grants. The configured local Development Superadmin can use both audit endpoints. Ordinary Administrators receive administrative and security history. External clinicians cannot retrieve internal history.

The [FHIR document service](fhir-r4-export.md) records report.export in its generation transaction. An event records representation and outcome without storing the payload. Generation does not establish delivery or acknowledgement.

The final [FHIR export authorization decision](fhir-r4-export.md) precedes audit commit. A denied or failed export never returns clinical bytes and audit details omit the session lookup digest.

FHIR operations write protected exchange events with integration attribution. See [FHIR audit and release boundaries](fhir-r4-api.md).

Phase 12.4 corrective hardening records exchange releases with verified patient and report-version associations. Integration administration, empty searches and security denials appear under administrative audit permissions. Earlier records keep their original associations. [Exchange audit policy](fhir-r4-api.md#phase-124-corrective-hardening)

FHIR provisioning events keep verified grant targets in storage-only audit metadata. Both audit APIs redact this field. The migration owner's [read-only investigation procedure](fhir-r4-api.md#phase-124-closure) applies to new events. Native machine patient registration and its exchange event share one correlation and the recorded integration label.
