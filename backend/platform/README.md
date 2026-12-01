# Test Intelligence Platform Backend POC

This source package is integrated into the current TIP backend. Follow
[the integration guide](../PLATFORM_INTEGRATION.md) instead of installing this
directory as a separate distribution. The instructions below document the
original standalone application and its retained feature boundaries.

For the combined workspace, also see the [TIP backend guide](../README.md) and
[repository guide](../../README.md). Commands below that reference standalone
extras or a `backend/` working directory belong to the imported application;
use the integration guide for combined installation, activation, and migrations.

## Objective and Scope

The POC implements the original Phases 1-8 with explicit mock/disabled adapters
where real configuration is unavailable. The React frontend is maintained
separately. No dummy network address receives source data or credentials.

| Phase | Implemented Scope |
|---|---|
| 1 | API foundation, settings, logging, errors, identity abstraction, async database, migrations, Docker/CI |
| 2 | Project CRUD, secure files/ZIP/chunks, repository API providers, normalized source inventory |
| 3 | Static Python/FastAPI/configuration/SQL analysis, evidence chunks, mock/internal LLM, generation and immutable human review |
| 4 | Read-only Jira mock/live client, controlled search, field mapping, normalized sync and partial reports |
| 5 | Exact/token/embedding comparison, duplicate candidates and version-aware human decisions |
| 6 | Manual/CSV/optional XLSX test cases, qTest/Tosca mock slots, suggested/manual/reviewed traceability |
| 7 | Approved-current-mapping coverage, zero-denominator handling, breakdowns, JSON/CSV reports |
| 8 | Evidence-linked gap suggestions with review and no automatic coverage credit |
| Training readiness | Explicit curation, quality/redaction approval, JSONL export, offline training/evaluation/registry/deployment interfaces |

AI outputs remain candidates until reviewed. Corrections do not automatically
become training data, and dataset export does not train or deploy a model.
Uploaded source is never executed. Analysis records uncertainty and limitations.

Guides: [ingestion](docs/phase2-api.md), [analysis/requirements](docs/phase3-analysis-requirements.md),
[Jira](docs/phase4-jira.md), and [complete workflow and live-connection handoff](docs/complete-workflow.md).
Offline verification is distinct from real SQL Server/provider certification.

The [original-requirements status](docs/requirements-status.md) separates verified
POC behavior, detailed gaps fixed during review, live-deployment work, and features
the original scope intentionally deferred. Route availability alone is not a
claim of complete semantic or production-integration coverage.

## Mock Demo Quick Start

After creating/activating the environment below, run from `backend/`:

```text
python -m pip install -e ".[demo,excel]"
python scripts/run_demo.py --port 8001
```

The explicit demo binds to loopback, migrates its own persistent SQLite TEST
database, forces mock LLM/Jira/embeddings and disabled repository access, and
requires no real credentials. This is not a fallback in the SQL Server runtime.
Data is under `storage/mock-demo`; `--data-dir` selects another private directory.
Reusing the directory preserves data across restarts. Do not expose this mode
publicly or use it as a production database choice.

Swagger: http://127.0.0.1:8001/docs. In a second terminal:

```text
python scripts/smoke_demo.py --base-url http://127.0.0.1:8001
```

The repeatable check refuses remote/non-demo/live-configured targets. It creates
labelled synthetic data, exercises every major workflow with explicit review
calls, verifies zero credit before approval and stale-link invalidation, then
archives its project. `--keep-project` retains the synthetic data for inspection.
The demo extra is sufficient to run; the dev extra also installs all test tools.

## Architecture

```text
React (separate application)
    -> Request IDs -> CORS -> request limits and error boundary
    -> /api/v1 routes -> injected identity and services
    -> repositories -> request-scoped AsyncSession
    -> SQL Server, via SQLAlchemy + aioodbc + ODBC Driver 18

Files / ZIP / upload parts / repository provider
  -> bounded staging -> shared validation/redaction -> files and inventory
  -> persisted ingestion jobs -> polling/cancellation/recovery/cleanup

Static analysis -> evidence chunks -> mock/internal LLM -> requirement review/history
Read-only Jira -> normalized local items -> reviewed comparison candidates
Test cases -> reviewed traceability -> coverage snapshots -> JSON/CSV exports
Approved requirements/tests -> reviewed gap suggestions (no coverage credit)
Explicit curation -> quality/redaction review -> JSONL (no runtime model training)

Alembic -> explicit, separately invoked database migrations
Pytest -> HTTPX ASGI transport + isolated SQLite databases + controlled failures
```

- Routes accept/return Pydantic schemas, never raw ORM objects.
- Services decide application behavior; repositories perform database operations.
- `app/application.py` owns the injectable factory and lifespan. `app/main.py` is
  only the Uvicorn entry point. Importing the factory does not read deployment
  configuration or open network connections.
- Settings, identity provider, database engine, and pool belong to an application
  instance. Request IDs use context variables, not shared mutable request state.
- `Database.session()` provides a scoped session without implicit commit.
  Business services must use `async with session.begin()` for related writes, or
  `Database.transaction()` for non-HTTP use cases. Exceptions roll back changes.
- SQL Server is the normal runtime database. There is **no automatic SQLite
  fallback**; the separate demo launcher explicitly selects a test database.
- Repository APIs use a pooled, backend-owned `httpx.AsyncClient`. Uploaded and
  repository content share the same validator. No `git clone` is used.
- External connectivity and credentials remain backend-only. React must never
  connect directly to SQL Server or provider APIs.
- Blocking file, ZIP, hashing, and redaction operations use thread offloading.
  Long ingestion returns a job receipt, not a long-running HTTP response.
- Worker recovery initializes on ingestion/job access, not health checks. Once
  initialized, maintenance handles queued work and expiry without frontend polling.

## Structure

