# Report amendments and addenda

Phase 11.4 uses the existing report, draft, lease and immutable version records. An amendment replaces the complete report with corrected content. An addendum supplements the authorized report through separately signed findings. The current authorized version stays available while a revision is prepared. Draft saves, previews and discard do not consume clinical version numbers.

## Editing and authorization

- Start an amendment or addendum from the latest authorized report. Both require a reason and impact classification. Amendments also require a reason category.
- Drafts start with the exact preceding clinical snapshot and archived template references. Amendments allow clinical edits. Addenda allow only supplementary text. Canonical corrections are separately attributable. The amendment editor can explicitly incorporate reviewed patient demographics, referral information, collection and preservation details, and letterhead changes. The workflow retains original identifiers and specimen membership. Identity incidents and report withdrawal require a separate workflow.
- Saving uses the existing lease and increasing draft revision. Authorizing requires fresh MFA and confirmation of either the complete corrected report or the supplementary findings. When the base contains addenda, the authorizer must review and incorporate relevant findings into the amendment. Prior versions remain available.
- The database checks successor lineage and requires an addendum to preserve the preceding version's clinical fields and specimen findings. Finalization, sealing, authorization, issuance, audit and lease release commit together. Assigned pathologist and signatory remain independent.

## Viewing and communication

The report workspace offers the working revision, current authorized document and a minimal issued-version selector. Preview pins the exact version, and export checks that version again before recording the browser print request. A newly superseded preview or changed warning requires review before printing. Working revisions display NON-FINAL. External clinicians retain only their existing explicit version grants.

Urgent warnings are associated with the affected version. Discarding a working revision leaves its urgent warning and communication records in place. Resolve an urgent concern explicitly and record the reason. Revision follow-up records repeated attempts, separates error warnings from notification of issued revisions, and shows outstanding issued-revision notification. It does not deliver messages or withdraw reports.

The design follows the approved principles of attributable, traceable corrections and preservation of original entries in German BGB § 630f, access to original results and amended reporting in Rili-BÄK, and traceable revisions, reasons, identification and recipient notification in ISO 15189:2022 section 7.4.1.8. The workflow distinguishes pathology amendments from supplementary addenda. Formal legal and accreditation assessment remain separate.

## Upgrade and manual checks

Use the standard Windows updater from the project root. Migration `0014_report_revisions` extends the status constraint and installs the protected revision trigger. Existing immutable snapshots remain readable. The updater handles migrations and provisions restricted grants through its normal path.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Update-PathoDesk.ps1
```

In a synthetic case, authorize the original, start an urgent addendum, and open the current authorized document. Confirm the warning and report signature. Save supplementary findings and preview the NON-FINAL working copy. Authorize with fresh MFA and confirm the independent addendum signature. Open version 1 and print or save PDF. Start and discard an amendment, then verify the warning and notification history still exist. Review an amendment from a version that includes addenda and confirm that all relevant findings are carried into the corrected report.
