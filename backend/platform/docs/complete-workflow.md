# Complete POC Workflow and Integration Handoff

This guide covers comparison, test cases, traceability, coverage, exports,
reviewed gap suggestions, and explicit training-data curation. For earlier steps,
see [source ingestion](phase2-api.md), [analysis and requirements](phase3-analysis-requirements.md),
and [Jira](phase4-jira.md). All API paths below start with `/api/v1`.

All requested baseline REST routes are covered by the contract test suite. Swagger
provides the full request/response schemas, filters, and sorting options. IDs in
examples must be replaced with IDs returned by your API; no synthetic UUID is a
real project, requirement, mapping, or test case.

## Run Without Real Integrations

From `backend/`, in the project's activated Python environment:

```text
python -m pip install -e ".[demo,excel]"
python scripts/run_demo.py --port 8001
```

The launcher explicitly sets test mode, uses its own persistent SQLite database,
forces mock LLM/Jira/embeddings and disabled repositories, applies migrations, and
binds only to loopback. Its data is under `storage/mock-demo` by default; use
`--data-dir` for a different private directory. Restarting with the same directory
preserves data. This is an explicit demo path, never an automatic SQL Server
fallback. It is not suitable for untrusted production users.

- Swagger: http://127.0.0.1:8001/docs
- Readiness: http://127.0.0.1:8001/api/v1/health/ready
- Integration slots: http://127.0.0.1:8001/api/v1/integrations

In another terminal with the same environment, run the repeatable workflow check:

```text
python scripts/smoke_demo.py --base-url http://127.0.0.1:8001
```

The script refuses non-loopback targets, servers not explicitly labelled as the
mock demo, and any live/connected integration. It creates synthetic data and uses
explicit tester-review API calls; the application itself does not auto-approve
anything. It archives its project on success. Add `--keep-project` to retain the
synthetic project for inspection. Failed checks leave labelled data for diagnosis.
No source is executed and no model training is performed.

## Mock and Live Connection Slots

Do not put `dummyapi` into an HTTP URL. The mock classes simulate responses locally;
they never transmit confidential source to a placeholder service. Integration
inventory reports configuration, not proof of a live connection. A slot with
`connected=false` is not a successful connectivity test.

