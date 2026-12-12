# Step 13 synthetic clinical dataset

The dataset is for local development and workflow verification. Patient names come from fictional characters in television, film, books, games, animation and comics. All demographics and clinical histories are invented independently. Email addresses use `example.invalid`. The workforce is represented by five referring organizations, fifteen requesting-physician names and five reporting-pathologist names. The pathologist names are draft text fields and carry no login credentials.

## Default dataset

Seed 13 plans 100 patients, 250 cases, 600 specimens and 250 permanent report identities. These are additions to the existing database. The approved domain counts are 100 gastrointestinal, 38 skin, 25 breast, 25 gynaecological, 25 urological, 13 hepatopancreatobiliary, 12 respiratory and 12 other. Complexity is 125 simple, 87 intermediate and 38 complex. There are 100 single-specimen cases, 75 two-specimen cases, 50 three-specimen cases, 19 seven-specimen cases, five eight-specimen cases and one 27-specimen case.

All reports remain working drafts. Content varies across 25 empty drafts, 50 early drafts, 75 partial drafts and 100 fully written unsigned drafts. The authored case scenarios include biopsies and resections, inflammatory and reactive findings, dysplasia and malignancy. Ancillary findings are included selectively. Molecular and immunohistochemical examples are fictional observations. They provide no reference material for diagnosis, staging or treatment. The scenario selection and counts live in `pathodesk/synthetic_plan.py`. The original clinical prose lives in `pathodesk/synthetic_scenarios.py`.

## Plan before writing

From the project root in PowerShell, use the Python interpreter configured for PathoDesk. The examples below use the original workspace interpreter.

```powershell
..local-python	oolspython.exe -m pathodesk.synthetic_dataset --dry-run
..local-python	oolspython.exe -m pathodesk.synthetic_dataset --dry-run --profile small --seed 91
```

The dry run does not connect to a database. `--seed` selects repeatable demographics, case assignments and drafted content. `--profile small` selects eight patients and twelve cases, retaining the specimen suffix edge case. `--patients` and `--cases` optionally override the profile sizes. The exact approved domain, complexity and completeness quotas apply to the 100-patient, 250-case profile. Server-generated identifiers, UUIDs and registration timestamps depend on the target database. Historical receipt dates do not change the accession year policy.

## Provision organizations and populate the local development database

Use the already provisioned loopback PostgreSQL database and the existing offline fixture actor with username `pathodesk-step11-development`. That actor is used only by the synthetic dataset command. It does not need a Keycloak identity or web access. Run organization provisioning once as the migration owner. It adds missing fictional organizations and preserves existing matching organizations. The application role has read-only access to organizations.

```powershell
$env:PATHODESK_DATABASE_URL = 'postgresql+psycopg://pathodesk_migrator@127.0.0.1:5432/pathodesk'
$datasetSecret = Read-Host 'Local pathodesk_migrator password' -AsSecureString
try {
    $env:PGPASSWORD = [pscredential]::new('pathodesk_migrator', $datasetSecret).GetNetworkCredential().Password
    ..local-python	oolspython.exe -m pathodesk.synthetic_dataset --target development --provision-organizations
} finally {
    Remove-Item Env:PGPASSWORD, Env:PATHODESK_DATABASE_URL -ErrorAction SilentlyContinue
    $datasetSecret.Dispose()
}
```

Run the clinical generator in a regular PowerShell terminal using the restricted application login. The generator is independent of the launcher and runs only on explicit request.

```powershell
$env:PATHODESK_DATABASE_URL = 'postgresql+psycopg://pathodesk_app@127.0.0.1:5432/pathodesk'
$env:PATHODESK_DATABASE_SCHEMA = 'pathodesk'
$env:PATHODESK_LAB_TIMEZONE = 'Europe/Berlin'
$datasetSecret = Read-Host 'Local pathodesk_app password' -AsSecureString
try {
    $env:PGPASSWORD = [pscredential]::new('pathodesk_app', $datasetSecret).GetNetworkCredential().Password
    ..local-python	oolspython.exe -m pathodesk.synthetic_dataset --target development --seed 13
} finally {
    Remove-Item Env:PGPASSWORD, Env:PATHODESK_DATABASE_URL, Env:PATHODESK_DATABASE_SCHEMA, Env:PATHODESK_LAB_TIMEZONE -ErrorAction SilentlyContinue
    $datasetSecret.Dispose()
}
```

