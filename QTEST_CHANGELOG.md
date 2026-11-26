# TIP qTest Change Log

Date: 2026-11-24

## Status

The native browser import implementation is present in TIP, but a successful live
import has not been verified. Managed Edge failed to launch on this development
machine. The public qTest requirement-field endpoint still returns HTTP 403.
No live requirements were created during this work. No project, module, or field
IDs were hardcoded into the application.

This document records code changes and validation results, not runtime application
logs. No credentials, browser cookies, or upstream response bodies are recorded.

## Runtime Logging Follow-up

Actual runtime logging was subsequently added for investigating the API 403:

- Added [backend/tip/qtest_logging.py](backend/tip/qtest_logging.py) with rotating
   JSON-lines output under `TIP_DATA_DIR/logs/qtest.log`, a 2 MB limit, and three backups.
- Updated [backend/tip/connections.py](backend/tip/connections.py),
   [backend/tip/qtest.py](backend/tip/qtest.py), and [backend/tip/app.py](backend/tip/app.py)
   to log connection, access-check, field-lookup, and requirement-creation requests.
- Added redaction, correlation, transport-failure, and upload-403 assertions in
   [backend/tests/test_qtest_upload.py](backend/tests/test_qtest_upload.py).
- Updated [.gitignore](.gitignore) to exclude runtime log files and backups, and
   [README.md](README.md) with the read-only diagnostic workflow.

Events contain status/timing/context and selected boolean permissions, never
credentials or raw response text. Error categories are hints, not confirmed root
causes. A backend restart and a fresh access check are required to capture a new
live 403; no server was restarted or live import attempted for this change.

## Latest qTest File Set

| File | Change |
| --- | --- |
| [backend/tip/qtest_browser.py](backend/tip/qtest_browser.py) | Added a dedicated desktop browser worker, native wizard mapping, module validation, existing-folder worksheet naming, import confirmation checks, and duplicate protection. |
| [backend/tip/qtest.py](backend/tip/qtest.py) | Added import-only workbook preparation, required-field validation, and explicitly approved preservation of unmatched metadata in Description. Original artifacts stay unchanged. |
| [backend/tip/app.py](backend/tip/app.py) | Added managed-browser opening and native-upload endpoints; bound uploads to the saved connection, report confirmation, and browser lifecycle. Also contains the earlier manual-handoff endpoint. |
| [backend/tip/connections.py](backend/tip/connections.py) | Connected qTest disconnect to dedicated-browser cleanup. Retains the existing session and access-check behavior. |
| [backend/pyproject.toml](backend/pyproject.toml) | Added the optional Playwright browser dependency. |
| [backend/tests/test_qtest_upload.py](backend/tests/test_qtest_upload.py) | Added workbook, destination, confirmation, connection-change, import-ledger, duplicate, and browser-mapping tests. |
| [frontend/src/components/document-download.tsx](frontend/src/components/document-download.tsx) | Added Browser Excel/API selection, managed-browser sign-in, native import submission and results; retained the manual download-and-open workflow. |
| [frontend/src/components/document-download.test.tsx](frontend/src/components/document-download.test.tsx) | Added native-mode, cancellation, confirmation, request-routing, handoff, and error-separation coverage. |
| [frontend/src/lib/requirements-api.ts](frontend/src/lib/requirements-api.ts) | Added browser-opening, native-upload, workbook-preparation, and workbook-download API helpers. |
| [frontend/src/lib/requirements-api.test.ts](frontend/src/lib/requirements-api.test.ts) | Added native request-contract and read-only workbook-handoff tests. |
| [README.md](README.md) | Documented setup, separate browser SSO, numeric module IDs, field handling, duplicate safeguards, and verification limitations. |

The browser worker is new in this implementation. Some other files in this table
were introduced earlier and are still untracked in Git; this table is a task file
set, not a claim that every listed file existed in the current commit.

## Earlier Model-Setting Changes

