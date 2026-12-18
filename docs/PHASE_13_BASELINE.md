# Phase 13.1A frontend technical baseline

The [Phase 13.1B visual baseline](PHASE_13_VISUAL_BASELINE.md) records later browser evidence
and updates the narrow-view reflow risk.

Source reviewed at `b1a6d3db6c7c2403a808d345f5be1cf8df7d2f8c` on `codex-dev`. An existing
local change to `docs/gui.md` is outside the audit. The [requirements](requirements.md),
[UX/UI standards](ux-ui-guidelines.md), and [brand guide](../BRAND_GUIDELINES.md) define the
constraints. This checkpoint ends at 13.1A. Findings below come from source inspection unless
listed under executed checks.

## Architecture and ownership

| Boundary | Current ownership and safe extraction point |
|---|---|
| Startup and authentication | `frontend/src/main.tsx` dispatches activation and fresh-verification result paths before the regular `AuthenticationGate` and `App`. Keep session transitions, same-user recovery, inactivity and reauthentication above shell presentation. `access.ts` supplies capabilities used by the UI. `api.ts` attaches identity/CSRF context and handles failures. Preserve backend resource authorization. |
| Shell and workspace | `App.tsx` owns the current route, top navigation, modal targets, selection, workspace loading and command orchestration. Extract shell markup around the existing destination and command callbacks first. Retain the mounted workspace and all navigation guards across layout or appearance changes. |
| Clinical state | `App.tsx` owns the working draft, lease, dirty state, revision, selection, pending mutations and recovery. `report.ts` owns draft types and edit operations, `draftSerialization.ts` the payload boundary and `persistence.ts` durable API operations. Extract view composition from handlers before considering any state boundary change. |
| Editor presentation | `EditorMetadata`, `ReportEditor`, `SpecimenWorkspace`, `SectionField` and `OptionalFindingField` already accept focused props. Preserve specimen UUID as the routing key for section operations and template dialogs. `TemplateDialog.tsx` owns unconfirmed inputs and preview, while confirmed forms/contributions remain draft data. |
| Asynchronous views | `Patients.tsx`, `Administration.tsx`, `ReportPreview.tsx` and `ReportHistory.tsx` own view-specific fetching and errors. Preserve cancellation and source/identity checks. `App.navigate`, `perform` and draft save/mutation handlers coordinate competing operations and feedback. Keep that coordination above presentation primitives. |
| Preferences | `App.initialReadingSize` reads a local fallback for the applicable workspace. Managed access starts at Comfortable, then fetches the authenticated user's preference. `changeReadingSize` uses server write/readback or local reading-size persistence according to capability. The effect applies a root data attribute. `api_workspace.Preferences` validates four values, with rows keyed by user UUID. |

### Navigation inventory

| Entry or state | Current behavior to preserve |
|---|---|
| `/`, `/reports`, `/patients` | Reports workspace and patient search parsed by `navigation.destination`. Header actions and breadcrumbs call `App.navigate`. New report or case registration is capability-dependent. |
| `/reports/:uuid`, `/patients/:uuid` | Direct records are resolved after startup/storage readiness. Report availability and privileges can lead to read-only overview, issued document, editor or unavailable state. Invalid routes and inaccessible records have recovery paths. Browser URLs use opaque record IDs. |
| `/activate`, `/authentication-verified` | Dedicated entry points owned by `main.tsx`, outside ordinary workspace routing. |
| Local views | Templates library, settings, administration surfaces, report preview/history, case preparation, assignment and confirmation flows are controlled locally through state and dialogs. Preserve Templates as a working destination in the interaction design. Home and Cases are illustrative future labels. |
| History and restoration | `useNavigation` indexes app history entries. On `popstate` it restores the prior entry, calls the guard and only then commits the approved delta. `showDestination` and its effect retain window scroll by destination URL. `PatientSearch` owns filters, submitted search and offset. Patient-case continuation and editor specimen selection have separate owners. No app-wide claim of universal filter or scroll restoration. |
| Recent and role-dependent access | `RecentReports` opens records through existing callbacks and server-scoped recent history. `ClinicalAccess.RestrictedWorkspace` and capability checks limit available surfaces. Sidebar state must remain independent of authorization and retain the same guarded navigation, without parallel clicks around the guard. |