Package directories contain `__init__.py`. The retained foundation layout and
incremental phase additions are listed below; these are implemented modules,
not an empty project skeleton.

```text
Backend-TIP/
|-- .gitignore
|-- .github/workflows/ci.yml
|-- README.md
`-- backend/
    |-- app/
    |   |-- __init__.py
    |   |-- main.py
    |   |-- application.py
    |   |-- api/
    |   |   |-- dependencies.py
    |   |   `-- v1/
    |   |       |-- router.py
    |   |       `-- endpoints/
    |   |           |-- auth.py
    |   |           `-- health.py
    |   |-- core/
    |   |   |-- config.py
    |   |   |-- constants.py
    |   |   |-- error_handlers.py
    |   |   |-- exceptions.py
    |   |   |-- logging.py
    |   |   |-- middleware.py
    |   |   |-- security.py
    |   |   `-- time.py
    |   |-- db/
    |   |   |-- base.py
    |   |   |-- session.py
    |   |   `-- models/
    |   |       |-- user.py
    |   |       `-- audit_event.py
    |   |-- repositories/health_repository.py
    |   |-- services/health_service.py
    |   `-- schemas/
    |       |-- common.py
    |       |-- health.py
    |       `-- identity.py
    |-- tests/
    |   |-- conftest.py
    |   |-- unit/
    |   |   |-- test_config.py
    |   |   `-- test_logging.py
    |   |-- integration/test_database.py
    |   `-- contract/test_api_foundation.py
    |-- alembic/
    |   |-- env.py
    |   |-- script.py.mako
    |   `-- versions/0001_foundation.py
    |-- scripts/healthcheck.py
    |-- storage/.gitkeep
    |-- .env.example
    |-- .dockerignore
    |-- alembic.ini
    |-- pyproject.toml
    |-- Dockerfile
    |-- docker-compose.yml
    `-- README.md
```

Phase 2 additions to that layout:

```text
app/api/v1/endpoints/         projects.py, sources.py, repositories.py, jobs.py
app/core/                     source_types.py, source_errors.py
app/db/models/                project.py, source.py, background_job.py
app/schemas/                  project.py, source.py, repository.py
app/repositories/             project, source, job, identity, audit repositories
app/services/                 project_service.py, source_service.py, ingestion_service.py
                              upload_storage.py, file_security.py, repository_source_service.py
                              job_service.py, context.py
