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
| `PATHODESK_FHIR_BASE_URL` | Loopback URL with explicit port ending in `/fhir/R4` |
| `PATHODESK_FHIR_ISSUER` | Configured loopback Keycloak realm issuer with explicit port |
| `PATHODESK_FHIR_AUDIENCE` | FHIR resource-server audience |
| `PATHODESK_FHIR_INTROSPECTION_CLIENT` | Separate confidential client for token validation |
| `PATHODESK_FHIR_INTROSPECTION_SECRET` | Server-side secret of the introspection client |
| `PATHODESK_FHIR_CURSOR_KEY` | Stable, secret 32-byte value encoded as hex |
| `PATHODESK_ISSUING_AUTHORITIES` | Approved external identifier namespaces |

In Keycloak, provision a dedicated confidential sender with service accounts enabled and browser and direct password flows disabled. Assign the `pathodesk-fhir` client scope and an audience mapper for the FHIR resource server. Enable the mapper for access tokens and introspection. Set access tokens to at most five minutes. Provision the confidential introspection client separately without human or privileged administration roles. The resource audience can be the introspection client's ID when provider policy requires it. Record the service-account user's subject from the trusted realm. Leave the existing browser client and its MFA flow in their approved configuration. [Keycloak introspection](https://www.keycloak.org/securing-apps/oidc-layers)

Provision the inactive machine attribution user and integration together as the migration owner. `scripts/manage-fhir-integration.py create` takes the label, sender client, service-account subject, selected `--permission` values and `--identifier-system` values. It returns an integration UUID. See the script's `--help` for the supported permissions. Use `enable` and `disable` to change activation. Use `grant INTEGRATION version VERSION` for an exact issued-version grant, or `grant` with `patient` or `request` for independent resource access. `revoke` removes the specified grant. Use a securely configured migration-owner connection and enter secrets using the local development credential procedure. Disable the integration during rotation, replace the relevant Keycloak secret in its intended consumer, then re-enable after verification.

The application role can read integration policy and grants. It cannot grant permissions or rewrite integration identities. The non-human attribution row cannot be activated or assigned human roles. Integrated clinical creation and exchange audit events record the actual integration UUID. A successful audited response represents release preparation and does not establish delivery or receipt.

## Clinical workflow and security boundary

Patient import uses the existing registration and duplicate review logic. Accepted fields are one structured name, exact complete birth date, optional administrative gender and one or more approved external identifiers. The server allocates the internal and laboratory identifiers. A demographic duplicate requires human resolution. Plain POST with an already used identifier returns conflict. To retry idempotently send `If-None-Exist: identifier=urn%3Asynthetic%3Amrn%7CDEMO-1` using an identifier in the payload. Matching requires authorization and equivalent recorded facts. Ambiguous ownership fails the precondition. Sorted identifier locks serialize competing integration POSTs, with database uniqueness remaining authoritative against other writers.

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

The integration supports R4 synthetic exchange. Complete external system interoperability, production institutional identity, licensed terminology verification and full MII conformance remain Phase 12.5 work.

The official HL7 Validator CLI 6.5.26 validated ten actual synthetic API responses as R4 4.0.1 with zero errors and zero notes. The cohort included the CapabilityStatement, OperationDefinition, OperationOutcome, Patient, ServiceRequest, DiagnosticReport, three search Bundles and the authorized document Bundle. The 43 warnings covered optional supporting-resource narrative, Observation performer and examination time, preferred Provenance activity coding and unavailable offline LOINC evidence. The CapabilityStatement advertises the R4 `json` shorthand. HTTP responses use `application/fhir+json`. [R4 CapabilityStatement format](https://hl7.org/fhir/R4/capabilitystatement-definitions.html#CapabilityStatement.format)

The isolated Keycloak 26.8.2 workflow exercised simultaneous conditional creation, report-version grant revocation during generation and an audit failure that prevented release and rolled back an import. Synthetic response files and disposable database schemas were removed after verification.