## Shared components and accessibility

| Family and current consumers | Reuse or consolidation | Regression evidence / gap |
|---|---|---|
| `ui.Field` wraps native controls in patient, referral, editor and admin forms. It assigns a label ID and links field errors. The required marker and the control's required semantics are supplied separately. `ErrorText` announces errors. | Retain native semantics. Standardize required, disabled and read-only communication and error focus. | `patients.spec.ts`, `clinicalFields.spec.ts`. Check multi-error focus and screen-reader announcements manually. |
| `ui.Modal` uses native `showModal`, labelled header, Escape delegation and trigger-focus restoration when connected. `DecisionDialog` presents contextual confirmation actions. | Preserve top-layer containment and existing close/cancel owners. Test stacked dialogs and restoration when the initiating control moves or is removed. | `navigation.spec.ts`, `templateLayout.spec.ts`, `authentication.spec.ts`. Add an explicit focus regression matrix later. |
| `ui.Icon`, inline native buttons, title-based help, profile and contextual menus across `App`, `TemplateDialog` and admin. | Reuse icon geometry. Standardize names, hit areas, keyboard-accessible tooltips and menus. Native title help alone leaves focus and touch behavior browser-dependent. | `editorPresentation.spec.ts`, `typography.spec.ts`. Audit tooltip discovery and destructive adjacency. |
| `LaboratorySearchInput`, `SpecimenNameField`, `ReferralFields` and native selects have different input and suggestion semantics. `SpecimenList` selects specimens within the editor. | Share mechanics only where behavior matches. Keep custom values, validated directory identities, identifier masking and specimen targeting distinct. | `patients.spec.ts`, `specimens.spec.ts`, `laboratoryAdministration.spec.ts`. Test combobox focus, arrows, Escape and announcements. |
| Patient/case lists, `RecentReports`, administration lists and audit timeline; `ReportStatus` and inline lifecycle/lease notices. | Reuse table and list structure where semantics match while keeping pagination and selection with their owners. Standardize explicit status, empty, loading and error feedback without hiding urgent warnings. | `workspace.spec.ts`, `clinicalAccess.spec.ts`, `persistentEditor.spec.ts`. Test long labels, non-color status recognition and constrained widths. |

## Styles and personalization

`frontend/src/styles.css` combines brand literals, named color variables, spacing, size and
reading-scale variables, native-control defaults, and workflow selectors. For example, `:root`
mixes `--navy`, `--canvas`, `--pink-icon`, `--input-line` and `--danger`; `.draft-label`
has a direct color, and specimen data attributes provide tint values. Responsive rules are
distributed across template panels, navigation, history and editor. The template and history
dialogs have internal scroll, and native dialog top-layer behavior differs from positioned
autocomplete and sticky UI with explicit stacking. Source review identifies migration risks
from global control rules and overlapping responsive scopes. It establishes no computed
specificity, contrast or duplicate-declaration census.

For 13.2, preserve brand primitives and font assets. Map workspace, secondary surfaces,
text, borders, selection and actions to semantic theme roles. Separate shared spacing,
type and layout tokens from hover, focus, active and disabled states. Keep clinical and
system status tokens independent of appearance accents. Scope print tokens to the document.
A component should consume semantic roles without branching on stain family. Audit autofill,
native dates/selects, scrollbars, focus rings, SVG fills, overlays, overflow and keyboard
focus under all four appearances. Do not copy global overrides into each theme.

For appearance initialization, evaluate a neutral startup default until an authenticated user's
preference becomes available, and apply the result above the workspace without remounting it.
Verify first meaningful paint, fallback, reload, logout, account switching, write failures and
older users. Decide explicitly how OS preference interacts with the four explicit choices.
The existing per-user API is evidence of ownership and isolation for reading size. Theme
persistence and first-paint strategy remain design decisions. Preserve reading size and keep
clinical data, credentials and drafts outside appearance storage.

## Form and date inventory