app/integrations/uploads/     base.py, local.py, chunks.py, zip_upload.py
app/integrations/repositories/ base.py, github.py, gitlab.py
app/workers/                  in_process.py
tests/unit/                   project schemas, file security, upload storage, repository providers
tests/integration/            projects, sources, repository sources, ingestion jobs, upload recovery
alembic/versions/             0002_projects.py, 0003_sources.py
docs/                         phase2-api.md
```

Phases 3-8 add `app/analyzers/`, `app/prompts/`, `app/integrations/llm/`,
`app/integrations/jira/`, `app/integrations/test_management/`,
`app/integrations/exports/`, and `app/training/`, with matching schemas,
repositories, services, endpoint modules, and tests. Migration revisions 0004-0009
extend the existing schema. `scripts/run_demo.py` and `scripts/smoke_demo.py`
provide an explicit local demo and guarded end-to-end verification.

The app factory remains separate from the Uvicorn entry point. Generic workflow
executors share durable job records and cancellation/recovery with ingestion,
while domain services remain independent of the in-process runner implementation.

## Technology and Dependencies

The installable source of truth is `pyproject.toml`. Compatible ranges are
intentional for the POC; produce an approved, scanned, platform-specific lock and
pin image digests before a controlled enterprise release.

| Component | Dependency / Constraint | Purpose |
|---|---|---|
| Runtime | Python >=3.12; Docker uses 3.13 | Modern typing and async APIs |
| HTTP API | FastAPI >=0.115,<1 | REST and OpenAPI |
| Validation | Pydantic >=2.10,<3 | Public contracts |
| Settings | pydantic-settings >=2.7,<3 | Typed environment configuration |
| ORM | SQLAlchemy[asyncio] >=2.0.36,<2.1 | Async sessions and SQL Server dialect |
| Migrations | Alembic >=1.14,<2 | Versioned schema changes |
| SQL driver | aioodbc >=0.5,<0.6; pyodbc >=5.2,<6 | Async interface over ODBC |
| Native driver | Microsoft ODBC Driver 18 | SQL Server transport |
| HTTP client | httpx >=0.28,<1 | Async tests and repository clients |
| Multipart | python-multipart >=0.0.20,<1 | File/ZIP request parsing |
| Static parsers | sqlparse >=0.5.3,<1; PyYAML >=6,<7; defusedxml >=0.7,<1 | SQL statements and safe configuration/XML parsing |
| Optional XLSX | openpyxl >=3.1.5,<4 | Bounded, read-only spreadsheet imports; excel extra |
| ASGI server | uvicorn[standard] >=0.34,<1 | Local and container runtime |
| Tests | pytest >=8.3,<10; pytest-asyncio >=0.25,<2 | Offline async test suite |
| Coverage | pytest-cov >=6,<8 | Test coverage reports |
| Test database | aiosqlite >=0.20,<1 | Isolated SQLite, test environments only |
| Quality | Ruff >=0.11,<1; mypy >=1.15,<2 | Lint, formatting, strict runtime typing |
| Containers | Docker and Compose v2 | Optional development deployment |

No public OpenAI SDK/service dependency, training framework, or organization-specific
identity package is required. External APIs use provider interfaces and HTTPX.
The demo extra adds aiosqlite; it is not a production SQL Server replacement.

## SQL Server Connectivity

Use SQL Server 2019+ or an organization-approved compatible service with a
pre-created database and principal. Install Microsoft ODBC Driver 18 on the host;
`pyodbc` alone does not install it. Linux hosts also require unixODBC. The Docker
image installs Driver 18 from Microsoft's Debian package repository; building it
accepts the driver EULA and requires access to the configured package registries.

```text
mssql+aioodbc://username:password@server/database?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no
```

The example is a format, not working credentials. Percent-encode reserved
characters in usernames/passwords or build the URL with SQLAlchemy `URL.create`
in your approved secret provisioning process. Driver names must match the actual
installed driver. Windows integrated authentication requires a suitable service
identity and driver configuration; it is not assumed or auto-provisioned.

- TLS encryption and certificate validation default on. Do not bypass corporate
  certificate validation to fix a connection problem; install an approved trust
  chain. In staging/production, disabling encryption or trusting arbitrary server
  certificates is rejected by settings validation.
- Driver calls use aioodbc's asynchronous interface, backed by worker threads for
  ODBC operations. They are not synchronous calls in API handlers.
- Each application instance has a bounded connection pool: size 5, overflow 10,
  30-second pool wait, 1,800-second recycle, and pre-ping by default. The POC
  supports one Uvicorn process; see the worker limitations below.
- Login timeout and readiness deadline default to 5 seconds. Driver cancellation
  still depends on the ODBC implementation; this is not a query-kill mechanism.
- No connections or table creation occur during module import. Startup builds
  the engine; readiness opens a connection and verifies the exact Alembic revision.
- The database must already exist. Migrations create tables, not the database or
  login. Migrations are explicit and must run before routing business traffic.
- Use a separate migration principal for DDL. The runtime principal should have
  least-privilege table permissions; audit records need INSERT/SELECT, not
  UPDATE/DELETE. Do not use `sa` or grant broad DDL permissions to the API.
- A development server may start with `DATABASE_URL` empty. Liveness is `200`, but
  readiness is honestly `503 DATABASE_NOT_CONFIGURED`. No persistence is claimed
  until a SQL Server connection is configured and migration is applied.

### Entities and Migrations

| Entity | Purpose and Constraints |
|---|---|
| `users` | UUID PK, unique provider + external subject, display name, role, active/archive flags, UTC timestamps, creator/updater FKs, optimistic integer version |
| `audit_events` | UUID PK, event/entity identifiers, optional user FK, request/correlation IDs, safe JSON metadata, UTC creation time, entity/time/request/actor indexes |
| `Project` | Name/description, archival, actor FKs, UTC timestamps, optimistic version |
| `SourceConnection` | Source selection, status/counts, idempotency key, expiry, repository reference |
| `SourceFile` | Relative path, original/sanitized hashes, sanitized text, redaction metadata, duplicate reference |
| `SourceInventoryItem` | File/directory inventory, language/category/text-marker hints, uncertainty |
| `UploadPart` | Upload receipts, per-file chunk indexes, hashes, byte counts |
| `BackgroundJob` | Ingestion/workflow status, bounded payload, progress, safe error, cancellation and timing |
| Analysis/generation records | Analysis runs, evidence chunks, AI generation runs, source/model/prompt metadata |
| Requirement records | Current requirement, immutable versions, evidence and review decisions |
| Jira records | Normalized items and synchronization history |
| Requirement matches | Version-aware candidates and human decisions |
| Test records | Cases, ordered steps, import results and reviewed traceability |
| Reporting records | Coverage snapshots and bounded metadata-bearing exports |
| Assistance/curation | Reviewed gap suggestions and explicit training-dataset records |
| `alembic_version` | Required current revision: `0009_assistance` |

Migration order: foundation (0001), projects (0002), sources (0003),
analysis/requirements (0004), Jira (0005), comparison (0006), test cases/traceability
(0007), reporting (0008), and assistance/curation (0009). Run
`alembic upgrade head` on an existing earlier-phase database; do not rewrite an applied
revision. Back up real data first. Tests check metadata drift and migration
round-trips on isolated databases, plus offline SQL Server DDL compilation.

UUIDs map to SQL Server `uniqueidentifier`. Timezone-aware values map to
`datetimeoffset` and normalize to UTC; naive timestamps are rejected. Text uses
Unicode types; JSON uses the SQL Server-compatible SQLAlchemy JSON mapping.
No credentials are stored in these tables.

Audit events deliberately have no edit/version/archive lifecycle: they are
append-only records, not mutable resources. ORM update/delete guards are tested;
database permissions must also prevent bulk/raw SQL mutation. Long-term retention
and tamper-evident archival are deployment responsibilities. Project creation,
editing/archival and source/job actions produce transactional audit records.

Development identities have stable server-derived UUIDs and are not automatically
inserted into `users` on health or identity reads. Mutation services
provision/resolve the acting user in the same transaction before writing actor FKs.

## API Foundation

| Method / Route | Behavior |
|---|---|
| `GET /api/v1/health` | Liveness summary; no database or provider call |
| `GET /api/v1/health/live` | Process liveness; `200` when serving requests |
| `GET /api/v1/health/ready` | `200` only with a reachable database at the required migration |
| `GET /api/v1/auth/me` | Current identity through the authentication provider |
| `GET /docs`, `/redoc`, `/openapi.json` | Interactive API documentation and schema |

Phase 2 routes below also use `/api/v1`:

| Routes | Behavior |
|---|---|
| `POST /projects`, `GET /projects` | Create and list projects |
| `GET/PATCH/DELETE /projects/{project_id}` | Read, version-checked edit, or archive |
| `POST /projects/{project_id}/sources/files` | Multipart file/subset upload; `202` |
| `POST /projects/{project_id}/sources/zip` | Multipart ZIP upload; `202` |
| `POST /projects/{project_id}/sources/chunks` | Base64 JSON part receipt; `200` |
| `POST /projects/{project_id}/sources/{source_id}/complete` | Validate parts and enqueue ingestion; `202` |
| `GET /projects/{project_id}/sources` | Paginated source history |
| `GET /projects/{project_id}/sources/{source_id}` | Source status and counts |
| `GET /projects/{project_id}/sources/{source_id}/files` | Paginated file metadata, never source text |
| `GET /projects/{project_id}/sources/{source_id}/chunks` | Paginated received-part metadata |
| `GET /projects/{project_id}/sources/{source_id}/report` | Paginated rejection/warning/info records |
| `GET /projects/{project_id}/inventory` | Paginated basic inventory |
| `POST /repositories/validate`, `POST /repositories/tree` | Metadata/reference validation and directory browsing |
| `POST /projects/{project_id}/sources/repository` | Selected files or bounded whole-repository ingestion; `202` |
| `GET /jobs/{job_id}`, `POST /jobs/{job_id}/cancel` | Poll or cooperatively cancel ingestion |

`DOCS_ENABLED=false` disables all three documentation routes. Swagger/ReDoc use
their framework-default browser asset CDNs; air-gapped deployments must host
approved UI assets locally or consume the JSON OpenAPI schema directly.

Resource response example:

```json
{
  "data": {
    "status": "UP",
    "service": "Test Intelligence Platform",
    "version": "0.1.0",
    "checks": {"application": "up"}
  },
  "meta": {
    "request_id": "e4ec7f39-764a-41c5-bd6f-0db3a3c29cc6",
    "timestamp": "2026-10-28T12:00:00Z"
  }
}
```

Readiness failure example (`503`):

```json
{
  "error": {
    "code": "DATABASE_NOT_CONFIGURED",
    "message": "The database connection is not configured.",
    "details": {"category": "configuration_related"},
    "request_id": "e4ec7f39-764a-41c5-bd6f-0db3a3c29cc6"
  }
}
```

Other implemented errors include `DATABASE_SCHEMA_NOT_READY`,
`DATABASE_UNAVAILABLE`, `AUTHENTICATION_REQUIRED`, `PERMISSION_DENIED`,
`VALIDATION_ERROR`, `UPLOAD_TOO_LARGE`, `INVALID_REQUEST`, `RESOURCE_NOT_FOUND`,
`METHOD_NOT_ALLOWED`, and `INTERNAL_ERROR`. Invalid request fields return `422`;
unexpected errors return a generic `500`, never a traceback or raw upstream error.

Reusable `ListResponse`, `PaginationParameters`, and `list_response` are tested:
page starts at 1, default size is 20, maximum is 100, and empty lists have zero
total pages. Project/source/inventory lists implement allowlisted filtering and
sorting. Repository tree pagination belongs in its POST JSON body.

CORS is restricted to configured origins. `X-Request-ID` and `X-Correlation-ID`
are returned and exposed to React. Incoming UUIDs are accepted; invalid identifiers
are replaced. Response metadata always includes a UTC timestamp. CORS is a browser
policy, not authentication or protection against non-browser callers.

Health and identity examples in PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:8000/api/v1/auth/me
Invoke-WebRequest http://127.0.0.1:8000/api/v1/health -Headers @{Origin="http://localhost:5173"}
```

