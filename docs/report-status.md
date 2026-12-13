# Report status

New persistent reports start as Draft. A pathologist with editing access can mark a saved report Ready for review or return it to Draft. This action is optional. The same report row lock, laboratory access policy, lease and expected draft revision apply to status changes. Existing audit events record the actor, old and new codes and reason. A saved change to report narrative, date, case details or specimen data returns a ready report to Draft. Closing the editor, previewing, exporting and saving the same clinical content preserve readiness. The temporary workspace remains a synthetic draft workspace.

The persistent `PUT /api/persistent/reports/{id}/status` endpoint takes the target `status`, the current draft `revision` and `lease_id`. It returns the existing draft response envelope with `report_status` outside the serialized draft. Draft save and retrieval use the same outer field.

The editor and case and report lists display the persisted workflow status. Historical status codes retain their meanings. Finalized, amended, completed and cancelled reports cannot enter this editing workflow. An existing amendment in preparation remains a working copy under the existing restrictions. Finalization, signing, review assignment, cancellation, entered-in-error and amendment actions remain deferred.

## Document labels and access

Draft preview, print-to-PDF and plain-text export display **NON-FINAL**, including when the report is Ready for review. The version API derives the document label from the historical version and its authorization record. A sealed and authorized original has no label. A sealed and authorized amendment, identified by its previous version and amendment reason, has **AMENDED**. An unauthorized version has **NON-FINAL**. The issued viewer and existing JSON export use this value. The authorized snapshot PDF workflow remains part of finalization and signing.

External clinicians can only retrieve an explicitly granted sealed, authorized and issued version. Internal status gives no external access. Ready for review is an internal workflow code. In particular it establishes no verification of early results, which is part of the [FHIR DiagnosticReport preliminary status](https://hl7.org/fhir/R5/codesystem-diagnostic-report-status.html). Future interoperability mapping must use the clinical verification and issuance facts.

The separation of internal review, authorization and release supports traceability and controlled access. Formal assessment and interoperability implementation remain separate work. See the [anatomic pathology guidance for ISO 15189](https://www.iso.org/standard/77070.html), [MII pathology reporting scenarios](https://www.medizininformatik-initiative.de/Kerndatensatz/KDS_Pathologie_Befund_2026_EN/MIIIGModulePathologieBefund-UseCases-Descriptionofscenariosfortheapplication.html) and [GDPR Article 5](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng/).

## Local upgrade and manual check

For synthetic development only, set `PATHODESK_ENVIRONMENT=development` and `PATHODESK_DEVELOPMENT_SUPERADMIN_ID` to the permanent PathoDesk user UUID of the mapped Development Superadmin before starting the launcher. Use the PathoDesk UUID, which is returned as `id` by the authenticated session endpoint. The override requires loopback web and identity origins. Leaving the UUID unset disables it. The override grants role checks and catalogue permissions without changing persisted role memberships or audit identity.

Back up the development database and run `python -m alembic upgrade head` as the migration owner, then restart PathoDesk. Revision `0011_report_review_status` extends the existing status check constraint without rewriting report rows. Existing grants are sufficient. A downgrade requires returning ready reports to Draft through the authorized workflow first.

1. Open a saved synthetic report as its assigned pathologist and choose **Mark ready for review**.
2. Reload the report and preview the document. Check the Ready for review badge in the editor and NON-FINAL on the document.
3. Save a change to the diagnosis or another clinical field. Confirm that the badge returns to Draft.
4. Mark the report Ready again and select **Return to Draft**. Verify that the report content stays the same.
