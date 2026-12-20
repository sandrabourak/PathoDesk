# PathoDesk UX/UI design and engineering guidelines

**Visual simplicity. Functional sophistication.**

**An interface that is quiet until it has something important to say.**

Use these guidelines for future interface work. Phase 13 can materially redesign layouts,
navigation, interaction patterns, components, styling and printed appearance. The
[project requirements](requirements.md) govern clinical and technical behavior, and the
[brand guidelines](../BRAND_GUIDELINES.md) govern the current visual identity. This
preparation records standards and the existing architecture. Phase 13 implementation has
yet to begin.

## Protected workflows and boundaries

Preserve authentication, authorization and role restrictions, canonical patient–case–specimen–report
relationships, database integrity, audit attribution, clinical content, report lifecycle, issued
versions and amendments, and FHIR interoperability. Keep API contracts and backend validation
authoritative. Identify any proposed change to these boundaries explicitly before implementing it.

Keep editable drafts and immutable issued reports visually distinguishable. Preserve unsaved work,
draft recovery, lease and conflict handling, and explicit confirmation for consequential actions.
Template-generated text remains editable and enters the report through explicit user action.
Interface defaults may guide navigation and administrative entry. Clinical findings, diagnoses and
missing facts require an authoritative source or explicit user input.

## Baseline before Phase 13

| Area | Existing implementation and foundation to reuse | Question or inconsistency to evaluate |
|---|---|---|
| Application | React 19 and TypeScript with Vite. [App.tsx](../frontend/src/App.tsx) coordinates workspace and editor flows. Dedicated patient, administration, authentication, template, specimen, report revision and history components own parts of the UI. | Review where page composition can be separated from session, draft and navigation orchestration without duplicating state. |
| Navigation | [navigation.ts](../frontend/src/navigation.ts) uses the History API for destinations and back/forward handling. [App.tsx](../frontend/src/App.tsx) coordinates workspace transitions. [RecentReports.tsx](../frontend/src/RecentReports.tsx) supports recent-work access. | Decide which workspace, filter, selection and scroll state should survive navigation or direct links. Verify unsaved-change and role-sensitive transitions. |
| Shared controls and styling | [ui.tsx](../frontend/src/ui.tsx) provides `Field`, `Modal`, `Icon`, error text and a decision dialog. [Logo.tsx](../frontend/src/Logo.tsx), [styles.css](../frontend/src/styles.css) and the brand guide supply shared branding, local Atkinson Hyperlegible Next and CSS tokens. | Review consistent ownership for buttons, menus, tooltips, list patterns, focus and loading states. Shared field wrappers coexist with controls implemented in individual workflows. |
| Forms and dates | [PatientBirthDate.tsx](../frontend/src/PatientBirthDate.tsx) and [patientRegistration.ts](../frontend/src/patientRegistration.ts) provide a specialized birth-date path. [App.tsx](../frontend/src/App.tsx) includes native date controls and [ReportRevision.tsx](../frontend/src/ReportRevision.tsx) handles a laboratory-zone timestamp workflow. Forms combine native constraints with workflow checks and backend validation. | Define one calendar-date interaction and error contract. Separately review timestamp formatting and timezone display across revision, audit and preview surfaces. |
| Report editing | [report.ts](../frontend/src/report.ts), [draftSerialization.ts](../frontend/src/draftSerialization.ts), [persistence.ts](../frontend/src/persistence.ts) and [TemplateDialog.tsx](../frontend/src/TemplateDialog.tsx) support draft state, serialization, persistence and editable template contributions. | Review editor density, navigation and action placement while preserving specimen context, contribution ownership, conflict handling and user-authored text. |
| Preview and export | [ReportPreview.tsx](../frontend/src/ReportPreview.tsx) renders browser preview and invokes printing. [reportDocument.css](../frontend/src/reportDocument.css) contains print-specific styles. [reporting.py](../pathodesk/reporting.py) provides backend plain-text rendering. Issued browser preview loads the authorized version, and FHIR document exchange follows its own [export contract](fhir-r4-export.md). | Review the relationship between editor, preview and print typography. Decide which presentation tokens can be shared and which belong to print. Test pagination and visual fidelity independently of editor appearance. |
| Integration and verification | [api.ts](../frontend/src/api.ts) handles browser API requests and CSRF headers. Persistence and the API enforce server-side workflow rules. [Playwright](../frontend/playwright.config.ts) supports browser fixtures and a disposable live backend. The [browser suite](../frontend/tests) covers navigation, accessibility-related presentation, editor flows, report documents, authentication and live persistence. | Set a manual accessibility and usability baseline alongside automated tests. The repository inspection establishes implementation structure, with no conformance or usability certification. |

