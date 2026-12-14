# Report amendments and addenda

Phase 11.4 uses the existing report, draft, lease and immutable version records. An amendment replaces the complete report with corrected content. An addendum supplements the authorized report through separately signed findings. The current authorized version stays available while a revision is prepared. Draft saves, previews and discard do not consume clinical version numbers.

## Editing and authorization

- Start an amendment or addendum from the latest authorized report. Both require a reason and impact classification. Amendments also require a reason category.
- Drafts start with the exact preceding clinical snapshot and archived template references. Amendments allow clinical edits. Addenda allow only supplementary text. Canonical corrections are separately attributable. The amendment editor can explicitly incorporate reviewed patient demographics, referral information, collection and preservation details, and letterhead changes. The workflow retains original identifiers and specimen membership. Identity incidents and report withdrawal require a separate workflow.
- Saving uses the existing lease and increasing draft revision. Authorizing requires fresh MFA and confirmation of either the complete corrected report or the supplementary findings. Amendments automatically carry forward supplementary findings with their original addendum numbers and historical attribution. Edit them in the Supplementary findings section or record an explicit removal reason. Retained or corrected findings are authorized as part of the complete revised report. Earlier sealed versions stay intact, including reports issued before this correction.
- The database checks successor lineage and requires an addendum to preserve the preceding version's clinical fields and specimen findings. Finalization, sealing, authorization, issuance, audit and lease release commit together. Assigned pathologist and signatory remain independent.

## Viewing and communication

The report workspace offers the working revision, current authorized document and a minimal issued-version selector. Preview pins the exact version, and export checks that version again before recording the browser print request. A newly superseded preview or changed warning requires review before printing. Working revisions display NON-FINAL. External clinicians retain only their existing explicit version grants.

Urgent warnings are associated with the affected version. Discarding a working revision leaves the correction outstanding and preserves warning communication history. Resume the same concern from the workspace. Issuing the linked amendment fulfills the correction obligation and leaves a separate notification obligation for the corrected report. The recipient-facing document warns about unresolved concerns and identifies when a correction has been issued. When a concern is found to be unfounded, use **Correction no longer required** and record the explanation.

Routine notification is available after issuance. Authorized reports display a separate action for each outstanding issued version. Successful urgent authorization opens a confirmation with **Document notification** and **Document later**. Reopening the report shows any outstanding obligations without repeating the confirmation.

Use **Record urgent safety communication** on the urgent correction banner to document a warning while the concern is unresolved. A resumed amendment shares the original concern's warning history, including attempts recorded before discard. Safety communication does not fulfill the separate notification obligation for an issued correction.

Both communication forms offer recipient and service suggestions from the relevant report and previous attempts. Communication time is entered in the laboratory timezone when available. Choose the actual outcome and record the information communicated or attempted. Failed contact and pending acknowledgment leave the obligation outstanding. **Revision follow-up** retains access to communication history. PathoDesk records documented attempts without delivering messages or withdrawing reports.

The design follows the approved principles of attributable, traceable corrections and preservation of original entries in German BGB § 630f, access to original results and amended reporting in Rili-BÄK, and traceable revisions, reasons, identification and recipient notification in ISO 15189:2022 section 7.4.1.8. The workflow distinguishes pathology amendments from supplementary addenda. Formal legal and accreditation assessment remain separate.

## Upgrade and manual checks

Use the standard Windows updater from the project root. Migration `0014_report_revisions` extends the status constraint and installs the protected revision trigger. Existing immutable snapshots remain readable. The updater handles migrations and provisions restricted grants through its normal path.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Update-PathoDesk.ps1
```

In a synthetic case, authorize the original and issue an addendum. Start an urgent amendment, verify its automatically carried findings, edit one and preview the NON-FINAL working copy. Record a failed warning attempt, discard the amendment and confirm the concern is still outstanding. Resume it and authorize with fresh MFA. Confirm that the corrected report retains supplementary findings and its own authorization, the affected version identifies the issued correction, and the notification obligation stays open until communication is documented.
