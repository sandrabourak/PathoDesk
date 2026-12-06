# Graphical report editor

The local editor is intended for synthetic data. Register a patient or find one under **Patients**. The storage notice identifies the active mode. Temporary records last until the backend restarts. In PostgreSQL mode, records and confirmed draft saves survive restarts. Unsaved editor changes are held in the current browser page. The Templates navigation opens a read-only catalog.

## Install on Windows

Use Python 3.11+ and Node.js 20.19+ or 22.12+. The browser tests use the installed Microsoft Edge by default. From the project root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
npm.cmd --prefix frontend ci
```

In the original workspace, Python is available at `.\.local-python\tools\python.exe`. To install dependencies there, use this in place of the first two commands:

```powershell
.\.local-python\tools\python.exe -m pip install -r requirements-test.txt
```

`requirements-web.txt` installs the application without the Python test dependency. Uvicorn serves the FastAPI application. HTTPX exercises the API in process, and Playwright verifies the browser against both running development servers.

For PostgreSQL mode, follow the [persistent editor setup and verification guide](database-persistence.md#step-12-frontend-integration). To open an independent temporary session, use `http://127.0.0.1:5173/?storage=temporary`.

## Start the application

In one PowerShell terminal at the project root, start the backend.

```powershell
.\.venv\Scripts\python.exe -m uvicorn pathodesk.api:app --host 127.0.0.1 --port 8000 --reload --reload-dir pathodesk
```

If you're using the workspace-local runtime, run this backend command instead.

```powershell
.\.local-python\tools\python.exe -m uvicorn pathodesk.api:app --host 127.0.0.1 --port 8000 --reload --reload-dir pathodesk
```

If an older backend is already running on port 8000, stop it before starting this command. Development reload keeps the running API schema current after changes to Python source.

In a second terminal at the project root, start the frontend.

```powershell
npm.cmd --prefix frontend run dev
```

In a third terminal, open the editor.

```powershell
Start-Process 'http://127.0.0.1:5173'
```

Choose **New report** to find or register a patient. On the patient record, choose **Create new report**, then enter an accession and initial specimen identifier. **Open synthetic example** creates a fresh registered synthetic patient and example report. For a gastric template on a new specimen, select **Gastric biopsy** or **Gastric antrum biopsy** from the specimen name suggestions.

Registration requires first name, last name and date of birth. Middle names, external identifiers and other demographics are optional. The backend assigns a provisional laboratory identifier using a random session prefix and an increasing counter. A duplicate warning compares first name, last name and birth date. Review the matching record, cancel, or explicitly confirm that the new registration is a different person. The patient record opens without creating a report.

Use **Edit patient details** on the patient record for demographics. The report editor shows the current identifying snapshot read-only. **Open patient record** leaves the working copy available under **Reports**. Use **Save for this session** before switching to a different report to retain the current findings and confirmed template forms. A switch warns before discarding unsaved changes. Saved reports are listed on the associated patient record.

1. Open a template beside **Gross description**. Enter a finding, add an optional measurement, choose an output format, and review the editable preview. Click **Insert into report**. For a section with existing text, choose **Append** or, when available, **Replace**. Replace is disabled when it could remove another contribution.
2. Reopen the same section for the same specimen. The most recently confirmed applicable template opens with its saved values. Change a value, remove the measurement, and click **Update template**. Only the previous contribution is replaced. To discard trial changes, close the dialog or click **Cancel**.
3. If you edited the preview and then change the form, choose **Regenerate text** to use the current selections or **Keep edited preview** to retain your wording. Review the preview again before confirming.
4. Manually rewrite or delete the inserted text in the report editor. Reopen the template and click **Update template**. Review the current and proposed text. Select the exact text to replace or place the cursor for an insertion, then confirm. Cancel to leave the report and saved form as they were.
5. In **Clinical information**, insert from specimen A and append from specimen B. The template picker distinguishes shared forms by their original specimen context. Select A’s saved form while viewing B and update it. B’s contribution stays in the shared field.