Equivalent shell requests:

```bash
curl -i http://127.0.0.1:8000/api/v1/health/live
curl -i http://127.0.0.1:8000/api/v1/auth/me
curl -i -H 'Origin: http://localhost:5173' http://127.0.0.1:8000/api/v1/health
```

The [API guide](docs/phase2-api.md) covers project CRUD, multipart/ZIP/chunk uploads,
repository selection, polling/cancellation, and inventory. The analysis, Jira,
and complete-workflow guides cover all subsequent APIs. Additional routes include
integration inventory/health, evidence chunks, sync/import reports, export downloads,
gap review, and reviewer-restricted training-dataset curation/export. The original
required route checklist is enforced by automated contract tests.

## Security Decisions

1. Development identity is allowed only in `local`/`test`. It trusts server-side
   settings, not client identity or role headers. Roles are ADMIN, ANALYST,
   TESTER, and VIEWER. ADMIN bypasses role restrictions; other roles are checked
   by the injectable `require_roles` dependency.
2. Staging/production rejects anonymous configuration. `AUTH_ENABLED=true` without
   an injected enterprise `AuthenticationProvider` fails startup. This is a
   fail-closed extension point, not a pretend Entra ID implementation. A future
   provider must validate tokens, issuers, audiences, expiry, and role claims.
3. Bind local development to loopback. Never publish a development identity
   server as an enterprise API. TLS termination, host allowlists, rate limiting,
   and trusted proxy configuration belong to the deployment security boundary.
4. Credentials use `SecretStr`, are excluded from settings representations, and
   are provisioned externally. No real `.env`, credential, certificate, or token
   belongs in source control or the container image. Settings errors hide inputs.
5. JSON logs contain allowlisted operational events/fields only. Request query
   strings, actual unmatched paths, arbitrary log messages, SQL parameters,
   exception text, HTTP headers, source content, and prompts are not rendered.
   SQL echo is prohibited. `DEBUG` never enables HTTP traceback responses.
6. Request-size enforcement checks both Content-Length and bytes consumed from
   streams. A proxy must also enforce body limits and slow-client deadlines.
  Validation enforces extensions, byte limits, binary/encoding checks, safe
  relative paths, hashes, and pattern-based redaction. No uploaded source is
  executed, dynamically imported, built, or used to install project dependencies.
7. Explicit CORS origins are required; wildcard origins are rejected even when
   credentials are off. Responses include no-store, nosniff, and no-referrer.
   CORS preflight and documentation responses follow framework HTTP formats;
   API resource/error bodies use TIP envelopes.
8. Audit ORM guards are not a substitute for database access control. The POC
   is a secure foundation, not a security certification or production rollout.

### Source Security

