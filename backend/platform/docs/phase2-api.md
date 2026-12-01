# Phase 2 API Guide

Base URL: `http://127.0.0.1:8000/api/v1`. Change the port when needed. Projects,
sources, and jobs require a migrated database at `0003_sources`. Development
identity is allowed only in local/test environments. See the [runbook](../README.md)
for configuration and operating limits; this is not an anonymous production API.

Resources use `{ "data": ..., "meta": ... }`; lists also include `pagination`.
Metadata has a request UUID and UTC timestamp. `X-Request-ID` and `X-Correlation-ID`
are exposed through the configured CORS allowlist. Example UUIDs/times below are
illustrative: use IDs returned by your requests. Provider credentials stay on the
backend and must never be supplied by the React client.

## Permissions

| Operation | Required role |
|---|---|
| Read projects/sources/inventory/jobs and browse repositories | Any authenticated TIP role |
| Create/edit/archive projects | ADMIN or ANALYST |
| Upload/complete/ingest sources or cancel ingestion | ADMIN, ANALYST, or TESTER |

Development roles come from server settings, never client identity headers. These
are workspace-level roles, not per-project ACLs or tenant boundaries.

## 1. Create and Manage a Project

`POST /projects`, JSON body; returns `201`:

```json
{
  "name": "Payment QA",
  "description": "Source inventory for a quality engineering review."
}
```

Representative response:

```json
{
  "data": {
    "id": "00000000-0000-4000-8000-000000000001",
    "name": "Payment QA",
    "description": "Source inventory for a quality engineering review.",
    "archived": false,
    "version": 1,
    "created_by": "00000000-0000-4000-8000-000000000002",
    "updated_by": "00000000-0000-4000-8000-000000000002",
    "created_at": "2026-10-29T12:00:00Z",
    "updated_at": "2026-10-29T12:00:00Z"
  },
  "meta": {
    "request_id": "00000000-0000-4000-8000-000000000003",
    "timestamp": "2026-10-29T12:00:00Z"
  }
}
```

PowerShell, used by subsequent examples:

```powershell
$base = "http://127.0.0.1:8000/api/v1"
$body = @{name="Payment QA"; description="Source inventory review"} | ConvertTo-Json
$project = Invoke-RestMethod -Method Post -Uri "$base/projects" -ContentType "application/json" -Body $body
$projectId = $project.data.id
```

`GET /projects?page=1&page_size=20&search=payment&sort_by=name&sort_order=asc`
returns a TIP list envelope. Filters: `search`, `archived` (default false).
Sorts: `name`, `created_at`, `updated_at`; default `created_at desc`.
`GET /projects/{project_id}` returns one project.

`PATCH /projects/{project_id}` requires the latest version:

```json
{
  "expected_version": 1,
  "description": "Updated review scope."
}
```

Success returns `200` and the updated project with a new version. A stale version
returns `409 PROJECT_VERSION_CONFLICT`; fetch again and resolve the conflict
before retrying. Empty patches and null name/description values return `422`.
`DELETE /projects/{project_id}?expected_version=2` returns the archived resource,
not an empty `204`. Archival preserves source/audit history and prevents further
active-project operations. It is not a data-purge API.

## 2. Upload Files or a Project Subset

`POST /projects/{project_id}/sources/files` accepts multipart form data:

- Repeat `files` for each file.
- Optional repeated `paths` must align one-for-one with the files and preserve
  repository-relative paths. Without `paths`, multipart filenames are used.
- An optional UUID `Idempotency-Key` header makes retries refer to the same source.

Run from `backend/` using existing files; these commands never execute source:

```powershell
$uploadKey = [guid]::NewGuid().ToString()
curl.exe -sS "$base/projects/$projectId/sources/files" `
  -H "Idempotency-Key: $uploadKey" `
  -F "files=@app/main.py;type=text/plain" -F "paths=app/main.py" `
  -F "files=@README.md;type=text/markdown" -F "paths=README.md"
```

On Linux/macOS use `curl` and backslash line continuation instead of PowerShell
backticks. A full folder can be represented by relative-path file uploads, a ZIP,
or multiple file contents in one resumable session. No API makes the server read
an arbitrary filesystem path supplied by a client.

Returns `202` with the ingestion receipt below. Poll `data.job.id` for completion;
accepting the HTTP request does not mean every file was accepted.

## 3. Upload a ZIP

`POST /projects/{project_id}/sources/zip` accepts one multipart field named `file`:

```powershell
curl.exe -sS "$base/projects/$projectId/sources/zip" `
  -H "Idempotency-Key: $([guid]::NewGuid())" `
  -F "file=@project.zip;type=application/zip"
