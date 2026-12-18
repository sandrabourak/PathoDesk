# Phase 9.2 clinical access

The [Phase 10.2 permission matrix](laboratory-administration.md#access-and-http-contracts) documents the additional laboratory and referral capabilities. The clinical permissions below still govern access to cases and reports.

PathoDesk reads active role memberships and permission grants from PostgreSQL on each authenticated request. Keycloak verifies the identity and MFA. Its token does not supply clinical permissions. Browser sessions continue to use the encrypted shared store. The session endpoint now returns the effective permission codes for the current identity.

| Role | Default access |
| --- | --- |
| Development Superadmin | Broad synthetic access including draft override, assignment and forced lease release. |
| Administrator | Case operations and assignment, including reasoned lease release. Clinical reports and patient search require a separate grant. |
| Accessioning Staff | Patient registration and correction, case preparation, specimen registration and initial assignment. |
| Pathologist | Laboratory patients and reports, templates, editing non-final reports under an exclusive lease, claiming unassigned cases and controlled handover. |
| External Clinician | Only explicitly granted clinical versions already sealed, authorized and issued. |

Multiple roles contribute the union of their active permission grants. Future signing, amendments and deletion requests have no active operation in this milestone. Template and preview routes have explicit permissions. Protected clinical routes must declare a policy before the API can start.

## Ownership and editing

The operating laboratory owns patients and provisioned users. Cases inherit ownership through the patient, and reports, specimens and historical versions inherit it through the case. Referring organizations remain independent. This milestone enables one operating laboratory. It checks ownership in queries and before accessing individual resources. Existing identifiers and sequences retain their uniqueness behavior. Configuring a separate operating laboratory and independent numbering remains future work.

Pathologist-created cases are assigned to their creator. Accessioning staff may create an unassigned case with supplied clinical information and register specimens using the restricted preparation operations. They cannot read or submit the full draft. Preparation cannot race a live editing lease. Report identities and clinical attribution are separate from case registration and specimen metadata. The saved reporting-pathologist name comes from the authenticated pathologist when findings are saved. An unassigned draft can be previewed without a reporting pathologist.

Initial assignment and handover use the report lock, an expected assignment and a reason. A handover releases the outgoing assignee’s lease if they hold it. A separate collaborator’s lease survives assignment changes. Administrators can separately release a specific lease with a reason. Draft saves check current editing permission, laboratory ownership, lease and revision under the report lock. The responsible pathologist changes only through an assignment operation. A read-only user's preview uses saved findings. Temporary workspaces retain per-user synthetic isolation and are available only to users with the temporary-workspace permission. See [collaborative editing and audit history](audit.md).

An issued-report grant is for a specific user and immutable version. A version must also have recorded authorization and issuance. External reads expose clinical report content and findings without internal template or review snapshots. The external workspace rechecks access during viewing and before JSON export.

## Upgrade the regular local installation

1. Save open drafts and use the [Windows updater](gui.md#update-and-restart) to back up and migrate the dedicated development database.
2. Reapply the [restricted database grants](database-migrations.md#role-provisioning). The migration backfills the operating laboratory, retains users and existing assignments, and seeds role permissions. The application login has read-only access to the authorization catalogue and issued access grants.
3. Keep the existing Keycloak realm, issuer/sub mappings and session encryption key. Provision or review memberships under the migration owner using the [identity guide](authentication.md). Give ordinary reporting users the Pathologist role. Use separate synthetic accounts for Accessioning Staff, Administrator and External Clinician when validating those workspaces.
4. Sign in as Accessioning Staff, register a synthetic case with supplied clinical information, add a specimen and assign a pathologist. Open the report as another Pathologist. Confirm the editor offers read-only or editing, and refuses a lease while another editor holds it. After acquiring the lease, save a synthetic finding and verify the assigned pathologist stays the same.
5. External accounts start with no reports. An authorized migration owner may provision an explicit `issued_report_access(version_id, user_id)` row for an existing issued version in the operating laboratory. Do not create issuance merely to grant access. Verify a recipient sees only that version and can export it.

### Provision an additional synthetic role

Create the human account and require TOTP in Keycloak. Use its exact issuer and subject to insert the PathoDesk user in the operating laboratory as described in the identity guide. The migration already provides the role rows. To assign a role, use the migration owner and the verified PathoDesk user UUID in the following query. Repeat only for explicitly approved additional roles.

```sql
INSERT INTO pathodesk.user_roles (user_id, role_id)
SELECT u.id, r.id
FROM pathodesk.users AS u CROSS JOIN pathodesk.roles AS r
WHERE u.id = '<verified-pathodesk-user-uuid>'
  AND u.is_active AND u.synthetic_access
  AND u.oidc_issuer IS NOT NULL AND u.oidc_subject IS NOT NULL
  AND r.name = 'Accessioning Staff' AND r.is_active
ON CONFLICT DO NOTHING;
```

For revocation, remove the approved role membership or the corresponding grant as migration owner. Open browser sessions reflect the change on the next authorized operation. Revoking a grant does not change author attribution or report assignment. Reassign work separately as needed.

The deployment uses exclusively synthetic records. [Phase 9.3 account administration](administration.md) adds the controlled user workspace. Production access and advanced laboratory administration remain deferred.

## Verification

- The disposable PostgreSQL backend suite passed 132 tests with no skips. It exercised the authorization migration, all five roles, multiple-role grants, laboratory isolation, the accessioning-to-pathologist workflow, handover, clinical identity, lease release and recipient-specific issued-version access. Disposable schemas were removed.
- The regular Playwright suite passed 121 tests, including the accessioning and external-clinician screens. The PostgreSQL-dependent browser workflow passed separately. TypeScript, the Vite build and Git whitespace checks passed.
- A live local Keycloak and Edge run verified MFA, cross-worker sign-in, session continuity after worker restart, and that both workers denied clinical access after the same database permission was revoked. Temporary-workspace restart behavior was also verified.

The [FHIR export service](fhir-r4-export.md) evaluates ownership, active identity, session validity, effective grants and exact-version access in a single final PostgreSQL statement. It excludes the Development Superadmin override.

See [FHIR R4 API access policy](fhir-r4-api.md) for machine permissions, trusted operating laboratory ownership and explicit issued-version grants.

A machine issued-version grant does not authorize an externally scoped identifier namespace. Historical Patient and ServiceRequest identifiers must all be permitted for release of the complete document. [Phase 12.4 corrective access policy](fhir-r4-api.md#phase-124-corrective-hardening)
