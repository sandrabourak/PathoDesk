# Phase 12.5 FHIR R4 verification

The supported target is synthetic, loopback-only exchange. The clinical source of truth
remains PathoDesk's canonical records and immutable issued snapshots. Independent
consumption, base validation, profile assessment, and clinical deployment are separate gates.

## Reproduce the independent exchange

Use the [disposable PostgreSQL test roles](database-runtime.md) and the extracted Keycloak 26.8.2 distribution
from the [FHIR API verification procedure](fhir-r4-api.md#verification). Use the pinned HL7
Java R4 implementation bundled in [Validator CLI 6.5.26](https://github.com/hapifhir/org.hl7.fhir.core/releases/tag/6.5.26).
Its JAR SHA-256 is `3a63b27b228c64aca670d57bcbf11f92440f4a51dbcb8ed27320241bdfde143e`.
The fixture checks the hash before starting the consumer. It sends its two disposable
access tokens through standard input and starts Uvicorn on an ephemeral IPv4 loopback port.
The Java client uses JDK HTTP and the HL7 Java R4 model and parser.

```powershell
$env:PATHODESK_TEST_FHIR_JAVA_JAR = (Resolve-Path 'local-data/validator-6.5.26.jar').Path
$env:PATHODESK_TEST_FHIR_ARTIFACTS = '1'
try {
    & .\.local-python\tools\python.exe scripts/verify-fhir-keycloak.py PATH_TO_EXTRACTED_KEYCLOAK
    if ($LASTEXITCODE) { throw 'Independent FHIR verification failed' }
} finally {
    Remove-Item Env:PATHODESK_TEST_FHIR_JAVA_JAR, Env:PATHODESK_TEST_FHIR_ARTIFACTS
}
```

The Java client saves unmodified responses under `local-data/fhir-validation/independent`.
The existing fixture additionally writes machine and historical exports to `phase124` and
`live` beneath the same ignored directory. To add the existing legacy codec-1 document,
run `python -m unittest discover -s tests -p 'test_fhir_export.py' -k legacy_codec1` with
`PATHODESK_TEST_FHIR_ARTIFACTS=1`. Validate each fixture directory with the pinned
CLI using `-version 4.0.1 -tx n/a` and the package cache documented in the
[export verification procedure](fhir-r4-export.md#verification). Remove the generated JSON
from the three fixture directories after review. The harness stops the disposable listener,
removes its copied Keycloak installation and drops the disposable PostgreSQL schema.

## Capability and evidence boundaries

| Capability | Verification boundary |
|---|---|
| Discovery, Patient and ServiceRequest import and read | Independent Java HTTP scenario plus internal API and database tests |
| Current issued DiagnosticReport and document | Independent Java read, patient-scoped search and document parsing, backed by grant and lifecycle tests |
| Exact-version history, amendments, addenda and corrections | Authorized human export service and existing PostgreSQL lifecycle fixtures |
| Multiple pages and grant changes during response preparation | Java follows three HTTP pages over 24 issued reports with 12 version grants. It rejects cursor reuse by the other service account. Separate PostgreSQL tests check membership changes and authorization during preparation. |
| Protected audit history and fail-closed release | Existing transactional and restricted-role PostgreSQL regressions |
| Saved document | Byte-preserving local file read and reparse by the Java model. No separate FHIR repository was used |
| Public delivery, write-back, REST history, transactions and batch | Outside the supported API |

## Verification results

- Independent Java HTTP and consumption checks passed against two real Keycloak service accounts.
  Java created patients and orders, retried conditional creates, tested a conflicting create, and
  read and searched Patient, ServiceRequest and DiagnosticReport resources. It verified that a different
  account could neither read the new patient nor reuse a continuation cursor. Three HTTP pages contained
  all 12 authorized reports from the 24-report fixture. The single-report scenario verified patient
  isolation, parsed the current document, resolved its local references and reopened its saved bytes.
- The full disposable suite ran 189 tests with 188 passes and one skip for the unavailable separate
  demo database. The live Chromium test passed. Focused FHIR and local terminology runs passed 21
  and 11 tests. The two Keycloak integration scenarios passed, including conditional-create races,
  exact-version and namespace restrictions, protected grant history, and mandatory audit rollback.
- The official base R4 CLI validated 40 fixtures with zero errors. The 24 independent HTTP responses and
  one legacy codec-1 document had 126 warnings and three informational notes. The ten additional
  machine responses and five historical exports had 191 warnings and one informational note.
  Both populated and empty searches for the supported resource types were represented.
  The notes were successful empty-search results. Warnings cover offline LOINC evidence and
  recommendations for narrative, Observation performer and examination time, and Provenance
  activity coding. Authoritative terminology verification was unavailable under offline validation.
- The bounded test verifies unchanged SELECT count between one and five report results, page-size
  limits and lookahead, and grant revocation between continuation requests. The underlying SQL uses
  indexed resource and grant identifiers and batches page safety and audit reads.
  Existing size, serialization and shared worker-rate tests remain in the regression suite.
  These isolated scenarios establish bounded behavior in the exercised cases without a production
  capacity or large-dataset performance estimate.

## MII gap register

The pinned MII Pathology package is **2026.0.2**, SHA-1
`909046879b3f600f23a520fc5a3e8f0cc4527b20`. Its applicable StructureDefinitions declare
**2026.0.0**. The shorthand profile IDs below use the canonical prefix
`https://www.medizininformatik-initiative.de/fhir/ext/modul-patho/StructureDefinition/`.
The register compares the packaged differential to current emitted facts. It is not a
substitute for a complete profile validation run.

The official CLI run explicitly selected the Bundle profile at version `2026.0.0`
using `-ig local-data/mii-patho-2026.0.2.tgz -profile <bundle canonical>|2026.0.0`.
Initialization stopped at missing `de.gematik.isik#5.1.0` in the offline cache, before
applying the profile to the document. The other declared dependencies include MII Meta
and Base `2026.0.x`, Biobank `2026.0.0` and mCODE `2.1.x`. A dependency-complete
local package set is needed for official document and individual-resource profile results.
The gap register reports machine-readable differential findings, not validator verdicts.

| Profile | Material gap | Prerequisite |
|---|---|---|
| `mii-pr-patho-bundle` | Required signature and profile-specific slicing exceed the base R4 document graph. Clinical authorization and issuance are recorded in Provenance. | Approve the profile-specific signature and document rules before representing them. |
| `mii-pr-patho-composition` | Required encounter and attester, custodian, event and section constraints exceed the current historical projection. | Confirm authoritative source facts and profile-specific representation. |
| `mii-pr-patho-report` | Required typed identifiers, references, and result slices extend beyond the emitted base report and existing specimen observations. | Add verified source facts and profile-specific result grouping where clinically approved. |
| `mii-pr-patho-service-request` | Imported requests retain recorded identifiers, intent, status, code or text, and optional authored time and requester. The profile additionally requires identifier typing and prescribed category, encounter and requester evidence. Legacy snapshots may omit the resource. | Establish missing authoritative order and encounter facts and licensed terminology evidence. |
| `mii-pr-patho-specimen` | The current historical specimen projection does not establish all typed identifier or required collection method evidence. | Confirm source and licensed terminology requirements before expanding representation. |
| `mii-pr-patho-base-observation` and finding/group profiles | Structural codes and verbatim text do not establish profile-specific categories, slices or coded observations. | Approve structured findings and authoritative code membership. |

Do not treat unavailable offline LOINC or SNOMED CT evidence as a negative clinical finding,
an invalid clinical code, or a successful authoritative terminology check. Production exchange,
clinical validation and full MII conformance remain separate decisions.
