# Cases registry · Phase 13.5

Implemented, awaiting owner acceptance. The owner accepted the Phase 13.4 shell at `7b3bcd2`.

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
  an optional cursor. The response has rows and a nullable continuation. A nonempty page uses
  one projection with a lookahead and one scoped specimen query for at most 50 cases. No total
  count, draft, narrative, lease, version or recent-history retrieval is required.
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
