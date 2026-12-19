# PathoDesk brand guidelines

## Identity
PathoDesk is a professional pathology reporting workspace. Calm, approachable, precise and legible. Write PathoDesk with uppercase P and D, no space. Preserve the approved cell master SVG unchanged.

## Logo usage
Use horizontal for navigation/login; cell alone for collapsed navigation; stacked for centered layouts; wordmark where the cell is unnecessary. Use dark variant on midnight navy, monochrome for single-color printing on white. The favicon is deliberately simplified for small sizes. Keep clear space at least 1/4 of the cell height; preserve proportions. Suggested minimums: horizontal 160 CSS px wide, cell 32 px, favicon 16 px. Do not stretch, rotate, add shadows or recolor the master. Avoid busy backgrounds. Check readability in context.

## Colors

The table below records established logo colors and the legacy interface palette. For
Phase 13 interface work, the approved appearance roles and values in the next section
supersede legacy prescriptions for lavender workspaces, routine navy text and decorative
dusty-pink surfaces. The current implementation retains its legacy styling until migrated.

| Token | Hex | Role |
|---|---|---|
| Cornflower | #6281DC | Desk wordmark, primary accent |
| Periwinkle | #9FB0E8 | Selection, nucleus |
| Midnight navy | #1B2D52 | Patho wordmark, headings |
| Slate | #4C608F | Secondary controls |
| Dusty pink | #E0BACF | Decorative accents |
| White | #FFFFFF | Workspace |
| Black | #000000 | Report content |
| Membrane | #5E74AF | Cell outline |
| Cytoplasm | #F5C2DC | Cell fill |
| Granules | #E37BAF | Cell granules |
| Nuclear highlight | #E2E8F7 | Cell highlight |
| Accessible action | #4C60A8 | Primary buttons, focus rings and active indicators |

The legacy interface uses black or navy on pale backgrounds. Do not assume brand colors pass contrast for text. Reserve cornflower on white for the large wordmark and verify small-text colors separately. Verify WCAG AA: 4.5:1 normal text, 3:1 qualifying large text and relevant non-text controls. Never encode clinical status by color alone.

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
Preserve official cell, wordmark and light/dark logo colors, local typography and fallbacks,
and reading-size personalization.

The approved future shell has a compact header, collapsible vertical navigation with neutral
surfaces and restrained selection, contextual page actions, compact patient/case context,
clear specimen selection, authoritative save feedback and appearance selection in settings.
Clinical content leads the hierarchy. Detailed destinations, placement, dimensions, responsive
behavior and page hierarchy follow the [approved Phase 13 design specification](docs/PHASE_13_DESIGN_SPECIFICATION.md).
See the [technical baseline](docs/PHASE_13_BASELINE.md) for existing behavior.

## Typography
Use the self-hosted Atkinson Hyperlegible Next font in `frontend/public/fonts/`. The application uses Noto Sans Greek and system sans-serif fallbacks when needed. Set the wordmark at weight 700, with Patho in navy and Desk in cornflower. On midnight navy, use white and periwinkle.

Use the React `Logo` component for interface placements. Its lettering uses the local font and its cell uses the approved SVG master. The standalone wordmark and lockup SVGs in `frontend/public/brand/` use outlines from Atkinson Hyperlegible Next 2.001 at weight 700. They render independently of installed fonts. The dark lockup has a transparent canvas for use over midnight navy. The supplied monochrome variant is for single-color use.

The favicon uses the supplied simplified SVG with an ICO fallback. The web manifest references the supplied 192 px and 512 px application tiles with purpose `any`.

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
