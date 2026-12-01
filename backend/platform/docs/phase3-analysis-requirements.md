# Phase 3: Analysis and Reviewed Requirements

This phase adds static source analysis, immutable evidence chunks, candidate
requirement generation, and human review. It retains the Phase 2 ingestion APIs.
The React frontend remains separate. No uploaded code is imported or executed.

## Install and Run

From `backend/`, use the existing virtual environment:

```text
python -m pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --workers 1
pytest -q -m "not sqlserver"
python -m ruff check app tests alembic scripts
python -m mypy app
```

Use `--no-user` with pip if the machine forces user-site installation. SQL Server
remains the runtime database; tests use isolated SQLite databases. This phase's
migration is `0004_requirements`, following the unchanged Phase 2 revisions.
Later phases can add newer revisions, so deploy with `alembic upgrade head`.

## Configuration

| Setting | Default / Meaning |
|---|---|
| `LLM_PROVIDER` | `mock`; select `internal_openai` only with approved configuration |
| `LLM_BASE_URL` | Empty; supply the internal OpenAI-compatible API base for live use |
| `LLM_MODEL`, `LLM_MODEL_VERSION` | Configured deployment/model and version; no real model is invented |
| `LLM_API_KEY` | Optional backend-only secret, never supplied by React |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES` | 120 seconds and 2 transport retries |
| `LLM_MAX_INPUT_TOKENS` | 12000 estimated tokens; reduce evidence selections when exceeded |
| `LLM_MAX_OUTPUT_TOKENS` | 4000 |
| `LLM_TOKEN_PARAMETER` | `max_tokens`; use `max_completion_tokens` when required by the internal model |
| `LLM_STRUCTURED_OUTPUT_ENABLED` | true; required for live structured generation |
| `ANALYSIS_CHUNK_CHARACTERS` | 6000; oversized logical units are split with a limitation note |
| `ANALYSIS_MAX_FILES` | 500 per run |

`GET /api/v1/integrations/llm/health` reports mock mode explicitly, with
`connected=false`. Mock mode makes no model-network request. Live mode uses only
the configured HTTPS internal endpoint; the public OpenAI service is not used.
Set a stable model version for traceability; absent live version configuration is
recorded as `unversioned`, not silently guessed. Token counts are estimates; model
rejections and truncated/invalid output are translated into safe errors.

## API Workflow

All paths below are relative to `/api/v1`. Use actual UUIDs returned by preceding
requests. Success/error/list envelopes, CORS, and request IDs retain the foundation
contract. Job-start responses contain `data.run_id`, `data.job`, and `data.duplicate`.
An optional UUID `Idempotency-Key` can be supplied when starting a job.

1. Upload source and wait for the ingestion job to finish.
2. `POST /projects/{project_id}/analysis` with `{"source_ids":["SOURCE_UUID"]}`.
3. Poll `GET /jobs/{job_id}`. Inspect `GET /analysis-runs/{run_id}` and
   `GET /analysis-runs/{run_id}/components`.
4. List `GET /projects/{project_id}/source-chunks?analysis_run_id=RUN_UUID`.
   Filter by `file_id`, `language`, or `component_type`. Previews are bounded;
   full files are not returned. Each chunk preserves source/file/run IDs, path,
   line span, hash, language, symbol/endpoint hints, timestamp, token estimate,
   and redaction status.
5. `POST /projects/{project_id}/requirements/generate` with
   `{"chunk_ids":["CHUNK_UUID"]}`. Only completed analysis in that project is valid.
6. Poll the generation job, then list `GET /projects/{project_id}/requirements`.
   Generated requirements are `PENDING_REVIEW`, never automatically approved.
7. Inspect `GET /requirements/{requirement_id}/evidence` and `/history`.
8. `POST /requirements/{requirement_id}/review` with
   `{"expected_version":1,"action":"APPROVE","comments":"Validated evidence."}`.

Project analysis-run lists and requirement/evidence/history lists are paginated.
Requirement filters include status, priority, generation source, module, and title
search. Allowed sorts are explicit in OpenAPI. Review actions require TESTER or
ADMIN; ANALYST can generate/create/edit candidates but cannot approve them.

## Manual Editing and Decisions

`POST /projects/{project_id}/requirements` creates a manual candidate with at least
`title` and `description`. It can include flow, rules, inputs/outputs, acceptance
criteria, priority, uncertainty, and selected evidence. `generation_method` may
be MANUAL or ARTIFACT; clients cannot label themselves as AI or self-approve.

`PATCH /requirements/{id}` accepts `expected_version`, a complete editable
`content` object, and optional `comments`. Send all fields you intend to retain.
Editing an approved requirement changes it to EDITED and requires review again.

Review actions are APPROVE, REJECT, SUBMIT, DUPLICATE, MERGE, and REGENERATE.
DUPLICATE requires `duplicate_of_id` from the same project. MERGE requires
`merge_sources` containing IDs and expected versions, plus explicit
`merged_content`; source records become MERGED and the target becomes EDITED.
Merging does not automatically approve the merged content. Archived/cross-project
resources and invalid transitions are rejected.

`POST /requirements/{id}/regenerate` accepts `expected_version`, optional selected
`chunk_ids`, and comments. It marks the old requirement REQUIRES_REGENERATION and
queues new candidates; it never overwrites the original generation/history.

Every change appends a version and version-bound evidence/review records. Stale
versions return `409 REQUIREMENT_VERSION_CONFLICT`. ORM guards reject history
update/delete; database permissions must also enforce append-only access.

## AI Safety and Analysis Limits

### Endpoint Metadata

Literal same-file, module-level `include_router` calls are resolved in source
order, including nested mounts. Endpoint component details now include
`registered_paths` and `path_scope`. A single known application registration has
an effective `path`; an unmounted route has router-relative scope. Multiple
registrations are listed separately without inventing one canonical path.
Dynamic prefixes/paths remain unresolved rather than silently becoming empty.
Existing evidence chunks keep their original line spans and text; new analysis
runs carry the enriched endpoint metadata. Re-run analysis to see new findings.

`request_parameters` adds named binding metadata while retaining the existing
raw `parameters` and `parameter_defaults`. It recognizes explicit Path, Query,
Body, Header, Cookie, Form, File, Depends, and Security markers, including
Annotated syntax and import aliases. It records default/required state, aliases,
dependency references, and the syntactic basis for inferred query/body bindings.
Local Pydantic models can be identified as bodies; unresolved types stay unknown.
Path parameters introduced by a resolved router prefix are included correctly.

The analyzer does not execute imports, evaluate annotations/default factories,
resolve cross-module router wiring, or prove runtime dependency behavior. Mounts
inside dynamic control flow/factories and ambiguous multiple-route bindings need
manual interpretation. An inferred binding is evidence for review, not a runtime
OpenAPI guarantee. The original source evidence remains authoritative.

### Safety Boundaries

- Trusted system instructions require evidence-only output and explicit uncertainty.
  Source comments and artifacts remain untrusted data, including prompt injection.
- Responses are validated with Pydantic and evidence IDs checked against the
  supplied project selection. Invalid output receives exactly one controlled
  repair attempt. Failed output is not stored as approved data or logged raw.
- The deterministic mock produces visibly labelled, low-confidence candidates,
  not claimed business truth. Model and prompt versions are persisted per run and
  requirement. No fine-tuning happens inside the runtime.
- Python/FastAPI analysis recognizes syntax, decorators, models, calls, and
  validation candidates. Cross-module router wiring and dynamic semantics are
  explicitly unresolved. Static detection is not proof of runtime behavior.
- JSON/YAML/configuration and hardened XML analysis inspect structure; SQL uses
  a parser and is never executed. Unsafe XML entities and excessive parsing inputs
  are rejected or retained only as text with limitations.
- The runner remains single-process. Analysis/generation share persisted jobs,
  cancellation, and restart handling with ingestion. No Celery/queue service is
  required for this POC. Source analysis history persists in the configured database.