```

Use a ZIP you intend to analyze. Returns `202` with a ZIP-source receipt. ZIP
validation runs in the job. Unsafe archives fail with a safe job error; supported
and ordinary unsupported members can produce a partial-ingestion report. Do not
infer job success from HTTP acceptance. Members are never executed or extracted
to submitted paths.

## Common Ingestion Receipt

Files, ZIP, repository ingestion, and chunk completion use this response shape.
This is a representative queued single-file upload; kind/counts/timestamps vary.
The job can start before the client polls it.

```json
{
  "data": {
    "source": {
      "id": "00000000-0000-4000-8000-000000000010",
      "project_id": "00000000-0000-4000-8000-000000000001",
      "kind": "FILES",
      "status": "QUEUED",
      "job_id": "00000000-0000-4000-8000-000000000011",
      "repository_url": null,
      "reference": null,
      "resolved_commit": null,
      "received_bytes": 12,
      "received_file_count": 1,
      "accepted_file_count": 0,
      "rejected_file_count": 0,
      "duplicate_file_count": 0,
      "expires_at": "2026-10-30T12:00:00Z",
      "completed_at": null,
      "version": 1,
      "created_at": "2026-10-29T12:00:00Z",
      "updated_at": "2026-10-29T12:00:00Z"
    },
    "job": {
      "id": "00000000-0000-4000-8000-000000000011",
      "job_type": "INGEST_SOURCE",
      "project_id": "00000000-0000-4000-8000-000000000001",
      "source_id": "00000000-0000-4000-8000-000000000010",
      "status": "QUEUED",
      "progress": 0,
      "stage": "QUEUED",
      "message": "Source ingestion is queued.",
      "error_code": null,
      "cancel_requested": false,
      "created_at": "2026-10-29T12:00:00Z",
      "started_at": null,
      "completed_at": null,
      "version": 1
    },
    "duplicate": false
  },
  "meta": {
    "request_id": "00000000-0000-4000-8000-000000000003",
    "timestamp": "2026-10-29T12:00:00Z"
  }
}
```

`duplicate=true` means the operation/part was already received. An idempotency key
is a UUID scoped to a project's source operation, not a source-content checksum.
Reuse it only for the same operation, not for new content or a new job. A new
ingestion attempt needs a new source/key; retries do not reset failed jobs.

## 4. Resumable Uploads

`POST /projects/{project_id}/sources/chunks` accepts JSON and returns `200`.
This uploads `hello world\n` as two six-byte parts, intentionally out of order.
First send part 1 with a new optional idempotency UUID and no source ID:

```json
{
  "relative_path": "docs/example.txt",
  "chunk_index": 1,
  "total_chunks": 2,
  "content_base64": "d29ybGQK"
}
```

The receipt has `source.kind=CHUNKS`, `source.status=UPLOADING`, and `job=null`.
Keep the returned `source.id`. Send part 0 using that ID:

```json
{
  "source_id": "00000000-0000-4000-8000-000000000010",
  "relative_path": "docs/example.txt",
  "chunk_index": 0,
  "total_chunks": 2,
  "content_base64": "aGVsbG8g"
}
```

Indexes are zero-based and must be less than `total_chunks`. Use the same path,
part count, and optional `expected_file_hash` (lowercase SHA-256 hex) for each part
of a file. The expected hash covers the complete original bytes, not sanitized
text or base64. The default decoded part limit is 4 MB; base64 adds about one third
to the HTTP payload. Multipart is not accepted here. Multiple paths can belong
to the same `source_id`.

Identical part retries succeed with `duplicate=true`. Conflicting bytes/counts or
a part for a finalized source returns `409`. Inspect received parts with
`GET /projects/{project_id}/sources/{source_id}/chunks?page=1&page_size=100`.
Then `POST /projects/{project_id}/sources/{source_id}/complete`:

```json
{
  "expected_file_count": 1,
  "expected_total_bytes": 12
}
```

These assertions are optional; `{}` still checks that each registered file has
all parts. Supplying counts also catches an omitted intended file. Missing parts
or mismatched counts/bytes return `409`. Successful completion returns `202` with
the common receipt and enqueues reconstruction/validation. Full-file hash/content
failures appear in the ingestion report/job result. Expired sessions require a
new source; completion never approves incomplete input.

## 5. Poll, Cancel, and Inspect Results

`GET /jobs/{job_id}` returns a resource envelope around the job object shown in
the receipt. Poll on a bounded interval and stop on a terminal status:

| Status | Interpretation |
|---|---|
| QUEUED / RUNNING | Processing; inspect progress/stage/message |
| SUCCEEDED | Ingestion completed successfully |
| PARTIALLY_SUCCEEDED | Some files rejected; inspect the source report |
| FAILED | Inspect the safe error code; this is not complete valid input |
| CANCELLED | Prior ingested files remain in history |

Source states are UPLOADING, QUEUED, PROCESSING, COMPLETED,
PARTIALLY_COMPLETED, FAILED, and CANCELLED. Source and job vocabularies differ.
`POST /jobs/{job_id}/cancel` returns `200` with the updated job, or `409` if it has
already completed. Cancellation is cooperative, not an immediate rollback.

PowerShell single poll:

```powershell
$job = Invoke-RestMethod "$base/jobs/$jobId"
$job.data | Select-Object status, progress, stage, error_code
```

Read results through metadata-only routes:

```text
GET /projects/{project_id}/sources?page=1&page_size=20&status=COMPLETED
GET /projects/{project_id}/sources/{source_id}
GET /projects/{project_id}/sources/{source_id}/files?page=1&page_size=20&language=python
GET /projects/{project_id}/sources/{source_id}/report?page=1&page_size=20&severity=REJECTED
GET /projects/{project_id}/inventory?page=1&page_size=20&kind=FILE&sort_by=relative_path
```

File metadata includes relative path, language/extension, original/sanitized hash,
byte/line counts, redaction status/count, category, framework indicators, and a
duplicate reference where applicable. It excludes source text and disk paths.
`NOT_DETECTED` means no configured pattern matched, not a guarantee of no secrets.

Lists include `page`, `page_size`, `total_items`, and `total_pages`. Default page
size is 20; maximum 100. Sources filter by kind/status and sort by created/updated
time. Files filter by language/search and sort by path direction. Inventory
filters by source/kind/language/category/search and sorts by path/time. Reports
filter by severity; parts filter by relative path. OpenAPI lists exact field limits
and allowed sort values; arbitrary SQL-style expressions are rejected.

## 6. Browse and Select Repository Files

Enable the approved provider on the backend first. GitLab requires an API base;
public GitHub's API base has a default. No live repository is built into TIP.
Use your own approved configuration in this PowerShell example:

```powershell
if (-not $env:TIP_REPOSITORY_URL) { throw "Set TIP_REPOSITORY_URL to an approved repository root URL." }
if (-not $env:TIP_REPOSITORY_PROVIDER) { throw "Set TIP_REPOSITORY_PROVIDER to github or gitlab." }
$selection = @{
  provider = $env:TIP_REPOSITORY_PROVIDER
  url = $env:TIP_REPOSITORY_URL
  reference = $env:TIP_REPOSITORY_REFERENCE
}
$repository = Invoke-RestMethod -Method Post -Uri "$base/repositories/validate" `
  -ContentType "application/json" -Body ($selection | ConvertTo-Json)
$selection.reference = $repository.data.resolved_commit
$treeRequest = $selection.Clone()
$treeRequest.directory = ""
$treeRequest.recursive = $false
$treeRequest.page = 1
$treeRequest.page_size = 20
$tree = Invoke-RestMethod -Method Post -Uri "$base/repositories/tree" `
  -ContentType "application/json" -Body ($treeRequest | ConvertTo-Json)