## Manage specimens

The **Specimens** card shows each specimen’s current name and identifier. Use the three-dot button on a row to reset or remove that specimen. Both actions ask for confirmation. Reset keeps its identification and clears its specimen-specific findings and saved template forms. Removal keeps the remaining identifiers and selects the nearest specimen when needed. If the list becomes empty, use **Add specimen** to continue. Shared clinical information and comments remain editable throughout, including text already inserted into those sections. Undo restores the latest removed specimen and its template state until the next draft edit.

The specimen name commits when you choose a suggestion, press Enter, or leave the field. Escape discards an unfinished edit. Case and whitespace corrections and reconfirming the same catalog entry preserve the association. Changes to the specimen identifier, collection date, or preservation leave findings and saved template forms in place. If you change clinical identity or clear a confirmed association on a specimen with findings or saved forms, confirm that you want to retain them for review. Cancel restores the prior name and association. Use Remove specimen and Add specimen when a different submitted specimen is replacing the original.

Use **Acknowledge review** on the affected specimen once you have reviewed its retained findings. An incompatible saved template remains available for read-only inspection. The template dialog shows its original specimen context. It checks specimen applicability separately from the installed template version and the location of previously inserted text. You can continue to edit the report field manually. Shared templates keep their historical context after a change or removal and can reopen when that exact definition still supports the original context.

Reset clears the selected specimen’s optional sections and associated review indication along with its findings and specimen-owned forms. Removal undo restores the previous selection, specimen positions, findings, review indication and saved forms. Removing an optional section confirms when it contains text or a saved form and clears only that section’s content and forms.

## Preview and print a report

**Case information** includes optional Requesting physician and Date received fields. The receipt date starts blank and is separate from the specimen collection date. **Fixative / preservation** accepts a suggestion or custom text for each specimen. Add Immunohistochemistry, Special stains or Molecular studies below Microscopic description. Open optional editors remain open when you return to that specimen during the draft session.

Enter an optional **Requesting service** in **Case information**. The field accepts suggestions or custom text and belongs to the case. **Preview report** shows the formal A4 document with the fictional hospital letterhead. **Print / Save PDF** uses the browser print dialog. Chromium printing generates A4 pages with repeated patient identifiers and page numbers. Turn off the browser’s own headers and footers if the print dialog adds them.

The on-screen sheet retains its document width and scrolls horizontally on narrow screens. Long content flows continuously in the preview and is paginated by the browser for print. Clinical information appears once before the first specimen’s descriptions, or by itself if the draft has no specimens. Comment appears once after the specimen blocks. Both are labelled case-wide.

The editor submits a clinical snapshot and uses the validated response for the A4 preview and print copy. Printing becomes available once the current snapshot passes validation. Failed or superseded requests leave no printable report. Validation leaves the working draft and its specimen review indications intact. The A4 document shows the designated primary patient identifier. The plain-text renderer lists all identifiers.

All prototype outputs are unsigned drafts. Imported signature and timestamp pairs can be displayed as unverified records. Editing the draft, validating a preview or acknowledging review has no authorization effect.

## Report reading size


Open **Settings** in the main navigation to choose Compact (14 px), Comfortable (16 px, default), Large (19 px) or Extra large (22 px). This changes the on-screen editor immediately. The browser remembers the selected preset for this application origin. The A4 document preview and printed output use fixed 11 pt body typography. Drag the bottom-right handle of any report text area to change its height.

The interface serves the original variable Atkinson Hyperlegible Next font, packaged as WOFF2 from the official full font. Locally bundled Noto Sans Greek subsets cover Greek characters outside Atkinson's character set. Both SIL Open Font Licenses are in `frontend/public/fonts/`. [Atkinson source](https://github.com/googlefonts/atkinson-hyperlegible-next) · [Noto Sans source](https://github.com/notofonts/latin-greek-cyrillic)

## Run automated tests

