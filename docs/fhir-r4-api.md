# PathoDesk FHIR R4 API

Phase 12.4 provides a loopback-only synthetic interoperability service backed by canonical PostgreSQL records and issued clinical versions. The existing browser API uses its existing cookies, MFA and clinical permissions. FHIR machine requests use Bearer authentication and separate owner-managed grants.

## Supported interactions

| Endpoint | Interaction |
| --- | --- |
| `GET /fhir/R4/metadata` | CapabilityStatement |
| `GET /fhir/R4/OperationDefinition/pathology-document` | Custom document operation declaration |
| `GET /fhir/R4/Patient/{id}` | Granted or integration-created canonical patient |
| `GET /fhir/R4/Patient?identifier=system%7Cvalue` | Exact authorized identifier lookup |
| `POST /fhir/R4/Patient` | Register a canonical patient |
| `GET /fhir/R4/ServiceRequest/{id}` | Granted or integration-created examination request |
| `GET /fhir/R4/ServiceRequest?identifier=system%7Cvalue` | Exact authorized order identifier lookup |
| `POST /fhir/R4/ServiceRequest` | Import an examination request awaiting accession |
| `GET /fhir/R4/DiagnosticReport/{id}` | Current, granted, exchange-eligible R4 summary |
| `GET /fhir/R4/DiagnosticReport?patient={id}` | Current eligible summaries in authorized patient scope |
| `GET /fhir/R4/DiagnosticReport/{id}/$document` | Current eligible pathology document Bundle |

Clinical requests use `application/fhir+json`. Compatible `application/json` is accepted. Creates return 201 and a configured-base Location. A matching conditional create returns 200. Only `Prefer: return=representation` is supported. Errors are sanitized OperationOutcome resources. Authentication failures include a Bearer challenge and request throttling returns Retry-After. Unsupported parameters, unsupported content, malformed JSON and unrecognized interactions produce non-success responses. All responses on the supported surface use no-store.

Patient and order searches require an exact system/value tuple. This subset excludes token modifiers, escaped delimiter values, include, chained and other search expressions. Report search accepts `UUID` or `Patient/UUID`. The default page size is 10 and the maximum is 20. The integrity-protected five-minute cursor binds the sender, resource, patient, count and position. The server reapplies authorization on each page. Search Bundles include a self link and match entries. Report searches include a next link when another authorized page exists. An unsafe matching page fails closed and exposes no partial result set. The API does not calculate an unrestricted total.

## Local configuration and Keycloak

Use the standard Windows updater to apply migration `0015_fhir_interoperability` and refresh advisory schema checks and restricted grants before enabling exchange. The normal launcher still performs no schema writes. Downgrade refuses installations with FHIR attribution records. Preserve those records by restoring a verified pre-upgrade backup if a rollback is required.

Configure the following server-side settings only in an explicitly authorized loopback synthetic installation. The reverse proxy is outside the supported local mode. Bind the backend to loopback and avoid proxy-header processing for FHIR. Incoming forwarding headers are rejected and generated URLs come from trusted configuration.

| Setting | Purpose |
| --- | --- |
| `PATHODESK_ENVIRONMENT=development` | Required for synthetic operation |
| `PATHODESK_FHIR_ENABLED=1` | Explicit opt-in |
| `PATHODESK_FHIR_BASE_URL` | Loopback URL with explicit port and exact `/fhir/R4` |
| `PATHODESK_FHIR_ISSUER` | Configured loopback Keycloak realm issuer with explicit port |
| `PATHODESK_FHIR_AUDIENCE` | FHIR resource-server audience |
| `PATHODESK_FHIR_INTROSPECTION_CLIENT` | Separate confidential client for token validation |
| `PATHODESK_FHIR_INTROSPECTION_SECRET` | Server-side secret of the introspection client |
| `PATHODESK_FHIR_CURSOR_KEY` | Stable, secret 32-byte value encoded as hex |
| `PATHODESK_ISSUING_AUTHORITIES` | Approved external identifier namespaces |