- Staging uses UUID-only names, never submitted paths. Raw staged input can contain
  unredacted secrets: protect `STORAGE_PATH` and the OS temporary directory with
  service-user ACLs and approved disk encryption. Terminal ingestion attempts clean
  staging; expiry maintenance cleans abandoned sessions and old orphaned parts.
- Paths normalize separators and reject traversal, absolute/drive/UNC paths,
  control characters, unsafe Windows names, and alternate-data-stream syntax.
  Case-folded path keys prevent platform/collation-dependent collisions.
- ZIPs are read member-by-member, never extracted to submitted paths. Checks bound
  central-directory metadata, counts, expanded size, ratio, types, and compression.
  ZIP64, multi-disk/encrypted archives, symlinks, and unsupported compression are
  rejected. Nested archives and unsupported members are reported, not executed.
- Supported text extensions are configurable. Common configuration filenames and
  environment templates are supported; actual `.env` secret files and binaries
  are not. Invalid/unsupported text encoding is rejected.
- Known secret patterns are redacted before text persistence. Redaction preserves
  line positions; original and sanitized hashes are separate. Detection is not a
  guarantee that every secret is found. Review sensitive inputs before upload and
  extend `SecretRedactor` for enterprise rules. Ingestion does not call an LLM;
  generation sends only selected bounded evidence to the configured provider.
- Prompt-injection content remains untrusted source data, never instructions.
  Ordinary source-list responses contain metadata/hashes/safe reports, not entire
  files or staging paths. Evidence endpoints intentionally return bounded sanitized
  chunks to authorized users. Database records can contain sanitized source text.
- Identical same-path files in one source are not stored again. Same-content files
  elsewhere in the project retain path provenance and a duplicate reference; they
  are not automatically merged. Rejections remain visible in the source report.
- Ingestion inventory uses filenames/text markers. A separate static analysis job
  parses Python/FastAPI constructs and supported artifacts into components/chunks.
  Dynamic runtime behavior, cross-module composition, and semantic completeness
  are not assumed; limitations and uncertainty are recorded.

## Configuration Requirements

Start from `.env.example` only as a reference. The application reads a local
`.env` if supplied, but none is created or committed by this implementation.
Environment variables override it. Secret stores may inject environment values.

| Setting | Required When / Default |
|---|---|
| `APP_ENV` | `local` by default; `test`, `staging`, `production` supported |
| `DATABASE_URL` | Required for migrations, persistence, and successful readiness; blank allows offline startup |
| `DATABASE_*`, `READINESS_TIMEOUT_SECONDS` | Optional bounded pool and timeout tuning; SQL echo must stay false |
| `CORS_ALLOWED_ORIGINS` | Explicit comma-separated or JSON list; defaults to `http://localhost:5173` |
| `AUTH_ENABLED` | false only for local/test; true requires an actual injected enterprise provider |
| `DEVELOPMENT_USER_ID`, `DEVELOPMENT_USER_NAME`, `DEVELOPMENT_USER_ROLE` | Local-only identity; defaults are generic, not employee details |
| `LOG_LEVEL`, `DOCS_ENABLED`, `API_V1_PREFIX` | INFO, true, `/api/v1` |
| `MAX_UPLOAD_SIZE_MB` | Enforced request limit, default 100 MB |
| `MAX_FILE_SIZE_MB`, `MAX_ARCHIVE_*`, `ALLOWED_FILE_EXTENSIONS` | Active ingestion limits; defaults below |
| `STORAGE_PATH` | Private, writable persistent staging directory; `storage` locally |
| `GITHUB_ENABLED`, `GITHUB_BASE_URL` | false; public API default `https://api.github.com` |
| `GITLAB_ENABLED`, `GITLAB_BASE_URL` | false; explicitly supply the API base, including its API path |
| `GITHUB_TOKEN`, `GITLAB_TOKEN` | Reserved secret settings; repository access is currently public/anonymous |
| `JIRA_*` | Mock by default; enable the read-only Server/Cloud adapter with approved bearer-token or Basic service-account settings; see the [Jira guide](docs/phase4-jira.md) |
| `JIRA_API_VERSION` | `3` for existing Cloud configurations; set `2` for the supplied enterprise Jira Server host |
| `JIRA_EPIC_ISSUE_TYPE_ID` | Empty by default; `10000` enables the approved enterprise Feature-to-Epic mapping for searches and normalization |
| `LLM_*`, `EMBEDDING_*`, `EMBEDDINGS_ENABLED` | Mock by default; internal OpenAI-compatible generation/embedding adapters are configuration-driven |
| `QTEST_*`, `TOSCA_*` | Explicit mock adapter slots; live contracts and adapter wiring remain deferred |
| `DUPLICATE_HIGH_THRESHOLD`, `DUPLICATE_REVIEW_THRESHOLD` | Defaults 0.90 / 0.75; configurable initial heuristics, not universal scoring rules |
| `TIP_TEST_SQLSERVER_URL` | Optional test-only connection to an explicitly approved, already migrated test database |

No variables are required for offline liveness or the default test suite. Project
and source workflows need a migrated database; the demo launcher supplies its own
test database explicitly. Enable live access only for approved providers/hosts.
No repository, model name, custom Jira field ID, or service account is invented.

### Analysis, AI, and Reporting Settings

The [integration handoff](docs/complete-workflow.md) lists every connection slot,
required URL shape, and health check. Real URLs/model names remain blank until
supplied. Secrets are masked by typed settings and must be provisioned externally.

