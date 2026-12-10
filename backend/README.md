# TIP Backend

This directory contains the main FastAPI application (`tip`) and the optional
imported platform application (`platform/app`). The combined distribution also
installs the local `codebase_rag` package from the repository's `src` directory.

- [Repository overview](../README.md)
- [Frontend guide](../frontend/README.md)
- [Platform integration](PLATFORM_INTEGRATION.md)
- [Imported platform reference](platform/README.md)

## Runtime Boundaries

| Application | Entry point | API | Storage |
| --- | --- | --- | --- |
| Main TIP | `tip.app:create_app` | `/api/v1` | Local SQLite; optional Kuzu graph backend. |
| Imported platform | Mounted by `tip.platform` when enabled | `/platform/api/v1` by default | Separately configured SQL Server; explicit SQLite TEST mode only. |

The normal frontend uses the main TIP API. Enabling the platform does not migrate
TIP records, transfer dashboard credentials, or add platform screens to the UI.
Do not install `platform` as a second distribution with the same package name.

## Installation

Prerequisites: Python 3.12 or newer, Git for repository inputs, and Node.js 22.12+
with the frontend packages installed for Mermaid rendering. SQL Server and ODBC
Driver 18 are needed only when configuring the optional platform's SQL Server runtime.

From the repository root, for a new checkout:

```bash
python --version
python -m venv .venv
./.venv/Scripts/python.exe -m pip install --upgrade pip
./.venv/Scripts/python.exe -m pip install -e "./backend[platform,platform-test,test]"
npm --prefix frontend ci
```

These commands use Windows Git Bash paths. On Linux/macOS, replace
`.venv/Scripts/python.exe` with `.venv/bin/python`. Keep an existing environment
instead of recreating it. Install into the same interpreter that starts Uvicorn.
If pip inherits user-site installation settings, set `PIP_USER=0` for the install.

The full test command includes mounted-platform tests, which import Alembic and
the platform libraries. Installing only the `test` extra is not sufficient for
the complete combined test suite.

Optional extras in [pyproject.toml](pyproject.toml):

| Extra | Purpose |
| --- | --- |
| `test` | Core pytest support and legacy workbook fixtures. |
| `platform` | SQLAlchemy, migrations, SQL Server client dependencies, and platform parsing dependencies. |
| `platform-test` | Isolated SQLite platform tests, asynchronous test support, Ruff, mypy, and type stubs. |
| `graph` | Optional Kuzu graph storage. Default SQLite does not require it. |
| `semantic` | Optional sentence-transformer embeddings. Default hash embeddings do not require model downloads. |
| `browser` | Optional legacy Playwright qTest tooling; the current UI uses direct API upload. |

## Run Locally

From this `backend` directory, using the root environment:

```bash
../.venv/Scripts/python.exe -m uvicorn tip.app:create_app --factory --host 127.0.0.1 --port 8000
```

Main Swagger: `http://127.0.0.1:8000/docs`.
Health: `http://127.0.0.1:8000/api/v1/health`.
Run the frontend in a separate terminal; do not start a second backend on the
same port. Restarting clears all in-memory service credentials.

`TIP_DATA_DIR` defaults to `./data` relative to the process working directory.
Starting from the repository root and starting from `backend` can therefore use
different databases. Use a consistent working directory or configure an explicit
data directory. Do not delete either existing data directory to resolve a mismatch.

## Configuration

[tip/config.py](tip/config.py) is the authoritative settings definition.
Settings use the `TIP_` prefix. The loader reads `backend/.env`, then a `.env` in
the current working directory; process environment variables take precedence.
Environment files must remain local and uncommitted. If an editor protects an
environment file from assistant access, edit it yourself rather than bypassing
that protection. Never put credentials in source code. The enterprise Jira URL
below is an intentional non-secret application default.

