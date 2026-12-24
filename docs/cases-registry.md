# Cases registry · Phase 13.5

Phase 13.5A implemented, awaiting owner acceptance. The owner approved the layout, density,
striping, column distribution, navigation and interactions at `6478040`. Final registry acceptance
remains open. Slides (FD13-01) and shared notes (FD13-03) remain unavailable.

## Using Cases

Open **Cases** at `/cases`. Internal `/reports` links still work. The separate issued-report workspace
keeps its existing authorization and terminology. Patient and report links retain their UUID paths.
Home shows bounded, per-user recently opened cases independently of the registry. Patients shows
longitudinal case history. Temporary synthetic sessions use Patients for lookup and never query
the PostgreSQL registry.

**My cases** uses the signed-in pathologist's UUID and is the initial personal view.
**All cases** is the initial view for other eligible accounts. **Unassigned** requires no assigned
pathologist. The workspace remembers the view and criteria in memory during guarded navigation,
refetches authorized rows on return and restores scroll as the batches arrive. The preference
contract has no registry setting. Reloading starts fresh.

Type to search after 300 ms or press Enter. Each of up to ten whitespace-separated terms must
match somewhere in the authorized projection. Terms can match different columns or specimens.
The maximum is 160 characters. Names (including middle names), accession, specimen labels,
assigned clinician, Unassigned and visible lifecycle labels use case-insensitive literal substrings.
Text search uses Unicode NFC and database lowercase rules. Preserve punctuation and accents.
Use a Unicode-aware PostgreSQL locale. Dates of birth and receipt match DD.MM.YYYY or YYYY-MM-DD.
LAB candidates use the existing exact sequence and optional checksum rules across both widths.
Other identifier values match whole tokens including leading zeros. Numeric input may also
match part of an accession. Use Patients for dedicated identifier or issuing-authority searches.

**Filters** combines an assignee, multiple materials, permitted report statuses and inclusive
calendar receipt dates. Choices within a category are alternatives. All categories, the view and
the text search must agree. Searchable directories offer up to 100 matches per request, including
registered custom materials. Narrow the term for additional choices. Remove chips individually
or clear advanced filters without changing the search, sort or view.

Click a row or accession to open the existing authorized editor or preparation workflow.
The patient link opens the patient record separately. Expand the first material and +N to
inspect all current registered specimens in position order. Assignment and status are read-only.
Dashes under Slides and Notes mean unavailable. FD13-01 and FD13-03 remain deferred.

Choose **New case**, search in **Select patient**, then select a patient. **Register new patient**
uses the existing form and duplicate review. Either path continues with that patient in the
case dialog. Only submission registers the case. Existing review of uncertain registrations,
draft guards, successful-open history, clinical access checks and lease handling still apply.

## API and implementation

The authenticated, CSRF-protected POST operations under `/api/persistent/case-registry` accept
JSON bodies. Keep identifying criteria out of URLs, logs and durable preferences.
The existing GET accession lookup remains unchanged.

- `search` accepts view, search, assignee, statuses, materials, start, end, sort, descending and
  an optional cursor. The response has rows, a nullable continuation and the configured laboratory timezone. A nonempty page uses
  one projection with a lookahead and one scoped specimen query for at most 50 cases. No total
  count, draft, narrative, lease, version or recent-history retrieval is required.
- `count` accepts the same matching criteria as `search`, excluding sorting and the cursor.
  It returns `{"count": number}` from a single aggregate over the shared authorization and
  filter predicates. The one-report-per-case relationship and specimen existence predicates
  ensure that each qualifying case is counted once. Both operations reject receipt bounds
  after the current date in the configured laboratory timezone.
- `options` accepts category (material or pathologist) and search. It returns id/name pairs
  derived from eligible registered cases.
- Every operation requires case.read, patient.read and either report.read or case.prepare.
  Preparation alone receives null report ID and status. Status search, sorting and filtering
  are unavailable to that projection. Standalone administration or issued access does not qualify.
  The session's can_have_cases flag reflects the existing effective Pathologist check. The server
  independently checks personal scope. No grants, migrations or new dependencies are needed.

