# PathoDesk brand guidelines

## Identity
PathoDesk is a professional pathology reporting workspace. Calm, approachable, precise and legible. Write PathoDesk with uppercase P and D, no space. The owner-approved `PathoDesk-brand-assets-v2` identity supersedes the earlier cell artwork. Integration is pending owner acceptance.

## Logo usage
Use the horizontal lockup for expanded navigation and sign-in. Use the standalone PD monogram for compact navigation and the supplied square assets for browser and application icons. Keep clear space of at least 12% of the mark height on every side where the surrounding layout permits. Preserve proportions, silhouette, gradient and transparency. The stacked lockup and monochrome special-use variants remain in the supplied package for future placements.

| Branding surface | Production asset | Patho | Desk |
|---|---|---|---|
| Hematoxylin Light, Eosin Light and explicitly light surfaces, including Keycloak and printed invitations | `pathodesk-horizontal.svg` | `#1B2D52` | `#4C5BA8` |
| Hematoxylin Dark, Eosin Dark and explicitly dark surfaces | `pathodesk-horizontal-dark.svg` | `#F1F2F6` | `#8495D8` |
| Compact navigation in every appearance | `pathodesk-monogram.svg` | | |

Use the asset for the actual branding surface. Both lockups use the unchanged full-color PD artwork and the same outlined letters. Keep one asset per surface treatment across Hematoxylin and Eosin. Keep the artwork transparent and free of background plates, filters and runtime recoloring.

## Colors

The table below records established logo colors and the legacy interface palette. For
Phase 13 interface work, the approved appearance roles and values in the next section
supersede legacy prescriptions for lavender workspaces, routine navy text and decorative
dusty-pink surfaces. The current implementation retains its legacy styling until migrated.

| Token | Hex | Role |
|---|---|---|
| Hematoxylin blue | #4C5BA8 | Desk wordmark, monogram blue |
| Eosin magenta | #B24C8E | Monogram gradient endpoint |
| Periwinkle | #9FB0E8 | Interface selection accent |
| Midnight navy | #1B2D52 | Patho wordmark, headings |
| Slate | #4C608F | Secondary controls |
| Dusty pink | #E0BACF | Decorative accents |
| White | #FFFFFF | Workspace |
| Black | #000000 | Report content |
| Accessible action | #4C60A8 | Primary buttons, focus rings and active indicators |

Verify WCAG AA for interface text and controls. Use 4.5:1 as the project readability target for each wordmark segment against its displayed surface.

## Approved Phase 13 appearance direction

Adopt a restrained clinical workspace inspired by the simplicity and functional sophistication
of ChatGPT. Use predominantly neutral surfaces, near-black or near-white primary text,
restrained secondary text and functional accents for actions, selection and active navigation.
Favor compact, readable layouts, recognizable icons, contextual actions, progressive
disclosure, accessible tooltips and discoverable shortcuts. Avoid decorative gradients,
glass effects, heavy shadows, oversized cards, excessive rounding, decorative banners and
gratuitous motion. Retain all clinically relevant information and functionality.

Maintain all four appearances equally. Eosin uses the Azalea accent family.
Use semantic roles from the [workspace token and preference implementation](docs/PHASE_13_THEME_AND_PREFERENCES.md).
The case-creation reference governs density and visual hierarchy. Shared actions use
400 weight for ordinary labels and 500 for emphasized labels. Use neutral header and
sidebar surfaces, compact controls and the functional outline weight described in the
[interaction component contract](docs/PHASE_13_INTERACTION_COMPONENTS.md).

| Semantic role | Hematoxylin Light | Hematoxylin Dark | Eosin Light | Eosin Dark |
|---|---|---|---|---|
| Workspace | #FFFFFF | #161C28 | #FFFFFF | #202124 |
| Secondary surface | #F7F7F8 | #202939 | #F7F7F8 | #191A1D |
| Primary text | #171719 | #F4F2F4 | #171719 | #F2F2F3 |
| Secondary text | #65656E | #C0B9C2 | #65656E | #B4B4BD |
| Primary action/accent | #4C60A8 | #9FB0E8 | #A94282 | #ED9FD0 |
| Selection surface | #E2E8F7 | #303E5B | #F9E6F2 | #402C3C |
| Reference border | #E2E2E6 | #354057 | #E2E2E6 | #3B3C42 |
| Primary action foreground | #FFFFFF | #171719 | #FFFFFF | #171719 |