| Setting | Purpose |
| --- | --- |
| `TIP_DATA_DIR` | SQLite databases, report state, and local logs. |
| `TIP_GATEWAY_URL` | Complete AI completion endpoint. No default live address is supplied. |
| `TIP_GATEWAY_MODELS_FILE` | Model catalog; defaults to the bundled [model_profiles.json](tip/model_profiles.json). |
| `TIP_REQUIRE_CONNECTION_SESSIONS` | Keep `true` for the interactive single-user workflow. |
| `TIP_QTEST_BASE_URL` | qTest instance base URL, not a project/module URL. |
| `TIP_JIRA_BASE_URL` | Defaults to `https://enterprise-jira.onefiserv.net`, including when a legacy value is blank. Administrators may override it; connection requests cannot. |
| `TIP_JIRA_API_VERSION` | Defaults to `2` for Server/Data Center; administrators may select `3` for Cloud. Not a user input. |
| `TIP_JIRA_AUTH_METHOD` | Defaults to `bearer`. Explicit `basic` and legacy `auto` remain supported. The UI explicitly selects Bearer under `auto`, even with an account name. |
| `TIP_JIRA_ACCEPTANCE_FIELD` | Optional configured `customfield_<number>` containing acceptance criteria. |
| `TIP_GRAPH_BACKEND` | `sqlite` by default; `kuzu` requires the graph extra. |
| `TIP_EMBEDDING_PROVIDER` | `hash` by default; `sentence_transformers` requires the semantic extra. |
| `TIP_LOCAL_SOURCE_ROOT` | Explicit allowlisted root for server-directory input. |
| `TIP_REPOSITORY_HOSTS` | Authorized repository hosts. |
| `TIP_PLATFORM_ENABLED` | Opt into the separate mounted platform. Default is false. |
| `TIP_PLATFORM_ENV_FILE` | Optional alternate platform settings file. |

Upload, extraction, repository, batch, concurrency, and token limits are defined
in the settings model. Do not increase limits or truncate evidence to disguise a
validation or token-budget failure. Service URLs require HTTPS except loopback
test services and cannot contain credentials, query strings, or fragments.

## API Groups

The running OpenAPI document is the exact request/response reference. Main groups:

| Group | Routes |
| --- | --- |
| Readiness and models | `GET /api/v1/health`, `/configuration`, `/models`, `/metrics`. |
| Connections | `GET /api/v1/connections`; `POST` to `/gateway`, `/jira`, `/qtest`; `DELETE /{service}`. |
| Model check | `POST /api/v1/connections/gateway/check`, with explicit confirmation. |
| Jira evidence | `POST /api/v1/connections/jira/evidence`. |
| qTest discovery | `GET /api/v1/connections/qtest/applications`, `/qtest/access`, `/qtest/modules`; legacy `POST /qtest/resolve-module`. |
| qTest destinations | `POST /api/v1/connections/qtest/destination`; explicitly confirmed `POST /qtest/modules` to create and select a module. |
| Analysis | `POST /api/v1/analysis`, multipart form with `options` JSON and upload groups. |
| Tasks | `GET /api/v1/tasks`, `/tasks/stats`, `/tasks/{task_id}`; `POST /tasks/{task_id}/cancel`. |
| Artifacts | `GET /api/v1/tasks/{task_id}/analysis`, `/document`, `/qtest-xlsx`, `/artifacts.zip`. |
| qTest publication | `POST /api/v1/tasks/{task_id}/qtest-upload`, requiring reviewed/confirmed input. |
| Ingestion | `POST /api/v1/ingest/repo`, `/documents/process`, `/documents/process-directory`. |
| Retrieval and graph | `/api/v1/knowledge/*`, `/graph/*`, `/context/pack`. |
| Memory and conversations | `/api/v1/memory/*`, `/conversations/{session_id}`. |
| SQL helpers | `/api/v1/sql/*` and `/pipeline/transform`. |

Some compatibility/maintenance routes remain API-only, including optional browser
import and deletion operations. Route availability is not permission to invoke
destructive operations. The current UI does not expose every backend route.

`GET /api/v1/tasks` accepts `search` (up to 200 characters), `status`, `limit`,
`offset`, and `include_result`. Search matches readable task names, application/
repository metadata, and task IDs across saved history. `total_count` counts
matching tasks, while `status_counts` covers all saved tasks. Each row includes
`task_name`, `output_summary`, and `document_available` even with
`include_result=false`; the table does not need full report bodies.

Model profiles may set an approved `temperature_default` within their supported
range. Otherwise supported models use `TIP_GATEWAY_TEMPERATURE`. Unsupported
profiles omit temperature. Per-analysis overrides do not replace the configured
default when switching models in an existing Gateway session.

## Analysis Inputs and Outputs

Multipart upload groups are `code_files`, `design_files`, `requirements_files`,
and `story_files`. [tip/models.py](tip/models.py) defines `AnalysisOptions` and the
strict evidence/output schemas. Supported inputs include readable source files,
folders/ZIPs, authorized repositories, design DOCX/PDF/TXT/MD, requirement
XLSX/XLS/TXT/MD, and story JSON/TXT/MD.

`max_files` and `max_upload_bytes` apply to all multipart file groups combined
(defaults: 500 files and 5,000,000,000 bytes). Each supporting-evidence file also
has a `max_supporting_file_bytes` cap (default 50,000,000 bytes); oversized
supporting files are rejected with HTTP 413 before an analysis task is queued.
That per-supporting-file cap is not applied to source-code uploads.