In Keycloak, provision a dedicated confidential sender with service accounts enabled and browser and direct password flows disabled. Assign the `pathodesk-fhir` client scope and an audience mapper for the FHIR resource server. Enable the mapper for access tokens and introspection. Set access tokens to at most five minutes. Provision the confidential introspection client separately without human or privileged administration roles. The resource audience can be the introspection client's ID when provider policy requires it. Record the service-account user's subject from the trusted realm. Leave the existing browser client and its MFA flow in their approved configuration. [Keycloak introspection](https://www.keycloak.org/securing-apps/oidc-layers)

Provision the inactive machine attribution user and integration together as the migration owner. `scripts/manage-fhir-integration.py create` takes the label, sender client, service-account subject, selected `--permission` values and `--identifier-system` values. It returns an integration UUID. See the script's `--help` for the supported permissions. Use `enable` and `disable` to change activation. Use `grant INTEGRATION version VERSION` for an exact issued-version grant, or `grant` with `patient` or `request` for independent resource access. `revoke` removes the specified grant. Use the migration-owner connection in `PATHODESK_DATABASE_URL` with an explicit loopback host and port,
the `pathodesk` database and schema, and the `pathodesk_migrator` login. Supply the password through the existing
local credential procedure or a process-scoped `PGPASSWORD`. The command verifies the server-side database,
session user, schema owner and migration head before it writes. The disposable test path accepts only
`pathodesk_test_runner` and an isolated `pathodesk_test_<uuid>` schema in `pathodesk_test`. Disable the integration during rotation, replace the relevant Keycloak secret in its intended consumer, then re-enable after verification.

The application role can read integration policy and grants. It cannot grant permissions or rewrite integration identities. The non-human attribution row cannot be activated or assigned human roles. Integrated clinical creation and exchange audit events record the actual integration UUID. A successful audited response represents release preparation and does not establish delivery or receipt.

## Clinical workflow and security boundary

Patient import uses the existing registration and duplicate review logic. Accepted fields are one structured name, exact complete birth date, optional administrative gender and one or more approved external identifiers. The server allocates the internal and laboratory identifiers. A demographic duplicate requires human resolution. Plain POST with an already used identifier returns conflict. To retry idempotently send `If-None-Exist: identifier=urn%3Asynthetic%3Amrn%7CDEMO-1` using an identifier in the payload. Matching requires authorization and equivalent recorded facts. Ambiguous ownership fails the precondition. Sorted identifier locks serialize competing integration POSTs. A conditional match then locks the canonical
patient row before comparing demographics or loading identifiers. Human corrections take the same row lock.
The matched path acquires no demographic matching advisory lock. Database uniqueness remains authoritative
against other writers.

The ServiceRequest subset accepts a single external order identifier, an authorized local patient reference, `status: active`, `intent: order`, a verified examination concept or explicit text, optional authored date or zoned dateTime, optional established referring directory reference and optional notes. Unverified coded concepts and unsupported elements or extensions are rejected. Inbound specimen references are unavailable because there is no independent specimen grant contract. The order UUID is allocated at import and remains stable through accession. The order does not create a case or assert receipt. An authorized accessioning user supplies the `examination_request_id` and actual `date_received` through the existing case registration API. Only the matching patient can be linked. Unique, protected case linkage prevents re-accessioning the same request. The accession number remains independently allocated.

Finalization captures the linked request in the immutable authorization snapshot. The document includes the recorded request, local DiagnosticReport and specimen links, and request facts in narrative. Addenda carry the selected historical facts. Earlier sealed snapshots are not enriched. Standalone DiagnosticReports use a limited REST summary and ordinary Patient references. Nested document access grants no independent Patient, ServiceRequest, or historical-version access.

Provider introspection is authoritative at request authentication, uses bounded local I/O, and happens outside clinical database locks. The server verifies active access-token type, configured issuer and audience, sender client and subject, token time and required scope. PostgreSQL then applies the specific local permission, operating laboratory, exact version or resource grant, and clinical safety. Final local authorization is a READ COMMITTED statement under the applicable clinical locks. A revoke visible before that decision applies to the operation. Later changes apply to later decisions. A decision cannot retract an already released payload. Provider revocation after introspection can only be observed on a subsequent provider check. Browser requests use a separate worker-bound account/session assertion and cannot serve as machine credentials.

Report access selects only the current issued version under the report lock, then applies the lineage-wide safety policy and explicit version grant. An older grant never authorizes a fallback. The machine representation uses the explicit `r4-1` Bundle derivation discriminator, including predecessor document identifiers. Changes to released meaning require a new explicit representation version. Report, observation and clinical version identities and the trusted synthetic business namespace retain their established rules. REST history and production external exchange remain outside the supported scope.

Incoming bodies are capped at 64 KiB with depth, collection and query limits. Repeated JSON keys, unsupported numeric values and unsafe characters fail closed. Shared PostgreSQL minute windows bound pre-authentication traffic and per-integration operations, with a tighter document/report-search bucket. Clinical queries are bounded, report items are locked in UUID order, and safety metadata is batched across the result page. FHIR paths are excluded from Uvicorn access logs to avoid retaining sensitive identifier criteria. Deployments must keep equivalent protections on any future proxy. No remote references are dereferenced.

## Verification

Use the existing disposable database test environment and the local extracted Keycloak distribution. The following fixture runs a real Client Credentials exchange in a copied installation and destroys the disposable realm afterward.

```powershell
$env:PATHODESK_TEST_FHIR_ARTIFACTS = '1'
& .\.local-python\tools\python.exe scripts/verify-fhir-keycloak.py PATH_TO_EXTRACTED_KEYCLOAK
Remove-Item Env:PATHODESK_TEST_FHIR_ARTIFACTS
```

The test registers and conditionally reuses a synthetic patient, imports and reuses an order, accessions the actual receipt, authorizes a report as a human clinician, and requires an explicit grant before machine summary and document retrieval. It checks refusal after grant revocation and on a subsequently issued ungranted version. Test JSON is written only on opt-in to the ignored `local-data/fhir-validation/phase124` directory. Run the pinned HL7 Validator CLI described in the [export verification procedure](fhir-r4-export.md) against that directory with `-version 4.0.1 -tx n/a`. Remove generated clinical fixture JSON after validation.

The integration supports R4 synthetic exchange. Phase 12.5 is the independent interoperability verification milestone. Production institutional identity, licensed terminology evidence and full MII profile validation remain unresolved and require separate evidence and scope.

The official HL7 Validator CLI 6.5.26 validated ten actual synthetic API responses as R4 4.0.1 with zero errors and zero notes. The cohort included the CapabilityStatement, OperationDefinition, OperationOutcome, Patient, ServiceRequest, DiagnosticReport, three search Bundles and the authorized document Bundle. The 43 warnings covered optional supporting-resource narrative, Observation performer and examination time, preferred Provenance activity coding and unavailable offline LOINC evidence. The CapabilityStatement advertises the R4 `json` shorthand. HTTP responses use `application/fhir+json`. [R4 CapabilityStatement format](https://hl7.org/fhir/R4/capabilitystatement-definitions.html#CapabilityStatement.format)

The isolated Keycloak 26.8.2 workflow exercised simultaneous conditional creation, report-version grant revocation during generation and an audit failure that prevented release and rolled back an import. Synthetic response files and disposable database schemas were removed after verification.

## Phase 12.4 corrective hardening

Patient and ServiceRequest results are serialized before the final authorization statement. That statement
checks current integration state, expiry, grants, search membership and namespace scope together. Identifier
searches keep the entire initial namespace set as part of the decision, including for an empty result.
DiagnosticReport searches prepare their complete Bundle and cursor before the final membership check.
Imports, including conditional-create matches, finish serialization before success auditing and commit.
Failed preparation or commit releases no clinical bytes. If delivery fails after commit, repeat the same
conditional create to recover the existing authorized result.

A document's exact-version grant permits release only when the integration can receive every external
identifier namespace recorded for the historical Patient and examination request. The laboratory-assigned
patient identifier, internal document/business identifiers, local references and terminology system URLs
are evaluated according to their own roles. A scope mismatch denies the whole document. Identifiers are never
removed from an immutable document to accommodate a narrower grant.

The existing clinical audit endpoint exposes per-resource exchange events with canonical patient and, for
report results, report and exact version associations. Search hits share a correlation identifier. The
administrative endpoint exposes integration management, empty searches and rejected exchange requests
without attaching unverified clinical identities. Events from earlier implementations remain append-only
and entries missing a recorded association may not appear in the intended scoped history. Rate-limit
rejections do not add a per-rejection audit write.

Use the same test and validator procedures above. The Keycloak fixture provisions two independent
machine clients in its disposable realm. It exercises the owner management CLI rather than inserting
integration policy directly. The shared limit and Uvicorn logging tests run with the disposable backend
regression suite.

The corrective verification used the disposable PostgreSQL backend runner, the isolated two-client Keycloak
runner, the existing live Chromium test, and HL7 Validator CLI 6.5.26 with R4 4.0.1 and `-tx n/a`.
The backend ran 187 tests with 186 passing and the separate disposable demo test skipped. The focused
FHIR suite ran 19 tests and the terminology suite ran 11, all passing. The two-client Keycloak and
live Chromium workflows passed. Ten actual API fixtures had zero validator errors, 43 warnings and
zero notes. Warnings cover the same offline terminology and optional resource guidance described above.

The database tests exercise namespace changes after preparation, empty-search deactivation, exact-version
and namespace document denial, canonical patient row locking, multipage grant revocation, shared rate
counters, and real Uvicorn access-log suppression. Injected serialization, mandatory audit and deferred
commit failures exercise non-release and rollback. The live provider run verifies Client Credentials and
independent grants for two real service accounts. Individual malformed claims and provider response
variants are isolated boundary tests rather than separate live Keycloak realm scenarios.

## Phase 12.4 final corrective hardening

- Clinical exchange auditing checks the canonical laboratory, integration and patient together
  with the request owner or issued report version, where applicable. Search audits validate the
  whole released page in one batch. The clinical audit view applies the same checks to historical
  FHIR events and retains its separate clinical-read permission requirements. Report and version
  associations resolve to the original case through permanent database relationships. Administrative
  grant events show the integration, opaque grant ID, grant type and whether the operation changed
  anything. The granted clinical resource ID is excluded from that view.
- Report-to-case and case-to-patient links are immutable. DiagnosticReport searches refresh ORM
  objects after locking the selected reports. The final statement compares report, issued version,
  patient and live status for the bounded page and lookahead. Scope changes return a FHIR conflict.
  Continuation requests authorize independently, so changing data can change subsequent pages.
  The [PostgreSQL statement snapshot](https://www.postgresql.org/docs/current/transaction-iso.html)
  remains the authorization boundary.
- The owner CLI checks the repository's Alembic head, the actual loopback connection and schema,
  the shared runtime grant and trigger policies, object ownership, and FHIR table constraints
  before mutation. The CLI reports a sanitized rejection and leaves repairs to the database owner.
- Audit history identifies machine integrations explicitly. New FHIR events record a display label
  at audit time, and older events fall back to the stable integration ID. Provisioning is attributed
  to System. Clinical authors and authorizers continue to come from the historical report version.

Verification used `python -m unittest discover -s tests -p 'test_fhir*.py' -v` and the full
disposable PostgreSQL backend suite with the live Chromium test enabled. The FHIR tests passed
19 of 19. The full suite passed 186 of 187, with the separate demo-database test skipped because
its disposable target was absent. The live Chromium test passed. The focused PostgreSQL rerun of
`test_live_clinical_access_and_handover` also passed with the audit fallback exercised. It covers
disabled audit triggers, a missing grant constraint, excess runtime privileges, report reassignment
restrictions, revocation during report preparation, idempotent grant auditing, and preserved audit
attribution after rename and disablement.

The existing two-service-account Keycloak verification passed on 26.8.2. The generated API fixtures
were checked with HL7 Validator CLI 6.5.26 against R4 4.0.1 with `-tx n/a`. All 10 fixtures had zero
errors and zero notes. The 43 warnings match the offline terminology and representation advice
listed above. The synthetic API fixtures were removed, and each PostgreSQL run reported zero
disposable schemas remaining. The frontend build and the focused Playwright audit-history scenario
passed. The audit fallback itself was exercised by injecting a database failure at the audit
boundary. The provisioning checks do not replace administrative inspection of migration history
and trigger definitions.

## Phase 12.4 closure

The provisioning transaction preserves the canonical grant target in the immutable audit event,
including effective revocation and idempotent creation. A revoke with no matching grant records
neither an opaque grant ID nor a verified target. Both cursor and offset audit API views exclude
the storage-only target. Older events may lack this data and are preserved as recorded.

For a local historical investigation, the authorized migration owner may use their existing
approved loopback database connection. Start a read-only transaction and select only the
relevant integration by UUID. Keep the output inside this trusted maintenance boundary.

```sql
BEGIN READ ONLY;
SELECT occurred_at, correlation_id, outcome, details->>'operation' AS operation,
       details->>'grant_id' AS grant_id, details->>'grant_kind' AS grant_kind,
       details->>'verified_grant_target' AS verified_target, details->>'changed' AS changed
FROM pathodesk.audit_events
WHERE action = 'fhir.integration_manage'
  AND resource_id = CAST(:integration_uuid AS uuid)
ORDER BY occurred_at, id;
ROLLBACK;
```

Bind `integration_uuid` using the local client. This procedure uses existing database-owner
access and grants no additional application or administrative audit permissions.

DiagnosticReport search captures its original report/version membership as scalar keys, refreshes
the selected ORM objects after locking the page, and compares the serialized scope against the
final authorization statement. Machine Patient creation supplies a trusted integration label and
one correlation UUID to both the native registration audit and the exchange audit. Conditional
reuse records only its own exchange event.

The inbound authored date accepts a complete calendar date or a zoned timestamp with seconds.
The offset cannot exceed ±14:00, and individual time and offset components must be in range.
Partial dates and leap seconds remain outside the supported inbound subset. Accepted text retains
its original offset and precision. Exact search, conditional criteria and imported identifiers use
the same bounded token grammar. PathoDesk's general issuing-authority directory and historical
export retain their broader domain; new FHIR integration namespaces must fit the exact-token
subset. Previously recorded identifiers retain their original spelling. [HL7 R4 dateTime definition](https://hl7.org/fhir/R4/datatypes.html#dateTime)

Closure verification ran the FHIR unittest discovery suite (21 passed), the terminology suite
(11 passed), the complete disposable PostgreSQL backend suite (188 passed and one skipped without
a separate disposable demo database), and its live Chromium regression (one passed). The
independent Keycloak 26.8.2 run passed with two machine service accounts. The PostgreSQL tests
covered a permitted revision committed between the initial query and page lock, pre-decision
grant revocation, mandatory import and grant audit rollback, and durable grant target redaction.
The inbound transport test confirmed malformed orders produced sanitized outcomes and no order.

HL7 Validator CLI 6.5.26 with R4 4.0.1 and `-tx n/a` reported zero errors across ten actual API
responses and five historical document exports. The API responses had 42 warnings and one
informational note because this run captured an empty ServiceRequest search. Its populated
search is separately exercised by the integration test. The historical exports had 149 warnings
and no notes. Warnings cover offline LOINC evidence and recommendations for supporting-resource
narrative, Observation performer and examination time, and Provenance activity coding. Both
generated fixture sets and the created disposable infrastructure were cleaned up.
