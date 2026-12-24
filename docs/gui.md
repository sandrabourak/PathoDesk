# Start PathoDesk on Windows

Use this page for everyday startup. PathoDesk runs locally and is for synthetic records. The normal editor saves confirmed working drafts to the dedicated PostgreSQL development database.

## One-time setup

Install Python 3.11 or later, Node.js 20.19 or later on the 20.x line or Node.js 22.12 or later, and PostgreSQL. From the project root in PowerShell, install the application and test dependencies.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
npm.cmd --prefix frontend ci
```

In the original workspace the launcher uses the existing interpreter at `.local-python\tools\python.exe` when available. The dedicated database `pathodesk`, application schema `pathodesk`, restricted login `pathodesk_app` must already exist. A new workstation needs one-time [database provisioning](database-runtime.md#provision-the-local-development-database). The daily launcher applies no migrations and creates no database objects.

Configure the [local Keycloak realm, database migrations, session encryption key and two synthetic accounts](authentication.md) before the first launch. Then configure the Windows launcher once from the project root.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Configure-PathoDesk.ps1
```

The script reuses existing non-secret environment settings and asks for missing settings and credentials. Use the permanent PathoDesk account UUID for the optional Development Superadmin. Settings are saved in `%LOCALAPPDATA%\PathoDesk`. Hidden credential prompts save Windows current-user DPAPI ciphertext separately from the settings. Keep the existing session key. Use `-Edit` to change settings or run `.\scripts\Configure-PathoDesk.ps1 -ReplaceCredential Runtime,Migration` in PowerShell to replace selected credentials. Valid names are `Oidc`, `Administration`, `Runtime`, and `Migration`.

For saved forms to reopen against exact definitions, archive the authorized local template catalog once. From the project root, run the following in a separate PowerShell terminal. Use `.\.local-python\tools\python.exe` in place of the virtual-environment interpreter if that is the Python environment you installed.

```powershell
$env:PATHODESK_DATABASE_URL = 'postgresql+psycopg://pathodesk_migrator@127.0.0.1:5432/pathodesk'
$env:PATHODESK_DATABASE_SCHEMA = 'pathodesk'
$archiveSecret = Read-Host 'Local pathodesk_migrator password' -AsSecureString
try {
    $env:PGPASSWORD = [pscredential]::new('pathodesk_migrator', $archiveSecret).GetNetworkCredential().Password
    .\.venv\Scripts\python.exe -m pathodesk.clinical_archive
} finally {
    Remove-Item Env:PGPASSWORD, Env:PATHODESK_DATABASE_URL, Env:PATHODESK_DATABASE_SCHEMA -ErrorAction SilentlyContinue
    $archiveSecret.Dispose()
}
```

The archive command preserves existing definitions and rejects different content under an existing template ID and version. A missing archived definition leaves previously inserted report text intact.

## Everyday PostgreSQL startup

1. Open PowerShell in the PathoDesk project root. Close any old PathoDesk backend and Vite terminals using ports 8000 and 5173.
2. Run the launcher.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Start-PathoDesk.ps1
   ```

3. Keep the launcher open. In the browser at `http://127.0.0.1:5173/`, sign in to Keycloak and complete TOTP. Wait for **PostgreSQL storage** before working with records.
4. Save any edits, then press **Ctrl+C** in the launcher terminal when finished. Windows stops the backend and frontend processes owned by that launcher, including their workers. PostgreSQL and Keycloak continue running.

The launcher can start the configured PostgreSQL service without elevation if Windows grants permission. It reuses healthy Keycloak or starts the configured installation on loopback when port 8080 is free. It verifies database and realm readiness before opening the browser. The legacy manual startup remains available when no local configuration exists. Set the issuer and client ID in a dedicated PowerShell session and use the hidden prompts.

## Update and restart