```

Validation returns `200` with metadata: provider, normalized URL, name, default
branch, selected reference, and resolved commit. A null/omitted reference selects
the default branch. Tree results contain path, kind (file/directory/symlink/submodule),
object ID, optional size, and a supported flag. Use a relative `directory` to enter
it or `recursive=true` for a bounded recursive view. Tree pagination is in the
JSON body; `sort_by` is `path` or `kind`. Reuse the resolved commit for consistency.

Select a supported path returned by the tree:

```powershell
if (-not $env:TIP_REPOSITORY_FILE) { throw "Set TIP_REPOSITORY_FILE to a selected supported relative file path." }
$selection.paths = @($env:TIP_REPOSITORY_FILE)
$selection.include_all = $false
$receipt = Invoke-RestMethod -Method Post -Uri "$base/projects/$projectId/sources/repository" `
  -ContentType "application/json" -Headers @{"Idempotency-Key"=[guid]::NewGuid().ToString()} `
  -Body ($selection | ConvertTo-Json)
$sourceId = $receipt.data.source.id
$jobId = $receipt.data.job.id
```

Alternatively use `paths=[]` and `include_all=true` for bounded whole-repository
ingestion. Do not combine include-all and explicit paths. The response is `202`
with the common receipt (kind GITHUB or GITLAB). Unsupported members, symlinks,
submodules, budget failures, and inaccessible files are reported, not silently
accepted. Token/private access is deferred. A disabled provider returns
`503 REPOSITORY_NOT_CONFIGURED`.

## Error Handling

Error bodies do not include raw source, credentials/upstream errors, stack traces,
or storage paths. Representative configuration failure:

```json
{
  "error": {
    "code": "REPOSITORY_NOT_CONFIGURED",
    "message": "Enable and configure this repository provider before using it.",
    "details": {"category": "configuration_related"},
    "request_id": "00000000-0000-4000-8000-000000000003"
  }
}
```

Handle `409` as a version/upload/job conflict requiring state refresh, `413` as a
size-limit issue, `422` as invalid fields, `429` as throttling, and `502/503` as
provider/configuration/database failures. HTTP acceptance and item-level ingestion
success are separate outcomes. Use request/job IDs for support, not confidential
file contents or credentials in ordinary logs.