Default order is receipt date descending. Other keys use fixed-width accession order, family
then given and middle names, first material, assigned display name or alphabetical lifecycle
label. Missing keys sort last in both directions. Case UUID breaks ties. Continuations encrypt
and authenticate the nullable key and UUID with a purpose-derived session key, fresh nonce,
30-minute expiry and associated principal, laboratory, effective permissions and query.
The registry is a live read. A concurrent change can move a row across a boundary. Press Enter
to refresh from the beginning. An expired continuation requires a fresh query.

`RegistryTable` owns semantic sortable headings, aria-sort and header positioning within
horizontal overflow. The shell retains vertical scrolling. The caller supplies row markup,
navigation and sorting. `useRegistry` cancels replaced searches and keeps one continuation
in flight. It retains ten batches, deduplicates displayed UUIDs and keeps opaque boundary
tokens for earlier windows. A return visit rechecks the server. Account or permission changes
and session lock discard registry state. Search and rows are never stored in browser history.

## Synthetic verification

On disposable PostgreSQL with 5,000 cases, 1,667 in-scope patients, 7,500 specimens, two
statuses and assigned and unassigned cases, a TestClient sample measured 65 ms for the initial
50 rows (21,877 bytes), 59 ms for continuation (21,816 bytes), 42–119 ms for ordinary searches
and 88 ms for combined filtering. These are local samples with fixture authentication.
The material search plan used existing laboratory, patient-to-case and report indexes and
scanned identifiers and specimens for literal matching. Reassess substring costs with larger
production-like distributions before proposing specialized indexes.

A separate Edge test with synthetic responses traversed 1,100 rows in 22 requests. Initial
render including startup was 307 ms. Garbage-collected JavaScript heap was approximately
9.9 MB at 50 rows, 21.7 MB at 500 and 19.4 MB at 1,100. Up to 500 rows were rendered.
These samples exclude native browser memory and do not establish production latency guarantees.

## Phase 13.5A interaction and verification notes

Choose **Filters** to reveal Assigned pathologist, Material and authorized Report status above
From, Until and Clear all filters. The grid wraps on narrow screens. Select multiple registered
materials (up to 30) or statuses with the pointer or arrow keys and Enter. Selections apply
immediately. Escape or leaving the list closes it. Each internal X clears only its own category.
The chips and advanced count remain available when collapsed. The search X preserves filters.

The directory previously displayed an empty match during debounce and network retrieval.
This reproduced for lower, upper and mixed case. After responses arrived, eligible results
matched. PostgreSQL already normalizes Unicode and compares lowercase substrings within
the authorized directory. The client now distinguishes pending, failed and empty replies,
ignores superseded requests and accepts server matches without a second local name test.
An unassigned clinician outside the directory does not become eligible through search.

From and Until restrict each other's calendar inclusively after valid input. Clear either
to release its bound. An inverted typed range remains editable and suspends the query.
The format remains accessible through the input description. The calendar formerly
centered itself if neither side fit. It now remains beside the field with internal scrolling
when needed. Extremely small viewports prioritize reachable controls.

Registry inputs request autocomplete off and the search form suppresses native completion.
Browser history, extensions, password managers and organizational policies can override
this preference. A clean browser profile cannot reproduce a particular owner's stored
suggestions. PathoDesk neither stores these queries as suggestions nor clears browser history.

The 13.5A disposable 5,000-case rerun measured 64 ms for the first page and 62 ms for
continuation. The Edge traversal still requested exactly 22 pages for 1,100 cases, with
500 retained. No total-count query was added. These synthetic measurements include local
timing variation. Both Edge and Chrome checked re-entry after a synthetic search in
isolated profiles. No application list appeared and the submitted term was not replayed.


## Phase 13.5B corrections