Save any open drafts. From any directory, invoke the updater by its full path or run this from the checkout.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Update-PathoDesk.ps1
```

The updater requires a clean `codex-dev` checkout and fast-forwards from `origin/codex-dev`. Type `SAVED` when asked to stop its identified regular launcher. Close any temporary, demo, or older unmanaged workspace yourself. The updater installs changed or missing dependencies. When migrations are pending it verifies a custom archive under `%USERPROFILE%\PathoDesk-Backups`, upgrades the development schema, reapplies its restricted grants, and checks startup. Healthy PostgreSQL and Keycloak processes stay running. Failed stages leave the workspace stopped after any requested shutdown. Use the [manual database procedure](database-migrations.md) for recovery and provisioning.

The updater synchronizes managed Keycloak theme files into the configured installation and skips identical copies. If it updates a running provider, verify login and logout in a fresh browser session. The updater leaves any required Keycloak restart to the operator so active sessions can be coordinated. The regular launcher does not rebuild or deploy theme files. See [theme-only deployment](authentication.md#deploy-the-pathodesk-login-theme).

If you already maintain a libpq password file protected by your Windows user account, pass `-UsePasswordFile` to skip the prompt. The launcher recognizes the usual `%APPDATA%\postgresql\pgpass.conf` location or a locally configured `PGPASSFILE`. The entry must match host `127.0.0.1`, port `5432`, database `pathodesk` and role `pathodesk_app`. Keep that file outside the repository. The default prompt passes the credential only to the PostgreSQL preflight and backend process.

### If startup is blocked

| Message or symptom | What to check |
| --- | --- |
| Port 8000 or 5173 is occupied | Stop the old PathoDesk terminals you own. To run alongside them, pass a distinct pair such as `-ApiPort 18442 -WebPort 15442` and open the URL printed by the launcher. |
| PostgreSQL service or listener check fails | Start the PostgreSQL Windows service from Services if stopped. Keep port 5432 bound only to loopback. |
| Preflight or synthetic identity check fails | Verify Keycloak discovery, the mapped active user and role, the applied identity migration and the application-role password. The launcher leaves the database unchanged. |
| The browser reports persistent storage unavailable | Use the launcher, open the exact URL it prints, and click **Retry connection**. Normal startup stays blocked until PostgreSQL is ready. |
| The running backend did not confirm the laboratory filter | Save open edits, stop the launcher serving that browser tab, and restart it from the updated checkout. |
| Cases displays the count restart message | Save open edits and restart the regular launcher from the updated checkout. Vite can serve updated frontend files while the already-running API workers still serve their startup revision. The standard updater restarts the pair. |
| A local server fails to start | Read the matching backend or frontend error log under the ignored `local-data/` directory. |

For a diagnostic check on the default port, run `Invoke-RestMethod http://127.0.0.1:8000/api/health/ready`. Ordinary startup requires `database: ready` and `persistent_api_storage: postgresql`. The separate `clinical_storage: temporary_session` field identifies the legacy API contract and does not determine the editor's active mode.

## Navigate the workspace

The horizontal logo and **Home** open the workspace landing page. **Cases** opens the [authorized registry](cases-registry.md) and **Patients** returns to the search workspace with its current criteria. Breadcrumbs lead to the parent workspace, and browser Back and Forward follow visited pages. Templates and Settings remain dialogs. Enabled navigation uses a 184 px sidebar from 1024 CSS px upward and a 56 px rail below that width. The top bar toggle directly hides or restores either presentation. The report scrolls within the workspace while the top bar and sidebar stay in place. Settings includes Account security when available. Identity and Sign out are in the sidebar footer.

| Destination | Route |
| --- | --- |
| Home | `/` |
| Cases registry | `/cases` (internal `/reports` links still work) |
| Report editor | `/reports/<report UUID>` |
| Patient search | `/patients` |
| Patient record | `/patients/<patient UUID>` |

Direct routes retrieve the current records, subject to availability and editing access. Temporary mode carries `?storage=temporary` through navigation. The browser stores route IDs and a numeric history position. Search input, filters, scroll positions, and selected specimens are kept in page memory. Refresh and tab closure clear that context.

