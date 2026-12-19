# Phase 13.3A — Shared interaction components

## Local playground

From the repository root, use the existing frontend installation.

```powershell
npm.cmd --prefix frontend run dev
```

Open [the component playground](http://127.0.0.1:5173/component-playground). If the regular development Vite server already owns port 5173, use its existing route. PostgreSQL and Keycloak are unnecessary for playground review. Use the appearance and reading-size selectors, then try **Narrow preview**, keyboard focus, a pending save, the icon gallery and the native example dialog. In the example dialog, hover over Close dialog, then press Escape once to dismiss the tooltip and again to close the dialog.

Vite's development middleware serves a separate entry that mounts the shared components without the authenticated application. The entry uses synthetic, in-memory state and has no clinical or preference API integration. The production build starts from the regular application entry and excludes the demonstration modules. A production SPA fallback may serve the usual authenticated application HTML for the playground path.

## Components and tokens

- `frontend/src/actions.tsx` includes the native `Button`, named `IconButton` and `ShortcutLabel`. It defaults to `type="button"` and forwards native button attributes and refs. Use **primary**, **secondary**, **ghost**, **outlined** or **destructive**, with standard or compact size. Preserve visible labels for consequential actions and use anchors for navigation.
- `frontend/src/icons.tsx` contains the typed semantic icon registry. Replace a glyph at its existing key so every consumer inherits the change. Use the common 24-unit view box, outline style and `currentColor`. Action and status icons use the existing relative size tokens. Imports of `Icon` from `ui.tsx` remain supported.
- `actions.css` consumes Phase 13.2 roles for color, spacing, focus and type. Added tooltip roles resolve to a high-contrast neutral pair in each existing palette. Pending state keeps dimensions and focus stable and blocks activation. The caller still owns pending state and must retain its domain and server guards. For native disabled controls, provide any needed explanation as adjacent text and associate it through `aria-describedby`.

## Tooltip and shortcut contracts

Supply concise action text with `tooltip`. An icon-only button always receives an independent accessible name. Tooltip content is supplemental, noninteractive and free of patient details. A native manual popover places the tooltip in the top layer and keeps theme inheritance within a native dialog. It opens after 380 ms on pointer hover and immediately on keyboard-visible focus. An open tooltip tracks scroll and viewport position. Hover can move into the bubble. Activation, focus exit, Escape and teardown dismiss it. Escape consumed by an open tooltip leaves an underlying dialog open.

`frontend/src/shortcuts.ts` defines production bindings and registers live handlers in the owning workspace. To add a shortcut, define its stable ID, label and key, then register the existing guarded handler and a live availability check under its owning element. Pass the same definition to the action that advertises it. Supply the actual action to the button as well. The shared document listener handles only registered, available scopes, and ignores composition, extra modifiers and repeated activation. A modal prevents handling in background scopes.

The only production binding in 13.3A is **Ctrl+S** on Windows and Linux or **Cmd+S** on macOS, for Save draft and Save for this session. It uses the button's existing save route, revision, lease, permission and recovery guards. The browser's default is suppressed when PathoDesk handles the shortcut. It can operate from editable report fields while the action is available. The playground binding affects only the local Save example demonstration. Native editing commands remain available. Formatting, application search, structured undo and the full shortcuts settings page remain deferred.

The editor uses the shared save button and template triggers. The existing native Modal uses the shared close control. Form controls, dialog redesign, tables and status components remain in the later 13.3 checkpoints.

## Verification

`frontend/tests/components.spec.ts` exercises palette and size combinations, native actions, tooltip hover and focus, modal Escape, pending requests, keyboard scopes, narrow reflow and synthetic isolation. The disposable persistent browser test verifies that the shortcut saves through the restricted PostgreSQL login. Run the separate production-exclusion check after building.

```powershell
npm.cmd --prefix frontend run build
node frontend/tests/playgroundProduction.mjs
```

The final Playwright run passed 144 tests. The one live PostgreSQL workflow skipped by that command passed separately in an isolated migrated cluster, and no disposable schemas remained. TypeScript, Vite, the production-route check, and the 320 CSS px reflow and focus-restoration regression passed.

The local captures are in `local-data/phase133a-review-captures`. Rerun the component tests with `--output ../local-data/phase133a-review-captures` to recreate them. They show Comfortable in all four appearances and include Large, Extra large at a narrow width, keyboard focus and the native-dialog tooltip. The screenshots and browser checks support owner review and do not establish full accessibility conformance.
