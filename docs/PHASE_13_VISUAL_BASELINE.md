# Phase 13.1B visual and functional baseline

This companion to the [technical baseline](PHASE_13_BASELINE.md) records the current
application at `dddbaa53de22bc6f00ef60ed55f2cb8fa0c66ed0` on `codex-dev`.
Screenshots depict synthetic records and the existing interface. The approved references
show the direction for later phases. The existing GUI guide edit remains outside this checkpoint.

## Approved reference index

| Appearance | Supplied PNG | Dimensions |
|---|---|---|
| Hematoxylin Light | [hematoxylin-light.png](design/approved-references/hematoxylin-light.png) | 1127 × 846 |
| Hematoxylin Dark | [hematoxylin-dark.png](design/approved-references/hematoxylin-dark.png) | 1140 × 941 |
| Eosin Light | [eosin-light.png](design/approved-references/eosin-light.png) | 1185 × 912 |
| Eosin Dark | [eosin-dark.png](design/approved-references/eosin-dark.png) | 1205 × 871 |

All four originals were inspected and preserved byte-for-byte. The references establish
neutral and accent distribution, hierarchy, density, navigation and workspace composition,
surface treatment, and typography, spacing and interaction direction. Use the
[approved palette](../BRAND_GUIDELINES.md#approved-phase-13-appearance-direction) for
exact values. Mock patient text, actions, destinations and positions are illustrative.
Existing Templates functionality and permitted clinical workflows remain in scope.

## Capture conditions and manifest

Captured with locally installed Microsoft Edge Chromium **159.0.4402.55** on Windows
NT **10.0.26300**. The dedicated capture config uses **en-GB**, **Europe/Berlin**,
device scale factor **1**, and default browser zoom. Desktop is **1440 × 900** unless
listed otherwise. Large-text capture uses the real reading-size setting. Runtime dates
and timestamps may vary. Fonts are awaited before each capture and the screenshots are
reviewed locally. **All 19 retained screenshots are fixture-backed.** The temporary backend
serves disposable synthetic workspaces, while selected role, audit and lifecycle states
use existing simulated API scenarios. The live browser test is separate functional evidence.

| Artifact | Scenario and capability | State / risk |
|---|---|---|
| [Sign-in entry](design/current-baseline/authentication-entry.png) | Restricted entry / signed out | Development notice and no clinical controls. UX13-02 |
| [Empty workspace](design/current-baseline/workspace-empty.png), [recent work](design/current-baseline/workspace-recent.png) | Temporary synthetic editor | Empty fixture then recent reports after opening the example. Recent link reopened its report. UX13-01 |
| [Patient record](design/current-baseline/patient-record.png), [correction](design/current-baseline/patient-correction.png) | Newly registered temporary patient | Identity, empty case list, correction dialog with populated date. UX13-03 |
| [Empty search](design/current-baseline/patient-search-empty-mobile.png) | Temporary patient search, 390 × 800 | Nonexistent query, explicit empty state. UX13-01/06 |
| [Case creation](design/current-baseline/case-creation.png) | Temporary editor / new report | Accession and initial specimen entry before submission. UX13-01 |
| [Editor context](design/current-baseline/editor-multiple-specimens.png), [specimen B](design/current-baseline/editor-specimen-b.png) | Populated synthetic example / editor | Patient/case context and specimen-specific content. B gross description asserted separately. UX13-01/07 |
| [Tablet editor](design/current-baseline/editor-tablet-large-text.png) | Same draft, 768 × 900, Large reading size | Narrower layout with scaled clinical text. UX13-05/06 |
| [Template generated preview](design/current-baseline/template-generated-preview.png) | Same draft / keyboard entry to gross template | Selected elements and editable generated text before commit. Escape restored focus and preserved existing gross text. UX13-06 |
| [Settings](design/current-baseline/settings-reading-size.png) | Temporary editor | Large reading-size selection and preview. UX13-05 |
| [Non-final preview](design/current-baseline/preview-non-final.png) | Temporary multi-specimen report | A4-styled browser preview with letterhead and non-final label. UX13-04 |
| [Assigned report read-only](design/current-baseline/assigned-report-read-only.png), [finalize confirmation](design/current-baseline/finalize-confirmation.png) | Simulated Pathologist collaborating on an assigned report | Read-only choice and separate signing confirmation. No real signing or MFA completion. UX13-02/06 |
| [History comparison](design/current-baseline/report-history-comparison.png), [historical preview](design/current-baseline/historical-issued-preview.png) | Simulated Pathologist with audit and historical version access | Before/after comparison and superseded version view. Historical preview is 390 × 900. UX13-02/04 |
| [External empty issued list](design/current-baseline/external-issued-empty.png) | Simulated External Clinician with issued-read capability | Empty authorized scope and no report creation button. UX13-02 |
| [Laboratory administration](design/current-baseline/administration-laboratory.png) | Simulated ordinary Administrator with laboratory access | Profile view and administration subnavigation. UX13-08 |

## Review sequence and observations

| Group | Classification and evidence | Owner review question |
|---|---|---|
| Authentication, shell and recent work | **Preserve** the quiet sign-in entry, explicit development notice and direct reopening of recent work. **Redesign** the horizontal shell as approved. The current surface repeats navigation and workspace labels, and narrow layouts wrap the navigation. | Which current quick entry point is most useful to keep immediately accessible? |
| Patient, case and specimen | **Preserve** explicit correction, case preparation, identity labels and specimen-specific findings. **Refine** density and continuity of patient/specimen context while scrolling. Current patient details and case creation occupy distinct layers. The mobile temporary query is a single search field; managed search has a different form. | Which identifiers need to stay visible while editing, and which metadata can move into contextual details? |
| Report editing and templates | **Preserve** specimen isolation, editable generated preview and explicit insertion or update. **Refine** the amount of vertical space before specimen findings and separation of toolbar actions. At tablet size, header controls wrap under large reading size. | Which current editor controls or template interactions feel efficient enough to preserve directly? |
| Lifecycle, history and documents | **Preserve** read-only explanations, explicit signing, current-versus-historical distinction and side-by-side field changes. **Refine** the small-screen hierarchy. The 390 px historical preview keeps its warning and actions visible, with the fixed-width document extending beyond its viewport. **Investigate** printed pagination with more realistic long multi-specimen examples in 13.9. | Which details do you consult first when reviewing a previous version or previewing a draft? |
| Settings and administration | **Preserve** readable-size preview and capability-scoped administration. **Refine** profile density and empty-field presentation. The laboratory fixture shows a tall list of unspecified fields and local navigation grouped differently from the main workspace. | Which laboratory profile fields should be easiest to find during ordinary use? |

The existing Playwright suite adds functional coverage for patient duplicate and validation
flows, date handling, specimen state and correction, draft recovery and save failure,
template replace/append and confirmed contributions, role-sensitive navigation, lifecycle
and fresh-authentication prompts, notifications and audit history. These are functional
checks rather than screenshots of every state. The live browser scenario covered registration,
save, reopening, preview and discard with a restricted database login in disposable PostgreSQL.
Its authentication fixture and the screenshots do not prove an independent real Keycloak/MFA
session. The broader live backend suite covered report lifecycle and authorization. No
user-facing FHIR integration administration was invented. The established operations use
owner CLI provisioning and authorized audit views.

## Accessibility, scale and safety

- The keyboard entry and Escape return-focus check passed for the gross template dialog.
  The existing narrow-layout test checked a template trigger at least 44 CSS px high and
  contained dialog scrolling before dismissal. The separate 390 px search and 768 px
  editor captures passed document-width assertions. Status text identifies read-only,
  empty, non-final and superseded states without needing color.
- **UX13-06 update, confirmed reflow defect.** At 320 CSS px, with Extra large reading size
  and 200% root text scaling inside the template workflow, the dialog dismissed and focus
  returned to its trigger, but document scroll width measured **335 CSS px**. The full
  suite and targeted rerun both observed it. Preserve it as a regression case for the
  redesign. Root cause, cross-browser reach and assistive-technology impact remain unverified.
- Large or long-content evidence includes the 52-template browser matrix, two specimens
  with isolated text, a long historical finding and the A4 test's long narrative. Search
  and history regression coverage exercises filtering, navigation and cursor behavior.
  No timing, render-count, request-volume, full assistive-technology or touch benchmark
  was performed. Measure these separately before claiming scalability or conformance.
- Synthetic data and isolated local services were used. The screenshots expose no passwords,
  tokens, MFA material or actual accounts. Restricted controls are UI evidence. Backend
  authorization checks belong to the separate regression run. No clinical integrity or
  security regression was demonstrated by the checks run. Live independent MFA and all
  role × state combinations remain outside this capture set.

## Executed checks and reproduction

| Check | Result |
|---|---|
| `npm.cmd --prefix frontend test -- --workers=3` | 136 passed, 1 failed, 1 skipped. The skip requires the disposable backend used separately below. The failed reflow case is documented above. |
| `npm.cmd --prefix frontend test -- typography.spec.ts --grep 'controls and dialogs reflow'` on separate fixture ports | 1 failed with the same 335 px width at 320 px. |
| `npm.cmd --prefix frontend test -- --config playwright.visual-baseline.config.ts` | 4 passed in the reviewed capture configuration. An initial capture run used a managed-field label on the temporary search form. The capture selector was corrected and the application was unchanged. |
| Established disposable PostgreSQL runner and `persistentLive.spec.ts` | Backend 188 passed, 0 failed, 1 skipped because the separate disposable demo database was unavailable. Live Chromium 1 passed. Zero disposable schemas remained. |
| PDF checks within `reportDocument.spec.ts` in the fixture suite | Passed. Generated Chromium PDFs covered A4 and long-narrative pagination. PDFs and raw Playwright output remain outside Git. Only screenshots are linked in this baseline. |

Use the existing test-only Playwright setup and free loopback ports. From the repository root
in PowerShell, with the established local Python and frontend dependencies available, run:

```powershell
$env:PATHODESK_PYTHON = (Resolve-Path '.\.local-python\tools\python.exe').Path
$env:PATHODESK_PLAYWRIGHT_WEB_PORT = '15213'
$env:PATHODESK_PLAYWRIGHT_API_PORT = '18213'
npm.cmd --prefix frontend test -- --config playwright.visual-baseline.config.ts
```

The isolated config reuses the established fixture services and writes PNGs to ignored
`local-data/phase131b-captures`. The history case adds opt-in capture calls after existing
assertions. Normal test assertion behavior is preserved. Review PNGs before promoting
them into the baseline. Do not copy trace, browser state, or unreviewed output.

**Ready for owner review and later 13.1C scope approval.** The reflow finding remains
open for specification and regression coverage. Additional captures of duplicate
review, account recovery, urgent follow-up, and live issued-document workflows would
extend the baseline. The current artifact set prioritizes representative states and
does not attest to those uncaptured interactions visually.