Upload acceptance is separate from extraction eligibility. Uploaded code files,
including source ZIP members, are limited to `max_artifact_characters` decoded
characters (default 150,000); oversized code is omitted with a warning.
Source ZIPs share `max_archive_files` (50,000 by default), while
`max_archive_entries` (100,000) applies per ZIP, including directories.
The extractor's `max_extracted_bytes` budget (10,000,000,000) includes uploaded
file sizes and expanded source ZIP content. Nested source archives are rejected.
These settings are exposed by `/api/v1/configuration` for accurate UI guidance.

Story JSON contains a nonempty array of records with `id`, `title`, and
`description`; `acceptanceCriteria` and `priority` are optional. The Jira fetch
endpoint returns files in this upload-compatible format. Do not submit arbitrary
raw Jira search responses as story-upload JSON.

The main pipeline is:

```text
Input validation and extraction
  -> authoritative source inventory and bounded batches
  -> Gateway candidate generation and schema/evidence validation
  -> exact duplicate cleanup and cross-batch semantic consolidation
  -> final functional/technical IDs and traceability
  -> final consistency validation
  -> canonical JSON, final DOCX, qTest XLSX, and artifact ZIP
```

Raw source evidence is retained while reviewer-facing text is sanitized. Processing
notes and candidate mappings stay in separate consolidation audit metadata.
Missing, repeated, or unknown candidate references trigger at most two additional
Gateway correction requests using the same authoritative candidate set. Each
response is schema-checked and must account for every candidate exactly once.
Correction requests are included in model-request metrics and recorded as
`candidateCorrectionAttempts` in the consolidation audit.
Invalid consolidation does not publish an appended or partially validated report.
Generated requirements are candidates for human review, not independent proof of
implementation or executed tests. Existing reports are not rewritten when prompts change.

## Workflow metrics

`GET /api/v1/metrics` exposes saved-history gauges for analysis task statuses
and successful-analysis duration sums and sample counts.
Analysis gauges exclude repository/document-processing tasks. Timings come from
numeric, nonnegative `result.duration_ms` values on successful analysis tasks;
missing timings are excluded rather than treated as zero. The frontend success
rate excludes cancelled runs.

Metrics are read-only and never trigger analysis, retry an upload, or contact qTest.

## Jira and qTest

