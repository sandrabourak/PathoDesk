# Phase 13.2 — Workspace appearance and preferences

The existing Settings dialog previews Hematoxylin Light, Hematoxylin Dark, Eosin Light and Eosin Dark. Following the system saves the selected stain family with a system setting and resolves light or dark locally. With no color-scheme support, system mode resolves to the family's light palette. Sign-in and locked screens use the default Hematoxylin Light appearance.

## Design tokens

`frontend/src/appearance.css` defines each palette and the semantic roles consumed by shared UI styles. Use surface, text, border, action, focus and feedback roles in components. Settings previews use the same palette scopes as the workspace. The four reading presets use relative role sizes, and the browser remains in control of root font sizing. See the [design specification](PHASE_13_DESIGN_SPECIFICATION.md#typography-spacing-and-density).

Add a semantic role once and map it to an existing role where its behavior is shared. Set palette overrides only where values differ, then verify the affected text, control or state against its surrounding surface in both light and dark modes. Existing components use the `--size-*` and `--touch-size` bridges in `styles.css` while the reusable components and workspaces are migrated in later phases.

The on-screen report document and the print document keep their own colors and typography. Workspace appearance applies to the preview surroundings.

## Persistence

Migration `0016_workspace_appearance` adds validated `appearance` and `sidebar_expanded` preferences to existing per-user rows. It retains existing reading presets. A user without a row receives Hematoxylin Light, Comfortable and expanded navigation. Sidebar consumption is deferred to Phase 13.4.

The existing `GET` and `PUT /api/workspace/preferences` derive the preference owner from the authenticated account. A PUT updates only supplied fields and returns the committed preferences. Clients sending only `reading_size` can continue to do so. The in-memory settings provider serializes writes within a tab and retains a failed edit for retry. A system color change updates the resolved palette without sending a preference write. Authenticated PostgreSQL sessions use the server as their durable preference store. The existing temporary-workspace reading fallback is scoped to the permitted local mode. Other temporary appearance selections live in the active workspace.

Apply the schema update via the [standard Windows update workflow](gui.md). The migration owner applies the additive revision and provisions restricted grants. The everyday launcher remains read-only with respect to the schema.

## Verification

The browser appearance tests exercise palette previews, system changes, account isolation, preference failure and retry, draft retention and the white report document. The PostgreSQL migration and workspace tests exercise defaults, existing reading presets, user ownership, restricted grants and concurrent updates. [Functional dependencies](PHASE_13_FUNCTIONAL_DEPENDENCIES.md) tracks later consumers of these preferences.

The existing 320 CSS px, 200% zoom reflow regression passes with Extra large after template dismissal. The accession can wrap in an extremely narrow breadcrumb. The specimen suggestion list opens on typing, click or an arrow key so restoring focus after a confirmation does not cover report actions.

Synthetic browser screenshots are written to the configured Playwright output directory. Phase 13.2 captured the four Settings palettes, the Extra large editor and narrow template dialog, dark patient search and validation, and the white clinical preview. These checks cover representative screens and do not establish full accessibility conformance.
