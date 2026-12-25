# Proposed implementation roadmap

Each milestone delivers a locally testable increment using synthetic records. Milestones 1 through 4 cover the report engine, reusable templates, educational template expansion, and the local graphical editor. Approve subsequent milestones before implementation.

The six pre-database work packages and the patient-centered refactoring prepare the local prototype for conceptual database design for an independent laboratory. Use the [authoritative requirements](requirements.md) for approved boundaries and deferred work.

| Milestone | Scope | Acceptance check |
| --- | --- | --- |
| 1. Basic pathology report engine | Model patients, identifiers, cases, specimens, and reports with Python and Pydantic. Render a plain-text report in the terminal using synthetic data. | A patient has multiple cases, a report can include multiple specimens, and tests verify identity, validation, and readable output with specimen findings in the right place. |
| 2. Specimen-specific template engine | Validate reusable JSON definitions and generate narrative and synoptic text. Include one original educational endoscopic biopsy gross description template. | Tests cover selection validation, conditional fields, measurement formatting, singular and plural, multiple choices, and omission of absent optional content. |
| 3. Template expansion and terminal demonstration | Add gastric, colorectal, and breast educational templates, measurement ranges, and grouped prompts. Preview, edit, and apply draft section text in the terminal. | Both output modes work with the same engine for every template. Tests distinguish omitted, absent, and unassessable findings and verify that explicit replacement preserves other specimen content. |
| 4. Local graphical report editor | Add React, TypeScript, Vite, and a stateless FastAPI adapter. Create and edit one in-memory report with multiple specimens, generate previews, and reopen confirmed template forms to update their contributions. | Switching specimens preserves their content. Preview and form edits remain provisional until confirmed. Manual edits to a contribution require explicit placement if its range becomes ambiguous. |
| Pre-database patient-centered refactoring | Register and find independent patients, edit demographics separately and create reports against existing patients. Save and reopen incomplete drafts within the backend session. | Multiple cases keep one patient identity. Report snapshots cannot update demographics and saved drafts retain template contributions. |
| 5. Local records and saved drafts | Design persistence for an independent laboratory. Prefer lossless JSON working drafts and relational canonical records and completed findings. Plan exclusive editing and separate demographic updates. | Save and reopen an incomplete draft, preserve specimen ownership and order, and keep ordinary draft saves separate from completed report versions. |
| 6. Identity, access, and report lifecycle | Add authentication, backend authorization, report completion and amendment, protected change history and deletion workflows. Plan development-only Superadmin access with production exclusion. | Marking a report done creates a recoverable clinical version. Amendments and restoration preserve history. Clinical authority stays separate from technical administration. |
| 7. Interoperability and deployment | Validate FHIR mapping against the chosen MII profile. Prepare secure laboratory-hosted and external-server deployment, including encrypted connections, protected storage and auditing, and backup restoration. | Synthetic reports pass the agreed profile validation. A deployment exercise verifies access controls, report integrity and backup restoration before use with clinical data. |

## Phase 7 · Database development roadmap

The phase and step labels below track database design within the project roadmap. The milestone numbers above track application delivery.

| Step | Scope | Status |
| --- | --- | --- |
| 1 | Define what information needs to be stored | Completed |
| 2 | Define entities and their relationships | Completed |
| 3 | Design tables and columns | Completed |
| 4 | Define primary and foreign keys | Completed |
| 5 | Define business identifiers and numbering | Completed |
| 6 | Define constraints and validation | Completed |
| 7 | Confirm database architecture and technology | Completed |
| 8 | Implement database schema, numbering and integrity foundations | Completed |
| 9 | Implement database migrations | Completed, including live non-owner application-role verification |
| 10 | Connect the Python backend to PostgreSQL | Completed, including restricted development login and live transaction verification |
| 11 | Implement persistent clinical services | Completed for the separate local PostgreSQL API |
| 12 | Integrate the report editor with persistent clinical services | Completed, including the project owner's Windows restart check |
| 13 | Populate and verify a reproducible synthetic clinical dataset | Completed in the local development database |
| 14 | Verify database persistence, relationships, integrity and recovery | Completed and accepted by the project owner on 2026-12-07 |

