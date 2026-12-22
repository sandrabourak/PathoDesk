# PathoDesk development instructions

- Read [docs/requirements.md](docs/requirements.md) before proposing or implementing every implementation task. It is the authoritative requirements reference. Identify the relevant requirements and architectural invariants, and check the proposed changes against them before editing.
- Report conflicts before implementing contradictory changes. Preserve approved requirements and never silently remove, weaken or reinterpret them. Explicit project-owner revisions supersede earlier requirements. Document the revision and update the requirements when the owner establishes or approves a change.
- Work one approved milestone at a time and use the [roadmap](docs/roadmap.md) to identify the current phase. The six pre-database work packages and Phase 7 database development are complete. The ongoing approval requirement applies to starting a new unapproved milestone or expanding its scope.
- Explain important architecture decisions and unfamiliar technologies in terms of the workflow they support. Ask before adding major dependencies or changing established requirements. Introduce tooling only when the current milestone needs it.
- Keep clinical records, report text, template definitions, and rendering logic separate. Keep UI components independent of individual template definitions. Preserve patient, case, and specimen identity and associations through every workflow.
- Use exclusively synthetic patient data in fixtures, screenshots, logs, demos, and documentation. Run development services locally and keep them off the public internet.
- Treat template output as editable draft text. Require explicit user action before inserting it or replacing existing text. Render only explicitly supplied findings with deterministic logic. Diagnosis content comes from the pathologist.
- Document each template's source, version, clinical review status, and licensing or redistribution constraints. Use original educational prototype content and label it accordingly. Obtain permission before redistributing proprietary protocols.
- Add automated tests alongside implemented functionality. Cover normal workflows and relevant failure cases, including cross-specimen isolation, draft preservation, and version integrity when those features are introduced. Run the relevant checks and report what was verified.
- Keep implemented and planned functionality accurately distinguished. The README, roadmap and other documents may summarize or link to requirements and must not establish conflicting requirements. Include relevant requirement compliance and any exceptions in the implementation completion report.
- Follow [the PathoDesk brand guidelines](BRAND_GUIDELINES.md) for all user interface work. Use the existing typography tokens and Logo component, and preserve the approved PD monogram and wordmark.
- Follow the [UX/UI design and engineering guidelines](docs/ux-ui-guidelines.md) when planning, implementing or reviewing interface work.

## Cross-layer architectural consistency

Develop PathoDesk as an integrated software system. Before implementing a feature, fix, or other modification, assess its impact on every relevant layer:

- UI and user experience.
- Frontend components, types, and state management.
- API endpoints and request and response contracts.
- Backend models, services, business logic, and validation rules.
- Database schema, relationships, constraints, and migrations.
- Serialization, persistence, retrieval, and downstream use of data.
- Dependent workflows and report generation, preview, and export.
- Automated tests and documentation.
- Security, privacy, and clinical data integrity.

Trace data from user input to persistent storage, retrieval, and downstream consumption. Harmonize data definitions, names, types, and validation across affected layers. Keep the backend authoritative for validation and integrity. Address architectural issues at their source. Maintain clear sources of truth and minimize duplicated business logic.

Reuse established components and patterns. Modify only the layers that genuinely require changes. Consider extensibility and interoperability within the approved phase and keep unrelated refactoring outside the task.

## Persistent data integrity

The designated Development Superadmin can exercise permission- and role-based workflows through the centralized development override. It requires explicit enablement, an active mapped synthetic account and loopback deployment. Keep it disabled by default, reject it in production, and retain the actual actor UUID, resource ownership, leases, fresh authentication, clinical validation and immutable history. Future features must use the shared authorization checks and permission catalogue.

## Windows development tooling

- Use `scripts/Update-PathoDesk.ps1` for standard local updates. Keep the everyday launcher read-only with respect to schema changes.
- Keep future migrations compatible with verified backups, fast-forward updates and the existing restricted-role grant provisioning mechanism. Document any unavoidable owner-only provisioning action.
- Integrate new local settings and credentials with the shared configuration helper. Automate recurring steps where they can be handled safely, and keep local development tooling separate from production deployment.

- Assess the impact on existing records, identifiers, relationships, and constraints before changing persistent data.
- Use the established migration mechanism for schema changes. Preserve existing records and identifiers through migrations and ordinary operations.
- Protect clinical and patient information from silent removal, overwrite, or corruption. Verify that new or changed data survives save, retrieval, editing, and application restart.
- Never reset the database as a shortcut. Preserve established FHIR-oriented structures where applicable.

## Regression prevention and definition of done

Identify dependent workflows and preserve existing working functionality. Add or update relevant automated tests, run the applicable existing suites, and verify integration across affected layers. Use exclusively synthetic patient data in development and testing. Preserve the PathoDesk design system unless the project owner explicitly requests a redesign.

A change is complete when it functions correctly across all affected layers, integrates with existing workflows, preserves data integrity, and passes relevant tests. Visual correctness is one part of that verification.

## Decision-making responsibilities

The project owner leads clinical decisions, pathology workflows, medical content, and clinical requirements. Escalate clinically consequential assumptions and seek the owner's approval before changing clinical requirements.

Codex leads technical implementation and software engineering decisions within the approved scope. Explain significant architectural choices and their trade-offs. The existing approval requirements for major dependencies, established requirements, and milestone scope continue to apply.

## Implementation reporting

Report the following at the end of each implementation task:

1. Completed changes.
2. Modified files.
3. Impact across software layers, including the relevant layers assessed that required no modification.
4. Database and migration changes, if applicable.
5. API contract changes, if applicable.
6. Significant architectural choices and their rationale.
7. Tests run and their results.
8. Remaining limitations, risks, or technical debt.
9. Recommended manual verification steps.