| Environment Variable | Default | Purpose |
|---|---|---|
| `ANALYSIS_CHUNK_CHARACTERS` | 6000 | Bounded logical evidence chunks |
| `ANALYSIS_MAX_FILES` | 500 | Files per analysis run |
| `LLM_MAX_INPUT_TOKENS` | 12000 | Estimated input budget |
| `LLM_MAX_OUTPUT_TOKENS` | 4000 | Requested output token limit |
| `LLM_TIMEOUT_SECONDS` | 120 | Model HTTP timeout |
| `LLM_MAX_RETRIES` | 2 | Transient transport retries; structured repair is separately bounded |
| `JIRA_REQUEST_TIMEOUT_SECONDS` | 30 | Jira request timeout |
| `JIRA_MAX_RESULTS_PER_REQUEST` | 100 | Jira page size |
| `JIRA_MAX_RETRIES` | 2 | Bounded transport/rate-limit retry budget |
| `JIRA_MAX_PAGES` | 20 | Synchronization page budget |
| `COMPARISON_MAX_ITEMS` | 200 | Comparison/traceability candidate budget |
| `TRACEABILITY_THRESHOLD` | 0.75 | Initial suggestion threshold; still requires review |
| `TEST_CASE_IMPORT_MAX_ROWS` | 2000 | CSV/XLSX row budget |
| `EXPORT_MAX_RECORDS` | 1000 | Export record budget |
| `EXPORT_MAX_SIZE_MB` | 20 | Export output byte budget |

`LLM_TOKEN_PARAMETER` selects `max_tokens` or `max_completion_tokens`.
`LLM_MODEL_VERSION` and `EMBEDDING_MODEL_VERSION` should identify approved deployed
versions; absent versions are explicitly recorded as `unversioned`. Keep
`LLM_STRUCTURED_OUTPUT_ENABLED=true` for internal JSON-schema generation.

### Phase 2 Settings

Typed defaults are defined in `app/core/config.py`; 1 MB = 1,048,576 bytes. The
existing environment template is editor-excluded and was left untouched; this
table documents all new Phase 2 settings. No new variable is required when using
defaults. Environment overrides take effect after restarting the application.

| Environment Variable | Default | Purpose |
|---|---|---|
| `MAX_UPLOAD_SIZE_MB` | 100 | HTTP request/raw ZIP limit, including transfer overhead |
| `MAX_FILE_SIZE_MB` | 20 | Complete reconstructed/normalized file |
| `MAX_ARCHIVE_FILES` | 5000 | Ingestion file-count budget |
| `MAX_ARCHIVE_EXTRACTED_SIZE_MB` | 500 | Expanded ZIP/normalized ingestion bytes |
| `MAX_ARCHIVE_COMPRESSION_RATIO` | 100 | ZIP member expansion ratio |
| `MAX_UPLOAD_CHUNK_SIZE_MB` | 4 | Decoded chunk bytes, not base64 length |
| `MAX_CHUNKS_PER_FILE` | 1000 | Parts per file |
| `MAX_UPLOAD_PARTS` | 20000 | Total parts per upload session |
| `UPLOAD_SESSION_TTL_HOURS` | 24 | Abandoned session expiry |
| `UPLOAD_CLEANUP_INTERVAL_SECONDS` | 60 | Maintenance interval after worker initialization |
| `INGESTION_WORKERS` | 1 | Concurrent tasks in one API process; maximum 4 |
| `JOB_QUEUE_CAPACITY` | 100 | Bounded in-process dispatch capacity |
| `JOB_SHUTDOWN_TIMEOUT_SECONDS` | 5 | Graceful shutdown budget |
| `REPOSITORY_TIMEOUT_SECONDS` | 30 | Individual HTTP request timeout |
| `REPOSITORY_MAX_RETRIES` | 2 | Transient/network retry budget |
| `REPOSITORY_MAX_ENTRIES` | 5000 | Repository tree entry limit |
| `REPOSITORY_MAX_REQUESTS` | 200 | HTTP request budget, including retries |
| `REPOSITORY_RESPONSE_LIMIT_MB` | 32 | Decoded provider response bytes |

Example non-secret PowerShell overrides:

```powershell
$env:INGESTION_WORKERS = "1"
$env:UPLOAD_SESSION_TTL_HOURS = "24"
$env:UPLOAD_CLEANUP_INTERVAL_SECONDS = "60"
```

POSIX equivalent:

```bash
export INGESTION_WORKERS=1
export UPLOAD_SESSION_TTL_HOURS=24
export UPLOAD_CLEANUP_INTERVAL_SECONDS=60
```

### Repository Connectivity

URLs must use HTTPS on the configured host, without embedded credentials, query
strings, fragments, or nonstandard ports. Public GitHub's API maps to `github.com`;
enterprise APIs use their configured host. GitLab subgroups are supported. Supply
a repository root URL, not a browser `tree/blob` URL; branch/tag/commit belongs in
`reference`. Ingestion pins the resolved commit before retrieving content.

Retrieval is read-only and API-based. Redirects are not followed. Outbound clients
do not inherit proxy/environment credentials (`trust_env=False`). An enterprise
proxy/custom CA needs an approved injected HTTPX client, not disabled TLS checks.
Runtime access is public/anonymous; private repositories fail safely. Token
settings are reserved for future authentication. Both providers default disabled.

Tree browsing paginates a bounded provider tree; it is not a persistent tree
cache. A bounded per-ingestion blob cache avoids duplicate downloads. Oversized
or truncated trees and exhausted request budgets fail safely. Unsupported members
and inaccessible files appear in reports, not as silently accepted input.
Rate limits use bounded retries and Retry-After handling; long waits return an
actionable error instead of indefinitely holding an HTTP request open.

### Worker Operations

Use **one Uvicorn process and one API replica** with the in-process runner.
Multiple processes share jobs without distributed ownership leases; one process's
recovery could mark another process's work interrupted. `INGESTION_WORKERS` changes
task concurrency within the single process, not this deployment restriction.

QUEUED jobs resume after worker initialization. Interrupted RUNNING jobs become
FAILED with `WORKER_INTERRUPTED`, not silently reprocessed. Start a new operation/key
to retry them. Cancellation is cooperative between files or workflow checkpoints;
already-persisted results remain historical evidence. Expired uploads require a new source. Maintenance
also removes old unreferenced staging parts; do not delete active storage manually.
Cleanup is periodic and is not a guarantee of secure filesystem-block erasure.