The count below the controls shows the exact authorized total for the selected view and
effective criteria. Search or advanced filters add ?matching? to the label. Zero results
display ?0 matching cases?. The browser requests the count independently of the first batch,
debounces typed search, cancels replaced requests, and discards superseded totals. Sorting and
continuation leave the count request alone. Submit search to refresh both results and count.
Count failure leaves row retrieval usable and displays ?Case count unavailable.?

Count and row requests read separate PostgreSQL snapshots. Each result is correct for its
statement snapshot. Concurrent registrations, assignments or report status changes can cause
a temporary mismatch between the total and the visible rows. An explicit refresh rereads both.

**Date received** defaults to **Exact date**, sending the chosen date as both inclusive ISO
bounds. **Date range** supports either bound independently and retains the existing calendar
placement and inclusive reciprocal restrictions. Switching from an exact date copies that date
to both bounds. Switching back retains only a valid equal pair. Future dates are disabled in
the picker and rejected during manual validation and at both API boundaries. Exact date creates
one removable chip. Range bounds create one chip each. Clear all resets the date mode and values
while preserving search, view and sorting.

Universal search and the Assigned pathologist and Material directories already meet the
case-insensitive requirement. The PostgreSQL fixture verified partial and mixed-case terms
against known synthetic records. Phase 14 owns the broader search audit and independent
specimen catalog. See [functional dependencies](PHASE_13_FUNCTIONAL_DEPENDENCIES.md#phase-14-approved-dependencies).

The disposable 5,000-case PostgreSQL fixture measured 13 ms for a plain count, 35 ms for a
mixed-case material search, and 46 ms for a combined personal-view search with status, material,
assignment and date filters through the local TestClient. The initial 50 rows took 45 ms in
the same run. EXPLAIN ANALYZE measured 10.3 ms for the plain aggregate and 32.9 ms for the material
search. Plans used the existing laboratory, patient-to-case and unique case-to-report indexes.
The material search also scanned registered specimens and identifiers for literal matching.
These are synthetic local samples. The count adds one query per effective search or refresh and
needs no added index at this fixture size.


## Phase 13.5C targeted corrections

Owner review of Phase 13.5B passed 16 of 22 checks. Date filtering passed 9 of 9,
case-insensitive search passed 3 of 3, and appearance passed 4 of 4. All six exact-count
checks showed ?Case count unavailable.?

The regular backend workers had started before the Phase 13.5B commit. Vite served the updated
frontend, but the running API returned 404 for the new count route both directly and through
the proxy. The existing row route returned the expected authentication challenge. Restarting
the regular launcher from the updated checkout restored the count route under the normal
PostgreSQL and Keycloak configuration. The count API, authorization and database queries
required no changes. On a count-route 404, the registry now advises saving work and restarting
the launcher. Other count failures retain the existing message. The standard updater already
restarts the application servers together.

The **Date received** heading now shares a row with an **Exact date** / **Date range** segment
group. Native radio controls provide one tab stop and arrow-key selection. The date fields
keep the Phase 13.5B criteria, validation and calendar behavior.

An authenticated read-only check on the regular Windows launcher (Vite 5173, API 8000,
restricted PostgreSQL role and Keycloak) verified totals for views, search and a receipt-date
filter. Sorting and continuation requested rows without requesting another total. Focused
browser regressions cover missing-route guidance, recovery, pointer and keyboard selection,
calendar anchoring, and control alignment across all four appearances and representative
desktop and laptop widths. Phase 13.5C is implemented and awaiting owner acceptance.


The owner verified the exact count correction and accepted date-filter behavior. The final
visual refinement uses the same label typography and color as the other registry filters.
The label, mode selector, and date controls share a compact row when the workspace has room.
Each input wraps with its calendar trigger, and range labels stay beside their inputs.
Clear all filters aligns to the right of its line. Browser checks covered both modes across
400?1920 CSS px, expanded, compact, and hidden navigation, all four appearances and reading
presets, keyboard selection, clearing, and viewport-bounded calendars. Phase 13.5C remains
awaiting owner acceptance of the refined layout.