These earlier changes are separate from the latest native-import implementation.

| File | Change |
| --- | --- |
| [backend/tip/config.py](backend/tip/config.py) | Per-analysis model overrides, bounded validation, and effective generation parameters. |
| [backend/tip/gateway.py](backend/tip/gateway.py) | Checks configured generation parameters before sending and reports parameter rejection without silently retrying defaults. |
| [backend/tests/test_connections.py](backend/tests/test_connections.py) | Tests model defaults, overrides, isolation, token limits, timeouts, and connection behavior. |
| [backend/tests/test_workflow.py](backend/tests/test_workflow.py) | Tests outgoing generation settings and sanitized parameter-rejection handling. This file also contains unrelated renderer tests. |
| [frontend/src/routes/requirements.tsx](frontend/src/routes/requirements.tsx) | Preserves validated model settings through review and submission. |
| [frontend/src/routes/requirements.test.tsx](frontend/src/routes/requirements.test.tsx) | Tests model controls, override opt-in, resets, and submission. |

The shared API client and README also contain earlier model-setting changes.
Passing tests demonstrate TIP's handling, not that a live model service honors
every manually supplied override.

## Implementation Log

1. Added the manual XLSX download-and-open workflow and separated its status from
   API-import errors. Removed the frontend mapping-file chooser.
2. Confirmed the public field endpoint returns 403 despite successful token and
   project checks. Browser import is an alternative, not a fix for that denial.
3. Verified the native wizard's field targets. The user approved preserving
   unmatched populated metadata in Description instead of silently discarding it.
4. Verified qTest's documented destination convention: existing-folder imports
   need an Excel sheet named `MD-# Folder name`, within Excel's 31-character limit.
   The numeric API module ID is different from the MD display number.
5. Added dynamic workbook preparation, managed-browser submission, and a shared
   pending/created import ledger. Uncertain submissions block automatic retries.
6. Wired Browser Excel mode into TIP, with separate SSO sign-in and explicit report
   confirmation. Native import leaves generated qTest IDs unmapped and notification
   emails unchecked.
7. Installed Playwright in the existing virtual environment. A command-local
   `PIP_USER=0` override was required because user-site installation was configured.
8. Windows denied Playwright's bundled Node executable. Added support for preferring
   the installed Node runtime through `PLAYWRIGHT_NODEJS_PATH`, without changing
   Windows or browser security policies.
9. Both headless and visible Edge launch checks failed. Added a bounded launch
   timeout and documented the environment blocker. Servers were not restarted.

## Validation Log

These are recorded results from the implementation checks, not a new live import.

| Check | Recorded result |
| --- | --- |
| Backend: `pytest backend/tests/test_qtest_upload.py backend/tests/test_connections.py -q -p no:cacheprovider --tb=short -rs` | 96 passed; 1 browser interaction test skipped because Edge could not launch. |
| Frontend: `npm --prefix frontend test -- src/components/document-download.test.tsx src/lib/requirements-api.test.ts src/components/connection-settings.test.tsx` | 26 passed. |
| Scoped TypeScript check for the import component and API client | Passed. |
| Scoped ESLint check for the import component, component tests, and API client | Passed. |
| Editor diagnostics for the touched backend/frontend files | No errors reported. |
| Live native import | Not verified; no requirements created. |
| Public qTest field-settings API | HTTP 403 remains unresolved. |

The backend run also reported the existing Starlette/httpx deprecation warning.

## Outstanding Work

- Verify managed-browser launch in an approved desktop environment.
- Verify the current qTest wizard end to end, including field values, final record
  creation, and destination before relying on native import in production.
- Have the qTest owner investigate the public field endpoint's access denial if
  API import is required.

## Worktree Boundaries

Git also reports database, bytecode, build output, and other source changes outside
the file set above. They were not reverted or included as native-import source
changes. No commit or staging operation was performed.

This change-log request adds this document and a link from the README.