On Home, **Recently opened cases** shows up to 20 successful opens in recency order. Reopening moves the report to the top. Filter by accession, patient name, or laboratory number. The overview reads record details from the existing APIs and marks the active unsaved report. Persistent history is private to the account and survives refresh. Temporary history clears on refresh. Opening a report leaves its clinical modification timestamp and versions alone.

A visit to another workspace can keep the current working copy. A clean PostgreSQL draft releases its lease when leaving the editor. A dirty working copy can keep and renew its lease in the background. Returning after a lease release checks the current saved revision and case before allowing edits. If access or the saved baseline changes, the editor keeps unsaved content available for review. In-app confirmations protect replacement, browser history transitions with a dirty draft, and dirty patient forms. **Save draft and continue** waits for success. **Discard unsaved changes** preserves the last saved draft. **Discard working draft** remains a separate explicit action.

Browser refresh, tab closure and leaving the site can still show the browser's own unsaved-work warning. Navigation between existing app history entries restores the prior URL before asking for a decision.

Navigation verification covered direct routes, refresh, Back and Forward, cancelled navigation, a failed save followed by a successful retry, and delayed record retrieval. A live check on ports 5173 and 8000 registered a synthetic patient and two reports, confirmed **Draft saved to PostgreSQL**, reopened the saved draft, and checked recent ordering and search restoration. The disposable PostgreSQL backend and browser integration suites passed, with the optional maintenance-role check skipped.

## Work with persistent records

- Use **Patients** to search by name, date of birth, laboratory patient number or external patient number. Select an issuing authority to narrow identifier searches. When the same external number matches different authorities, review the authority, demographics and laboratory number before choosing a patient. Registration needs names and birth date or an explicit reason for missing data. PostgreSQL issues new permanent numbers in the form `LAB-NNNNNN-C` with six sequence digits and a calculated Damm check digit. Previously issued numbers keep their stored format.
- Choose **New case** from Cases and select a patient or register one. You can also start from a patient record. Provide the required case receipt date and any referral details. The server issues the accession and creates the case and report together. Use **Load more cases** for additional cases.
- Use **Add specimen** to register one directly or record provisional findings before registering it. Registration assigns the permanent specimen identifier, normally the accession followed by an alphabetical suffix. Promotion preserves the provisional specimen UUID and its findings. Use the correction and reorder actions to manage registered metadata. Reset clears draft findings. Provisional specimens support removal and undo. Registered specimens remain associated with the case.
- Select a specimen name from the catalog to enable applicable templates. A custom name supports manual reporting. Review the generated text before inserting it, and choose **Append** or **Replace** when available. Saved forms reopen with their original archived definition when available. If inserted text has been edited or deleted, review its replacement location explicitly.
- Use **Save draft** and wait for **Draft saved to PostgreSQL**. Reopen it from the patient's case history. Unsaved changes remain in the page. A conflict or failed save keeps pending input available for review. A second session can read a leased report, switch specimens, copy text and open the preview.
- Use **Preview report** for the canonical unsigned A4 draft and **Print / Save PDF** for the browser print dialog. Diagnosis, Clinical information and Comments are shared across the report. Gross description, Microscopic description and ancillary findings belong to individual specimens. **Settings** controls on-screen reading size.

Acknowledging a specimen or Diagnosis review does not authorize or sign a report. The editor supports working drafts and local synthetic use. Production authentication, authorization, issuance and registered specimen cancellation remain out of scope. The educational template catalog is clinically unvalidated. Private G085 files need an authorized local copy.

### Register a patient

Use the separate **First name** and **Last name** search fields to carry a name into registration. The tick beside each suggestion confirms that field. Typing a replacement makes it a manual entry and removes the confirmation control for that field. A single mixed search, such as the temporary editor's search, stays visible as a reference. Ordinary lowercase names capitalize when you leave the field. Compound names, surname particles and existing capitalization retain their spelling.