| Value and consumers | Boundary to preserve |
|---|---|
| Birth date in patient registration/correction and search | `PatientBirthDate.tsx` and `patientRegistration.ts` supply segmented entry and native calendar backing. Keep incomplete editing, no future birth date and canonical date-only serialization. |
| Collection/receipt in `App.NewReport`, specimen forms, corrections and editor metadata | Native date controls coexist with the specialized birth-date input. Keep server chronology, allowable exceptions and optional blanks. Consolidate presentation and client-side parsing later, with server validation authoritative. |
| Report date and document dates | Preserve the report's recorded calendar date and historical snapshot. `ReportPreview.dateLabel` formats dates separately from authorization instants. |
| Revision communication and audit time | `ReportRevision` uses `datetime-local` with laboratory-zone handling. `ReportHistory` formats stored event times and zone offsets. Never substitute date-only controls or reinterpret an instant through the workstation zone. |
| FHIR date and dateTime | Preserve existing ISO values, original precision and offsets. Keep input formatting outside API and export representations. |

The approved guided `DD.MM.YYYY` behavior and calendar requirements live in the
[UX/UI date standards](ux-ui-guidelines.md#forms-and-calendar-dates). Segment-confirmed
`2122007` yields `21.02.2007`. Unsegmented ambiguous paste requires clarification.
Evaluate parity for typing, paste, selection, deletion, keyboard movement, Gregorian dates,
leap years and field-specific server validation. Current browser-specific behavior remains
to be exercised during 13.1B and later implementation tests.

## Clinical workflow preservation matrix

File names here refer to `frontend/src`, `pathodesk` and `frontend/tests` as applicable.

| Workflow | Frontend owner and backend dependency | Protected behavior / existing test |
|---|---|---|
| Patient search, registration, retrieval and correction | `Patients`, `App.loadPatient`, `persistence`; persistent patients and search APIs | Exact identifiers, reviewable duplicates, canonical identity, demographic corrections and draft synchronization. `patients.spec.ts`, `persistentLive.spec.ts`. |
| Case and specimen creation, correction, assignment and ordering | `App`, `ReferralFields`, `SpecimenWorkspace`, `ClinicalAccess`; case/specimen and referral commands | Ownership, explicit correction, stable UUID/order, authoritative assignment and preserved draft content. `clinicalAccess.spec.ts`, `specimens.spec.ts`, `laboratoryAdministration.spec.ts`. |
| Editing, autosave, conflict recovery and navigation | `App`, `report`, `persistence`, `draftSerialization`; persistent draft and lease APIs | Exclusive lease, revision checks, dirty recovery, read-only status, server-confirmed saves and object-scoped access. `persistentEditor.spec.ts`, `navigation.spec.ts`, `draftSerialization.spec.ts`. |
| Specimen and report text, optional sections and template contributions | `App.ReportEditor`, `TemplateDialog`, `report`; deterministic template API and draft contract | Explicit insert/update, manual edit preservation, accurate ownership and isolation across specimens. `clinicalFields.spec.ts`, `templateText.spec.ts`, `diagnosis.spec.ts`. |
| Ready for review, signing and issuance | `App`, `ReportStatus`, `FreshAuthentication`; status, finalization and verified session | Preserve eligible transition, authoritative permission and lease, fresh MFA where required, attribution and immutable issued snapshot. `clinicalAccess.spec.ts`, `persistentLive.spec.ts`, backend database integration tests. |
| Amendment/addendum and follow-up | `ReportRevision`, `App`, `ReportHistory`; revision/follow-up endpoints | Explicit base version and corrective reasons, supplementary finding attribution, urgent warning visibility, notification and resolution obligations. See [revision rules](report-revisions.md). `clinicalAccess.spec.ts` and backend database integration tests. |
| Preview, history and external access | `ReportPreview`, `ReportHistory`, `ClinicalAccess`; exact version, export and audit routes | Keep source/version tied to requested record, authorized export, read-only external grants and backend audit attribution. History offers event details and comparisons for recorded changes. `reportDocument.spec.ts`, `clinicalAccess.spec.ts`. |
| Retention and interoperability administration | Audit history shows authorized FHIR activity. Integration provisioning remains the owner CLI. Ordinary deletion-request processing and full template authoring remain deferred. | Preserve audit redaction, permissions and immutable history. Demo maintenance is a separate synthetic-only workflow. See [audit](audit.md), [FHIR exchange](fhir-r4-api.md), and [administration](administration.md). |

## Authentication, administration and document boundaries

`AuthenticationGate` owns regular session gating, reauthentication and logout flows.
`FreshAuthentication` and `AccountAdministration` handle verified actions and account
activation, invitation and recovery. `Administration` loads scoped accounts and audit
access. `LaboratoryAdministration` owns laboratory/referral editing, `DemoMaintenance`
is development-only, and `App` presents settings and the template library. Preserve
permission-dependent visibility and backend enforcement, session expiry, same-user recovery,
MFA, freshness and synthetic-only warnings. The Development Superadmin override remains
explicit, loopback-only, rejected in production and attributed to the actual actor.

`ReportPreview` validates editable drafts through the appropriate API and retrieves
authorized snapshots for finalized or historical views. Its print path rechecks access
before handing output to the browser. `reportDocument.css` owns A4/print presentation,
`reporting.py` plain text and the FHIR mapper the separate document Bundle. Preserve
non-final markings, authorization/issuance details, correction warnings, version identity,
historical letterhead, signatures as recorded and timestamp meaning. Personal theme and
reading-size changes must leave exported clinical presentation independent. Test multi-page
findings, long unbroken text and names, repeated headers, specimen alignment and font loading.

## Prioritized risk register

Severity describes migration impact. “Confirmed” identifies source evidence of coupling or
variation. “Risk” identifies a scenario to verify. This audit exercised no security exploit.

| ID / severity / category | Evidence and affected workflow | Mitigation, milestone and proof | Owner decision |
|---|---|---|---|
| UX13-01 / high / clinical safety | Confirmed coupling in `App.navigate`, `allowReplacement` and `useNavigation`. Moving navigation can replace dirty clinical work or lose context. | 13.4 retain one guarded transition entry point. Test history, direct links, denial, failed save and specimen continuity. | Approve destination structure and state-restoration behavior. |
| UX13-02 / high / security | Risk from moving `AuthenticationGate`, capability checks and preview/history into shell components. Session switch or stale response could expose the previous context. | 13.4/13.6 retain session/identity boundaries and cancellation. Test expired session, account switch, cross-record delayed response, CSRF, print permission and masked logs. | Separate approval for authorization or session changes. |
| UX13-03 / high / clinical data | Confirmed native and segmented date split in `App`, `PatientBirthDate`, and `ReportRevision`. | 13.3/13.6 consolidate calendar entry only. Test ambiguous paste, impossible dates, server chronology and DST/offset round-trip on the distinct timestamp path. | Approve concrete interaction in 13.1C. |
| UX13-04 / high / exported content | Risk from inherited global CSS and the `ReportPreview` draft/issued split. | 13.9 retain print scope and authoritative version. Compare preview and PDF under each appearance with warnings, multi-specimen and long text. | Approve print specification. |
| UX13-05 / medium / preferences | Confirmed root reading-size effect and asynchronous authenticated preference fetch in `App`. | 13.2 test first paint, fallback, failed preference write, logout, isolation and no workspace remount. | Approve default, OS interaction and any persistence contract change. |
| UX13-06 / medium / accessibility | Confirmed title-based help and native dialog focus restoration only to a still-connected target. | 13.3/13.4 standardize help and focus fallback. Verify keyboard, screen reader, zoom, touch targets, contrast and unobscured focus. | Approve any palette change required for accessibility. |
| UX13-07 / medium / performance | Risk from mounting the editor or large lists again on shell/theme change. Search offset, audit cursors, template filters and draft serialization already span distinct owners. | 13.4–13.8 preserve pagination/cursors and cancellation. Measure render counts, network requests and serialization with synthetic long narratives, histories, large catalogues and multi-specimen cases before optimizing. | Approve only changes affecting established workflow. |
| UX13-08 / medium / maintenance | Confirmed shared global CSS, scoped overrides and layout-specific selectors in `typography.spec.ts`, `editorPresentation.spec.ts` and `templateLayout.spec.ts`. | 13.2/13.10 maintain scoped token mappings and separate behavior coverage from intentional visual assertions. Test responsive styling across all appearances. | Approve visual specifications and baseline updates. |

Keep clinical/template strings in text rendering paths and review any proposed HTML sink.
Keep sensitive values out of URLs, logs, storage and error details. Maintain actual actor
attribution and avoid duplicate submissions and misleading optimistic success. Frontend hiding
and disabled controls express eligibility. Server checks establish authority. This source audit
identified regression risks rather than a demonstrated disclosure or access bypass.

## Incremental migration and required approvals

Each milestone needs explicit scope approval. Retain History API routing, native controls and
the current authorization, draft, serialization and print boundaries as foundations.

| Milestone | Prerequisite and likely change | Preserve and verify / approval |
|---|---|---|
| 13.1B | This checkpoint; synthetic view, role and state inventory across existing frontend. | Capture current behavior and visual references. Agree representative scenarios and provide approved reference imagery if available. |
| 13.1C | 13.1B inventory; finalize shell, component, token and document specifications. | Validate interaction and contrast decisions. Approve navigation, density, date interaction and any palette adjustment. |
| 13.2 | Approved 13.1C; `styles.css`, preference initialization and theme boundary. | Four appearances, stable first paint, reading size, no editor remount, print isolation and account switching. Approve persistence/default contract. |
| 13.3 | Theme roles; `ui.tsx`, date and selection primitives, development-only playground. | Test semantic form behavior, keyboard, dialog focus, disabled/readonly and accessible announcements. Approve playground scope and control specifications. |
| 13.4 | Validated primitives; shell extraction around `App` and `navigation.ts`. | History, dirty guards, recents and role gates. Approve route layout and responsive collapse. |
| 13.5 | Approved shell and reference page selection. | Migrate one representative surface and verify keyboard/reflow, states, request semantics and parity before propagating patterns. |
| 13.6 | Reference patterns; patient, specimen, editor, revision, history and template views. | Protect text, UUIDs, leases, corrections, version access and urgent warnings. Approve page hierarchy and action placement. |
| 13.7 | Stable shell/components; settings and admin/lab/account surfaces. | Preserve fresh MFA, audit access, invitation/recovery, directory corrections and synthetic-only controls. Approve administrative layout. |
| 13.8 | Stable clinical/admin migrations; search, context menus and shortcuts. | Check role/privacy constraints, redundancy reduction and misclick prevention. Approve shortcuts and action semantics. |
| 13.9 | Approved print spec; `ReportPreview` and `reportDocument.css`. | Compare authorized draft and issued outputs, pagination, long narratives, provenance and appearance isolation. |
| 13.10 | All migrations available. | Run role, clinical/integration, keyboard, screen-reader, zoom and print matrices. Review visual baselines in all appearances with the owner. |
| 13.11 | Accepted parity and visual baselines. | Remove legacy rules/components only after last consumer migration, dependency search and regression checks. Approve removal scope. |

During migration, scope new rules to explicitly migrated surfaces and use a temporary mapping
from legacy tokens to semantic roles where values coincide. Track consumers before removing any
mapping, avoid permanent duplicate implementations, and keep print selectors isolated. A routing
or state library change requires separate evidence, alternatives, migration cost and review.

## Verification plan and limits

`frontend/playwright.config.ts` supports fixture-backed runs and a disposable live backend.
Semantic role/label assertions in navigation and clinical workflows protect behavior during
redesign. CSS class, geometry, computed colors/font and PDF assertions in typography, editor
presentation and report document suites require intentional review when presentation changes.
Keep behavioral assertions independent from CSS where practical. Existing tests provide a
baseline for preserved flows, with accessibility conformance, broad visual parity and clinical
usability still requiring additional validation.

For later visual baselines, use deterministic synthetic records, pinned local fonts, controlled
desktop/narrow/zoom-equivalent viewports, predictable locale/time, and the four appearances.
Include loading, empty, failure, disabled, read-only, conflict and authorization states, plus
keyboard focus, reduced motion and A4 multi-page output. Supplement snapshots with manual
screen-reader, touch, workflow and performance review. No approved design-reference screenshots
were available in the repository or task attachment. The shipped logo and icon images are assets.

### Executed baseline checks

- `frontend\node_modules\.bin\tsc.cmd --noEmit -p frontend/tsconfig.json` exited 0.
- `npm.cmd --prefix frontend test -- --list` exited 0 and discovered 138 tests in 18 files.
  Discovery did not execute browser cases.
- Browser, live service, database, PDF and assisted-use checks were outside this source-audit
  run. No services were started and no fixture or screenshot baseline was changed.
