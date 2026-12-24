# Phase 13.3A — Shared interaction components

## Local playground

From the repository root, use the existing frontend installation.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

Open [the component playground](http://127.0.0.1:5173/component-playground). If the regular development Vite server already owns port 5173, use its existing route. PostgreSQL and Keycloak are unnecessary for playground review. Use the appearance and reading-size selectors, then try **Narrow preview**, keyboard focus, a pending save, the icon gallery and the native example dialog. In the example dialog, hover over Close dialog, then press Escape once to dismiss the tooltip and again to close the dialog.

Toggle **Case workspace** for the synthetic composition based on the approved case-creation reference. It uses shared buttons, fields, tokens, icons and branding. Sidebar navigation labels represent the composition. The sidebar, synthetic patient switch, specimen editor, and case form operate locally. **Narrow preview** keeps the specimen table in a dedicated scroll container when necessary. Return to the gallery to try **Simulate save failure**.

Vite's development middleware serves a separate entry that mounts the shared components without the authenticated application. The entry uses synthetic, in-memory state and has no clinical or preference API integration. The production build starts from the regular application entry and excludes the demonstration modules. A production SPA fallback may serve the usual authenticated application HTML for the playground path.

## Components and tokens

- `frontend/src/actions.tsx` includes the native `Button`, named `IconButton` and `ShortcutLabel`. It defaults to `type="button"` and forwards native button attributes and refs. Use **primary**, **secondary**, **ghost**, **outlined** or **destructive**, with standard or compact size. Preserve visible labels for consequential actions and use anchors for navigation.
- `frontend/src/icons.tsx` contains the typed runtime icon registry. Replace a glyph at its existing key so every consumer inherits the change. Use the common 24-unit view box, rounded 1.75-unit strokes and `currentColor`. Standalone, labelled action and small contextual glyphs resolve to 22, 18 and 16 CSS px at Comfortable. The capped specimen container and its internal plus are restored from the 13.3A design and share the same stroke and size roles. The gallery and editor use the same component. Numeric overrides retain their nominal sizes at Comfortable and scale with browser zoom and reading-size adjustments.
- `frontend/src/playground/iconCatalogue.ts` groups the approved glyphs by use. It references the runtime registry for existing actions and holds preview-only glyphs separately so production excludes them. When introducing a new runtime action, move its glyph into the runtime registry and reference that entry from the catalogue. Labels carry meaning where glyphs are shared, including Draft and Report, Patients and Users, and Templates and Audit log.
- `actions.css` consumes shared roles for color, spacing, focus and type. Use the contextual variant for specific supporting actions. It uses a semantic accent foreground for the label and icon, a transparent resting surface and border, and the same geometry, hover, pressed, focus and availability behavior as a matching-size shared action. The contextual foreground resolves to the current accent in all four palettes and can be set independently of primary fill. Ordinary secondary actions retain their neutral treatment. Pending state keeps dimensions and focus stable and blocks activation. The caller still owns pending state and must retain its domain and server guards. For native disabled controls, provide any needed explanation as adjacent text and associate it through `aria-describedby`.

The standard text and icon actions have a 34 CSS px minimum at Comfortable. Compact contextual actions use 30 CSS px. The future dense table token reserves 32 CSS px. Shared actions retain at least 44 × 44 CSS px on coarse pointers. Flexible padding and minimums allow enlarged text to wrap. General form-control sizing is independent.

The gallery places equivalent actions in one standard-size row and demonstrates Compact separately. Ordinary actions use weight 400, primary and destructive actions use 500, and page headings use 600. The workspace composition uses 500 for section headings and patient identifiers. Atkinson Hyperlegible Next and the four reading scales remain in use. Compact case fields opt into a 32 CSS px minimum independently of buttons.

At Comfortable, use 8 px from icon to label and between related controls, 6 px from field label to input, 4 px from input to helper text, 8–12 px from section heading to content, 12 px between separate fields, 16–24 px between sections and 24 px standard workspace padding. Shared action corners are 6 px.

The official `lucide-react` package is pinned at `1.94.0`. It supports React 19 and adds no regular package dependencies. Icons are bundled locally. The complete package notice includes ISC and MIT notices for Feather-derived glyphs, and is copied into the build with other public assets. [Lucide package](https://www.npmjs.com/package/lucide-react/v/1.94.0) · [Bundled notice](../frontend/public/lucide-LICENSE.txt)

The development entry, demonstrations and preview-only catalogue are excluded from the production build.

## Tooltip and shortcut contracts

An ordinary labelled button has no tooltip. With an available registered binding, a labelled button shows the shortcut only. An icon-only button has an accessible name from its required `label` and shows that name with the shortcut when available. Supply `tooltipContext` for concise, genuinely supplementary information. Disabled and pending actions suppress shortcut advertising. Tooltip content is noninteractive and free of patient details.

A native manual popover places the tooltip in the top layer and keeps theme inheritance within a native dialog. It opens after 380 ms on pointer hover and immediately on keyboard-visible focus. An open tooltip tracks scroll and viewport position. Hover can move into the bubble. Activation, focus exit, Escape and teardown dismiss it. Escape consumed by an open tooltip leaves an underlying dialog open.

`frontend/src/shortcuts.ts` defines production bindings and registers live handlers in the owning workspace. To add a shortcut, define its stable ID, label and key, then register the existing guarded handler and a live availability check under its owning element. Pass the same definition to the action that advertises it. Supply the actual action to the button as well. The shared document listener handles only registered, available scopes, and ignores composition, extra modifiers and repeated activation. A modal prevents handling in background scopes.

The only production binding in 13.3A is **Ctrl+S** on Windows and Linux or **Cmd+S** on macOS, for Save draft and Save for this session. It uses the button's existing save route, revision, lease, permission and recovery guards. The browser's default is suppressed when PathoDesk handles the shortcut. It can operate from editable report fields while the action is available. The playground binding affects only the local Save example demonstration. Native editing commands remain available. Formatting, application search, structured undo and the full shortcuts settings page remain deferred.

The save action uses Save, LoaderCircle and Check for ready, pending and confirmed feedback. The text presentations reserve the same space. Pending preserves the accent, blocks duplicate activation and exposes `aria-busy`. Reduced-motion mode keeps the loader static. The editor only acknowledges a successful manual save for the current report and edit epoch, then returns to the ordinary control. Its authoritative saved notice and recovery paths remain in place. Failure restores Save and leaves error handling with the existing operation.

The editor uses the shared save button and template triggers. The existing native Modal uses the shared close control. Form controls, dialog redesign, tables and status components remain in the later 13.3 checkpoints.

## Verification

### Phase 13.3B form controls

Open the playground and select **Form controls**. Submit the empty form to see inline errors and focus land on the first invalid field. Try the select-only service control, institution search and calendar. The synthetic registration dialog demonstrates nested Escape, cancellation and retention of unconfirmed values. **Case workspace** shows the same controls in the approved composition.

- `Field` associates its persistent label, helper text and error with the control. Optional labels use the secondary foreground at weight 400. Required labels use primary text at weight 500 and an accent asterisk. `RequiredLegend` can explain an existing exception. Field presentation leaves domain rules and submission with the feature.
- Standard desktop fields use a 34 CSS px minimum with a 32 px compact case variant, 6 px corners, a 4?6 px label gap, and a 4 px helper gap. Coarse-pointer editable controls use a 44 px minimum target. All sides share one neutral 1 CSS px border without elevation. Pointer-focused fields retain a stronger neutral border while typing or after the pointer leaves. Keyboard and validation-driven focus use a single inset 2 CSS px boundary. Invalid fields use the error color for every interaction state and keep their associated description. Forced-colors mode uses the system highlight for keyboard focus.
- `ResizableTextarea` grows to a configurable line limit and preserves native vertical resizing. Manually resized heights stay with their editing context during the mounted editing session. The report editor uses two to four initial lines by section and four for addendum findings. The browser retains text editing and selection.
- `CalendarField` keeps editable text separate from the Gregorian date parser. It accepts explicit day/month separators and ISO paste, offers full dates for ambiguous compact input, uses a Monday-first calendar and serializes canonical `YYYY-MM-DD` strings through existing feature owners. The calendar uses bounded previous and next navigation, direct month and year entry and arrow-key day movement. Birth-date registration and correction use an adapter that supplies the existing future-date rule and demographic exception behavior.
- `StandardSelect` is a button-based select-only combobox with a trailing chevron. It supports explicit commitment, keyboard navigation and type-ahead. Its form proxy stays outside the tab order and accessibility tree. It supplies the selected ID to FormData and native required validation, then directs validation focus to the visible trigger. Uncontrolled values reset to their default and controlled values remain caller-owned. `SearchSelect` keeps the leading search icon and preserves the separate query, active option and committed ID. Both use a shared top-layer listbox and option presentation with neutral hover, tinted selection and a trailing checkmark. The active option has its own outline. Legacy native selects outside this checkpoint retain their present contracts.
- Native `Modal` supports small (390 px), medium (640 px) and large (1040 px) widths bounded by the viewport. Existing specialized dialog classes remain supported. Sized dialogs keep the header and footer available while the body scrolls. Ownership of Cancel, Save and destructive decisions stays with the caller. Calendar selection is a nested native dialog, so Escape dismisses it before the editing dialog.

The playground retains save-failure input recovery. The Phase 13.3C feedback example uses the same simulated save to demonstrate persistent error and recovery.

#### Owner review corrections

- The compact calendar uses editable Month and Year comboboxes. Month accepts 1?12, full names and unambiguous prefixes. Year accepts four digits and offers a bounded, scrollable list. Changing the period leaves the underlying date unchanged. Selecting a valid day commits and closes. Clearing an optional date commits the clear immediately and keeps the displayed period and calendar open.
- Date bounds follow the individual field. The synthetic birth, collection and case receipt examples use 20 December 2026 as their local reference. Calendar navigation can clamp its cursor to a permitted date. Manually entered or selected clinical dates still require validation.
- The synthetic registration form uses the same conservative first- and last-name formatting as production. Formatting happens on blur or submit and preserves intentional casing and existing names.
- Strict selector rows use compact desktop spacing and larger coarse-pointer targets. Results wrap and scroll within a bounded panel. Moving the active option scrolls the panel independently of the surrounding form.
- At narrow container widths, the case preview condenses navigation into a single icon row with accessible names, shared tooltips and current-location semantics. The row can scroll internally at extreme widths. This treatment is approved for the Phase 13.4 shell.
- Uniform field colors in resting / hover / pointer focus order are `#8E8E96` / `#73737C` / `#45454D` in light appearances, `#6E7889` / `#8792A5` / `#B5BDCB` in Hematoxylin Dark, and `#6F7078` / `#898A93` / `#B5B6BF` in Eosin Dark. The lowest resting contrast against checked editable, secondary and dialog surfaces is 3.04:1, 3.02:1 and 3.03:1 respectively. Invalid borders use `#8D2939` in light appearances and `#FFC0C9` in dark appearances, with the same single color on the 2 px keyboard or validation boundary. The laboratory number field paints the indicator on its shared wrapper.
- The elevated selector panel sits 4 CSS px above or below the trigger, aligning at inline start when the viewport and enclosing dialog permit. Its 1 px decorative border, 6 px radius and 4 px padding are specific to the panel. Its 0 2px 6px shadow uses 9% opacity in light appearances and 20% in dark appearances. Panels expand for measured option content and reserve checkmark space. A tinted committed row with an accent checkmark is independent of the keyboard-active row. Month options reserve space for the full name and scrollbar.
- Calendar period lists use 5 CSS px neutral pill scrollbars on fine-pointer Chromium and WebKit, with native thin styling where needed and system scrollbars in forced colors. Month and year names remain on one line. The year list retains at most 40 rendered rows. The calendar alone opts into backdrop dismissal. A press and release on the backdrop closes the picker without applying period navigation, undoing an explicit clear, activating the form beneath it, or closing its parent.
- Narrow and desktop case navigation both use the shared inline glyph role, 18 CSS px at Comfortable, and a 1.75-unit stroke. The new-case heading uses Folder, the patient summary uses UserRound, Case information uses ClipboardList and Specimens uses the approved capped specimen container. These mappings are approved for later production workspace migrations. The Required fields legend sits at the end of the Case information heading row and uses 12 CSS px regular text at Comfortable. It can wrap below the heading in confined layouts.
- Guided keyboard entry enforces day, month and year capacities throughout editing. Typing `2122007` yields `21.02.2007`. Pasting the same string requires choosing between February 21 and December 2. Invalid completed dates remain editable and fail clinical validation. No date formats or backend rules changed.
- The shared native dialog anchors the 290 CSS px Comfortable picker below the input, flips above when needed, and centers within the viewport when there is insufficient space on either side. Its accessible name replaces the visible header. The year combobox renders a scroll-driven window of at most 40 rows, with all permitted years searchable and keyboard-accessible.
- Standard and searchable controls, option rows, calendar days and choice labels resolve to 14 CSS px and weight 400 at Comfortable. Weekdays and field help resolve to 13 CSS px and weight 400. Ordinary suggestion panels grow only when measured content needs more width. Year options remain on a single line; ordinary long names wrap naturally.
- Updated captures and the reference comparison are in `local-data/phase133b-option-a-owner-review`. The owner accepted Phase 13.3B at `44d17d4`.

The synthetic captures and unscaled reference comparison are in `local-data/phase133b-acceptance`. The updated case frame follows the approved palette and shell proportions. The required-field legend, persistent date hint and three-line clinical writing field add vertical space relative to the reference.

`frontend/tests/components.spec.ts` exercises palette and size combinations, native actions, tooltip hover and focus, modal Escape, pending requests, keyboard scopes, narrow reflow and synthetic isolation. The disposable persistent browser test verifies that the shortcut saves through the restricted PostgreSQL login. Run the separate production-exclusion check after building.

```powershell
npm.cmd --prefix frontend run build
node frontend/tests/playgroundProduction.mjs
```

The baseline gallery capture is in `local-data/phase133a-calibration-before`. The updated gallery and workspace captures are in `local-data/phase133a-calibration-final`. The browser runs on Windows in Playwright Chromium with local fonts, a 16 CSS px browser base at ordinary zoom, and device pixel ratio 1. Gallery captures use 1440 × 900. The composition uses 1177 × 900 to yield a 1129 px-wide crop for comparison with the 1130 px reference. The narrow check uses a 320 CSS px viewport with a 200% root text size. The source reference has no browser rendering metadata, so its physical pixel dimensions establish comparison width only.

The unscaled calibration comparison is `local-data/phase133a-calibration-final/case-creation-comparison.png`, pairing the 1130 × 610 reference with the 1129 × 605 implementation capture. The owner accepted this visual foundation and approved the final playground changes below.

- Current navigation pairs the existing selection surface with the accent-colored icon and label and communicates location through `aria-current`. It retains the existing geometry and uses hover, pressed and focus feedback. The persistent notch is removed. Apply this treatment in Phase 13.4 when production navigation is in scope.
- Change patient and Add specimen use the contextual variant. Ordinary secondary actions retain their existing neutral treatment.
- Phase 13.3B will refine text-field outlines using the lightest accessible combination of boundary and surface contrast. Editable, read-only, focused, disabled and invalid states must remain distinct.

The final suite passed 147 Playwright tests. The one live PostgreSQL workflow skipped by that command passed separately with the restricted application login and zero disposable schemas remaining. The lease regression measures exactly one periodic heartbeat after the recovery step completes, which can include a separate renewal. TypeScript, Vite, production exclusion, and the 320 CSS px reflow and focus-restoration checks passed.

### Phase 13.3C feedback

The owner accepted Phase 13.3B at `44d17d4`. Phase 13.3C is pending review. Use **Feedback examples** in the synthetic component playground.

- Emerald Check or CircleCheck confirms a completed operation. Its foreground is `#16834A` in light appearances and `#4ADE80` in dark appearances. Status text stays neutral and the finalized label retains its dedicated readable semantic text color. Pending actions use the existing loader and selected options use the contextual accent. Accent-filled buttons retain their contrasting action foreground and can use adjacent semantic status.
- A neutral elevated success notification uses a 320 CSS px preferred width, a 6 px radius, a 1 px decorative border, 12 px horizontal and 10 px vertical padding, a shared 18 px glyph and the existing subtle shadow. Notifications appear at the viewport's lower inline end, with clearance for the focused control where space permits. A host keeps at most three notifications, uses a five-second timer paused during hover or focus, and clears on lock or account change. The polite announcement region stays mounted and reports each new acknowledgment once.
- Inline feedback uses a semantic tint, a 6 px radius, 12 px padding and the shared 18 px glyph. The failure survives unrelated edits and retry attempts. Use the existing guarded action to retry or reconcile. Field validation continues to use its existing local treatment.
- The report editor uses a transparent contextual status driven by the existing draft owner. Green confirmation requires the current saved edit epoch. Ordinary manual saves and autosaves leave writable text editable with its existing appearance and focus. A save confirms only the submitted snapshot. Newer edits remain unsaved. Autosaves produce contextual feedback only. Pending, unsaved, unavailable, failed and uncertain states remain distinct from confirmed save.
- Patient registration and case creation acknowledge confirmed results without including patient details. Patient search distinguishes loading, empty records, no matching results, unavailable results and denied retrieval. The notification lifecycle and amber warning palette are unchanged. Case creation confirms in the case preparation dialog when that dialog remains open, or uses the existing notification after the report opens. The backend remains authoritative for permissions, persistence and reconciliation.

Review captures are stored under `local-data/phase133c-emerald-review`.

## Shared filter controls (13.5A)

ControlInput reserves space inside the field for a leading search icon, optional neutral
clear action and trailing disclosure chevron. Keep the calendar trigger separate. Clear
uses a named compact button and restores focus. Required dates retain their guidance.
SearchSelect uses Select pathologist, Select material or Select status in Cases. Free-text
suggestions retain their own treatment. Multiple selection uses the attached listbox,
checkmarks, one label or a selection count and individually removable registry chips.
Selection is immediate, so Escape and click-away dismiss without an Apply step.

CalendarField supports compact guidance and separate picker bounds for paired dates.
The shared compact modal measures content and available visual viewport space on resize
and scroll. Prefer below when it fits, otherwise use the larger side, constrain the body
and preserve footer controls. Ordinary dialogs retain their layout. ReportStatusBadge
uses one presentation map and an opt-in inline variant. See [Cases](cases-registry.md).
