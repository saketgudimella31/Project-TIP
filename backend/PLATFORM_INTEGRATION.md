# Integrated Platform Backend

The supplied `tip-Backend_TIP` backend is now under `backend/platform`. Its `app`
package is installed by the current backend's root `pyproject.toml`; do not install
`backend/platform` as a second `tip-backend` distribution. The original source
folder, credentials, databases, and running servers have not been changed.

## Features and Boundaries

The mounted API includes projects; secure source ingestion and repository
providers; static analysis; generated requirements and versioned human review;
Jira synchronization and comparison; test-case import; reviewed traceability;
coverage; exports; gap suggestions; and curated training-data export and offline
training interfaces. Provider capabilities and limitations are retained, including
mock/disabled adapters. Importing these modules does not make live qTest/Tosca
adapters or real model training available where the supplied backend only provides
interfaces. See [platform/docs/requirements-status.md](platform/docs/requirements-status.md).

The current frontend continues to use TIP's `/api/v1` API. The additional API is mounted
under `/platform`, with its own schemas, lifecycle, database, and storage. It is
not a migration of existing TIP analysis records into platform projects, and no
new frontend pages have been added. Both APIs retain the current local-only host
and origin restrictions. Dashboard credentials are not copied into platform
configuration. Review and approval always require explicit user actions.

Both generation paths use the shared requirement-quality prompt. The existing
TIP document pipeline additionally performs final cross-batch semantic
consolidation, exact normalization, conservative evidence merging, final ID
assignment, and canonical exports. The platform retains its own versioned
requirement generation/review schema; the document pipeline is not substituted
for that workflow.

## Install and Enable

From the repository root, using the interpreter that runs the backend:

```sh
python -m pip install -e "./backend[platform,platform-test,test]"
```

Set `TIP_PLATFORM_ENABLED=true` in the existing backend environment. The platform
is opt-in so an existing TIP startup does not unexpectedly require another
database. Platform settings use the `TIP_PLATFORM_` prefix and are read from
`backend/.platform.env` by default; `TIP_PLATFORM_ENV_FILE` can select another
file. [`.platform.env.example`](.platform.env.example) lists non-secret defaults.
For example, the supplied backend's `LLM_PROVIDER` becomes
`TIP_PLATFORM_LLM_PROVIDER`. Keep secrets in local configuration, never in source
control or chat. Existing `TIP_GATEWAY_*` and dashboard sessions remain independent.

Configure `TIP_PLATFORM_DATABASE_URL` with a SQLAlchemy `mssql+aioodbc` URL for
the intended SQL Server database and installed ODBC Driver 18. SQL Server remains
the platform's normal runtime store; there is no automatic SQLite fallback.
An unset database leaves database-backed endpoints unavailable, not silently
connected to the existing TIP SQLite database.

Run migrations explicitly against that configured platform database:

```sh
python -m tip.platform migrate
```

Then restart the existing backend using the normal startup command. No extra
server is needed. When enabled with the default API prefix:

- Current TIP API: `http://127.0.0.1:8000/api/v1`
- Platform API: `http://127.0.0.1:8000/platform/api/v1`
- Platform Swagger: `http://127.0.0.1:8000/platform/docs`

The shared lifespan initializes and closes platform workers, HTTP clients, and
database resources. Startup never applies migrations. Default platform storage
is a `platform` subdirectory of TIP's data directory. No live migrations,
provider calls, or server restarts were performed during integration.

## Offline Verification

From the repository root:

```sh
python -m pytest -q backend/tests
python -m pytest -q -c backend/platform/pyproject.toml backend/platform/tests -m "not sqlserver"
python -m ruff check --config backend/platform/pyproject.toml backend/platform/app backend/platform/tests
python -m mypy --config-file backend/platform/pyproject.toml backend/platform/app
```

Platform tests explicitly select isolated SQLite TEST databases and mocked
providers. Mounted API tests cover project creation, sanitized requirement
persistence, human review/history, restart persistence, and unchanged TIP routes.
SQL Server certification requires separately configured live infrastructure.
Legacy core `ruff`/`mypy` checks currently report unrelated existing issues; the
platform's configured gates and focused new-helper checks are separate.

The imported README, Docker, demo, and deployment files describe the original
standalone application. They are retained for reference, not the combined
application's installation/deployment entry point. Use the root package and the
configuration above for this integration.