Enter the sequence in **Laboratory patient number** and press Enter. For example, `105` displays as `LAB-000105-X` and finds the exact sequence in either stored format. The final X indicates an optional checksum. After six sequence digits, the next digit enters the checksum position. You can also paste a complete current or historical number. If you supply a checksum, it must match the stored value. Search also accepts DD.MM.YYYY and the same calendar as registration. Expand **Search external identifiers** to enter an external patient number and optionally choose its issuer or require an exact external number.

Enter the date of birth as DD.MM.YYYY or use the calendar icon. You can also paste a complete ISO date. When a required demographic is unavailable, record the reason at the end of the persistent registration form. Expand **Address**, **Telephone** or **Email** as needed. Collapsing a row keeps its values. For a known external identifier, select **Add external identifier**, choose its established issuing institution or system, and enter the number as issued, including leading zeroes.

If registration detects a potential duplicate, review the candidate names, laboratory numbers, and matching reasons in the **Potential duplicate patient** dialog. Open an existing record to abandon registration, return to keep editing the form, or choose **Register as a different patient** and confirm. The backend checks the candidates again and continues to enforce external identifier uniqueness.

### Configure external issuing authorities

Set `PATHODESK_ISSUING_AUTHORITIES` in the same PowerShell session before running the normal launcher. This example uses a fictional hospital with two distinct systems.

```powershell
$env:PATHODESK_ISSUING_AUTHORITIES = @'
[
  {"system":"urn:synthetic:sample-hospital:mrn","name":"Synthetic Sample Hospital — MRN"},
  {"system":"urn:synthetic:sample-hospital:ehr","name":"Synthetic Sample Hospital — EHR"}
]
'@
```

For an installation, use each issuing system's confirmed canonical URI and a distinct human-readable label. Keep the mapping with the installation configuration and start PathoDesk from that environment. An unset directory leaves external identifier entry unavailable while registration remains usable. Historical identifiers with an unavailable authority keep their original number and namespace. Patient screens show **Issuing authority unavailable**.

Enter **Date of birth** as `DD.MM.YYYY` or use **Calendar**. A complete ISO date pasted into the field is also accepted and displays as `DD.MM.YYYY`. The API still receives `YYYY-MM-DD` and stores a calendar date. A partial date cannot stand in for a known date. In PostgreSQL mode, a dagger marks demographics that can be omitted for an explicit reason. Use the inline link to enter that reason at the bottom of the form. An asterisk marks a required field. Temporary mode requires the three identity fields and does not store demographic exceptions.

Review invalid fields in place and retry after correcting them. Existing patient and report data are independent. The patient breadcrumb shows the current patient, and the report breadcrumb shows the current report accession.

### Editing and preview details

The report editor shows patient and case details in read-only summaries at the top. Use **Open patient record** for demographic changes, **Correct case details** for a registered case, or **Edit case details** in a temporary session. The editor displays a case receipt date when available. It has no separate draft-generation date.

The specimen selector uses notebook-style buttons with a pressed state and a check mark. Click a specimen or use Left and Right Arrow while a specimen button has focus. Accents rotate by specimen position through powder blue, blush pink, mint cream, soft apricot, and lilac mist. The selected accent carries into the specimen fields and findings. Reordering specimens changes their position-based accents.

The template picker uses the selected specimen and report section. Type part of a name such as `gastric bi`, then confirm a catalog suggestion with the mouse or keyboard. The template dialog keeps report-owned forms tied to their original specimen context. Removing a provisional specimen or resetting specimen findings leaves shared content intact. A meaningful specimen identity change can require review before using the retained findings.

In a saved form, **Update template** replaces that form's previous contribution where its location is known. If the insertion was manually changed, choose the exact replacement range or place the cursor for a new insertion. When the form changes after an edited preview, choose **Regenerate text** or **Keep edited preview** before confirming. Cancelling leaves the confirmed form and report unchanged.

The editor validates the current clinical snapshot before enabling print. On narrow screens the A4 preview can scroll horizontally. Print paginates long content and repeats patient identifiers and page numbers. Turn off the browser's own print headers and footers if they are enabled. The reading-size setting changes the editor and on-screen report reading controls. The printed document uses its fixed typography.

