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