The generator verifies database identity, schema, restricted grants and the synthetic actor. It uses patient, case and specimen registration services for each official identifier, and uses the existing draft and lease services for report content. `--target test` accepts only `pathodesk_test` with `pathodesk_test_app` and a migrated `pathodesk_test_<32 hex digits>` disposable schema. The automated fixture provisions its actor, organizations and archive under the isolated migration owner, then uses the restricted login.

## Repeat runs and recovery

A PostgreSQL advisory lock serializes generator and organization provisioning operations. Append-only audit records identify each dataset by seed and size. An identical completed run exits without creating records. An interrupted write requires explicit `--resume` with the original options. Close any program reading the index and keep both the JSON file and any adjacent `.tmp` file.

```powershell
..local-python	oolspython.exe -m pathodesk.synthetic_dataset --target development --seed 13 --resume
```

Run this in the restricted application credential block above. Recovery tries the temporary and main checkpoints, compares their identities and case ownership against committed registration audit events, and verifies the recorded specimen counts and working drafts. It continues at the first unregistered case. A process killed mid-case or between the commit and the checkpoint write can leave an unaccounted registration. If neither checkpoint accounts for every committed registration, the command stops before writing anything. Preserve the committed records and both checkpoint files for review. A different seed represents a distinct cohort, so it is only appropriate if separately requested.

The scenario index is stored under ignored `local-data/synthetic-<schema>-<seed>-<patients>-<cases>.json`. It includes fictional names, accessions, receipt dates, scenario keys, case complexity and draft completeness. Use it to find the following examples.

| Scenario | Where to look |
| --- | --- |
| Pagination, 27 specimens, suffix AA, and a long report | Michael Élodie Anne Scott, earliest mapped colitis case in the index |
| Longitudinal breast diagnostic and excision sequence | Leslie Knope |
| Collection before birth with a recorded exception | Pam Beesly, placental tissue case |
| Missing family name with a recorded reason | Jim, corresponding generated identity in the index |
| Duplicate names and similar names | Peter Parker has two identities. Hermione Granger and Hermione Grainger share a date of birth. |
| Namespace and leading-zero handling | Search the fictional Gotham and Pawnee external namespaces. The paired values have the form `13-00000`. |
| Ancillary findings and variable completeness | Find a full lung, renal, liver or breast case, and compare it with a new, early or partial draft. |
| Preserved specimen and Diagnosis review flags | Open the large mapping case after the documented label correction. |

## Templates and isolated historical fixtures

The generator uses the existing gastrointestinal gross template when its exact local definition is present in the archive and applies to the submitted specimen. It renders from explicit selections, preserves the raw form and UTF-16 range and uses the specimen as owner. If the definition is unavailable or different, the draft uses original manually authored gross prose. Report-owned forms are outside this dataset's template coverage. The authorized checkout supplied no applicable report-owned definition for these scenarios. The database tests continue to cover report-owned contribution integrity separately.

Reusable isolated PostgreSQL tests in `tests/test_database_schema.py` cover sealed completed snapshots, simulated authorization and issuance, repeated amendments, the currently issued version during amendment, immutable patient and case snapshots, and protected historical specimen findings. These fixtures attribute synthetic audit tests to fixture actors and remain separate from the ordinary editor dataset. Production lifecycle transitions, authorization, issuance and signing remain deferred.

## Verification

The default cohort completed on the dedicated local development database with all approved counts and 28 archived gross template forms. Windows temporarily denied replacement of the scenario index during the first run. The verified continuation recovered the newer temporary checkpoint and registered only the remaining planned records. A replay wrote nothing. The existing synthetic startup acceptance report and its exact template contribution remained available.

The live backend suite passed 114 of 116 tests. The optional maintenance-login and independently run live browser fixture were skipped in that invocation. Disposable schemas were removed. The ordinary launcher browser check verified patient search, 25-plus-3 report pagination, access to specimen AA, exact saved template selection, and a nine-page unsigned A4 PDF. The ordinary Playwright regression passed 105 tests with the opt-in PostgreSQL browser fixture skipped. Ten narrative tests, TypeScript checking, production build and Git whitespace checks passed.