Legacy snapshots are validated through the backend before restoration. Specimen-specific legacy diagnoses are appended to report-wide Diagnosis with specimen labels. Legacy clinical history, findings and diagnostic summary text are preserved under their original labels in the current report sections.

## Computer-restart acceptance check

1. Start PathoDesk with the everyday command and confirm **PostgreSQL storage**.
2. Register a uniquely named synthetic patient, case and specimen. Add a distinctive finding and a template response where available. Save and note the LAB identifier and accession.
3. Stop the launcher, close the terminal, and restart Windows.
4. Run the same command in a fresh terminal. Find the patient and open the same accession. Verify the LAB and specimen identifiers, report text and saved template response.

Records entered under a **Temporary session** banner cannot be recovered from PostgreSQL after the session backend stops. Existing PostgreSQL records should reappear when the persistent launcher connects to the dedicated database.

## Account administration and demo maintenance

The [laboratory administration guide](laboratory-administration.md) explains the laboratory profile, referral selection during case registration and the migration required for existing installations.

The [administration guide](administration.md) describes the profile, invitation and recovery workflows, the dedicated Keycloak service account, and the separate disposable demo launcher setup. Use the everyday launcher above for ordinary synthetic development.

## Saving and recovering an active report

After session expiry, the sign-in tab verifies the same account and directs the user back to their original editing tab. To move editing to a different tab, save the original report and leave its editor first, then open the report in the destination tab and acquire its editing lease.

Persistent drafts save after about 1.5 seconds of quiet editing and at most 15 seconds of continuous editing before starting a save. The editor shows saving, saved, unsaved and failed states. **Save draft** is available for an explicit save. The editor keeps newer typing while an earlier save is in flight. Navigation can save a pending draft before leaving, and sign-out offers to save or discard unsaved report changes. A failed save keeps the workspace open.

When verification is temporarily unavailable the editor stays locked and retries automatically. Sign back in as the same user after expiry to return to the in-memory working copy. Unsaved clinical content stays in the tab. When the saved revision or canonical demographics no longer match, the editor keeps the working copy for review.

An eligible pathologist can claim an unassigned case from its overview. Cases outside the user's editing scope open for authorized reading without requesting a lease. An initial assignment records the operation automatically. Handover, unassignment and forced release require an explicit reason.

Phase 9.4 verification covered delayed autosave responses, reconciliation after a lost response, conflicting demographics, concurrent lease ownership, permission changes, cross-tab sign-out and retention after a failed sign-out save. The disposable PostgreSQL backend suite passed 139 tests. Playwright passed 130 browser tests, with the PostgreSQL-dependent browser workflow run separately. Disposable Keycloak verification covered renewal, contextual MFA, invitation, recovery and cross-worker revocation. The regular local installation was outside these verification runs.

## Temporary session for demonstrations

Temporary mode requires the dedicated single-worker launcher. The regular launcher defaults to two persistent API workers. It uses PostgreSQL to verify identities and keeps clinical session data separate and in memory per user. Add the exact callback and logout URLs for the chosen port in Keycloak. Use a distinct port pair if the persistent launcher is already running.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Start-PathoDesk.ps1 -Temporary -ApiPort 18001 -WebPort 15174
```

The launcher opens `http://127.0.0.1:15174/?storage=temporary`. Confirm the **Temporary session** banner. Use **Open synthetic example** for the example report. Temporary clinical records and saves clear when that backend stops. Authenticated browser sessions may survive a restart until they expire or are revoked.

## Run automated tests

From the project root, using the same interpreter as the launcher:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
$env:PATHODESK_PYTHON = (Resolve-Path '.\.venv\Scripts\python.exe').Path
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

Playwright normally uses its own ports 18000 and 15173. Temporary browser tests explicitly select temporary mode. Live database tests require an isolated, disposable PostgreSQL schema. Keep those tests separate from the [persistent editor acceptance workflow](database-persistence.md#final-step-12-review).

See the [persistent API reference](database-persistence.md#endpoints) for endpoint contracts.
