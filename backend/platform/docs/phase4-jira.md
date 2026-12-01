# Phase 4: Read-Only Jira

Run the existing installation command and `alembic upgrade head`. This phase adds
`0005_jira` after the analysis/requirements migration. `pytest -q -m "not sqlserver"`
uses only mock HTTP and isolated databases; it does not require Jira credentials.

## Explicit Mock Mode

With `JIRA_ENABLED=false`, the adapter is an offline mock. Connectivity reports
`mode=mock`, `connected=false`, and "Mock Jira API linked". The sample project is
`MOCK`; its four synthetic items cover Epic, Story, Requirement, and Task. These
are sample artifacts, not statements about your application or an actual Jira site.

To switch to live Jira, supply `JIRA_ENABLED=true` and an authentication method
through backend configuration. The configured base URL defaults to
`https://enterprise-jira.onefiserv.net` and can be overridden with `JIRA_BASE_URL`.
For bearer authentication set `JIRA_AUTH_TYPE=bearer_token` and provide
`JIRA_BEARER_TOKEN` through the approved secret mechanism or the backend process
environment. The existing `JIRA_AUTH_TYPE=service_account` mode uses
`JIRA_SERVICE_ACCOUNT_USERNAME` and `JIRA_SERVICE_ACCOUNT_TOKEN` for Basic auth.
Never store a real token in source control, frontend code, or documentation.
The account/token must have read access. No create/update/delete Jira issue API is
exposed. POST to Jira's enhanced search endpoint is a read operation.

## Jira Server and Cloud API Selection

The enterprise host above uses Jira Server REST API v2, not Jira Cloud v3.
Use the following non-secret settings for its normal backend runtime:

```text
JIRA_ENABLED=true
JIRA_BASE_URL=https://enterprise-jira.onefiserv.net
JIRA_API_VERSION=2
JIRA_AUTH_TYPE=bearer_token
JIRA_EPIC_ISSUE_TYPE_ID=10000
```

Supply `JIRA_BEARER_TOKEN` separately through the approved secret mechanism or
backend process environment, then restart the normal backend. Do not put the
token into Python files or this guide. The mock demo deliberately disables live
Jira, even when these environment variables are present.

This Jira instance names issue type `10000` "Feature". The explicitly approved
`JIRA_EPIC_ISSUE_TYPE_ID=10000` mapping presents it as Epic in TIP and uses its
stable ID in Epic searches. It applies to project issue-type lists and normalized
issues. The setting defaults to empty: other deployments retain name-based
matching, and unrelated Feature types are not automatically treated as Epics.

`JIRA_API_VERSION=3` remains the default for compatibility with existing Cloud
configurations. API version and authentication are independent settings. Version
2 uses `/rest/api/2/search` with `startAt`/`total` pagination, `/rest/api/2/project`
with local sorted pagination, and issue types from the selected project. Version
3 retains enhanced `/rest/api/3/search/jql` and its `nextPageToken`. Both modes
retain HTTPS verification, bounded responses, and disabled redirects; a login
redirect is not a successful connection.

## API Flow

Paths below use `/api/v1`; all responses use TIP envelopes and request IDs.

1. `POST /integrations/jira/test-connection` checks the current provider.
2. `GET /integrations/jira/projects?page=1&page_size=20` lists projects.
3. `GET /integrations/jira/projects/MOCK/issue-types` lists supported issue types.
4. `POST /projects/{tip_project_id}/jira/sync` with `{"project_key":"MOCK"}`
   starts a persisted job and returns `202` with `run_id` and `job`.
5. Poll `GET /jobs/{job_id}`. Read normalized data using
   `GET /projects/{tip_project_id}/jira/issues` and
   `GET /projects/{tip_project_id}/jira/issues/MOCK-1`.
6. Inspect `GET /projects/{tip_project_id}/jira/sync-runs` for mode, counts, and
   safe partial-sync errors.

`POST /projects/{tip_project_id}/jira/search` uses the same asynchronous,
locally-normalizing workflow. Its input accepts a project key, supported issue
types, optional text, and UTC `updated_since`. It never accepts raw arbitrary JQL.
The backend builds quoted, controlled JQL and retrieves only configured fields.
Use the optional UUID `Idempotency-Key` for retries of the same operation.

For live Epic/Story retrieval, replace `MOCK` with an accessible Jira project key
and send `{"project_key":"YOUR_PROJECT_KEY","issue_types":["Epic","Story"]}`.
The default also includes Requirement and Task; explicitly selecting types avoids
requesting a type that your Jira instance does not define.

Local issues support pagination, issue type/project-key/title filtering, and
allowlisted key/summary/sync-time sorting. Repeated syncs update timestamps without
changing content versions when normalized content is unchanged. Relationships
include parent keys, known children, links, labels, and components.

## Field Mapping and Limits

Standard summary/description fields default to their Jira names. Configure custom
fields explicitly through `JIRA_ACCEPTANCE_CRITERIA_FIELD`,
`JIRA_REQUIREMENT_TYPE_FIELD`, `JIRA_EXTERNAL_TEST_CASE_FIELD`,
`JIRA_BUSINESS_PRIORITY_FIELD`, and `JIRA_COMPONENT_FIELD`. No actual custom field
IDs are invented. Atlassian Document Format descriptions are converted to bounded
plain text and known secret patterns are redacted before local persistence.

`JIRA_REQUEST_TIMEOUT_SECONDS=30`, `JIRA_MAX_RESULTS_PER_REQUEST=100`,
`JIRA_MAX_RETRIES=2`, and `JIRA_MAX_PAGES=20` bound work. Cloud search pagination
uses provider page tokens; Server search uses offsets across all returned items,
including rejected items. Repeated tokens, nonadvancing offsets, invalid responses,
and exhausted page budgets fail safely. Retry-After is respected within a bounded
wait; long provider waits return an actionable rate-limit error instead of hanging
the API.

401, 403, 404, 429, 5xx, invalid requests/responses, and network failures have
distinct safe error codes. Raw upstream errors, account credentials, and
authorization headers are never returned. If a later page fails, previous pages
remain locally available and the job is PARTIALLY_SUCCEEDED, not falsely complete.

Live Jira verification remains separate from the mock tests and requires your
approved endpoint/account. Jira writes remain out of scope; enterprise end-user
identity is separate from this provider credential. No fake successful live
connection is reported.