These are approved baseline roles. Complete token specifications and accessibility
verification follow in later milestones. Both light appearances share the neutral foundation.
Hematoxylin Dark uses midnight blue and Eosin Dark uses neutral charcoal. Clinical and
system status, including destructive actions, retain independently identifiable semantic
colors. Document and obtain owner approval for accessibility-driven palette adjustments.
Preserve the PD artwork and approved surface-specific wordmark colors, local typography and fallbacks,
and reading-size personalization.

The approved future shell has a compact header, collapsible vertical navigation with neutral
surfaces and restrained selection, contextual page actions, compact patient/case context,
clear specimen selection, authoritative save feedback and appearance selection in settings.
Clinical content leads the hierarchy. Detailed destinations, placement, dimensions, responsive
behavior and page hierarchy follow the [approved Phase 13 design specification](docs/PHASE_13_DESIGN_SPECIFICATION.md).
See the [technical baseline](docs/PHASE_13_BASELINE.md) for existing behavior.

## Typography
Use the self-hosted Atkinson Hyperlegible Next font in `frontend/public/fonts/`. The application uses Noto Sans Greek and system sans-serif fallbacks when needed. Both wordmarks use the same outlined Atkinson Hyperlegible Next at weight 700.

Use the React `Logo` component for interface placements. Canonical production assets live in `frontend/public/brand/`. The monogram is byte-for-byte identical to the supplied `logo/pathodesk.svg`. The light horizontal lockup retains the supplied canvas and artwork. Its live text was converted to vector outlines from local Atkinson Hyperlegible Next 2.001 at weight 700, using the supplied layout with the intended font loaded in Chromium. The dark lockup changes only the two lettering group fills. Both SVGs are self-contained.

The browser uses the supplied favicon SVG and ICO. The Apple touch icon uses the supplied white 180 px tile. The manifest uses the supplied transparent 192 px and 512 px application icons with purpose `any`. New asset URLs distinguish the updated graphics from browser-cached legacy files.

The shared logo appears in the application header, signed-out and locked workspaces, administrative reauthentication, account activation, administration and the development playground. Expanded and collapsed navigation are currently playground previews. Keycloak ships a generated copy of the horizontal SVG, and new account invitations use it in print. Clinical report previews, print layouts and exports have no legacy logo asset to replace. Existing clinical documents and historical reference screenshots retain their original presentation.

| Element | Size (px equivalent) | Weight |
|---|---:|---:|
| Wordmark | 28–32 | 700 |
| Page title | 24 | 700 |
| Card heading | 20 | 600 |
| Major group heading | 18 | 600 |
| Report section heading, including diagnosis | 16 | 600 |
| Report content | 16 | 400 |
| Inputs/dropdowns | 16 | 400 |
| Buttons | 14 | 600 |
| Navigation | 15 | 500 |
| Tables | 15–16 | 400 |
| Form labels | 14 | 500 |
| Metadata/helper | 13–14 | 400 |

Use rem units, body line height 1.4–1.5, reports 1.5–1.6, and headings 1.2–1.3. Left-align text, use natural tracking and keep weights at 400 or above. Use tabular numbers where supported. Verify German, Greek and medical symbol coverage. Keep the four local reading presets at 14, 16, 19 and 22 px equivalents, with 16 px as the default. Apply them to on-screen report text while keeping print and export typography independent.

## Spacing and surfaces

These describe the current interface. The approved Phase 13 appearance direction takes
precedence over the legacy surface and accent prescriptions during migration.

- Use the 4, 8, 12, 16, 24 and 32 px spacing scale, with 20 px card padding on desktop. Use 12 px card corners and 8 px control corners. Keep mobile targets at least 44 px where practical.
- Use white cards with a `#DFE4EE` boundary on the `#F3F5FA` workspace. Use `#E1E5EF` for decorative group dividers and stronger boundaries where users need to identify an input.
- Reserve `#F5E5EE` for selected icon surfaces and icon hover, `#FCF7FA` for subtle diagnosis emphasis, `#D6B2C7` for decorative accent lines and `#F8EDF3` for informational notices. Keep blue for functional states and use the distinct semantic error style for validation.
- Align ghost template buttons with their section headings. Preserve keyboard focus, reflow at enlarged sizes, and the native vertical resize handle in each report text area.

## Mascot
Keep the official mark static. Future playful expressions are separate mascot assets, never replacements for the official logo or clinical status indicators.