Project deletion archives with version checking; it does not purge source/audit
history. Tenant isolation, per-project ACLs, storage quotas, malware scanning,
distributed workers, and enforced retention policies remain enterprise deployment
work, not hidden POC guarantees. Authorization is currently role-based within one
trusted development workspace.

## Install, Migrate, Run, Test

Run commands from `backend/`. Python 3.12+ is required. The verified local runtime
for this implementation is Python 3.13; CI is configured for 3.12 and 3.13 on
Windows and Linux, but a remote CI run is not implied by its configuration.

Windows PowerShell:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

If local execution policy blocks activation, use `.\.venv\Scripts\python.exe`
directly, for example `-m uvicorn app.main:app --reload`. Do not weaken machine
execution policy merely to activate an environment. If a corporate pip setting
forces user installation, use `python -m pip install --no-user -e ".[dev]"`.

Linux/macOS:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Migration commands, after securely supplying `DATABASE_URL` and provisioning the
database/driver. Stop the development server or use a second terminal:

```text
alembic upgrade head
alembic current
alembic check
alembic revision --autogenerate -m "description"
```

Review autogenerated revisions before applying them. Register new models in
`app/db/models/__init__.py` and update the required revision in `app/db/__init__.py`
with each schema change. Do not use more than one Uvicorn worker with this POC runner.
Offline SQL Server migration SQL can be rendered with
`alembic upgrade head --sql`; this does not test a live connection.

Tests and quality gates:

```text
pytest -q
pytest -q -m "not sqlserver"
pytest --cov=app --cov-report=term-missing
python -m ruff check app tests alembic scripts
python -m ruff format --check app tests alembic scripts
python -m mypy app
```

The default suite requires no live SQL Server, Jira, repository, LLM, or test
management connection. It uses real Alembic upgrades/downgrades on temporary
SQLite files; injected failures cover database errors and deadlines. SQL Server
DDL is compiled offline, including `uniqueidentifier`, `datetimeoffset`, Unicode
columns, foreign keys, indexes, and the registered entities. Tests also check metadata
drift, rollback, persistence across engines, optimistic concurrency, audit guards,
safe settings, request IDs, CORS, error envelopes, pagination, body limits, and logs.

Phase 2 tests cover project CRUD/audits/concurrency, hostile-file/ZIP cases,
resumable parts/completion/retries, inventory/partial reports, mocked repository
pagination/rate limits, and job cancellation/restart/expiry. Live provider checks
must use explicitly approved repositories; the default tests do not contact any.

Later-phase tests cover static analysis/evidence, invalid model output/repair,
requirement history/review/version conflicts, normalized Jira/partial sync,
comparison review, CSV/XLSX safety, stale mappings, coverage approval rules,
exports, reviewed gaps, dataset curation, and all original required routes.
`scripts/smoke_demo.py` exercises the combined mock workflow over real HTTP.

After applying the migration to an approved SQL Server **test** database and
supplying `TIP_TEST_SQLSERVER_URL` securely, run:

```text
pytest -m sqlserver -q
```

That opt-in test verifies the actual driver, current revision, UUID/timestamp
round-trip, and a rolled-back user insert. It does not create, migrate, truncate,
or drop a database. SQLite and offline SQL compilation are not substitutes for
this live driver verification.

Runtime URLs with the default port:

- API liveness: http://127.0.0.1:8000/api/v1/health/live
- Readiness: http://127.0.0.1:8000/api/v1/health/ready
- Swagger: http://127.0.0.1:8000/docs
- OpenAPI: http://127.0.0.1:8000/openapi.json

If the port is occupied, add `--port 8001` or select another unused port.

## Docker Development

Requires Docker with Linux containers and network access to approved package
registries. The image is multi-stage, uses a non-root UID/GID 10001, contains
ODBC Driver 18, and copies no credentials. Compose binds only to 127.0.0.1,
drops Linux capabilities, enables no-new-privileges, uses a read-only root file
system and tmpfs, and persists artifact storage in a named volume.

Compose forwards ingestion/worker and optional integration settings from environment
variables. Generation/Jira/embeddings default to mock; repositories are disabled. The
container explicitly uses one Uvicorn process. `TIP_TMPFS_SIZE` is a Compose-only
setting, default `256m`, for multipart spooling; increase it with request limits
and expected concurrent uploads. This is not a global storage/quota policy.

```text
docker compose build
docker compose up -d
docker compose ps
docker compose exec api alembic upgrade head
docker compose down
```

The migration command requires `DATABASE_URL` in the container environment.
Supply it from your environment/approved secret mechanism before starting
Compose, then recreate the service if configuration changes. Do not print
expanded Compose configuration into logs when it contains credentials.

Compose intentionally does **not** provision SQL Server or require an `sa`
password. Use an approved persistent external SQL Server database. SQL Server
running on the host may require a host-reachable DNS name rather than container
`localhost`. `tip-storage` persists active staging; SQL data lives in SQL Server,
not in the API container or this volume. Do not use `docker compose down -v`
unless you intend to delete the storage volume.

The image health check uses **liveness**, so offline development is healthy while
database readiness is `503`. Enterprise routing must separately probe readiness.
No Docker build or live SQL Server success is claimed unless verified on the
target environment. Proxy/certificate requirements, Docker availability, and
ODBC system prerequisites may require administrator-managed installation.

This is a development Compose configuration, not a production authentication or
secret-management deployment. Never expose it publicly. Production rollout needs
the real identity adapter, approved secret injection, HTTPS/ingress configuration,
image/dependency scanning and pinning, SQL permissions/backups, observability
retention policies, and a live SQL Server verification gate.

## Verification Status

