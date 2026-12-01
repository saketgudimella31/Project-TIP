# Original Requirements: Status and Remaining Work

Reviewed against the original request on 2026-10-30. This distinguishes the
implemented local POC, detailed behaviors fixed during this review, live
deployment checks, and features the original scope intentionally deferred.
Registered routes and passing mock tests are not proof of complete runtime
semantics or production integration readiness.

## Work Started and Completed in This Review

| Original Sections | Gap Found | Result |
|---|---|---|
| 6-7: FastAPI analysis/evidence | Same-file router mount prefixes were missing; dynamic prefixes could become falsely concrete paths | Fixed with source-order-aware, bounded same-file resolution, nested/multiple registrations, explicit scope, and unresolved dynamic prefixes |
| 6: Request schemas and dependencies | Parameters were retained as raw syntax without named binding classifications | Added path/query/body/header/cookie/form/file/dependency/security metadata, defaults, aliases, authentication candidates, and conservative unknown-type handling |
| 26: Structured observability | The formatter accepted project/job/integration fields, but HTTP request middleware did not supply them | Added validated UUID correlation and allowlisted integration names from matched-route metadata; secret-bearing raw paths, queries, headers, and bodies are excluded |

Regression tests cover nested/repeated mounts, registration order, dynamic
prefixes, path parameters introduced by mounts, explicit Annotated/default
bindings, unknown imported types, and safe request-log context. Existing raw
parameter metadata and evidence text are preserved. No schema migration is
needed for the additional component metadata.

## Original Requirement Groups

| Original Sections | Local POC Status | Remaining Qualification |
|---|---|---|
| 1-3: Workflow, stack, architecture | Modular FastAPI/SQLAlchemy backend and end-to-end mock workflow implemented | React is separate; live connectivity is not demonstrated by mocks |
| 4-5: Ingestion and security | Files, ZIPs, upload parts, API repository providers, hashing, bounds, redaction hooks, cleanup and reports implemented | Repository credentials/live access await approved configuration; redaction is pattern-based, not exhaustive secret discovery |
| 6-7: Analysis and evidence | Static Python/FastAPI/configuration/SQL analysis and traceable chunks implemented; detailed fixes above added | Cross-module/dynamic semantics and full business understanding remain uncertain and are not claimed |
| 8-10: LLM and requirement review | Mock/internal-compatible providers, structured validation/repair, evidence, versioned review/edit/merge/regeneration implemented | Real model endpoint/version and task-specific output evaluation must be supplied and verified |
| 11: Fine-tuning readiness | Explicit curation, quality/redaction approval, JSONL export and offline interfaces implemented | Actual training/evaluation/deployment is intentionally outside the runtime API |
| 12: Jira Cloud | Read-only client, configurable mapping, controlled search, normalization, sync and mock tests implemented | Service-account authentication, custom fields and live Jira pagination require environment validation |
| 13: Comparison | Exact/token/mock-or-live-embedding comparison and human decisions implemented | Mock vectors are not a semantic-quality benchmark; thresholds need tuning with real data |
| 14-15: Tests and traceability | Manual/CSV/optional XLSX tests, mock qTest/Tosca slots, version-aware suggested/manual/reviewed links implemented | qTest/Tosca live adapter contracts remain deferred until supplied |
| 16-17: Coverage and gaps | Approved-current-mapping coverage, breakdowns, zero-denominator status and reviewed gap suggestions implemented | Suggestions never grant coverage; current calculations require recalculation after evidence edits |
| 18: SQL Server model/history | Models, migrations and SQL Server-compatible DDL implemented | Actual SQL Server driver, database, permissions and restart persistence remain live checks |
| 19: Background operations | Persisted in-process jobs, polling, cancellation and interrupted-work recovery implemented | One API process/replica; distributed workers were a future extension in the original request |
| 20-21: REST contracts | Original endpoint checklist, envelopes, pagination, safe errors and request IDs covered by tests | Route registration is not a replacement for each behavior's integration tests |
| 22-25: Structure/config/frontend/auth | Modular structure, typed settings, CORS, OpenAPI and development identity abstraction implemented | Real enterprise identity was explicitly deferred; the excluded environment template was not bypassed |
| 26-27: Logs/audit/errors | Safe structured events, transactional audit records and centralized errors implemented; request context improved above | Production retention/access controls and database append-only permissions require deployment setup |
| 28: Testing | Offline unit/integration/contract checks and guarded real-HTTP mock smoke implemented | Live provider, native-driver, container and remote CI checks are separate gates |
| 29-30: Setup and containers | Windows/Linux instructions, migrations, non-root Docker and development Compose/CI supplied | Docker/ODBC system prerequisites and real image execution remain environment-dependent |
| 31: Reporting | JSON/CSV providers, metadata and safe downloads implemented | Excel/Word/PDF report adapters were future options, not initial mandatory formats |
| 32-37: Phases, quality, assumptions, acceptance | All-phase POC workflows implemented under the later authorization to use mocks | Live SQL Server acceptance and real integrations must not be marked complete without actual tests |

## Pending Live-Deployment Work

These items cannot be completed by replacing missing configuration with a made-up
URL. They do not prevent the explicit local mock demo from working.

1. **SQL Server:** install the approved ODBC Driver 18, supply the approved database
   and local credential configuration, apply the full migration chain, verify
   privileges/UTC/UUID/concurrency and persisted data, and run the opt-in live test.
2. **Internal LLM and embeddings:** supply approved base URLs, model/version names,
   credentials and certificate/proxy requirements; verify structured generation,
   embeddings, limits/error handling and evidence quality with known examples.
3. **Jira:** supply the service account/site and custom-field configuration; verify
   authentication, supported types, pagination, links, normalization and partial
   sync against the real tenant. Write operations remain out of scope.
4. **GitHub/GitLab:** supply approved public repositories/provider configuration and
   validate metadata/tree/selected files/rate limits. Private token-based retrieval
   remains a later integration extension, as specified initially.
5. **Docker and remote CI:** enable the approved tooling/repository, build and run
   the image, and execute the Windows/Linux workflow. No commits or pushes are
   created without authorization.
6. **Template synchronization:** the non-secret environment template can be
   synchronized only after editor policy permits access. Current settings and
   examples are documented in the runbook and integration handoff already.

## Intentionally Deferred, Not POC TODOs

- Organization-specific Entra ID/identity implementation: abstraction only was requested.
- Live qTest/Tosca: the original scope allowed dummy adapters until approved APIs arrive.
- Automatic model training in the API: expressly excluded; keep controlled offline execution.
- Jira write endpoints: expressly excluded for the current POC.
- Distributed worker deployment, additional language analyzers, and Excel/Word/PDF
  report adapters: extensibility points, not claims of implemented live features.

## Verification and Inspection

Run the offline suite and quality checks from `backend/` using its virtual
environment. Use `scripts/run_demo.py --port 8001` and the guarded
`scripts/smoke_demo.py --base-url http://127.0.0.1:8001` for the local mock workflow.
Review component output at `/api/v1/analysis-runs/{analysis_run_id}/components`;
new analysis runs are required to populate newly added metadata.

See the [runbook](../README.md), [analysis guide](phase3-analysis-requirements.md),
and [integration handoff](complete-workflow.md). No production-readiness percentage
or complete semantic understanding is implied by this status list.