Playwright uses its own ports, 18000 for the API and 15173 for the frontend. Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
$env:PATHODESK_PYTHON = (Resolve-Path '.\.venv\Scripts\python.exe').Path
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

With the workspace-local interpreter:

```powershell
.\.local-python\tools\python.exe -m unittest discover -s tests -v
$env:PATHODESK_PYTHON = (Resolve-Path '.\.local-python\tools\python.exe').Path
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

If Edge is unavailable and Chrome is installed, set `$env:PATHODESK_BROWSER = 'chrome'` before the frontend tests.

## Architecture

- `frontend/src/` contains the workspace, shared fields and native modal wrapper, the template dialog, and CSS design tokens. `frontend/tests/` contains the browser workflows. Vite serves React locally and forwards same-origin `/api` requests to FastAPI on loopback.
- `pathodesk/api.py` loads the JSON definitions and delegates to the existing Python models and renderers. React displays conditional controls from the definition. Python checks the applicability, conditions, and values again and produces all generated clinical text. The API accepts decimal strings for decimal and range fields to preserve trailing zeros.
- Registration allocates the patient UUID and provisional laboratory identifier. Draft creation requires that UUID and allocates separate case, specimen and report UUIDs. The report UUID stays fixed. Report snapshots use it as `id`.
- Canonical names use first, optional middle and last names. The report projection combines first and middle into `patient.given_names` and carries the last name in `patient.family_name`. The standalone legacy report and draft contracts retain their original fields. Combined legacy given names are never split. Patient comments and contact data stay within the patient record.
- The sex dropdown sends `female`, `male`, `other`, `unknown`, or null for Select. Optional clinical text is sent as null for blank content. Nonblank text retains its spacing and line breaks.
- The draft stores confirmed forms and their report contributions together. Each contribution has an internal UUID, a template ID and version, an owner, and an original specimen context. Report-owned forms survive specimen reset or removal. Closing a template dialog discards unconfirmed changes. Saving the working draft retains confirmed changes for the backend session.
- The editor tracks character ranges for known contributions. Edits clearly outside a range preserve its association. A deletion or ambiguous edit requires a new, explicit placement before any update. Undo can restore text while ownership still requires confirmation. Contributions from separate templates may contain overlapping clinical observations.

## API endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /api/specimen-names` | List deduplicated specimen names from template applicability metadata. |
| `GET /api/templates` | List template summaries. Filter by report section and the confirmed catalog name using `template_specimen_name`. Legacy clients can still filter using the specimen type and anatomical source pair. |
| `GET /api/templates/{id}` | Retrieve the full JSON-backed template definition. |
| `POST /api/templates/{id}/validate` | Validate the required template version, report section, specimen context and selected values. |
| `POST /api/templates/{id}/generate` | Apply the same checks and return deterministic narrative or synoptic text. A stale version receives HTTP 409. |
| `POST /api/patients` | Register a patient. Accept demographic fields, a request UUID and explicit duplicate confirmations. |
| `GET /api/patients?q=…` | Search patient summaries. |
| `GET /api/patients/{id}` | Retrieve canonical patient details. |
| `PUT /api/patients/{id}` | Update demographics against the current patient revision. |
| `GET /api/patients/{id}/reports` | List reports for this patient. |
| `POST /api/reports/drafts` | Create a working report using a registered patient UUID, request UUID, accession and initial specimen identifier. Returns the draft and revision metadata. |
| `GET /api/reports/drafts/{id}` | Restore a saved working report with current canonical identifiers and demographics. |
| `PUT /api/reports/drafts/{id}` | Temporarily save a structurally valid working draft against its current revision. Report payload demographics cannot update the patient. |
| `POST /api/reports/drafts/validate` | Validate and return a working draft, including contribution UUIDs, versions, content ownership and original specimen context. Allows incomplete clinical data and has no storage side effects. |
| `GET /api/reports/example` | Return the existing synthetic example report. |
| `POST /api/reports/example` | Register a fresh synthetic example patient and working report for the UI. |
| `POST /api/reports/validate` | Validate a complete report snapshot and return `{ "valid": true, "report": … }` with the canonical clinical report. |
| `POST /api/reports/preview` | Validate a complete snapshot and return the Python plain-text report. |

