# Report finalization, signing and issuance

An eligible pathologist can finalize directly from Draft or Ready for review. The editor requires explicit confirmation, a saved revision, and the active editing lease. If fresh MFA is required, complete verification and confirm the same action in the original workspace. The signature uses the authenticated pathologist's identity. Case assignment remains independent of authorization.

The backend validates the authoritative draft, registered specimens, report diagnosis, review requirements, and archived template responses. One transaction creates the initial immutable version, seals it, records authorization and issuance, writes correlated audit events, and releases the active lease. A failed operation rolls back the transaction.

Authorized previews and print exports use frozen patient, case, specimen, laboratory and signer data. Authorization and issuance dates come from the version records and use the recorded laboratory timezone. Browser export auditing records the request to print or save a PDF. Clinical authorization is an application workflow. See [amendments and addenda](report-revisions.md) for subsequent versions. Qualified electronic signatures and external delivery remain deferred.

## Local update and verification

Run the normal Windows updater to apply migration `0013_report_authorization`.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Update-PathoDesk.ps1
```

In a synthetic case, save a diagnosis and registered specimen, finalize with fresh MFA, and reopen the report. Verify the read-only editor, authorizing pathologist, and stable authorization date in preview and through the browser's Save as PDF action.

The optional Development Superadmin override requires the permanent PathoDesk user UUID for the active mapped synthetic account. The startup warning identifies a saved UUID that fails that check. Sign in as the intended account, read its `id` from `/api/auth/session`, then use `scripts/Configure-PathoDesk.ps1 -Edit` to correct `PATHODESK_DEVELOPMENT_SUPERADMIN_ID` and restart. Additional Pathologist role assignment is unnecessary for that configured development identity.

The [FHIR export context](fhir-r4-export.md) uses the existing codec-1 snapshot. New snapshots can carry the laboratory and established initial referral UUIDs. Historical versions retain their original contents.
