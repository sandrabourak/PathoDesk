# Laboratory administration

Phase 10.2 uses one operating laboratory. Its profile lives on the existing `laboratories` row and retains the original UUID and official name. Identity, address, contact and director fields are separate. A director is a display value. Account identities and roles are managed through the existing account workflows.

## Local upgrade

Save work and shut down the launcher. Back up the dedicated synthetic development database. Upgrade to Alembic head as the migration owner and reapply the [restricted database grants](database-migrations.md#role-provisioning). Restart using the [Windows launcher](gui.md#everyday-postgresql-startup). Keep existing Keycloak configuration and session encryption keys. The launcher checks readiness under the application role.

Revision `0010_laboratory_referrals` preserves existing laboratory, patient, case, specimen, report and user UUIDs. It adds bounded profile fields, referral eligibility and attribution to organizations, and creates the `referring_physicians` directory. The nullable case physician reference leaves legacy physician text intact. For cases already linked to an organization, the migration preserves the current organization name on the case and enables that organization for referral search. Organizations used only for account affiliation remain available for those accounts. The migration does not infer a physician from legacy text. Prefer backing up and restoring as an owner-controlled rollback procedure. Downgrading drops the new profile and referral-specific information, while preserving historical legacy case fields and the permission catalogue.

## Workflows and ownership

- In **Administration → Laboratory profile**, an authorized administrator can view or correct the profile. The official name is required when saving. An incomplete address or contact profile does not block clinical workflows. Updating the profile requires the same fresh identity verification used for sensitive account operations.
- In **Administration → Referral directory**, search institutions or physicians. Directory entries have stable identities and can be corrected, deactivated or reactivated. Inactive entries are excluded from suggestions. Case-level recorded names are independent of later directory corrections. Existing report versions and their snapshots are untouched.
- During persistent case registration or correction, search by typing and select an existing institution or physician from the results. Enter a new name when there is no suitable entry. Both entries and any audit events commit in the same transaction as the case. Matching normalizes Unicode composition, case and insignificant whitespace. Exact candidates require deliberate selection or explicit confirmation of a distinct entity. A transaction lock serializes matching per normalized name and, for physicians, affiliation. Stable client-generated UUIDs prevent repeated identical submissions from adding another directory identity.
- A referring physician can have no affiliation or an affiliation with a referring organization. Creation from a case uses the selected case institution if one is supplied. Names entered as a single string remain whole. Structured names and professional contact details can be supplied later. Referral entries confer no application or Keycloak access.
- **Laboratory preferences** shows supported English, the effective deployment time zone, DD.MM.YYYY and 24-hour conventions, UTC timestamp storage and UTF-8. Time-zone changes remain an installation decision because chronology and numbering use that setting. Calendar dates and API data keep their existing ISO conventions. Personal reading preferences remain per-user.

## Access and HTTP contracts

| Default role | Laboratory profile and preferences | Referral directory |
| --- | --- | --- |
| Development Superadmin | View and manage | Search, create during clinical operations, manage |
| Administrator | View and manage | Search and manage |
| Accessioning Staff | | Search and create during authorized clinical operations |
| Pathologist | | Search and create during authorized clinical operations |
| External Clinician | | |

Roles combine through the existing active-grant model. Clinical case permissions and editing leases still govern association changes. The directory cannot authorize a patient identifier namespace.

| Endpoint | Contract |
| --- | --- |
| `GET /api/administration/laboratory` | Operating profile fields and revision timestamp |
| `PUT /api/administration/laboratory` | Profile fields and `expected_modified_at`. Returns the saved profile or a conflict |
| `GET /api/administration/laboratory/preferences` | Effective display and deployment conventions |
| `GET /api/persistent/organizations?directory=true`, `GET /api/persistent/referrals/physicians` | Active suggestions with identity, name and available disambiguators |
| `GET /api/administration/referrals/{organizations,physicians}` | Administrative search including inactive entries |
| `PUT /api/administration/referrals/{organizations,physicians}/{uuid}` | Relevant profile fields, `is_active`, and `expected_modified_at` |

Searches accept bounded `q`, `limit` and `offset` parameters. The original organizations listing remains available without directory mode. Case commands accept existing IDs or explicit new entry objects with `id`, `name` and optional `distinct`. The enclosing operation continues to enforce its existing permissions, expected case revision and lease rules. Profile and directory writes record their actor, action, resource and changed fields through the existing audit model. Restrictive foreign keys and grants prohibit runtime deletion, truncation and updates to directory identities. No new fields are printed in reports.

### Correcting an existing referral on a case

In **Correct case details**, edit the name in place to keep the current referral identity, or choose a result from the same field's suggestions to use a directory entry. Choose **Create new physician** or **Create new organization** in the suggestions to create an entry when saving. Clear the field to remove the referral. Legacy physician text can be corrected without creating a directory identity.

Before fix 10-B01, typing into the referral search cleared the chosen identity, while the backend discarded an explicit physician name correction when the identity stayed the same. The case correction endpoint now accepts `requesting_physician` for the recorded physician name and optional `referring_organization_name` for the current linked institution. Omitted referral fields preserve the recorded values. Selecting a different identity captures that entry's name. Directory corrections remain independent. Case changes are audited and the saved working draft and its preview use the current recorded physician name. The case's recorded institution is visible in case details and the existing print layout is unchanged. No migration or grant update is required.

For future interoperability, the operating laboratory and referring institutions can map separately to FHIR Organization. Physician identities and optional affiliations can map to Practitioner and PractitionerRole. Future external identifiers would carry a separate namespace and value. External integration, identifier workflows, laboratory branding and clinical catalogue management remain deferred.

## Manual acceptance

1. As an Administrator, open the profile, save a synthetic Unicode name and a postal code with a leading zero, and verify the preferences page. Confirm that a Pathologist cannot edit the laboratory profile.
2. Register a synthetic case with a new institution and physician, then select those entries for another case. Confirm that cancelling a new case creates no entries.
3. Correct and deactivate a directory entry. Check that the existing case still displays its recorded name and new case suggestions exclude the inactive record. Reactivate it and check suggestions again.
4. Open an existing report and preview it. Confirm the recorded requesting physician, specimen findings, report identity and draft behavior are preserved.
