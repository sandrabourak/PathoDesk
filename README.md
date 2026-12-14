# PathoDesk

PathoDesk is a software engineering portfolio project for an independent pathology laboratory that receives specimens from multiple hospitals, clinics and physicians. The laboratory maintains its own patient records and accession numbering. The core workflow follows a patient through a pathology case and its specimens, from manual drafting to specimen-specific reporting assistance.

The reporting assistant uses reusable JSON templates to turn explicitly entered observations into editable draft text through deterministic rules. Pathologists retain control of the report content and diagnosis.

PathoDesk has a local graphical editor for synthetic records. Register or find a patient, then create a report from that patient’s record. Edit demographics independently. The editor supports PostgreSQL-backed drafts and an independent temporary session mode that clears on backend restart. Both use the same deterministic Python engine and educational templates as the terminal demonstration.

The stateless draft validation API checks incomplete working drafts independently of clinical report validation. Preview and print use the validated clinical response and show unsigned draft status. Only report-relevant demographics are projected from the registered patient. The editor and A4 output prefer the automatically assigned laboratory identifier, and plain text lists all report identifiers.

The six pre-database work packages and patient-centered refactoring prepared the prototype for the [approved conceptual database design](docs/database-erd.md). The [logical data dictionary](docs/database-data-dictionary.md) records the proposed tables and columns, and the [logical key design](docs/database-keys.md) defines primary and foreign keys. The [authoritative requirements](docs/requirements.md) describe approved behavior and deferred work. The [database design context](DATABASE_DESIGN_CONTEXT.md) records the prototype contracts, synthetic examples and open decisions. Full catalog and narrative regression checks use local template and reference files excluded from Git.

PostgreSQL stores canonical patient, case and specimen identities and lossless JSON working drafts. The editor uses renewable leases for exclusive editing. The database has foundations for historical clinical versions. Formal completion, authorization and issuance are deferred. See the [roadmap](docs/roadmap.md).

The standard local catalog contains 52 clinically unvalidated G085 templates. The catalog files are excluded from Git pending reuse review. A separate checkout needs an authorized local copy to run the catalog tests or use the templates.

- [Functional requirements](docs/requirements.md)
- [Implementation roadmap and open decisions](docs/roadmap.md)
- [Development instructions](AGENTS.md)
- [Template format and runnable example](docs/templates.md)
- [PathoDesk brand guidelines](BRAND_GUIDELINES.md)
- [Graphical editor setup, API, and browser tests](docs/gui.md)
- [Laboratory administration and clinical referrals](docs/laboratory-administration.md)

## Run and test locally

Use Python 3.11 or newer. The graphical editor also needs Node.js 20.19+ or 22.12+ and npm. See the [graphical editor guide](docs/gui.md) for the local server commands and browser tests. From the project root in PowerShell, set up Python and run the demos and Python suite.

For everyday use, follow the [Windows startup guide](docs/gui.md#everyday-postgresql-startup). It covers starting both servers, the hidden local credential prompts and the separate demonstration procedure. First-time setup requires a [local Keycloak realm and provisioned account](docs/authentication.md). The [schema foundation](docs/database-schema.md) documents database dependencies and test configuration.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m pathodesk
.\.venv\Scripts\python.exe -X utf8 -m pathodesk.template_demo
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

In the original Windows workspace, `.\.local-python\tools\python.exe` is the workspace-local Python provisioned for verification. Run the demo and tests with it directly. On Linux and macOS, use `python3` to create the virtual environment and `.venv/bin/python` for the remaining commands.

## Code and data flow

| File | Purpose |
| --- | --- |
| `pathodesk/__init__.py` | Declares the Python package. |
| `pathodesk/models.py` | Defines the Pydantic records and validates identifiers, relationships, and report metadata. |
| `pathodesk/reporting.py` | Formats validated report data as plain text in case specimen order, joining findings by internal specimen ID. |
| `pathodesk/api.py` | Exposes templates, validation, and rendering through the stateless FastAPI interface. |
| `pathodesk/templates.py` | Validates JSON template definitions and selected values, then generates narrative or synoptic draft text. |
| `templates/*.json` | Defines the educational template library, including group labels, applicability, reporting elements, and wording. |
| `pathodesk/template_demo.py` | Prompts for template values and explicitly applies reviewed text to the selected report section in memory. |
| `pathodesk/__main__.py` | Builds the synthetic multi-case example and prints its two-specimen report. |
| `tests/test_report_engine.py` | Exercises model validation, record relationships, and plain-text rendering with Python's built-in unittest runner. |
| `tests/test_template_engine.py` | Exercises template definition validation, selection validation, and both output modes. |
| `tests/test_template_library.py` | Checks each template, explicit finding statuses, ranges, and the terminal workflow against the report model. |
| `tests/test_api.py` | Tests the HTTP contract in process with HTTPX. |
| `frontend/src/` | Contains the React workspace, reusable controls, template dialog, and CSS design tokens. |
| `frontend/tests/` | Tests the browser workflow against the local API. |
| `requirements*.txt` | Separates core, web, and Python test dependencies. |
| `.gitignore` | Excludes local runtimes, dependencies, caches, and generated build and test output. |

Python callers can build a `PathologyReport` from model instances or validate a dictionary with `PathologyReport.model_validate(data)`, then pass the result to `render_report(report)`. Use a fresh validated snapshot to edit supplied content. The renderer prints supplied findings and diagnoses verbatim as text sections. It skips absent optional fields.

The local editor asks for confirmation before changing the clinical identity of a specimen with retained findings or saved forms. The [editor guide](docs/gui.md#manage-specimens) describes how to review those findings and inspect the original context of saved templates.

The prototype uses UUIDs for patient, case, specimen and report identity. Validated reports currently require at least one populated name component and at least one patient identifier from any valid namespace. The eventual mandatory identifier rules, matching policy and uniqueness scopes remain open. Dates accept complete calendar dates or can be left unknown. The prototype checks identifier pairs per patient, accessions across that patient's cases, and specimen labels per case. Diagnosis, Clinical information and Comments are shared across the report. Descriptions and ancillary findings belong to individual specimens. Recorded signature and timestamp pairs are displayed as unverified metadata. Development is local-first and uses synthetic data until clinical data security controls are implemented and verified.
