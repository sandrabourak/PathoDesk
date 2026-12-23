# Phase 13.2 — Workspace appearance and preferences

The existing Settings dialog previews Hematoxylin Light, Hematoxylin Dark, Eosin Light and Eosin Dark. Following the system saves the selected stain family with a system setting and resolves light or dark locally. With no color-scheme support, system mode resolves to the family's light palette. Sign-in and locked screens use the default Hematoxylin Light appearance.

## Design tokens

`frontend/src/appearance.css` defines each palette and the semantic roles consumed by shared UI styles. Use surface, text, border, action, focus and feedback roles in components. Settings previews use the same palette scopes as the workspace. The four reading presets use relative role sizes, and the browser remains in control of root font sizing. See the [design specification](PHASE_13_DESIGN_SPECIFICATION.md#typography-spacing-and-density).

Add a semantic role once and map it to an existing role where its behavior is shared. Set palette overrides only where values differ, then verify the affected text, control or state against its surrounding surface in both light and dark modes. Existing components use the `--size-*` and `--touch-size` bridges in `styles.css` while the reusable components and workspaces are migrated in later phases.

## Phase 13.3A visual calibration

The approved case-creation reference samples `#F7F7F8` inside the header, sidebar and patient summary, `#FFFFFF` inside the workspace, `#F5F5F7` inside the alternate specimen row, `#E2E8F7` inside selected navigation and `#4C60A8` inside the primary action. The four appearance references agree with the existing headline palette values. The calibration applies those values to distinct surfaces and gives the light case workspace the sampled alternate row and neutral hover color. Each dark appearance keeps its own neutral surfaces.

| Semantic role | Hematoxylin Light | Hematoxylin Dark | Eosin Light | Eosin Dark |
|---|---|---|---|---|
| Workspace and editable surface | `#FFFFFF` | `#161C28` | `#FFFFFF` | `#202124` |
| Header | `#F7F7F8` | `#161C28` | `#F7F7F8` | `#202124` |
| Sidebar, secondary and read-only surface | `#F7F7F8` | `#202939` | `#F7F7F8` | `#191A1D` |
| Elevated surface | `#FFFFFF` | `#252F40` | `#FFFFFF` | `#26272B` |
| Primary text | `#171719` | `#F4F2F4` | `#171719` | `#F2F2F3` |
| Secondary, muted, placeholder and functional icon foreground | `#65656E` | `#C0B9C2` | `#65656E` | `#B4B4BD` |
| Selected navigation surface | `#E2E8F7` | `#303E5B` | `#F9E6F2` | `#402C3C` |
| Alternate table row | `#F5F5F7` | `#202939` | `#F5F5F7` | `#191A1D` |
| Neutral hover / pressed | `#F5F5F7` / `#EDEDF0` | `#242D3E` / `#2B3446` | `#F5F5F7` / `#EDEDF0` | `#292A2E` / `#303136` |
| Decorative border | `#E2E2E6` | `#354057` | `#E2E2E6` | `#3B3C42` |
| Functional border | `#777780` | `#88919F` | `#777780` | `#88919F` |
| Accent, focus ring and primary fill | `#4C60A8` | `#9FB0E8` | `#A94282` | `#ED9FD0` |
| Primary action foreground | `#FFFFFF` | `#171719` | `#FFFFFF` | `#171719` |

The case reference's faint field outlines are a guide for Phase 13.3B. Current editable boundaries use a stronger functional border. In the approved playground, selected navigation pairs the sampled fill with an accent foreground for the label and icon. The semantic contextual and selected navigation foreground roles currently resolve to the theme accent. The browser checks ordinary text at 4.5:1 and relevant controls and focus indicators at 3:1. Font smoothing and the reference image's illustration scale can still affect apparent weight. [WCAG text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) · [WCAG non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)

The on-screen report document and the print document keep their own colors and typography. Workspace appearance applies to the preview surroundings.

## Persistence

Migration `0016_workspace_appearance` adds validated `appearance` and `sidebar_expanded` preferences to existing per-user rows. It retains existing reading presets. A user without a row receives Hematoxylin Light, Comfortable and enabled navigation. In Phase 13.4, `sidebar_expanded=true` enables the responsive expanded or compact sidebar and `false` intentionally hides it. The header toggle switches directly between those two states. Resizing applies the 1024 CSS px breakpoint without saving. Temporary workspaces retain sidebar intent in memory.

The existing `GET` and `PUT /api/workspace/preferences` derive the preference owner from the authenticated account. A PUT updates only supplied fields and returns the committed preferences. Clients sending only `reading_size` can continue to do so. The in-memory settings provider serializes writes within a tab and retains a failed edit for retry. A system color change updates the resolved palette without sending a preference write. Authenticated PostgreSQL sessions use the server as their durable preference store. The existing temporary-workspace reading fallback is scoped to the permitted local mode. Other temporary appearance selections live in the active workspace.

Apply the schema update via the [standard Windows update workflow](gui.md). The migration owner applies the additive revision and provisions restricted grants. The everyday launcher remains read-only with respect to the schema.

## Verification

The browser appearance tests exercise palette previews, system changes, account isolation, preference failure and retry, draft retention and the white report document. The PostgreSQL migration and workspace tests exercise defaults, existing reading presets, user ownership, restricted grants and concurrent updates. [Functional dependencies](PHASE_13_FUNCTIONAL_DEPENDENCIES.md) tracks later consumers of these preferences.

The existing 320 CSS px, 200% zoom reflow regression passes with Extra large after template dismissal. The accession can wrap in an extremely narrow breadcrumb. The specimen suggestion list opens on typing, click or an arrow key so restoring focus after a confirmation does not cover report actions.

Synthetic browser screenshots are written to the configured Playwright output directory. Phase 13.2 captured the four Settings palettes, the Extra large editor and narrow template dialog, dark patient search and validation, and the white clinical preview. These checks cover representative screens and do not establish full accessibility conformance.
