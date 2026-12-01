# TIP API Examples

This directory contains a Postman v2.1 reference collection and retained scripts.
The running backend's `http://127.0.0.1:8000/docs` and `/openapi.json` are the
authoritative API contracts. See the [backend guide](../backend/README.md) for
installation, configuration, authentication, and safety requirements.

## Files

- [TIP collection](tip-integration_postman_TIP.postman_collection.json): requests
  for readiness, analysis, tasks, artifact downloads, repository indexing,
  retrieval, graph queries, knowledge, and project memory.
- [PostScript TIP](Scripts/PostScript%20TIP.txt), [Test TIP](Scripts/Test%20TIP.txt),
  and [TIP Final](Scripts/TIP%20Final.txt): historical script references. Review
  them against current endpoints before using them; they are not a replacement
  for the application test suite.

The checked collection contains 26 requests, including a direct model smoke-test
request. Historical copies elsewhere in the workspace can differ. Use this
directory as the documented reference, and compare any request with current
OpenAPI before sending it.

## Safe Setup

1. Start the local backend and confirm its health endpoint responds.
2. Import the collection into Postman.
3. Configure local/environment values for the target instance and the input files
   you are authorized to process. Check whether each request already appends
   `/api/v1` before setting `baseUrl`.
4. Verify the needed service session through the TIP UI or its connection API.
5. Run only the requests required for the intended workflow, not the whole
   collection indiscriminately.

The collection's direct-model smoke test can send a billable request and does
not establish a verified TIP Gateway session. Source ingestion, analysis, memory
creation, and cancellation are operations with side effects. Do not run these
against another user's backend or a production target without authorization.

## Variables

The collection defines these variable names; their values are local configuration,
not defaults to copy blindly:

| Category | Variables |
| --- | --- |
| Local API and tasks | `baseUrl`, `taskId`, `repoId`, `memoryId`. |
| Repository scope | `repoUrl`, `branch`, `selectedPath`, `filePath`, `focus`. |
| Analysis bookkeeping | `indexedFileCount`, `analyzedFileCount`, `analysisBatchCount`, `analysisBatchConcurrency`. |
| Direct model smoke test | `gatewayBaseUrl`, `model`, `AppConsumerKey`, `AppConsumerSecret`. |

Keep secrets in your approved local secret/environment mechanism. Never commit
them into the collection, scripts, example bodies, screenshots, or exported
environments. Do not share token values in chat. Do not use global variable
values for credentials that may synchronize unexpectedly.

## Normal Analysis Sequence

1. Read health, configuration, and model profiles.
2. Connect AI Gateway using the main TIP connection endpoint.
3. Choose authorized local files or a repository scope. For repository indexing,
   poll the returned task before assuming the index exists.
4. Submit multipart analysis with an `options` JSON part and the applicable file
   groups. Select your own files rather than relying on exported local paths.
5. Poll the returned `task_id` until it reaches `success`, `failed`, or `cancelled`.
6. Download artifacts only after success. A failed task does not have a usable
   report simply because a task ID was created.

For current Jira and qTest workflows, use the
[Jira API reference](../README.md#jira-story-backend) and
[qTest upload reference](../README.md#limited-permission-api-import). The collection
is not a complete mirror of newer connection and review controls in the frontend.

## Current Service Boundaries

- Jira is read-only supporting evidence. Connect the account, then fetch selected
  issue keys through `/api/v1/connections/jira/evidence`.
- qTest receives reviewed generated requirements. Connecting or resolving a module
  does not upload anything. Upload requires the confirmed report workflow and uses
  the backend's project-bound session.
- A server restart clears service credentials. Reconnect before expecting a saved
  task or collection variable to provide authorization.
- Local loopback restrictions and configured service URLs remain enforced. Do not
  disable TLS validation or follow authentication redirects with API tokens.

## Validation and Troubleshooting

The collection was structurally parsed while these docs were written; requests
were not executed against live external accounts. JSON validity does not prove
that an example is current or that the account has the required permissions.

| Symptom | Action |
| --- | --- |
| `401` or session-required message from TIP | Verify the appropriate service connection in TIP. A direct Gateway call is not a TIP login. |
| `422 Invalid request fields` | Compare the body, multipart names, and options with current OpenAPI. |
| Task returned `202` but no report | Poll the task and inspect its terminal status/error. |
| Artifact endpoint returns `409` | The report is not ready or failed validation. Do not bypass the quality gate. |
| Jira/qTest upstream access error | Check the configured instance, account permissions, identifiers, and API version. |
| Partial qTest upload | Inspect confirmed IDs and the remote project before retrying. Do not clear the duplicate ledger. |
| Example references a missing local file | Select an authorized file on your machine; exported machine paths are not portable. |