Jira verifies the connected identity, then fetches selected stories read-only.
It supports service-account Basic authentication and Bearer PATs; raw and
`Bearer `-prefixed PAT input is normalized. It validates request limits, parses
rich-text descriptions/acceptance criteria, rejects inactive or malformed
identities, and returns no partial file list when a later story fails. The
[root Jira API reference](../README.md#jira-story-backend) documents payloads and errors.

qTest verification reads project identity without creating requirements. Upload
reuses the verified project-bound session and creates a fresh root-level module
named exactly after the saved report's Target application. Every new report gets
its own module, even when another module already has the same application name.
No timestamp or shared TIP parent folder is added. It requires report
review, validates the generated workbook and field mappings, and tracks confirmed
creations for duplicate protection. Denied field metadata does not prove that
creation is permitted. Partial or uncertain uploads must be checked before retrying.
Module discovery reads the qTest module tree, including installations whose
top-level modules refer to a project container that is not itself a listed module.
When creation omits `parentId`, a positive project-container parent in the response
is valid. TIP confirms the returned module ID and name with a separate GET, checks
parent consistency, and still enforces any explicitly requested parent.
The destination is reserved per report/server/project in SQLite. Its returned ID
is saved before verification so a failed verification can be retried without
creating another folder. Concurrent attempts and unknown creation outcomes
cannot create a second folder for the same report. Definite creation rejections
can be retried after fixing the cause. New report uploads reject a supplied
Module ID rather than silently using a manually selected destination.

Retries reuse the report's saved folder and skip confirmed requirements.
For older upload history without a folder record, TIP verifies the existing
requirements' original destination and retains it. Conflicting or uncertain
legacy destinations stop the upload; existing requirements are never moved.
If qTest rejects duplicate sibling names, that error is returned without silently
renaming the application folder or reusing another report's folder.

The legacy destination endpoints remain available for API callers. Selection
verifies a module in the connected project; it does not override the per-report
destination used by report upload. Explicit module creation requires `project_id`,
`name` (1-500 characters), optional
`parent_id`, and `confirmed=true`. It uses the documented qTest `POST /modules`
with the optional `parentId` query parameter, validates the response, and saves
the confirmed destination. It never uploads requirements or retries an uncertain
creation. Connection changes and overlapping creation requests are rejected.
Upload responses include project and per-record qTest links for confirmed records.
The [root qTest reference](../README.md#limited-permission-api-import) explains the
explicit observed-field fallback and its limitations.

Neither connection success nor mocked tests certify a live external integration.
Do not automatically approve requirements, infer missing business rules, or
invent qTest field IDs, option values, project IDs, or priorities.

## Code Map

| Module | Responsibility |
| --- | --- |
| [tip/app.py](tip/app.py) | FastAPI factory, API contracts, local security boundary, lifecycle. |
| [tip/config.py](tip/config.py) | Environment settings, service URL validation, model profiles. |
| [tip/connections.py](tip/connections.py) | Verified in-memory credentials and service connection APIs. |
| [tip/service.py](tip/service.py) | Task orchestration, bounded analysis, cancellation, final outputs. |
| [tip/extraction.py](tip/extraction.py) | Safe files, archives, documents, workbooks, and Jira extraction. |
| [tip/gateway.py](tip/gateway.py) | Signed model requests, budgets, validation/correction handling. |
| [tip/batching.py](tip/batching.py) | Batch planning and accumulated analysis scope. |
| [tip/consolidation.py](tip/consolidation.py) | Final semantic consolidation, traceability, quality gate. |
| [tip/requirement_normalizer.py](tip/requirement_normalizer.py) | Conservative exact duplicate cleanup. |
| [tip/outputs.py](tip/outputs.py) | Canonical records, DOCX and qTest workbook export. |
| [tip/documents.py](tip/documents.py) | Document and Mermaid rendering support. |
| [tip/storage.py](tip/storage.py) | SQLite task/results state, recovery, caches, upload ledger. |
| [tip/qtest.py](tip/qtest.py) | qTest API discovery, validation, destination resolution, publication. |
| [tip/qtest_logging.py](tip/qtest_logging.py) | Credential-safe qTest audit logging. |
| [tip/rag_routes.py](tip/rag_routes.py) | Local knowledge, graph, memory, conversation, and SQL routes. |
| [tip/platform.py](tip/platform.py) | Optional platform mount/settings and explicit migration command. |

Prompt files live in [tip/prompts](tip/prompts). Tests live in [tests](tests).
The codebase-RAG implementation is under [src/codebase_rag](../src/codebase_rag).

## Data and Safety

The main `tip.sqlite3` stores application state; `code-graph.sqlite3` stores the
default graph. `logs/qtest.log` records safe request metadata, not tokens or
upstream bodies. The selected data directory can contain sensitive source and
generated requirements even though credentials are not persisted there.

Keep the service loopback-only. Host/Origin checks and the UI session gate are not
a multi-user authorization system. Uploaded source is analyzed, not executed.
Back up local data before maintenance. Do not delete databases, report state,
or tracked user changes while troubleshooting. Stop the owning server before
operations that require exclusive database access.

## Tests and Quality Gates

From the repository root, using the installed root environment:

```bash
./.venv/Scripts/python.exe -m pytest -q backend/tests
./.venv/Scripts/python.exe -m pytest -q backend/tests/test_connections.py -k jira
./.venv/Scripts/python.exe -m pytest -q -c backend/platform/pyproject.toml backend/platform/tests -m "not sqlserver"
```

Without optional Kuzu, select the SQLite-compatible core tests explicitly:

```bash
./.venv/Scripts/python.exe -m pytest -q backend/tests -k "not kuzu"
```

Browser-automation tests may require a separately installed, organization-approved
browser runtime. Live SQL Server tests require dedicated infrastructure. Do not
report excluded or unavailable tests as passing. Existing broad core Ruff/mypy
findings are separate from the imported platform's configured quality gates;
see [PLATFORM_INTEGRATION.md](PLATFORM_INTEGRATION.md).

## Common Failures

- Missing service URL: configure it in the backend process/environment, restart,
  and reconnect. A frontend build cannot set a running backend's environment.
- Empty model catalog: check the configured model file and its budgets.
- Missing UML images: verify Node and frontend rendering dependencies; the pipeline
  deliberately does not publish text-only UML as a successful code report.
- Unexpected empty data: check working directory and `TIP_DATA_DIR` before changing anything.
- Jira HTTP 401/403/404/429: inspect the safe error, account access, key, API version,
  or rate limit. Do not disable TLS checks or follow login redirects with tokens.
- qTest partial/uncertain result: inspect confirmed IDs and the remote project
  before retrying; do not erase the upload ledger to force a retry.