| Integration | Default | Configure Later | Verification |
|---|---|---|---|
| LLM | `LLM_PROVIDER=mock` | `LLM_PROVIDER=internal_openai`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_MODEL_VERSION`, optional `LLM_API_KEY` | `GET /integrations/llm/health`, then a controlled generation |
| Embeddings | `EMBEDDINGS_ENABLED=false`, deterministic mock vectors | `EMBEDDINGS_ENABLED=true`, `LLM_BASE_URL`, optional `LLM_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_MODEL_VERSION`, `EMBEDDING_DIMENSION` | Controlled comparison with known inputs |
| Jira | `JIRA_ENABLED=false`, labelled mock project/items | `JIRA_ENABLED=true`, `JIRA_BASE_URL` (defaults to the configured enterprise Jira host), `JIRA_API_VERSION=2` for Server or `3` for Cloud (default), `JIRA_AUTH_TYPE=bearer_token`, `JIRA_BEARER_TOKEN` via a secure environment/secret store, field mappings; Basic service-account auth remains supported | `POST /integrations/jira/test-connection`, then controlled read-only sync |
| GitHub | Disabled | `GITHUB_ENABLED=true`, approved `GITHUB_BASE_URL` and repository URL | Repository validation/tree/selected-file ingestion |
| GitLab | Disabled | `GITLAB_ENABLED=true`, approved `GITLAB_BASE_URL` including API path, repository URL | Repository validation/tree/selected-file ingestion |
| qTest | Mock adapter, `connected=false` | `QTEST_BASE_URL`, `QTEST_TOKEN`, plus approved API contract and adapter implementation | Mock endpoint exists; live behavior is deliberately not implemented |
| Tosca | Mock adapter, `connected=false` | `TOSCA_BASE_URL`, `TOSCA_TOKEN`, plus approved API contract and adapter implementation | Mock endpoint exists; live behavior is deliberately not implemented |
| End-user identity | Local/test identity | Inject an enterprise `AuthenticationProvider` and enable auth | Enterprise token/role validation must be implemented and tested |

For the supplied enterprise Jira Server, also set `JIRA_EPIC_ISSUE_TYPE_ID=10000`
to use the approved mapping from its renamed Feature type to TIP Epic. Other
Feature types are not mapped implicitly. See the [Jira guide](phase4-jira.md) for
the complete non-secret configuration and Epic/Story sync request.

qTest/Tosca connection-test endpoints are
`POST /integrations/test-management/qtest/test-connection` and the corresponding
`tosca` route. They return the requested linked message with an explicit mock
label, never a false live-success claim. Setting their URLs alone does not make a
provider-specific API contract appear. Repository token settings remain reserved;
current retrieval is public/anonymous. No Jira write endpoints are exposed.

The internal OpenAI-compatible base must be HTTPS, without embedded credentials,
query strings, or fragments. Include any required API-version prefix in the base;
the adapter appends `/models`, `/chat/completions`, and `/embeddings`. Public
OpenAI hosts are rejected. Structured JSON-schema output is required. Configure
`LLM_TOKEN_PARAMETER=max_completion_tokens` when the selected model requires it;
otherwise it defaults to `max_tokens`. Model versions should be explicitly set
for a controlled deployment; missing versions are recorded as `unversioned`, not
guessed. TLS stays enabled. Approved proxy/CA needs should be handled by an
injected HTTPX client, not by disabling certificate checks.

Keep credentials in the approved secret mechanism or local environment, never
in the frontend, source control, API examples, ordinary database fields, or chat.
The editor-excluded environment template was left untouched. All relevant keys
are documented here and in the runbook. Restart the normal server after changing
configuration. The demo launcher deliberately ignores live enable flags.

## Workflow and Review Rules

### Analyze and Generate

Upload files, poll the ingestion job, then start `POST /projects/{project_id}/analysis`.
Read `/analysis-runs/{run_id}` and `/projects/{project_id}/source-chunks`. Select
evidence IDs for `/projects/{project_id}/requirements/generate`.

Generated requirements are candidates with model/prompt versions, evidence links,
confidence, and uncertainty. A deterministic mock is labelled `MOCK`, not live AI.
An invalid structured response gets one controlled repair attempt; malformed
outputs are not accepted as approved requirements. All content remains untrusted
data. Static parsing is not execution or complete semantic understanding.

Use `/requirements/{id}/review` with `expected_version` and an explicit action.
Edits, duplicates, merges, regeneration, evidence, and immutable history have
separate endpoints/records. Review is mandatory; changing evidence or content
invalidates old review assumptions. Follow the analysis guide for exact payloads.

### Compare Requirements

`POST /projects/{project_id}/requirements/compare` starts a job. Example:

```json
{"include_jira": true}
```

Read `/projects/{project_id}/requirement-matches`. Review a candidate with
`POST /requirement-matches/{match_id}/review`:

```json
{"expected_version": 1, "decision": "CONFIRM"}
```

Matching uses normalized exact text, token overlap, and the configured embedding
provider. Mock embeddings are deterministic lexical vectors, not evidence of
semantic correctness. Initial thresholds are configurable: 0.90 high-confidence
candidate, 0.75 possible match, below 0.75 no default suggestion. These are POC
heuristics, not universal scoring rules. Confirming a match never merges or
approves requirements. A changed source version makes the match stale.

### Create or Import Test Cases

`POST /projects/{project_id}/test-cases` accepts a manual test case:

```json
{
  "title": "Account lookup",
  "objective": "Retrieve account details.",
  "automation_status": "AUTOMATED",
  "module": "accounts",
  "steps": [{"action": "Request the account", "expected_result": "Account details returned"}]
}
```

Add `requirement_references` using actual requirement UUIDs to support reference
mapping. Updates use `PATCH /test-cases/{id}` with `expected_version` and `content`.
List/filter via `/projects/{project_id}/test-cases`.

CSV/XLSX imports use multipart field `file` at
`POST /projects/{project_id}/test-cases/import`. Poll the returned job and read
`GET /test-case-imports/{run_id}` for created/updated/rejected row counts and safe
issues. `steps` can be a JSON array in a CSV cell, correctly CSV-quoted. Preserve
external IDs/references for deduplication. Invalid rows do not become valid tests.
XLSX requires the `excel` extra; reading is bounded and read-only. Formulas,
macros, external links, unsafe archives, and malformed XML are not executed.

### Review Traceability Before Coverage

`POST /projects/{project_id}/traceability/generate` proposes links; it does not
confirm coverage. `/traceability/manual` under the project creates an explicit
tester mapping to a current approved requirement and valid active test case.
Read `/projects/{project_id}/traceability` and review a suggested link with
`POST /traceability/{mapping_id}/review`:

```json
{"expected_version": 1, "decision": "APPROVE"}
```

Statuses are SUGGESTED, APPROVED, REJECTED, MANUAL, and STALE. Only current
APPROVED/MANUAL links to active valid test cases count. A requirement/test-case
edit invalidates old link versions, regardless of a previously approved flag.

Start `POST /projects/{project_id}/coverage/calculate` with filter JSON (`{}` for
all eligible requirements). Poll, then read `/projects/{project_id}/coverage`.
Uncovered items are listed at `/coverage/uncovered-requirements` under the project.
The calculation counts each approved requirement once if it has a current
confirmed mapping. It returns NOT_CALCULABLE when the approved denominator is
zero, plus priority/module/source and automation breakdowns when calculable.

Coverage runs are historical snapshots with a calculation version and filters.
Recalculate after edits; do not present an old snapshot as a fresh calculation.
Suggested, rejected, and stale mappings never count toward confirmed coverage.

### Export Reports

`POST /projects/{project_id}/exports` starts a bounded export job:

```json
{"format": "CSV", "resource": "requirements"}
```

Formats are JSON/CSV; resources are requirements, test_cases, traceability, and
coverage. Filters and review states are retained with metadata. Read
`GET /exports/{export_id}` and download from its `/download` route when available.
CSV neutralizes spreadsheet-formula prefixes. Excel/Word/PDF report adapters are
future extensions; XLSX import does not imply XLSX report export is implemented.

### Review Gap Suggestions

Only after approved baseline traceability/coverage, call
`POST /projects/{project_id}/coverage/gap-suggestions/generate`:

```json
{
  "requirement_id": "00000000-0000-4000-8000-000000000001",
  "expected_requirement_version": 2
}
```

Read `/projects/{project_id}/coverage/gap-suggestions` and use
`POST /gap-suggestions/{id}/review` with an expected version and APPROVE/REJECT.
Suggestions cite the supplied requirement and mapped test evidence, carry model
and prompt versions, confidence, and uncertainty, and become stale when that
context changes. Approval does not create test cases, links, or coverage. A tester
must separately create/validate actual tests and mappings.

### Curate Training Data Explicitly

Tester corrections never automatically become training data. Reviewers can call
`POST /projects/{project_id}/training-records` to curate a reviewed source:

```json
{
  "source_kind": "REQUIREMENT",
  "source_id": "00000000-0000-4000-8000-000000000001",
  "source_version": 2,
  "dataset_version": "reviewed-v1"
}
```

Source kinds are REQUIREMENT, TRACEABILITY, and GAP_SUGGESTION. Records retain
input evidence, original/corrected output, source version, quality/redaction
state, reviewer metadata, dataset version, and export state. A separate review
at `POST /training-records/{id}/review` is required:

```json
{
  "expected_version": 1,
  "decision": "APPROVE",
  "quality_confirmed": true,
  "redaction_confirmed": true
}
```

`POST /projects/{project_id}/training-datasets/export` with
`{"dataset_version":"reviewed-v1"}` exports approved, quality-confirmed,
redaction-reviewed records as JSONL. An empty eligible dataset fails safely.
Training data and downloads are reviewer-restricted. No training job, model
deployment, or automatic learning runs in the API. Dataset validation/export
and interfaces for future training, evaluation, registry, and approved deployment
are under `app/training/`; live execution remains a separately approved workflow.

## Limits and Acceptance

- Keep one API process/replica with the POC in-process worker. It is not a
  distributed scheduler. Jobs have durable records, idempotency, progress, safe
  errors, cancellation, and interrupted-run recovery, not exactly-once execution.
- Analysis, generation, comparison, import, export, and provider calls have
  configured item/byte/token budgets. Token counts are estimates, not a guarantee
  for every model tokenizer. Review partial results and uncertainty.
- Pattern-based secret redaction is a hook, not comprehensive secret discovery.
  Protect storage/database access and review evidence before sending it to a
  newly enabled model or curating it for training.
- Live SQL Server, real model/Jira/repository access, enterprise identity,
  and container deployment require approved configuration and separate validation.
  Mock workflow success is not a live-integration or production-security claim.