## Interaction, accessibility and navigation

- Give equivalent actions consistent labels, appearance, placement, feedback and keyboard behavior. Prefer familiar browser and operating-system conventions. Keep frequent actions near the content they affect. Remove redundant steps only after checking their clinical or security purpose.
- Aim for approximately 32–40 CSS pixels for ordinary desktop hit targets and 44 CSS pixels for touch. Keep adjacent targets separated and destructive actions away from routine actions. Prevent overlapping or nested click targets, duplicate submissions and layout changes on hover.
- Keep toolbars and navigation spatially stable. Reserve space for expected asynchronous content and preserve useful focus, input selection and scroll position. Avoid moving a target while the user is about to activate it.
- Keep patient, case and relevant specimen identity visible during clinical work. Show current context automatically, supporting facts inline, brief help on focus or hover, extensive secondary information on demand, and exceptional warnings where attention is needed.
- Prefer recognizable choices, clearly distinguished search results and authorized recent records. Use autocomplete where it reduces effort. Keep frequent actions visible and progressively disclose secondary options. Explain unavailable actions when it helps users proceed.
- Use familiar icons, accessible names and tooltips available on both pointer hover and keyboard focus. Use visible text for ambiguous or consequential actions. Provide a discoverable shortcut reference, document shortcuts where they apply and avoid conflicts with browser or OS shortcuts. Irreversible clinical actions require more than a single keystroke.
- Treat global navigation, contextual record links, local tabs, breadcrumbs, search and recent records as a coherent system. Preserve applicable sorting, filters, pagination and scroll state on return. Support direct links and browser history while protecting unsaved work. Future search or shortcut surfaces must honor existing privacy, permissions and audit obligations.
- Give pending, successful, invalid and failed actions immediate, proportionate feedback. Prefer unobtrusive save status. Announce appropriate updates to assistive technology and offer a concrete recovery action. Show persistence, authorization or signing success only after authoritative confirmation. Retain editable input after recoverable errors and use undo where the operation is reversible.
- Target [WCAG 2.2 AA](https://www.w3.org/TR/WCAG22/). Build semantic controls with complete keyboard operation, logical focus order, visible focus that remains unobscured, screen-reader support, accessible error and status announcements, and sufficient text and control contrast. Use labels or symbols alongside semantic color. Verify browser zoom, text scaling, reflow and reduced motion. Provide alternatives to hover-only content and drag-only interactions.

## Visual system and reusable components

Use calm, neutral working surfaces and reserve brand accents for interaction and semantic colors
for meaningful states. Favor compact, readable layouts and clear grouping. Use tables or structured
lists when they improve scanning. Build hierarchy through type, alignment and proportion. Keep
gradients, glass effects, oversized headings, nested cards, heavy shadows, exaggerated rounding,
decorative banners and unactionable statistics out of routine workspaces. Use motion only for
orientation or useful feedback. Keep repeated work responsive.

Centralize tokens for color roles, typography, spacing, borders, radii, elevation, icon sizes,
control dimensions, focus, interaction states and motion. Define typography roles for headings,
labels, supporting information, clinical narrative and tabular numbers, including appropriate
families, fallbacks, sizes, weights and line heights. Use the existing brand and approved logo assets
while evaluating any future brand revision separately.

Develop shared implementations for buttons, icon buttons, tooltips, input and validation patterns,
dates, selects and autocomplete, dialogs, contextual menus, tables and record lists, tabs, status,
notifications, loading, empty and error states, and navigation and page layouts. Evaluate existing
primitives before standardizing new ones. Any proposed library requires an accessibility,
maintenance, compatibility, security and licensing review.

## Forms and calendar dates

Use the [Phase 13.3B shared form controls](PHASE_13_INTERACTION_COMPONENTS.md#phase-133b-form-controls).
Give required labels an accent asterisk and form-level legend. Use quieter
optional labels and keep entered text readable. Allow users to complete values
before validating, then report a nonempty invalid value on blur. Submission
reveals missing requirements and moves focus to the first invalid field.

Use persistent labels, explicit required or optional status, input modes appropriate to the
data, and a logical tab order. Support normal typing, selection, pasting and corrections.
Allow partial values during editing. Give timely contextual feedback for definitively invalid
values. Preserve entries after failure and avoid redundant input, hidden truncation or
reinterpretation. Leave authoritative validation at the backend.

Phase 13 should establish one accessible calendar-date component for applicable fields.
Display dates as `DD.MM.YYYY`. Keep display and serialization independent. Preserve established
ISO 8601 and FHIR values, including precision. A date-only value is a calendar date, with no
timezone conversion. Timestamp controls keep their own time, timezone and precision semantics.

- Support numeric typing, separators and unambiguous zero-padding, segment and full-field selection,
  Tab and Shift+Tab, appropriate arrow keys, Backspace and Delete, copy/paste and correction of existing dates.
- For an unsegmented value, use only a uniquely valid split. Keep any ambiguity visible and ask for
  clarification. Do not silently expand a two-digit year. Validate four-digit years in the supported
  range, actual Gregorian dates, leap years and applicable chronology. Reject incomplete dates on submit.
- Provide an accessible integrated calendar with direct month and year selection or entry, efficient decade
  navigation, keyboard interaction, selected-date indication, field-specific bounds, synchronization with
  typing, optional date clearing, and dismissal that preserves the current entry.
- Apply existing field rules, including a non-future date of birth and applicable collection, receipt and
  reporting chronology. Distinguish an optional empty value from an invalid or incomplete entry.

| Input | Expected behavior |
|---|---|
| `21022007`, `21.2.2007`, `21.02.2007` | `21.02.2007` |
| `1.2.2007`, `01.02.2007` | `01.02.2007` |
| `2122007` with day `21` and month `2` established by segment entry | `21.02.2007` |
| Unsegmented `2122007` or `1122007` | Ask for clarification. The first can mean 21 February or 2 December. The second can mean 11 February or 1 December. |
| `32.01.2007`, `21.13.2007`, `31.04.2007`, `29.02.2025`, `00.02.2007`, `21.00.2007` | Invalid. Preserve the editable input and explain the error. |

## Verification and open decisions

Test synthetic clinical workflows across routine tasks, permissions, errors, interruptions
and recovery. Measure task completion, unnecessary steps, elapsed time, misclicks, navigation
errors and context recognition. Exercise keyboard-only and screen-reader workflows, zoom,
visual consistency, small viewports, delayed and failed requests, and continuity of unsaved work.
Measure network and render performance where the changes affect them. Use stable local loading
indicators and keep unrelated controls usable. Assess tables with realistic volumes and verify
preview and printed output with realistic specimen counts and clinical text lengths.

Use Playwright to protect navigation, validation, focus, draft and document behavior. Manual
clinical usability and accessibility reviews complement automated coverage. Use exclusively
synthetic records for both.

The [brand guidelines](../BRAND_GUIDELINES.md#approved-phase-13-appearance-direction) record
the approved appearance direction and baseline palette. The
[technical baseline](PHASE_13_BASELINE.md) maps the current implementation and migration risks.
The [visual baseline](PHASE_13_VISUAL_BASELINE.md) indexes the approved references and
representative current workspaces.
The [approved Phase 13 specification](PHASE_13_DESIGN_SPECIFICATION.md) governs shell,
component and workflow decisions specific to the redesign. Use its dependency register
for implementation decisions still open and its linked backlog for owner observations,
including the Phase 10 findings. The template builder remains separately scoped.