Full POC verification on Windows/Python 3.13.16, updated 2026-10-30. Re-run these
checks after changes; historical results are not a new deployment verification.

| Check | Result |
|---|---|
| Editable installation with development dependencies | Passed |
| Offline pytest suite | 262 passed; 1 opt-in live SQL Server test deselected |
| Ruff lint and formatting | Passed across 207 Python files |
| Strict mypy check of application modules | Passed across 158 application modules |
| Alembic CLI upgrade, current, drift check, downgrade | Passed; existing Phase 1 user preserved through the Phase 2 upgrade on a temporary SQLite database |
| SQL Server DDL compilation | 26 tables, 32 explicit indexes, full migration SQL through 0009_assistance; no live connection |
| Full mock Uvicorn workflow | Passed: source -> analysis -> requirements/review -> Jira -> comparison -> tests -> reviewed mappings -> coverage -> reports -> reviewed gaps -> curated JSONL export |
| Demo restart/persistence | Passed: readiness/Swagger 200, current OpenAPI, all integration slots mock/disabled, synthetic project retained across restart |
| Approval safety | Suggestions receive no coverage; gap approval creates no tests; edits invalidate mappings; corrections require explicit curation |
| Missing-database readiness | Correctly returned `503 DATABASE_NOT_CONFIGURED` |
| Container health probe | Passed against the restarted current application |
| Documentation | Eight complete-workflow JSON examples validate against request models; 33 numeric defaults match Settings |
| Compose and CI | YAML, defaults, provider switches, one-worker command, and offline CI selection checked statically |
| GitHub/GitLab retrieval | Mocked HTTP tests passed; no approved live repository supplied |
| Live SQL Server connection | Not verified: no connection supplied and ODBC Driver 18 is not installed |
| Docker image build/run | Not verified: Docker CLI is not installed |
| Remote CI matrix | Configured, not executed in this workspace |

Linux CI installs unixODBC for the Python ODBC module; the offline suite does not
require Microsoft's driver or a SQL Server service. Before enabling real SQL
Server connectivity on this Windows machine, obtain the approved ODBC Driver 18
installation and database configuration through your normal environment process.

The Phase 2 HTTP check found a cancellation race with worker claim/progress writes.
Cancellation now sets its flag atomically for active jobs and then reads the
authoritative state. Three deterministic regression cases cover worker claim,
progress, and genuine completion; a completed job still returns a conflict.
Disposable smoke servers and their test data were removed afterward. The normal
local API runs with its configured SQL Server policy, not a SQLite fallback.

### Later Live-Deployment Checks

1. Install the approved Microsoft ODBC Driver 18 and provide a SQL Server database
  and least-privilege credentials through the approved configuration mechanism.
  Run `alembic upgrade head`, `alembic check`, and the opt-in SQL Server test on
  an approved test database. Confirm `/api/v1/health/ready` returns `200`.
2. Install/enable approved Docker tooling with Linux containers, then run
  `docker compose build` and `docker compose up -d`. Verify liveness, readiness,
  and uploads using a real SQL Server connection. Static YAML checks are not a
  substitute for this image/driver/runtime check.
3. Supply an approved public repository and enable its configured provider. Use
  the API guide to validate metadata, browse a pinned commit, ingest selected
  files, and inspect the job/report. No live repository was invented for testing.
4. Publish/connect this workspace to the approved GitHub repository and run the
  configured workflow on its push or pull-request trigger. The current workspace
  is not inside a Git worktree, and GitHub CLI is not installed. No repository,
  commit, push, or remote CI run was created automatically. Local quality gates
  passed, but the remote Windows/Linux matrix remains unverified.
5. Optionally synchronize the new defaults into the non-secret environment
  template after access to that template is explicitly permitted by editor policy.
  Its exclusion was respected. This does not block runtime configuration: the
  settings tables and integration handoff provide environment-variable configuration.

Prerequisites rechecked on 2026-10-29: Docker and ODBC Driver 18 remain absent;
no SQL Server test connection or approved repository target is configured in the
terminal environment. These are setup/verification gates, not unfinished project
CRUD or ingestion features. No database, system installation, or external
repository was modified during these checks.

The excluded environment template was not modified; configuration defaults and
environment override examples are documented above. No organization identity,
database credentials, provider tokens, or certificate settings were invented.
These checks are deferred while the POC uses the explicitly requested mocks.
They are not reported as successful live connections or production certification.

## Assumptions and Limits

- Python 3.12+ and a separately maintained React client are acceptable.
- SQL Server is externally provisioned; no connection details were supplied.
- Developer access is local-only. The enterprise identity provider is undecided.
- GitHub/GitLab, Jira, and internal LLM/embedding adapters are implemented and
  mock-tested. No approved live endpoints were supplied. qTest/Tosca expose explicit
  mock slots until their API contracts are provided. No dummy URL is contacted.
- `LLM_PROVIDER=mock` supplies deterministic candidate requirements and gap
  suggestions with explicit mock model metadata and mandatory review.
- Health routes are intentionally public. `/auth/me` validates the identity
  abstraction; it is not a login endpoint and does not issue tokens.
- Source, requirements, test cases, reviews, mappings, calculations, and exports
  persist in the configured database. Evidence/version checks preserve the
  untrusted-data and human-review boundaries. Static understanding is limited.
- Future fine-tuning remains a separate, curated offline workflow. No automatic
  training or automatic approval is introduced by this foundation.
- Baseline traceability/coverage was tested before gap suggestions were added.
  Gap review never creates coverage or test cases. Curated dataset export remains
  separate from training, evaluation, model registry, and deployment execution.

Successful readiness against real SQL Server, an actual container build, and
approved live-provider access remain environment gates, not claims inferred from
mocks or SQLite. Production rollout also needs approved identity, secrets,
network/storage controls, dependency/image pinning, and operational validation.