The [approved conceptual ERD](database-erd.md) records entities, relationships and snapshot boundaries. The [logical data dictionary](database-data-dictionary.md) documents the tables and columns. The [logical key design](database-keys.md) defines primary and foreign keys. The [approved Steps 5–7 policies](database-policies.md) govern identifiers, validation and technology. The [schema foundation](database-schema.md) records Step 8. The [migration guide](database-migrations.md) records migration commands and privileges. The [database runtime guide](database-runtime.md) describes the connection layer. The [persistent clinical API](database-persistence.md) records Step 11 and the requirements for editor integration.

## Application-wide navigation integration

The navigation milestone adds routed Reports and Patients workspaces, individual report and patient routes, in-app discard and save decisions, and a session-scoped recent report list. It builds on the Phase 7 draft and lease APIs and leaves the remaining Phase 8 patient-management work independent. See the [navigation guide](gui.md#navigate-the-workspace) for route and persistence behaviour.

## Architecture and tooling

The [synthetic dataset guide](synthetic-dataset.md) documents the generator, its recovery procedure and the local scenario index.

The [database verification report](database-verification.md) records Step 14 evidence, remaining limitations and the manual acceptance checklist.

- Diagnosis is report-wide and retains specimen context on confirmed diagnostic template contributions. Future multi-section generation may create several independent contributions from one confirmed interaction. Date received stays case-level while specimen receipt dates remain a possible extension.
- The future lifecycle must distinguish an editable draft, finalized clinical report, amendment in progress and amended finalized report. Finalized content remains recoverable and changes through a repeatable amendment workflow. The relationship between marking done, clinical version creation, finalization, signing and release remains a lifecycle design decision. Future authorization must evaluate unresolved Diagnosis and specimen findings reviews.
- Prototype preview and print consume the validated clinical response and always show unsigned draft status. Genuine authorization will require a verified signer, an authorized transition, an immutable issued snapshot and an audit record. Imported signature metadata alone has no authorization effect.
- The pre-database specimen integrity work adds a draft-only unresolved findings review indication. Future report authorization should check for unresolved specimen reviews before allowing authorization and keep that check separate from template applicability. Review acknowledgment records that the retained text was reviewed and has no signing or authorization effect. Authorization rules remain future work.
- The first milestone uses Pydantic to validate the Python domain model independently of HTTP, storage, and the UI. Tests use Python's built-in unittest runner.
- Represent patient identifiers as a collection separate from the internal ID. Start with a proposed local identifier subset using a namespace URI (`system`) and a string (`value`). This keeps a path open to FHIR identifiers while leaving full resource mapping to the interoperability milestone. [HL7 R4 Identifier](https://hl7.org/fhir/R4/datatypes.html#Identifier)
- The template engine uses Pydantic to validate definitions and produces plain strings independently of report records. FastAPI exposes the Python services to the local graphical editor. The schema foundation uses PostgreSQL with relational records and JSONB. Historical storage codecs and migration tooling remain open.
- Versioned template management remains future work. Earlier report text must remain intact when a template changes.
- Keep template validation and rendering independent of React. Persist accepted report text against the relevant case or specimen so its contents remain stable across template updates. Define the signed snapshot before implementing finalization.

## Open decisions

The [database design context](../DATABASE_DESIGN_CONTEXT.md) records pre-database verification. The schema foundation records database enforcement and the remaining service and migration decisions.

| Resolve by | Decision |
| --- | --- |
| Milestone 5 | Design enforcement of the approved cardinalities and ownership, laboratory accession scope, identifier uniqueness, matching and mandatory identifier rules, and the physical representation of referring organizations and historical snapshots. Design lease ownership and recovery, independent demographic updates, and exact persistence boundaries. Review demographics, partial dates and locale needs. |
| Milestone 6 | Define clinical completion and authorization, roles, allowed signers, administrator correction boundaries, external clinician access, audited lock release, and development Superadmin provisioning and production exclusion. Define issuance, retention and deletion policies. |
| Milestone 7 | Confirm the target MII profile and version, exchange workflow, and deployment ownership. |

The specification has no direct contradiction. Two areas need explicit rules. Administrative corrections must respect the integrity of signed content, including any identifying fields included in a signed snapshot. Deletion requests must be reconciled with retention of signed versions and audit events before any permanent removal is implemented.

## Phase 9.1 authentication and user identity

The Keycloak-backed identity and session integration is implemented for local synthetic development. Disposable end-to-end verification with Keycloak, TOTP, Edge and PostgreSQL passed. Shared encrypted session storage supports multiple workers. The owner's regular local realm and two accounts require separate provisioning. See [identity setup and acceptance](authentication.md). Phase 9.2 resource authorization and Phase 9.3 account administration remain separate.

## Phase 9.2 roles, permissions and clinical access

See [clinical access](clinical-access.md) for role grants, the accessioning and handover workflows, and local upgrade steps. Account administration remains Phase 9.3.

### Phase 9.3 administration and personalization

The [administration guide](administration.md) covers the account directory, invitation and recovery, profile preferences, persistent recent-report history, and controlled maintenance of the separate disposable demo.

### Phase 9.4 workspace stabilization

The [editor guide](gui.md) describes persistent autosave, conflict recovery and sign-out protection. The [authentication guide](authentication.md) describes workspace locking and same-user recovery. Future work queues, signing, amendments and advanced laboratory administration stay in their planned phases.

The Phase 9 acceptance corrections separate suspension from credential recovery, add confidential printable invitation handoffs, move editing between tabs through save and lease release, and place the Windows launcher children in a dedicated process job. Automated email delivery remains deferred to identity deployment setup.

## Phase 10 · Laboratory administration

- **10.1 · Completed.** The project owner approved the laboratory administration scope and safeguards.
- **10.2 · Completed.** The [laboratory administration guide](laboratory-administration.md) covers the operating profile, referral directory, permissions and effective preferences. Migration and regression results are recorded in [database verification](database-verification.md#phase-102-laboratory-administration).
- **10.3 · Pending final manual retest.** Fix 10-B01 covers [recorded referral corrections](laboratory-administration.md#correcting-an-existing-referral-on-a-case).

### Product refinement backlog

Defer the following Phase 10.3 findings to the comprehensive UX/UI refinement stage.

- **10-U01.** Laboratory profile label and value alignment, excessive vertical scrolling, wasted horizontal space and inconvenient edit-button placement.
- **10-U02.** Referral directory action alignment, insufficient separation between names and statuses, and oversized search controls.
- **10-U03.** Weak hierarchy and inefficient layout in laboratory preferences.
- **10-U04.** Inconsistent Administration navigation button styling, underlined labels and insufficient separation from page content.

## Phase 11 · Report lifecycle, audit and accountability

- **11.1 · Report status management.** See the [status controls and export rules](report-status.md).
- **11.2 · Immutable audit and collaborative editing.** See [audit infrastructure](audit.md).
- **11.3 · Implemented.** [Report finalization, signing and issuance](report-finalization.md).
- **11.4 · Implemented.** [Amendments and addenda](report-revisions.md).
- **11.5 · Implemented.** [Report history and administrative audit interface](audit.md#retrieval-and-deployment).

## Phase 12 · FHIR interoperability

- **12.1 · Implemented.** [FHIR R4 architecture and mapping foundations](fhir-r4-architecture.md).
- **12.2 · Implemented.** [Clinical terminology values, catalogue and R4 datatypes](clinical-terminology.md).
- **12.3 ? Implemented.** [Authorized synthetic base R4 document export](fhir-r4-export.md).
- **12.4 ? Implemented.** [Synthetic FHIR R4 exchange](fhir-r4-api.md).
- **12.5 · Complete within synthetic R4 scope.** [Independent interoperability and conformance evidence](fhir-r4-verification.md).

The [FHIR export contract](fhir-r4-export.md) describes the Phase 12.3 export and how Phase 12.4 represents recorded examination requests.

The [Phase 12.4 corrective hardening](fhir-r4-api.md#phase-124-corrective-hardening) verifies synthetic exchange provisioning, authorization, auditing and transactional response preparation. The [final corrective pass](fhir-r4-api.md#phase-124-final-corrective-hardening) covers canonical audit associations, report search consistency, provisioning integrity and machine attribution. The [Phase 12.4 closure record](fhir-r4-api.md#phase-124-closure) covers protected grant history, post-lock refresh, correlated machine registration and inbound validation. Phase 12.5 verified the supported synthetic exchange through the independent HL7 Java R4 client and official base validation. Dependency-complete MII profile validation and authoritative terminology verification remain deferred.

## Phase 13 · UX/UI refinement, branding and exported document design

- **13.1 — Baseline and architecture audit**
  - **13.1A — Technical inventory and architecture audit complete.** [Technical baseline](PHASE_13_BASELINE.md).
  - **13.1B — Visual and functional inventory complete.** [Observed baseline and owner review](PHASE_13_VISUAL_BASELINE.md).
  - **13.1C — Finalization of design specifications complete.** [Approved design](PHASE_13_DESIGN_SPECIFICATION.md), [functional dependencies](PHASE_13_FUNCTIONAL_DEPENDENCIES.md) and [owner UX backlog](PHASE_13_UX_BACKLOG.md).
- **13.2 — Design system, theme engine and personalization.** [Theme and preference contract](PHASE_13_THEME_AND_PREFERENCES.md).
- **13.3 — Reusable UI components and development-only component playground.**
  - **13.3A — Shared actions, icon registry, tooltips, shortcuts and playground foundation. Completed.** Owner accepted the calibrated foundation and approved the contextual action and selected navigation treatments. [Component contract and review instructions](PHASE_13_INTERACTION_COMPONENTS.md).
  - **13.3B — Forms, dates, dropdowns, validation and dialogs.** [Owner accepted at `44d17d4`](PHASE_13_INTERACTION_COMPONENTS.md#phase-133b-form-controls).
  - **13.3C — Semantic feedback, notifications and operation states.** [Implemented for owner review](PHASE_13_INTERACTION_COMPONENTS.md#phase-133c-feedback).
- **13.4 - Application shell and navigation.** Owner accepted at `7b3bcd2`.
- **13.5 - [Cases registry reference page](cases-registry.md).** Completed and owner accepted through Phase 13.5C at `b04d67e530eb6ca4db318c99c4356749a4a31e38`.
  - **13.5A - Cases registry refinement.** Completed within the accepted Phase 13.5 scope. Shared filter controls, inline statuses, date ranges and calendar placement.
  - **13.5B - Final Cases registry corrections.** Initial owner review passed 16 of 22 checks. Date filtering (9/9), case-insensitive search (3/3), and appearance (4/4) passed. The stale running backend blocked the six exact-count checks during that review. The owner verified the count correction in Phase 13.5C. [Registry verification](cases-registry.md#phase-135b-corrections).
  - **13.5C - Targeted final corrections.** Completed and owner accepted, including the final compact date-filter layout. Restored count retrieval in the regular runtime, added restart guidance for stale backends, and replaced the date-mode dropdown with accessible segments. [Live verification](cases-registry.md#phase-135c-targeted-corrections).
- **13.6 — Clinical workspace migration.**
  - **13.6A - Report editor workspace architecture.** Owner accepted at `99230e2`. [Workspace and verification](PHASE_13_DESIGN_SPECIFICATION.md#phase-136a-report-editor-workspace). The integrated formatting toolbar is approved in principle and pending a separate representation and output contract.
  - **13.6B - [Specimen navigation and workspace identity](PHASE_13_DESIGN_SPECIFICATION.md#phase-136b-specimen-navigation-and-workspace-identity).** Implemented, awaiting owner acceptance. Individual specimen colors, sticky navigation and a continuous colored boundary remain deferred.
- **13.7 — Administrative workspace migration.**
- **13.8 — Advanced interactions and workflow efficiency.**
- **13.9 — Exported document design.**
- **13.10 — Comprehensive validation.**
- **13.11 — Cleanup and consolidation.**

The [UX/UI guidelines](ux-ui-guidelines.md) and [approved visual direction](../BRAND_GUIDELINES.md#approved-phase-13-appearance-direction) govern future work. Separately approve the operational worklist, slide readiness and shared notes prerequisites before enabling dependent runtime surfaces in 13.6. Roadmap approval sets the sequence. Each later milestone requires explicit scope approval before work begins.


## Phase 14 - Functional Refinement & Feature Freeze

- **Independent specimen catalog.** Approve consistent specimen and material terminology for registration, Material filtering and template associations. Keep the catalog independent of registered descriptions and report templates. Preserve existing descriptions and support clinically necessary custom descriptions.
- **Application-wide search audit.** Review existing user-facing text search and searchable selection controls against [UX-SEARCH](requirements.md#6-uiux-requirements).

See the [functional dependencies](PHASE_13_FUNCTIONAL_DEPENDENCIES.md#phase-14-approved-dependencies).