Interactive API documentation is available at `http://127.0.0.1:8000/docs` while the backend runs.

Template requests accept a confirmed catalog name or a complete legacy type and anatomical source pair. When both mechanisms are supplied, the legacy values must match the named entry exactly. Authors must increment the template version whenever its definition changes.

## Prototype limits

The graphical workspace supports one case per working draft and multiple drafts per patient across cases. Saved content is temporary. Permanent storage, production authentication, report editing leases, verified authorization and graphical template administration belong to later phases. The educational templates are clinically unvalidated.

The prototype uses the laboratory patient identifier first. For legacy snapshots without it, the old namespace and first recorded identifier serve as fallbacks. External identifiers remain visible in the patient record and in plain-text reports.

## Specimen names and template lookup

Open the synthetic example or create a synthetic report. In **Specimen name**, type a fragment such as `gastric bi` or a typo such as `gastrc biposy`. Select **Gastric biopsy** with the mouse or use Arrow Down and Enter. Then open the template icon beside **Gross description** or **Microscopic description**. The first offers the reusable general mucosal gross template. The second offers both gastric and general mucosal microscopy.

Commit a custom specimen name by leaving the field or pressing Enter. A meaningful change clears the previous catalog association and retains report content, with confirmation where required. Custom names are valid for manual writing and report preview. Use a catalog selection to associate templates. The [complete local mapping](../references/specimen-name-catalog.md) lists the available names and corresponding template IDs.

## G085 template catalog

The backend and terminal demonstration load the same catalog from `templates/`. Restart a running backend to reload the catalog. No environment flag is needed. The G085 files remain excluded from Git pending reuse review, so a separate checkout needs an authorized local copy of the catalog.

Open **Templates** to browse the 52 names. For a worked example, open the synthetic report, select specimen A, and click the template icon beside **Gross description**. Select **Tissue identified**, choose **Exact**, and enter a count. Add the optional fragment size range. Try **No tissue identified** to see those conditional fields disappear. Return to the generated preview, edit it if desired, and insert it. Choose **Append** or **Replace**, or cancel. Switch to specimen B and check that its text is unchanged.

For gastric microscopy on specimen A, select the gastric template beside **Microscopic description**. For other modules, select a specimen name from the suggestions and open the relevant report section. Clinical information templates edit a case-level section. Gross and microscopic templates edit the selected specimen's section. Repeated observations that have no structured control can be entered in the relevant labelled text field.

## Report section order and legacy content

The editor and preview start with one shared **Diagnosis** and **Clinical information**, followed by **Gross description**, **Microscopic description** and any populated ancillary sections for each specimen, then shared **Comments**. Selecting a specimen changes only the specimen-specific fields and template applicability. You can label specimens within Diagnosis or write an integrated conclusion. Diagnosis remains editable with zero specimens.

When a legacy draft or clinical report is validated, the backend appends nonblank legacy diagnoses after existing shared Diagnosis, in specimen order under headings with the original identifier and name when available. It keeps the text verbatim. Legacy diagnostic forms become report-owned, with original context and inputs intact. Exact UTF-16 ranges move with their original text. Unverified locations become changed and require explicit placement. Validate legacy drafts through the backend before restoring them in the editor. Legacy history, findings and diagnostic summaries continue to migrate to Clinical information or Comments under their existing labels.

Removing a specimen leaves shared text intact. PathoDesk asks you to review Diagnosis after a removal or meaningful identity or identifier change when Diagnosis contains text. Reset also requests review when it clears specimen findings or their confirmed forms. Acknowledgment leaves text unchanged. Saving is allowed while review is pending, and the warning stays out of preview and print. Removal from an unfinalized working report is an editing operation, with physical specimen handling outside its scope.

Date received belongs to the case. Specimen-level receipt dates remain a future extension.
