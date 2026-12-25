# Phase 13 UX/UI design specification

Phase 13.1C records the owner-approved design. Implementation remains subject to each
milestone's scope approval. The [technical baseline](PHASE_13_BASELINE.md) and
[visual baseline](PHASE_13_VISUAL_BASELINE.md) describe the application at the start of
redesign. The [dependency register](PHASE_13_FUNCTIONAL_DEPENDENCIES.md) identifies
capabilities requiring separately approved contracts. The [UX backlog](PHASE_13_UX_BACKLOG.md)
records observations and acceptance evidence.

## Visual identity and theme

**Visual simplicity. Functional sophistication.** Keep the clinical workspace quiet
until action or attention is needed. Use alignment, spacing, type, proximity and subtle
neutral surfaces for hierarchy. Preserve high information density with clear orientation
and efficient repetitive work. Avoid decorative gradients, glass, ornamental banners,
oversized headings or cards, needless outlines or shadows, large decorative gaps and
gratuitous motion. Clinical writing surfaces stay neutral.

The [approved palette](../BRAND_GUIDELINES.md#approved-phase-13-appearance-direction)
defines Hematoxylin Light, Hematoxylin Dark, Eosin Light and Eosin Dark. Maintain all four.
Light appearances share the neutral foundation. Hematoxylin Dark stays midnight blue.
Eosin Dark stays charcoal with the Azalea accent. Accent denotes interaction and selection.
Status colors have independent semantic meaning and non-color cues. Preserve the approved
PD monogram and wordmark proportions. Use the [approved light and dark lettering fills](../BRAND_GUIDELINES.md#logo-usage)
for the actual branding surface, sharing each variant across the two appearance families. Keep local
Atkinson Hyperlegible Next, Noto Sans Greek and established fallbacks.

Use semantic roles for workspace, secondary, elevated and dialog surfaces, writable
fields, read-only content, primary/secondary/muted/placeholder text, functional and
decorative boundaries, primary and secondary actions, hover/pressed/selected/focus/disabled
states, table stripes, navigation selection, specimen context, and error/warning/success/
informational/destructive feedback. Components consume those roles across appearances.
Keep print roles separate. Check actual pairs in context. A decorative reference border
may need a distinct functional boundary. Document material contrast-driven palette
changes for owner approval before adoption.

The initial contrast calculation uses the approved hex values and WCAG relative
luminance. The reference border is suitable as a decorative divider. These ratios
do not establish contrast for focus rings, functional boundaries or other component states.

| Appearance | Primary/workspace | Secondary/workspace | Action label/fill | Reference border/workspace |
|---|---:|---:|---:|---:|
| Hematoxylin Light | 17.90 | 5.77 | 5.92 | 1.29 |
| Hematoxylin Dark | 15.32 | 8.90 | 8.40 | 1.64 |
| Eosin Light | 17.90 | 5.77 | 5.54 | 1.29 |
| Eosin Dark | 14.39 | 7.82 | 8.93 | 1.46 |

### Reference precedence

The four appearance PNGs and the [component reference index](design/approved-references/ui-components/README.md)
govern proportions, density, hierarchy, composition and surface treatment. Exact colors
come from the palette above. Preserve canonical data and the requirements where illustrations
differ. The desktop and mobile editor illustrations place Diagnosis after specimen findings.
The implemented design keeps **Diagnosis first**. An illustrative Reports item or
Interoperability settings item neither reverses approved navigation nor authorizes new
functionality. Illustrative author names, readiness, timestamps and counts require real
authorized source data. The appearance illustration's Standard label maps to the existing
**Comfortable** preset identity. Existing screenshots are regression evidence only.

## Typography, spacing and density

Comfortable is the nominal reference. Use hierarchy through weight and readable line
height, and use tabular figures for dates, identifiers and numeric tables where supported.

| Role | Nominal Comfortable size |
|---|---:|
| Page heading where needed | 22 px |
| Section heading | 16 px |
| Interface and narrative writing | 16 px |
| Navigation, action labels and table body | 14 px |
| Secondary metadata and help | 13 px |
| Functional icon, standard or small | 22 px or 16 px |
| Standard action and icon-only action minimum | 34 px |
| Compact contextual action minimum | 30 px |
| Future dense table action minimum | 32 px |
| Icon to label, closely related elements | 8 px |
| Field label to input | 6 px |
| Between fields | 12 px |
| Section separation | 16–24 px |
| Workspace padding | 24 px |
| Control radius, dialog radius | 6 px, approximately 8 px |
| Table row, header minimum target | approximately 32 px, 28 px |

Preserve Compact, Comfortable, Large and Extra large, including stored keys and
Comfortable default. Map Compact below, and Large and Extra large progressively above
the Comfortable reference across navigation, labels, tables, dialogs, metadata and
writing. Use relative text and content sizing so the presets work with browser zoom.
The [theme implementation](PHASE_13_THEME_AND_PREFERENCES.md) defines these role sizes
in rem. Values below show their nominal pixel equivalents at a 16 px browser base.
Printed and issued documents retain their independent typography.

| Role | Compact | Comfortable | Large | Extra large |
|---|---:|---:|---:|---:|
| Interface and narrative | 14 | 16 | 19 | 22 |
| Navigation, actions and tables | 13 | 14 | 17 | 19 |
| Secondary text | 12 | 13 | 15 | 18 |
| Section heading | 15 | 16 | 19 | 22 |
| Page heading | 20 | 22 | 26 | 30 |

## Components and states

Reuse `Field`, `Modal`, `Icon`, `DecisionDialog`, `ErrorText` and specialized controls
where contracts match. Keep native controls and dialog containment and restore focus to
the initiating control or a logical next location when it disappears. Use a central
semantic outline-icon registry so replacing an icon changes all uses. Align icon
containers and adjoining lines optically in the vertical center. Use Lucide outlines
at 22 px standalone, 18 px beside ordinary action labels or 16 px for small contexts, with
rounded 1.75-unit strokes. Use the capped specimen-container glyph for specimen identity.
Keep the registry developer-facing.

| Family | Implementation contract |
|---|---|
| Actions | Filled accent for the contextual principal action. Understated predominantly borderless secondary and tertiary buttons. Use outlines where they signal a functional boundary or differentiation. Separate destructive actions from routine controls. Familiar low-risk icons have accessible names and hover/focus tooltips. Use visible text for ambiguous or consequential actions. |
| Fields | Persistent labels and explicit required semantics before submit. Writable controls have a perceptible boundary. Render read-only facts as aligned labels and values with authorized edit/correction actions. Distinguish genuinely disabled controls by semantics and appearance. |
| Selects and choice controls | Compact dropdowns, native checkbox/radio where appropriate, searchable lists for sufficiently large option sets. Preserve keyboard selection, permitted custom entries and explicit directory/catalogue identity selection. |
| Menus, tabs and dialogs | Semantic controls, logical keyboard behavior, managed focus and dismiss/cancel without side effects. Keep an identifiable active selection and use bounded scrolling for long dialogs. |
| Tables and lists | Compact neutral zebra rows, minimal borders and no prominent vertical grid. Hover on both stripes, visible focus, distinct selection, tabular identifiers, sortable accessible headings with direction. Provide semantic single-click and keyboard opening, isolate row actions, and expose full values where truncation is used. Use selection checkboxes only for a real bulk action. Sort server-paginated data over the authorized dataset. |
| Status | Optically centered icon and concise authoritative label, generally neutral. Preserve distinct lifecycle, lease, save, assignment, readiness, issued version, amendments/addenda, supersession, warnings and restrictions. Strong semantics for urgent and destructive states. |
| Loading, empty and error | Reserve space for expected content. Differentiate loading, no records, no matches, unavailable service and denied access. Failed requests cannot imply zero counts. Errors identify the failed operation, known safe cause, known preservation outcome, recovery action and sanitized diagnostic reference if useful. Keep important feedback visible and preserve editable input. |

| State | Shared behavior |
|---|---|
| Rest, hover, pressed | Stable dimensions, subtle neutral hover and discernible pressed feedback. |
| Focus, selection | Visible unobscured focus, independent of selected styling. Selection uses accent selectively plus a label, shape or other non-color cue. |
| Disabled, pending | Explain restrictions where actionable. Prevent repeated submissions, distinguish pending from disabled, keep unrelated controls usable where safe. |
| Invalid, failed, succeeded | Associate inline errors to fields and announce actionable status at suitable urgency. Show successful persistence, signing and authorization only after authoritative confirmation. |

Use the desktop action minimums above and at least 44 × 44 CSS px for shared actions on
coarse pointers. Tooltips support keyboard focus and pointer hover. A visible text label
needs a tooltip only for an available shortcut or useful supplementary context. Icon-only
actions show their name and any available shortcut. Save draft uses its existing guarded
action. Essential validation and clinical context remain visible in the interface.
See the [interaction component contract](PHASE_13_INTERACTION_COMPONENTS.md).

The owner accepted the calibrated Phase 13.3A visual foundation. Use the shared
contextual variant for specific actions such as Change patient and Add specimen.
Its accent text and icon sit on a transparent resting surface with the geometry
and typography of the matching action size.

For Phase 13.4, use the subtle selection background with an accent-colored icon
and label, existing dimensions and radius, and semantic current-page indication.
Use hover, pressed and keyboard-focus feedback without a persistent accent notch. Desktop and condensed navigation use the same
inline glyph role and 1.75-unit stroke. In the case workspace use Folder for New case,
UserRound for the patient summary, ClipboardList for Case information, and the existing
capped specimen glyph for Specimens. These neutral decorative icons accompany the
existing labels. The Required fields legend uses 12 CSS px regular text at Comfortable
and sits at the inline end of the Case information heading row when space permits.
Production migration stays in its approved later phase.
The playground illustrates this treatment before production navigation migration.

Compact calendar period controls support typed and dropdown selection independently of
clinical date commitment. Optional date clearing keeps the calendar open on its current
period. Preserve field-specific bounds, accessible labels and current-period announcements.
Strict suggestion panels use compact wrapping rows, larger touch targets and internal
scrolling for keyboard navigation.

Phase 13.3B uses a uniform neutral one-pixel field border on writable surfaces.
Pointer focus strengthens the neutral border. Keyboard and validation-driven focus use one two-pixel boundary.
The semantic error color takes precedence in all invalid states. The exact appearance tokens are recorded in
the [interaction component guide](PHASE_13_INTERACTION_COMPONENTS.md#phase-133b-form-controls).
Use the compact action role for control values, choice labels and calendar days, and
the secondary role for weekdays and field help.

Calendar dates use DD.MM.YYYY entry, explicit disambiguation and a Monday-first
picker. The shared select-only combobox uses a placeholder and chevron. Searchable selectors
have an editable query and require explicit identity selection. Both use flat option panels,
a tinted committed selection with a checkmark, and an independent active option outline.
Selector panels use an elevated surface, a subtle decorative border and shadow,
and a 4 CSS px trigger gap. Month panels reserve width for full names and a checkmark.
Calendar period panels use thin neutral native scrollbars with single-line options.
The calendar alone supports backdrop dismissal. Clinical text
areas grow to a bounded size and preserve manual height in the editing context.
Native dialogs use responsive 390, 640 or 1040 px targets with an internally
scrollable body. See the [form component contract](PHASE_13_INTERACTION_COMPONENTS.md#phase-133b-form-controls).

In 13.3 the development-only playground uses the actual reusable production components
with synthetic examples across appearances, typography, spacing, buttons, icons,
fields, dates, dropdowns, tables, tabs, dialogs, focus, validation, read-only, empty,
loading and failure states, narrow layouts and enlarged type. Keep privileged operations,
clinical data and debug surfaces outside production. The owner accepted Phase 13.3B at `44d17d4`. Phase 13.3C remains pending owner review. The [feedback contract](PHASE_13_INTERACTION_COMPONENTS.md#phase-133c-feedback) defines Emerald completion checkmarks (`#16834A` in light appearances and `#4ADE80` in dark appearances), transient notifications, persistent inline recovery and contextual status. Ordinary saves preserve writable field styling and acknowledge the submitted edit snapshot. The existing notification lifecycle and amber warnings are retained.

## Forms and dates

Use persistent labels and accessible required and invalid semantics. Explain invalid values
when definitive, preserve partial entry and input after errors, and retain unavailable-
demographic exceptions and their recorded reasons. Keep backend validation authoritative.

Use the shared [calendar-date contract](ux-ui-guidelines.md#forms-and-calendar-dates).
Guided `DD.MM.YYYY` entry includes paste, segment navigation and replacement, selection,
arrows, Tab, Backspace and Delete, and a calendar with direct month/year navigation,
efficient decade access, bounds, selection and dismissal without mutation. Segment-defined
`2122007` yields `21.02.2007`. Ambiguous unsegmented input requires clarification.
Validate Gregorian dates, leap years, four-digit years and existing field restrictions.
Empty optional values differ from incomplete or invalid values. Serialize calendar dates
without timezone conversion. Preserve FHIR precision and separate laboratory-zone and
audit timestamp controls. Partial birth-date search affects search criteria only.

## Shell, navigation and responsive layout

The authenticated workspace uses one full-width top bar above a vertical sidebar and independently
scrolling workspace. The shell shares the neutral navigation surface across the top and left.
Clinical forms, dialogs, issued documents and the four theme palettes retain their own surfaces.

| Comfortable shell dimension | CSS px |
|---|---:|
| Sidebar, expanded / compact / intentionally hidden | 184 / 56 / 0 |
| Top bar / shell logo height / standard workspace padding | 40 / 26 / 24 |
| Navigation row / horizontal inset / vertical gap | 40 / 8 / 4 |
| Icon-to-label gap / selection radius | 12 / 6 |

Use the 18 px inline glyph and 1.75 stroke with the 14 px navigation type role. Show the current
destination with tint and accent foreground. Compact links retain their accessible names and use
the shared tooltips. Enabled navigation expands at 1024 CSS px and compacts below that width.
The persistent header toggle directly hides or restores navigation at every width and retains
focus. The existing per-user `sidebar_expanded` preference represents the two user-controlled
states, enabled and intentionally hidden. Hidden navigation occupies zero width. Responsive
changes cause no preference writes.

The expanded and hidden headers show the horizontal PD lockup for their actual surface and a
sidebar toggle. The compact header shows the PD monogram in the toggle slot. Pointer entry over
the compact rail or toggle and visible keyboard focus reveal the toggle. Coarse-pointer devices
have a visible control. The footer orders Settings, authenticated identity and Sign out. Account
security remains in Settings, and session warnings remain actionable independently of the sidebar.

Internal navigation uses **Home, Patients, Cases, Templates** according to effective access.
The legacy internal Reports overview opens Cases. Eligible external clinicians retain their
separate issued-report destination. Home owns recently opened cases.
Administration is capability-scoped. The active patient or report detail uses its parent navigation
state and an in-content breadcrumb. Clinical identity and existing report links remain intact.
Settings and Templates retain their modal workflows.

Home owns the future top-bar search integration under FD13-07 and Phase 13.8. Once an authorized
search contract exists, the Home control expands to a focused input with results directly below,
supports arrow and Enter navigation, closes on Escape or outside click, and starts empty on reopen.
The eventual Ctrl/Cmd+K shortcut is scoped to Home. Production exposes no search control or
shortcut until that contract exists.

The shell keeps `App` and the editor mounted during presentation changes. The existing guarded
History API remains authoritative for clinical navigation, save-before-transition, direct links
and working-copy recovery. The workspace owns page scrolling and restoration. Sticky session
and preference feedback stay within that scroll container. The fixed screen-reader notification
region stays inside the viewport. Native dialogs and shared tooltips retain their top-layer behavior. The shell does not change backend
authorization, clinical APIs, persistence contracts or report rendering.

The owner accepted the shell at `7b3bcd2`. Verify hidden and compact restoration, keyboard and touch
operation, reachable footer controls, all four appearances and continuous surfaces, direct links,
guarded navigation with unsaved edits, and 320 px reflow at increased text size. Review the
authenticated administration and issued-report workspaces separately from the clinical editor.

## Home and worklists

```text
                  Newly assigned     Recently opened
Sidebar + header  Slides ready       (narrow column)
                  Ready for review
```

Use compact tables, neutral separators and approximately 78/22 of usable workspace
width after sidebar, padding and gaps. Start with a 232–256 px recent column when space
permits and move it below queues if tables become constrained.

| Queue | Membership and guard |
|---|---|
| Newly assigned | Assigned cases awaiting the first successful meaningful saved report change. Opening, viewing, previewing, failed or unchanged saves and unrelated administration do not qualify. This indicates work started. It never certifies gross examination or adds a Gross complete button. Requires FD13-02. |
| Slides ready | Authorized staff record readiness per specimen. Group by case, disclose which specimens are ready and whether readiness is partial or complete. Distinguish unrecorded and pending. Exclude cases in completed review stages or finalized from the ordinary queue. Never infer readiness from creation, time, assignment, viewing, report content or lifecycle. Requires FD13-01/04. |
| Ready for review | Existing authoritative lifecycle. Remove finalized cases. A persisted clinical change resets a ready draft to Draft. Preserve authorized review, signing and issuance. |
| Recently opened | Existing per-user, bounded, permission-checked server history including clear-history. Keep it separate from task queues and investigate intermittent emptiness before changing persistence. |

No separate Pending queue. Older ongoing cases are found under My cases by received
date. Shared notes are sensitive, editable operational coordination from authorized
worklist and case context with space to read and edit the full note. They require
FD13-03 and remain separate from clinical narrative, urgent communication and
formal safety follow-up. Omit runtime controls for unavailable contracts.

## Patients and cases

| Table | Approved columns in order |
|---|---|
| Patients | Patient ID · Last name · First name · Date of birth · Sex · Number of cases · Most recent case date |
| Cases | Case ID · Patient name · Date received · Material/specimen summary · Assigned pathologist · Report status · Slide readiness · Shared notes |

Use canonical demographics and structured names, exact identifiers with namespaces and
leading zeros, and authorized case summaries without disclosing inaccessible cases.
Patient search is compact with progressively disclosed structured filters. Preserve exact
search and canonical registration, Unicode spelling, duplicate review, explicit distinct
confirmation, exceptions, optional contact fields and authorized external identifiers.
Register and correct patients in dialogs. Collapsed groups preserve entered data.
Patient records are compact read-only facts and case history with contextual authorized
correction and case creation. Retain correction reason, audit, identifier integrity and
active-draft synchronization.

[Cases](cases-registry.md) uses My cases, All cases and Unassigned views. The default order is
newest received first. Keep patient and material names readable. Use the assigned pathologist,
independent of authorship and signature. Status and assignment remain read-only. Slides and
Notes reserve their columns and show unavailable until FD13-01 and FD13-03 are approved and built.

Phase 13.5 uses Select patient followed by the existing New case dialog. The following
dedicated workspace design is deferred.

Case creation is a dedicated workspace with confirmed patient identity, case metadata,
applicable collection and receipt, referral/service, supplied clinical information and
specimen preparation and summary. Distinguish unsaved preparation from registered data.
Compact specimen add/edit dialogs support explicit **Add specimen** and **Add & next**
where appropriate, with fresh clinical fields and the next valid label from existing
allocation rules. Preserve canonical UUIDs, order, relationships, correction and
validation. Investigate preservation presentation against recorded data and available
choices before changing the control.

## Clinical editor, revisions and history

Keep compact patient and case context near the top and current identifiers visible.
Show read-only labels and values with dedicated authorized corrections. Use a compact
upper action area for Preview, History and appropriate contextual actions. Preserve the
section hierarchy **Diagnosis → Clinical information → specimen-specific findings →
Comments**, including specimen-specific optional Immunohistochemistry, Special stains
and Molecular studies.

Content-sized horizontal tabs use recorded identifiers and accessible full names.
A selected underline and a compact identity heading orient the writer. Writing fields stay neutral. Use UUIDs for routing and operations. Selecting
another specimen preserves unsaved text, form contributions and clinical ownership.

Narrative controls preserve a small native bottom-right vertical resize affordance,
appropriate growth and manual height retention, caret/selection and predictable scroll.
Provide an alternate accessible resize interaction without intrusive plus/minus controls.
When editing, place the contextual toolbar in reserved label-row space or another
stable location. Keep it available on toolbar focus. Approved actions are undo, redo,
bullets, numbering, bold, italic and underline. Continue lists on Enter and end on an
empty item. Support familiar safe shortcuts only in comparable narrative fields.
Formatting requires FD13-08. Names, identifiers, dates and structured values remain
ordinary inputs.

The sticky footer shows authoritative save feedback on the left and permitted routine
and clinical actions on the right, consistently in drafts and revisions. Distinguish
unsaved, saving, saved, failure, conflict/uncertain and lease-restricted/read-only states.
Preserve autosave, retry, reconciliation and recovery. Keep focused fields, errors and
last report lines visible beneath or above the footer at narrow widths and large text.

Amendments use the usual editor with an unmistakable revision context and the exact
approved baseline. Preserve predecessor, reason/impact, correction rules and retained
supplementary findings. Addenda use a dedicated editable **report-level** supplementary
section inside the editor. Prior reports and addenda stay read-only, and specimen tabs
remain for consultation. Tab switches never alter addendum ownership. Keep authorization,
issuance and notification obligations. History retains filters, before/after, exact
version access and prominent urgent warnings. Opening or closing history and preview
preserves draft and lease. Distinguish safety warning communication from notification
of issued corrections.

## Templates, settings and administration

Templates becomes a compact searchable filterable table with authoritative names,
types, applicability, organ/system and versions where available. Preserve definition and
archive identities, clinical review and licensing, validation, deterministic generation,
editable preview, explicit insert/replace/append, confirmed contributions and isolation.
Section dialogs show current specimen and section and keep Available elements internally
bounded so generated text remains reachable. Graphical authoring/publication stays
outside Phase 13. No inert creation or publishing controls.

Settings groups Account, Appearance, Keyboard shortcuts and Security where supported.
Show four recognizable previews and reading-size preview, applying selected appearance
live without reload or workspace remount. Default theme, first paint, system-following,
per-user persistence, sidebar state, failures and account switching require FD13-06.
An OS setting never silently overrides an explicit choice.

Administration uses compact aligned forms, tables and contextual actions. Preserve
user/role management, invitations/recovery, activation/deactivation, fresh authentication,
laboratory profile/preferences, referral directories, audit and scoped development
maintenance. Separate technical administration and clinical authority. FHIR provisioning
remains owner CLI work. Track Phase 10 profile, referral, preferences and navigation
issues in the [UX backlog](PHASE_13_UX_BACKLOG.md).

## Protected boundaries and verification

Preserve PostgreSQL relational canonical data and lossless JSON drafts, patient→case
→permanent report, case→specimens, report→draft/versions and exact specimen findings
ownership. Keep UUIDs, business identifiers, numbering, relationships and issued
snapshots. Reuse typed React/Vite modules with centralized tokens and scoped migration.
Guard authorization, CSRF, session/Keycloak/MFA and fresh authentication, actual actor
attribution, stale-response cancellation, edit leases and transactional saves, and exact
version rechecks on preview and print. Development override remains off by default,
synthetic, explicitly enabled, loopback-only and rejected in production. Keep clinical
content, credentials and drafts outside preference storage, URLs, telemetry and diagnostic
logs. Use synthetic fixtures, local fonts and local assets.

Use bounded authorized server sorting/filtering and summary queries, preserve pagination
and avoid leaking counts. Prevent N+1 and unrelated requests on local appearance and
layout changes. Measure requests, renders, serialization and task times with realistic
volumes before introducing heavy abstractions, caching or virtualization. Keep legacy
aliases scoped and remove them only after their last consumer and regression verification.

13.9 owns A4 portrait and print design. Preserve configured laboratory identity,
historical letterhead, canonical data, report/specimen hierarchy, long narratives,
pagination, NON-FINAL, clinical warnings, amendments/addenda, supersession, recorded
signatory/timestamps and exact version selection. Keep the independent FHIR contract
and immutable clinical meaning. Print presentation has its own owner approval.

| Surface | Required acceptance evidence |
|---|---|
| Theme and primitives | Compare all four appearances and accepted references for type, density, icon alignment, states, neutral/accent balance, long values and scaling. Check first paint, per-user boundaries and no workspace remount. |
| Navigation and tables | Verify authorized destinations, direct/history links, dirty guards, list state, no unauthorized counts and no control duplication. Test sort, pagination, keyboard row actions, narrow reflow and contained overflow. |
| Forms and editor | Verify dates and duplicate review, draft recovery and failure states, UUID isolation, canonical allocation, explicit template updates, lease/assignment, acknowledgement and no premature success. |
| Lifecycle, administration and output | Verify role gates, fresh MFA, current/exact historical views, immutable issuance, warnings and revision follow-up, preview and PDF isolation, audit attribution, and protected FHIR behavior. |
| Accessibility | Target WCAG 2.2 AA with semantic native controls, names, focus order and restoration, unobscured focus, keyboard menus/tabs/comboboxes, error association and meaningful announcements. Check contrast on actual pairs, zoom, reflow, touch, reduced motion and non-hover/non-drag alternatives. Use automated checks and manual screen-reader and keyboard review. |

Use deterministic synthetic captures and behavior-oriented tests without weakening
existing assertions. Obtain owner visual acceptance by component/page milestone.
The [13.1B verification](PHASE_13_VISUAL_BASELINE.md#executed-checks-and-reproduction)
records the 136 passing browser cases, reflow failure, one fixture-suite skip, four
passing captures, 188 passing backend cases and one demo skip, live browser persistence,
and A4/long-narrative PDF checks. It is baseline evidence, with broader accessibility,
performance, live MFA and role combinations still requiring verification.

## Milestone gates

| Milestone | Scope and handoff |
|---|---|
| 13.1C | Approved specifications, dependency contracts to approve and owner backlog. Documentation only. |
| 13.2 | Semantic theme roles, typography and approved preference contract. |
| 13.3 | Reusable controls, shared calendar and owner-reviewed development playground. |
| 13.4 | Guarded shell and navigation consolidation. No invented operational data. |
| 13.5 | Approved representative page with visual and protected-behavior parity. |
| 13.6 | Clinical migration with separately approved operational prerequisites before enabling dependent queues or notes. |
| 13.7 | Administrative migration under existing role and fresh-authentication boundaries. |
| 13.8 | Advanced workflow/search and separately approved narrative-formatting contract. |
| 13.9 | Approved print redesign and any explicitly approved formatting output integration. |
| 13.10 | Full role, accessibility, responsive, regression and document acceptance. |
| 13.11 | Consolidation after usage inventory and parity checks. |

Scope approval is required at each gate. The approved visual direction and sequence
are settled. Ask only for genuinely open implementation decisions identified here
and in the dependency register.

## Cases reference page refinement (13.5A)

Preserve the owner-reviewed 13.5 shell and eight-column registry at `6478040`. Center the
heading and New case on one row, with space-4 before views and space-3 before search.
Accent links underline on hover or keyboard focus. A chevron expands specimen details.
Use the shared inline status icon and full label without a box. Draft uses secondary text,
in progress uses blue, review and work on revisions use amber, completed and finalized
use emerald, amended and appended use violet and cancelled uses error red. Withheld or
unknown status carries no implied lifecycle state. Other workspaces retain their badges.
Follow the [Cases interaction rules](cases-registry.md) for compact filters, bounds and
window counts. Implementation awaits owner acceptance.


## Phase 13.6A report editor workspace

**Owner accepted at `99230e2`.** The owner accepted all of Phase 13.5, including
the final date-filter layout at `b04d67e530eb6ca4db318c99c4356749a4a31e38`.
The Phase 13.6A visual reference is the owner-supplied
`docs/design/approved-references/ui-components/example-layout-report-editor.png`.
Its illustrative dimensions and colors yield to the approved tokens and shared controls.

- **Header.** The owner-approved correction puts the guarded Cases breadcrumb, page-level
  Report editor title, accession, lifecycle status and contextual controls in the application
  top bar. The separate report heading and action region is removed. The bar uses the 40 CSS px
  shell baseline at the default reading size and reflows when space is constrained. Conditional
  report actions share the native More popover. Patient & case is a labeled toggle.
- **Navigation.** The approved editor monogram is the navigation toggle. Hover and keyboard
  focus reveal its sidebar icon in the same position. Touch shows the icon immediately. Initial
  editor entry, direct report URLs and refresh hide the shell rail. The existing editor-session
  override remains local. The saved preference resumes after successful navigation away.
- **Writing and context.** The writing area uses compact playground controls and spacing.
  Assignment values use the same semantic typography as patient and case values. The integrated
  right sidebar scrolls independently and is bounded to 27.75% of the workspace and 15 rem, or
  240 CSS px at the default root size. Below the existing 54 rem workspace threshold, the same
  context groups wrap above the writing fields and share their scroll region. Clinical fields
  remain available while context is open. The editor-session choice and writing focus carry
  across layout changes. When collapsed, patient name, identifier and birth date remain available
  in the top bar or its identity disclosure. Patient navigation, correction and assignment use
  existing guarded handlers.
- **Footer and warnings.** The existing sticky footer keeps its measured scroll clearance,
  authoritative save state and lifecycle actions. The bounded writing and context regions
  share the space between the rendered header and footer. Synthetic data only appears in
  the editor header. Storage risks, recovery, lease, concurrency and clinical warnings keep
  their existing paths.
- **Clinical fields.** Existing section order, specimen context, template handoff and text
  ownership are preserved. The editable field outlines and its label gains emphasis while focus
  is within the field, including its template action. Native textarea growth and manually set
  height remain in use. Changing available width triggers the existing resize measurement.

### Integrated formatting toolbar

The owner approved an integrated active-field toolbar for bold, italic, underline, lists,
undo and redo. Functional formatting remains pending under [FD13-08](PHASE_13_FUNCTIONAL_DEPENDENCIES.md).
The [editor model](../frontend/src/report.ts) and [draft serializer](../frontend/src/draftSerialization.ts)
store plain strings. Template replacement and [backend draft validation](../pathodesk/drafts.py)
use exact UTF-16 offsets and check the inserted text. A lossless design needs an approved
representation and range semantics for drafts, history, immutable snapshots, browser and
plain-text previews, print/export, and FHIR. It also needs selection, clipboard and undo rules
across formatting, template insertion and autosave. The editor continues to use native textareas.


### Verification

The compact-layout correction passed 19 focused Playwright regressions with synthetic fixtures.
They covered the single 40 CSS px top bar, navigation and guarded report transitions, mouse,
keyboard and touch toggling, overflow focus and revision actions, context width and independent
scrolling, the four appearances and reading presets, native textarea resizing, and footer
clearance. Clinical checks covered read-only access, editing recovery, save shortcut and request
count, review, signing and authorized version history. TypeScript, the production build and Git
whitespace checks passed. The build retains the existing bundle-size and Lucide module-directive
warnings. The correction affects frontend presentation and keyboard scope. API, storage,
clinical serialization and FHIR contracts remain intact.

The context-panel correction passed ten targeted Playwright checks, including a focused
rerun after allowing for subpixel differences in browser width measurements. Coverage
included assigned and unassigned values, all four reading sizes, the 240 CSS px width
ceiling, independent desktop scrolling, horizontal group wrapping and shared narrow
scrolling, focus and selection through resizing, guarded navigation, and clinical save,
review and signing controls. TypeScript, the production build and Git whitespace checks
passed with the existing Vite warnings.

## Phase 13.6B specimen navigation and workspace identity

**Implemented, awaiting owner acceptance.** The report editor uses a single horizontal
list of pressed-state buttons. Each shows the recorded identifier before the name.
Left and Right cycle through specimens. Home and End select the first and last. Tab,
Enter and Space retain native button behavior. A selected underline complements the
semantic foreground and selection surface. Add specimen follows the list and stays
reachable independently of strip scrolling.

The available writing width sets the tab limit at 20rem or 13rem below 54rem.
Below 32rem, identifiers remain and names move to accessible labels and shared
tooltips. Very long identifiers can ellipsize in the strip and wrap in full above the
writing fields. Selection and resizing adjust horizontal scroll within the strip only.
The heading uses the specimen name, type and preservation when available. Individual
specimen colors, sticky navigation and a continuous colored boundary remain deferred.

The chevron shows or hides metadata inline. Switching specimens closes details.
Registration and correction use their existing dialogs. Review warnings and
acknowledgment remain outside the disclosure. Structured validation can reveal the
affected details when returning to the editor. The contextual actions beside the
heading target the selected UUID and retain confirmation and removal undo.
Read-only users can inspect details. No disclosure state enters saved records.

Diagnosis, Clinical information and Comments stay report-wide. Gross, microscopic
and optional findings remain specimen-owned. Template triggers stay in the individual
field headings. Textareas, optional controls, save operations and document output
retain their existing contracts.

### Phase 13.6B verification

All 116 targeted Playwright tests passed, including insertion from all 52 templates.
A synthetic 20-specimen draft exercised widths of 400, 768, 1024, 1440 and 1920 CSS px,
all four appearances and reading sizes, sidebar and context changes, keyboard navigation,
overflow containment and stable selection geometry. Browser fixtures checked reordering,
two-specimen autosave and reopening, read-only inspection, validation focus, review,
reset, removal, undo and template isolation. Field-specific validation focus depends
on an identifiable specimen and structured metadata error. Unmapped errors retain
the normal error presentation.

Three disposable PostgreSQL tests passed, including restricted-login browser persistence,
editing access and handover, and account scoping. No disposable test schemas remained.
TypeScript, Vite and Git whitespace checks passed. The existing bundle-size and Lucide
directive warnings remain. Owner visual acceptance is pending.
