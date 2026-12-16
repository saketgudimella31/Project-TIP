# Project TIP

Quality Engineering Studio is a local, single-user workspace for turning authorized
source code and supporting evidence into reviewable requirements. It combines a
React frontend, a FastAPI backend, local retrieval/graph services, and optional
project/review/traceability workflows from the imported platform backend.

Generated requirements are evidence-derived drafts. They require human review;
generation does not execute the supplied application, prove implementation, or
grant approval in an external test-management system.

## Documentation

| Guide | Contents |
| --- | --- |
| [Frontend README](frontend/README.md) | UI setup, routes, wizard, service placement, tests, and design conventions. |
| [Backend README](backend/README.md) | Installation, environment settings, API groups, pipeline, storage, and troubleshooting. |
| [Platform integration](backend/PLATFORM_INTEGRATION.md) | Optional mounting, separate configuration/database, migrations, and verification. |
| [Imported platform README](backend/platform/README.md) | Full retained platform feature and standalone-reference documentation. |
| [Codebase RAG README](src/codebase_rag/README.md) | Retrieval/graph package, local web/MCP entry points, configuration, and limitations. |
| [Postman README](postman/README.md) | API example collection, variable handling, safe request sequences, and limitations. |
| [qTest change log](QTEST_CHANGELOG.md) | Detailed qTest implementation/change notes. |

This root guide contains the integrated setup and detailed model/qTest behavior.
The focused guides cover their own component; they do not imply that every
retained legacy adapter is enabled in the normal local application.

## Repository Layout

```text
frontend/                 React UI, Vite, shared components, and Vitest tests
backend/tip/              Main FastAPI application and analysis pipeline
backend/tests/            Core HTTP, workflow, security, and export tests
backend/platform/         Optional imported API, SQL models, migrations, and tests
src/codebase_rag/          Local knowledge, graph, memory, and MCP package
postman/                  Reference API collection and historical scripts
backend/data/ and data/   Local runtime data; actual location follows TIP_DATA_DIR
```

The root Node package contains supporting dependencies, not the frontend run
scripts. Use [frontend/package.json](frontend/package.json) for UI commands and
[backend/pyproject.toml](backend/pyproject.toml) for Python dependencies. Historical
alternative package/index/collection files are not replacement entry points.

## Architecture

```mermaid
flowchart LR
	UI["React frontend"] --> API["TIP /api/v1"]
	API --> DB[("Local SQLite")]
	API --> RAG["Codebase RAG and graph"]
	API --> Gateway["Configured AI Gateway"]
	Jira["Configured Jira"] -->|"read-only evidence"| API
	API -->|"reviewed requirements"| QTest["Configured qTest"]
	MCP["Optional local MCP client"] --> API
	API -->|"optional mount"| Platform["Platform /platform/api/v1"]
	Platform --> SQL[("Separate SQL Server")]
```

The platform mount is opt-in and does not replace TIP's existing APIs or SQLite
records. Normal UI service sessions are not copied into platform configuration.

## Local Setup

The combined backend requires Python 3.12 or newer. The additional platform
workflows are integrated as an optional mounted API; see
[backend/PLATFORM_INTEGRATION.md](backend/PLATFORM_INTEGRATION.md) for installation,
database configuration, migration, and offline verification commands.

TIP is a single-user, loopback-only workspace. SQLite is the default graph backend;
Kuzu is optional and is not required for normal operation. Keep
`TIP_GRAPH_BACKEND=sqlite` unless you explicitly install the backend's `graph` extra.

Prerequisites are Python 3.12+, Node.js 22.12+, npm, and Git for repository inputs.
For a new checkout on Windows Git Bash, run from the project root. Skip environment
creation if you already have the intended environment:

```sh
python --version
node --version
python -m venv .venv
./.venv/Scripts/python.exe -m pip install --upgrade pip
./.venv/Scripts/python.exe -m pip install -e "./backend[platform,platform-test,test]"
npm --prefix frontend ci
```

The platform extras support the combined test suite; installing them does not
enable the platform mount or provision SQL Server. Use the same interpreter for
installation, tests, and the server. On Linux/macOS, substitute `.venv/bin/python`
for the Windows interpreter path.

Configure the backend's service URLs and limits through local environment
settings before connecting. Do not commit credentials. Start the backend in one
terminal, from the project root:

```sh
cd backend
../.venv/Scripts/python.exe -m uvicorn tip.app:create_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal at the project root:

```sh
npm --prefix frontend run dev -- --port 3001
```

Open `http://127.0.0.1:3001/`. API documentation is at
`http://127.0.0.1:8000/docs`. The frontend proxies `/api` to the local backend on
port 8000. The Vite configuration defaults to port 3000; the command above
explicitly selects the commonly used local port 3001.

Do not start competing servers on occupied ports or stop another user's process.
The backend defaults to `./data` relative to its working directory: the command
above uses `backend/data`. Configure `TIP_DATA_DIR` explicitly if another directory
is intended. Existing root and backend data directories must not be deleted or
silently treated as interchangeable. Restarting the backend clears service sessions.

## Connections and Models

New analyses now pass through exact candidate cleanup and document-wide semantic
consolidation before final FR/TR IDs, traceability, and exports are built. Both
backend generation paths share the human-readable requirement prompt and text
sanitizer. Word, canonical JSON, and qTest XLSX use the same final requirements;
Word uses consolidated summaries and review items rather than raw batch notes.
Candidate mappings and processing notes remain in separate consolidation audit
metadata. If only review-source references are missing, repeated, or unknown,
TIP makes at most two review-only correction requests using the supplied notes
and final scope. It does not regenerate valid requirements, silently drop notes,
or renumber references. Corrections use the selected model's budgets, count toward
model requests, and check cancellation before each request. Corrected reference
mappings and the correction count remain in audit metadata, not report prose.
Invalid or over-budget consolidation still fails without publishing a report.
Existing saved reports are unchanged and must be regenerated to use these fixes.

The output hierarchy permits one parent-child level. If a model adds an empty
`childRequirements: []` field to a leaf child, the backend removes only that empty
field from a copy of the response, preserving child content and evidence. Nonempty
or malformed nested content is not discarded; it must pass the normal correction
and validation path. Mechanical normalization notices remain in audit metadata.

For the edited file set, implementation notes, and recorded test results, see the
[qTest change log](QTEST_CHANGELOG.md).

Configure service URLs on the backend using `TIP_GATEWAY_URL` (the complete
completion endpoint) and `TIP_QTEST_BASE_URL`. Jira uses the preconfigured
enterprise server; `TIP_JIRA_BASE_URL` is an optional administrator override. HTTPS is
required except for loopback test services. URLs must not contain credentials,
query strings, or fragments. Never commit credentials or enter them in chat.

Keep `TIP_REQUIRE_CONNECTION_SESSIONS=true` (the default). Connection forms verify
credentials before retaining them in backend process memory. AI Gateway connects
on the Start Analysis page, Jira connects in supporting evidence, and qTest connects in
wizard Step 4 after generation. The Start Analysis page does not show qTest authentication
or destination controls. Status responses
contain only connection flags, the qTest project/module IDs and connection revision, and the configured Jira
authentication method. Verified Gateway values remain masked in volatile UI
memory while navigating, and clear on browser reload or reported disconnection.
They are not fetched back from the backend. Jira and qTest password fields are
cleared after submitting verification; credentials are never saved to browser
storage, query-cache data, SQLite, or task metadata.
Disconnect and backend shutdown clear retained sessions. An operation already
in flight can finish using its private settings snapshot; disconnect prevents
new operations and invalidates unfinished connection checks.

After connecting qTest, the requirements wizard's **Target application** input
offers searchable application-name suggestions. Select the full label to retain
the exact qTest name in the analysis and workbook. The adjacent refresh button
reloads the catalog; manual entry remains available if qTest is not connected or
the lookup fails.

`GET /api/v1/connections/qtest/applications?project_id=232` uses the saved backend
session to read the project's requirement field definitions. It selects only the
exact `Application` field with `is_active: true`, not `Application (unused)`, then
uses its inline `allowed_values` when present. Otherwise it reads every page of
the supplied `allowed-values` link after checking its origin, endpoint path, and
project scope. It never substitutes a project field ID into an assumed global
field URL. Only named options with `is_active: true` are returned. Field IDs are
discovered, not hardcoded. Duplicate active names are shown once (ignoring case
and surrounding whitespace), keeping an original label. If duplicate names have
different option IDs, the catalog returns `value: null` rather than choosing an ID.
The picker selects the name only; upload validation still rejects ambiguous field
mappings. Failed pages and repeated pagination produce an error instead of a
partial catalog. This lookup creates no requirements.
Names are cached in frontend memory for one minute per connected project/session
and discarded when unused; no token or application catalog is persisted to browser
storage or SQLite. Upload-time validation still applies.

The Start Analysis page remains available for connection setup. All other frontend tabs and
direct page URLs require a freshly checked, verified AI Gateway connection.
Pending or failed initial checks keep navigation locked; disconnects or failed
status refreshes return protected pages to Start Analysis. qTest and Jira connections
remain optional for navigation. This is a frontend workflow gate, not a separate
user login system or a replacement for backend authorization.

The interface uses the same full-width shell, page headings, underlined navigation,
and status styling across Start Analysis, Requirements, Tasks, and Metrics, in that order.
Source Sans 3 is bundled locally; the browser does not request fonts from an external service.
The Start Analysis page uses large credential fields and a clear Continue action after verification.
Application and model settings share a compact two-column desktop layout. The
draft-memory field is not exposed in the wizard, and the first step has no Back
button. Source code and supporting evidence use equally sized panels and show
active file-count, combined-size, supporting-file, and ZIP limits.
Jira credentials and issue-key fetching open in a modal from Jira stories.
Shared colors, spacing, and keyboard focus are defined in
[frontend/src/styles.css](frontend/src/styles.css). Body text is 18px, standard
labels and controls are 16px, and secondary text is at least 14px. The workflow is:

1. **Application and model**: choose the application, scope, model, and optional model overrides.
2. **Source and supporting evidence**: add source code and supporting files.
	Under **Jira stories**, choose **Local upload** for JSON/TXT/MD files or
	**Jira account** to open the connection popup and fetch selected issue keys. Design documents
	and existing-requirement uploads remain available in either mode. Selected and
	fetched story files are retained when switching modes and can be cleared.
   A default analysis prompt is already provided; optional instructions add guidance.
3. **Review and generate**: check all inputs and confirm the warning before submitting.
   Input steps 1-3 are locked for the submitted run and cannot be revisited.
   A separate `/requirements?task=...` page shows progress, errors, report counts,
   and DOCX/JSON/XLSX/ZIP downloads.
4. **Upload to qTest (optional)**: unlocks only after generation succeeds.
   Use the fourth progress tab or **Continue to qTest upload** to enter this
   dedicated step, opt in, select or create a destination module, review the
   report, and upload. Downloads do not require entering this step.

**Tasks** searches saved history by readable task name, application, repository,
or ID. The paginated table shows status, output, errors, and result/download
actions. Summary counts cover all tasks, not just the displayed page.

Jira is an evidence source; qTest is the destination for reviewed generated
requirements. Fetching Jira evidence never writes to either service. The
`POST /api/v1/connections/jira/evidence` endpoint accepts 1-20 issue keys, uses the
verified in-memory Jira session, and returns files compatible with story uploads.
It preserves the source metadata, enforces input limits, rejects session changes,
and returns `Cache-Control: no-store`. Credentials are not included in the files.
Restart the backend to load new routes, then reconnect the required services.

- AI Gateway verifies access with a small JSON completion, which may incur a charge.
- qTest requires a positive numeric project ID and API token. Verification reads
	`/api/v3/projects/{project_id}` and confirms the returned project ID. It does
	not read field settings, upload requirements, or verify creation permissions.
	After opting into qTest upload, the analysis results page includes a form with
	project ID and token fields. Verification and disconnection are grouped together;
	a separate upload-destination section lists existing modules and the project root.
	**Create module** asks for a name and optional parent, then explicitly creates and
	selects the folder using the connected account's permissions. It does not upload requirements.
	The old URL field and resolver button are not shown.
	Destination editing is enabled only for a verified connection. Verification clears
	the token without hiding the form. Account and destination values come from the verified session,
	and server URLs come from backend configuration, never customer-specific UI constants.
	The selected module is retained with the session. API import also
	permits the Requirements root as the destination.
	After generation, review the report and choose **Upload to qTest** to
	create requirements using the saved token and project/module. Confirm the
	destination before the request is sent. The confirmation explicitly permits
	omitting unmatched/read-only TIP metadata from qTest, retaining it in the workbook. When field definitions
	are available, core qTest fields and dropdown values are validated before creation.
	If settings return HTTP 403, confirmation permits the observed-field fallback
	described below: core fields use exact observed option values; Description contains
	only the Excel Description cell, without appended column values. Confirmed records, duplicates from
	previous TIP imports, and partial/uncertain results are reported separately.
	Confirmed uploaded requirements link directly to their qTest records.
	Unsaved or in-progress connection/destination changes block review and upload.
	There are no automatic upload retries or browser-automation calls.
	The workbook remains available for download. Imports performed outside TIP
	are not automatically recorded in TIP's duplicate ledger.
	Browser SSO is separate from TIP's API token.
	Blank Vera approval fields
	remain unset: reviewing or importing a report does not grant Vera approval.
	Populated Vera workflow fields, existing qTest IDs, or attachment values are
	blocked because they require their separate authorized workflows.
	The direct JSON upload API reads field IDs and allowed values at upload time,
	unless approved project definitions are explicitly supplied.
	For populated fields with linked allowed values, upload preflight uses the
	validated metadata link and reads all pages before creating any requirement.
	It sends resolved option codes, not dropdown labels. Application options must
	have `is_active: true`; ambiguous codes, malformed options, unsafe links, and
	failed or repeated pages block the upload rather than guessing a value.
	Multi-select fields use an array-encoded `field_value` (for example, `"[71]"`
	for one numeric option), while single-select fields retain scalar option codes.
	HTTP 403 from
	`/api/v3/projects/{project_id}/settings/requirements/fields` blocks full-field mapping
	but can use the explicitly approved observed-field fallback;
	it does not establish whether creation is permitted.
	The backend's optional API mapping support is documented below.
	TIP never guesses field IDs or silently omits unmapped worksheet columns.
	Project login alone does not prove mapping access or creation permissions.
	The backend's `GET /api/v1/connections/qtest/access?project_id={project_id}`
	diagnostic performs read-only token, project,
	project-permissions, and requirement-field checks with the saved session. It
	reports only endpoint paths, HTTP statuses, and response formats, never tokens
	or upstream response bodies. It does not follow redirects or attempt creation.
	Successful checks do not guarantee that every worksheet field can be mapped or
	that requirement creation is permitted. After a backend restart, reconnect qTest
	on the results page before checking access or uploading requirements.
	HTTP 401 means qTest rejected credentials or project access.
	Failed or uncertain uploads are never represented as successful; confirmed
	earlier records are reported separately to avoid duplicate uploads and are not
	updated on retry. API responses retain total, newly created, previously uploaded,
	and remaining requirement counts. The frontend shows upload status and relevant
	warnings, not record-ID tables or count breakdowns. Older reports without a saved XLSX must be regenerated.
- Jira verifies `/rest/api/{version}/myself`. Set `TIP_JIRA_AUTH_METHOD` to `basic`
	for the account login/token, `bearer` for PAT, or `auto` to select Basic when
	a login is supplied and Bearer when it is blank. Jira Cloud Basic authentication
	requires the account email; a Server/Data Center username must be a login name,
	not a display name. `TIP_JIRA_API_VERSION` supports `2` or `3`. Issue imports reuse
	the verified session; uploaded story evidence does not require a Jira connection.

### Jira Story Backend

The supporting-evidence UI uses the existing TIP backend, not a separate Jira server:

| Endpoint | Request | Result |
| --- | --- | --- |
| `POST /api/v1/connections/jira` | `email` (service-account login), `token`, optional `auth_method` (`bearer` or `basic`) | Verifies the identity and retains credentials and their authentication mode in process memory only. Server overrides are rejected. |
| `POST /api/v1/connections/jira/evidence` | `issue_keys` array | Returns `files` containing a name and JSON content compatible with story uploads. |
| `DELETE /api/v1/connections/jira` | No credentials | Clears the Jira session and invalidates in-flight fetch results. |
| `GET /api/v1/connections` | No credentials | Returns configuration and connection flags, never tokens. |

The Jira server defaults to `https://enterprise-jira.onefiserv.net`, API v2,
with Bearer authentication. An unset or blank legacy `TIP_JIRA_BASE_URL` uses
this default. The popup asks only for the service-account name and token;
the server is shown as read-only text, with no URL or deployment selector.
Administrators can still configure another endpoint/API version through
`TIP_JIRA_BASE_URL` and `TIP_JIRA_API_VERSION`, but requests cannot override them.

The existing `email` request field accepts a service-account login name. PATs
may be supplied raw or with a `Bearer ` prefix. Supplying a name does not
change Bearer authentication to Basic. The UI sends an explicit `auth_method`;
under legacy `auto` it selects Bearer, while explicit administrator Basic
configuration remains supported. Verification and issue reads reuse the same
mode. Verification does not imply access to every issue, and HTTP 403 does not
trigger a fallback to Basic authentication. Restart the backend after settings
changes and reconnect; credentials remain only in process memory.

Fetch requests accept 1-20 issue keys, each at most 100 characters. Keys are
normalized to uppercase and deduplicated. Descriptions and a configured
`TIP_JIRA_ACCEPTANCE_FIELD` are converted from Jira rich text; source priority,
status, labels, and components are preserved in the exported evidence. No Jira
issues are created or changed. A later issue failure returns no partial file list.

Invalid request shapes return `422`; a missing verified session returns `400`;
session changes return `409`; combined evidence limits return `413`; upstream or
malformed-story failures return `502`; network timeouts return `504`. Upstream
`401`, `403`, `404`, and `429` responses include a safe explanation without the
upstream body or credentials. Inactive identities are rejected, redirects are not
followed, and evidence responses use `Cache-Control: no-store`.

### Limited-Permission API Import

A successful Create Requirement request does not imply permission to manage site
fields. The report's API import can continue after a field-settings **403** when
the creation confirmation explicitly approves observed-field mapping. API clients
send `omit_unmapped: true` and `allow_observed_fields: true` to match the report button;
the fallback is disabled by default for callers that have not approved it.
`omit_unmapped` and `preserve_unmapped` cannot both be true. Older API clients may
explicitly use `preserve_unmapped: true` instead to retain the original behavior of
appending unmapped workbook values to Description.

When a module is selected, TIP first verifies its numeric ID with the project's
module endpoint. An inaccessible, missing, or mismatched module stops the fallback
before any POST; it never silently switches the destination to the project root.
Use the folder's API ID, not a requirement ID or an `MD-#` display number.

TIP reads all available requirements from the selected project, across folders, to
discover unambiguous field IDs and exact display-label/API-value pairs. It requests
100 records per page until qTest returns a shorter or empty final page, with no
fixed record or page limit. The entire scan finishes before any requirements are
created; a failed or repeated page stops the upload rather than using incomplete
mappings. Large projects can take longer. This scans records accessible to the
connected token in that project, not other projects or the full Application dropdown.
It assigns the
workbook's Status, Priority, Type, Application, and Testable, plus Name and
Description. It never substitutes Draft for New, invents option IDs, or copies
another record's content. An Application containing only an APM number must match
one observed application label; a supplied APM/name pair must match the full label
(ignoring case and spacing around the separator). Serialized selection values are
retained as returned by qTest. Missing or ambiguous mappings stop the entire batch
before any POST, including when only a later row has an unsupported value.
Unspecified Priority is left unassigned, matching the workbook's blank value; TIP
does not choose a replacement. An all-blank Priority column needs no field/option
mapping. The result warns about omitted priorities: qTest may apply a default or
reject the import if its project rules require Priority.

Description contains only the Excel Description cell, with HTML escaping and line
break rendering to preserve its text and special characters. No TIP metadata or
values from other columns are appended by the report upload. Separately mapped fields
remain assigned; unmapped values remain in the saved workbook only. Sprint and Project Details
are not required by this fallback and are left unassigned as separate qTest fields.
Observed values do not prove field writability, option activity, or the complete
required-field schema: qTest can still reject additional mandatory fields. Approved
field definitions or field-settings access are needed for full-schema validation.
The saved XLSX is not changed. No browser automation is involved.

The older API-only `allow_project_defaults: true` option remains available with
`preserve_unmapped: true`, but cannot be combined with `allow_observed_fields`.
It sends only Name and Description and relies on qTest defaults for other fields;
it cannot satisfy mandatory fields without defaults. The report button no longer
selects that mode.

After every fallback POST, TIP reads back the returned requirement ID and checks
its Name, Description text, mapped field values, and configured module before confirming completion.
Denied creates are reported as failures. A timeout or unverifiable saved record
remains pending in the duplicate ledger and blocks blind retries; inspect the
record in qTest before reconciliation. Result warnings identify fallback use.
Runtime logs include `requirement_field_discovery` and `requirement_verify` events
without logging requirement bodies or credentials.

The supplied Postman result confirms one real requirement was created. Local
mocked regression tests cover the fallback, but a complete live TIP workbook
import has not yet been verified. No live records were created while implementing
this change.

### qTest Runtime Logs

qTest API runtime diagnostics are written as JSON lines to `logs/qtest.log` under
`TIP_DATA_DIR` (default `./data`, relative to the backend working directory).
For a backend launched from the workspace root, the default output is
`data/logs/qtest.log`; launching from `backend` instead uses
`backend/data/logs/qtest.log`. Each file rotates at 2 MB with three backups.
The log is created on the first logged request. Runtime logs are ignored by Git.

To capture a field-lookup 403, load the updated backend, reconnect qTest, and request
`GET /api/v1/connections/qtest/access?project_id={project_id}` with the saved TIP
session and connected project ID. The simplified report no longer has an access-check
button. This diagnostic is read-only and logs token status, project access, selected
permission flags, and field lookup.
Do not submit an import merely to collect the access diagnostics.

Entries include a UTC timestamp, local request correlation ID, operation, project
ID, HTTP method, host/path, status, response format, and elapsed milliseconds.
API-upload entries also include the TIP task ID. The permissions response records
only boolean `requirement.view`, `requirement.create`, `requirement.import`, and
`project_setting.manage` flags when provided by qTest. Error responses may record
an allowlisted category indicating permission, authentication, or policy/proxy
wording; this is a diagnostic hint, not proof of the denial's cause. A 403 alone
does not identify which role or proxy rule must change.

Tokens, cookies, authorization headers, query strings, workbook contents, raw
response bodies, and exception messages are not logged. The JSON log is dedicated
to TIP's qTest API requests, not general application or browser-driver logging.
Share relevant sanitized entries with the qTest owner to investigate access.

### Optional Browser Automation API

This optional backend-only workflow drives qTest's Classic Import Requirement Wizard.
It is not exposed in the report UI, which provides manual Excel import instead.
It does not remove the HTTP 403 from the public field-settings API. It uses the
user's separately authenticated browser session and discovers the wizard's mapping
targets instead. There are no hardcoded project IDs, module IDs, or field IDs.

Install the backend extra from the workspace root with
`python -m pip install --no-user -e "./backend[browser]"` using the backend virtual environment.
When already in the `backend` directory, use `python -m pip install --no-user -e ".[browser]"`.
Windows requires Microsoft Edge with browser automation allowed. TIP prefers the
installed Node runtime on Windows; an explicit `PLAYWRIGHT_NODEJS_PATH` is respected.
Other platforms require `python -m playwright install chromium` and a desktop display.
The backend must run on the user's desktop: this does not control a browser on a
remote user's machine. Do not disable corporate browser or endpoint policies.
If Edge reports "DevTools remote debugging is disallowed by the system admin",
TIP explicitly reports the policy block and stops without attempting an import.
Changing the qTest project/module or restarting TIP cannot remove that restriction.
Use manual Excel import or an IT-approved automation environment.

API clients must connect qTest with the intended project and the module's numeric
URL ID. Open the dedicated browser with `POST /api/v1/connections/qtest/browser`
and complete sign-in there before explicitly confirming a native-upload request.
The API requires confirmation to preserve unmapped metadata in Description.
Those values are not separate custom fields.

TIP reads the live module's `MD-#` and name, prepares an import-only XLSX with the
correct sheet name, maps every populated supported field, and validates mandatory
mappings. The original artifact stays unchanged. Existing qTest IDs, attachments,
and populated Vera workflow values remain blocked. Extra worksheets are excluded.
Notification emails are unchecked. Import results are marked successful only after
qTest shows completion and the expected new record IDs are found in the selected
module. Matching names and previous or uncertain attempts block duplicate imports.
Native and API imports share the import ledger; manually completed imports outside
TIP are not automatically reconciled. An interrupted submission stays pending and
requires checking qTest before any retry. Disconnect closes the dedicated browser
after any in-flight browser operation, and backend shutdown closes it as well.

Verification limitation: mapping, endpoint, and import-ledger tests pass locally,
but the managed Edge browser currently fails to launch on this development machine.
The local browser interaction test is skipped for that condition. A successful live
native import has not been verified; browser launch and the current qTest UI must be
validated in an approved desktop environment before relying on this workflow.

### qTest API Field Mappings

The report's API-import section accepts an optional **Field mapping JSON** file
under **Administrator-provided field mapping**. The file must be a JSON object
no larger than 1 MB; selecting or removing it clears the report-review checkbox.
It stays only in component memory for the current report/destination, is sent
with the confirmed upload, and is not saved or used for other reports.
Use it only when your qTest administrator provides complete, approved, current requirement field
definitions from the same qTest instance and project, for example a previously saved
successful field-settings response. Excel column headers are labels, not API field IDs;
the generated workbook alone cannot supply the missing IDs, allowed values, or required flags.
Site-wide field definitions are not a substitute for project-specific definitions.

Wrap the complete field-definition array in this JSON structure (the empty array below
is a placeholder and will be rejected):

```json
{
	"server_url": "https://your-qtest-instance.example",
	"project_id": 232,
	"object_type": "requirements",
	"fields": []
}
```

Each field needs its real positive integer `id`, exact `label`, boolean `required`,
`is_active`, and `constrained` flags, and an `allowed_values` array. Free-text fields
use an empty array. Dropdown entries need the actual `label` and API `value`, with
`is_active` if applicable. Preserve `read_only`, `is_read_only`, and `default_value`
when present. Do not invent IDs, infer required flags from an example requirement,
or include tokens in the file. TIP validates structure and workbook coverage;
it cannot independently verify that supplied definitions are complete or current.

For API clients, include the object as `field_mapping` in the JSON body of
`POST /api/v1/tasks/{task_id}/qtest-upload`, alongside `project_id` and
`confirmed: true`, after reviewing the report and supplied mappings.
The backend checks the server/project binding and populated worksheet values
before creating anything, then uses the verified Gateway session to call the documented
Create Requirement API. qTest still enforces your actual creation permissions.
Mappings are sent only with that import request; TIP does not persist the mapping file.
Normal duplicate protection, partial-result reporting, and Vera restrictions remain.

API clients may also explicitly set `preserve_unmapped: true`. The report UI sends
this flag only after its creation confirmation, which explains the preservation.
Only TIP metadata columns are eligible: Requirement ID, Parent Requirement ID,
Requirement Level, Evidence Status, Source Reference, Implementation Verified,
and Review Required. Their values are appended to the editable Description when
the project has no corresponding active editable field. If such a custom field
does exist, the value is mapped normally. API results list preserved metadata in
`warnings`; the UI shows those notices. The original workbook remains unchanged.
With full field mapping, missing required business fields, invalid dropdown values, read-only business
fields, attachments, and populated Vera workflow values still block import.

qTest generates the system requirement identifiers; TIP never supplies a top-level
`id` or `pid` to the Create Requirement API. The workbook's Requirement ID is a
local TIP reference. If the project exposes that label as a read-only/generated
field, preservation mode retains the TIP reference in Description instead of
attempting to set the qTest identifier. Required read-only fields without a
supplied value are left for qTest to populate.

Workbook priorities support the confirmed display labels Must have, Should have,
Nice to Have, Low, Medium, and High without translating them into each other.
Generated rows use Status = New, Type = Functional or Non-functional, and
Testable = Yes or No. Application uses the report's target application; Assigned
To, Target Release/Build, and Sprint remain blank unless configured. Text values
and special characters are preserved, with Description escaped for qTest HTML.
The API resolves field IDs and dropdown codes from authorized project definitions,
never from spreadsheet column positions or screenshot option order. These display
labels do not replace the actual definitions. Full-field import still requires
approved field access or administrator-provided mappings; the separately approved
project-default fallback preserves these values in Description instead.

The workbook retains its standard columns and the 16 supplied columns in order:
Requirement ID, Testable, Project Details, Sprint, Vera Id, Vera Approval Status,
Vera Pending Tasks, Vera Revision, Vera Approval Route, Vera Rejection Reason,
Parent Requirement ID, Requirement Level, Evidence Status, Source Reference,
Implementation Verified, Review Required.

The supplied gateway catalog is configured in `backend/tip/model_profiles.json`:
12 non-mock chat deployments, excluding the mock and embedding entries.
Deployment labels are selectable IDs and are sent in the completion request's
`model` field. The gateway's catalog `model` field is a family identifier, not
the routing identifier for this installation. Live synthetic checks reproduced
HTTP 500 with family identifiers such as `azure-openai-4o-mini` and passed with
deployment labels such as `azure-openai-4o-mini-east`. Keep the region/version
suffix; otherwise distinct deployments collapse to the same incorrect route.
The optional `request_model` mapping remains available for other gateways with
an explicitly verified different routing contract.
The supplied request ceiling is conservatively treated as the total context cap;
the input budget is that ceiling minus the supplied maximum response allowance.
These are configured request caps, not independently verified model capacities.
Temperature is disabled for this catalog because temperature support was not
specified. No live model access is implied by inclusion in the catalog.

Administrators can override it with `TIP_GATEWAY_MODELS` as a JSON array of profiles,
or `TIP_GATEWAY_MODELS_FILE` as a file path. An explicit empty model array disables
all models. The packaged file loads independently of the server working directory.
Every profile supplies `id`, `input_token_budget`, `output_token_reserve`,
`context_token_limit`, and `supports_temperature`. Use actual approved model IDs
and documented limits; TIP does not discover or invent models or capacity.
Input budget plus output reserve must not exceed the context limit. Optional
`temperature_min` and `temperature_max` default to 0 and 2. Set
`TIP_GATEWAY_TEMPERATURE` to an allowed shared default, or set a profile's
`temperature_default` to a verified model-specific value within its range.
The UI accepts decimal values (including values such as `0.375`) and displays
the effective default. Temperature is automatically
omitted when a profile sets `supports_temperature=false`.
Profiles may set `output_token_parameter` to `max_tokens` (the compatibility
default) or `max_completion_tokens`. The bundled `azure-openai-o3-mini` profile
uses `max_completion_tokens`, as required by Azure OpenAI reasoning-model Chat
Completions. This applies to analysis, correction, and connection-check requests
without changing the selected token cap. Custom gateway profiles must specify
the field their gateway accepts; TIP does not retry with a different field.
For the explicit single-model configuration below, use
`TIP_GATEWAY_OUTPUT_TOKEN_PARAMETER=max_completion_tokens` when required.
`TIP_GATEWAY_MODEL` selects the default profile when present in the list;
otherwise the first configured profile is used for verification and RAG queries.

Alternatively, a single legacy model profile is available only when all four
settings are explicitly provided: `TIP_GATEWAY_MODEL`,
`TIP_MODEL_INPUT_TOKEN_BUDGET`, `TIP_MODEL_OUTPUT_TOKEN_RESERVE`, and
`TIP_MODEL_CONTEXT_TOKEN_LIMIT`. Set `TIP_GATEWAY_MODELS_FILE` to an empty string
to disable the packaged catalog when no explicit profiles are configured.
Each requirements analysis selects exactly one model in wizard Step 1,
Application and model. Temperature and maximum output tokens are editable controls.
The wizard does not expose an Advanced settings section or a model-check button.
Request timeout, top-p, reasoning effort, and response verbosity use configured
backend defaults; API clients can still provide validated overrides.
The form displays effective backend
defaults returned by `/api/v1/models`; an omitted override uses that configured
default. Unknown upstream defaults are labelled Gateway default, not invented.
Maximum output tokens must be a positive integer no greater than the profile's
`output_token_reserve`; input and context limits remain read-only. These limits
apply per gateway request, not to the whole analysis: batches and retries may
increase total tokens and duration. Auxiliary JSON completions also retain
their existing 4,096-token cap.

Only enable capabilities after confirming the gateway accepts them for that
deployment. Profiles default to `supports_top_p=false`, with optional
`top_p_min`/`top_p_max` bounds (defaults 0/1). Set `reasoning_effort_options`
to the verified subset of `none`, `minimal`, `low`, `medium`, `high`, `xhigh`,
and `verbosity_options` to the verified subset of `low`, `medium`, `high`.
Both option lists default to empty. These capabilities remain disabled in the
supplied catalog until capabilities are configured; no model-name inference
is used. Enabled values are sent as `top_p`, `reasoning_effort`, and `verbosity`
alongside the existing gateway request fields. Optional administrator defaults
are `TIP_GATEWAY_TOP_P`, `TIP_GATEWAY_REASONING_EFFORT`,
`TIP_GATEWAY_VERBOSITY`, and `TIP_GATEWAY_TIMEOUT`.

Requests use task-local settings without changing another analysis or the
global configuration. Parameters not enabled by the selected profile are
omitted; explicit unavailable overrides are rejected unless the user enables
**Manual temperature override** in Step 1. This explicit per-analysis opt-in
(`allow_unverified_parameters=true`) unlocks temperature without declaring it
supported by the gateway. API clients can also use this opt-in for top-p,
reasoning effort, and verbosity. Entered values
are sent to the gateway and may be rejected for that model or parameter
combination. Range, enum, timeout, token-cap, and authentication checks still
apply. Enabling the switch alone does not send unverified defaults.
Turning it off clears an unverified temperature value. Switching models
clears the temperature/output-cap overrides and disables manual mode.
Reset model settings clears those overrides and manual mode, restoring
the displayed configured defaults. Step 3 reviews both the values and manual
mode before submission. No successful live gateway validation is implied.

Before sending, TIP checks that configured temperature, top-p, reasoning effort,
and verbosity exactly match the outgoing request; missing or changed values stop
the request locally. Structured gateway parameter errors identify the rejected
setting without exposing upstream response text. TIP does not remove rejected
parameters or retry them with defaults. Analysis requests use the selected output
cap; small auxiliary JSON calls retain their separate 4,096-token ceiling. The
selected timeout controls the HTTP client, not a model generation parameter.
These checks prove what TIP sends, not what an upstream gateway applies: HTTP 200
alone cannot establish that the provider honored each setting. Model support must
come from the gateway contract or provider-side evidence, not output style or a
model's own claim. No additional live validation calls are made automatically.

For gateway HTTP 500/501 failures, TIP reports the outgoing request model, a
structured error code when supplied, and a UUID gateway correlation ID when
available. Structured parameter rejections are recognized even on HTTP 5xx;
raw gateway response bodies and credentials are not logged or shown. If no
parameter is identified, the status alone cannot establish the cause. Give
these identifiers to the gateway administrator to check model routing, access,
request-field support, and upstream health. In particular, `azure-openai-4-east`
sends that exact deployment label, not `azure-openai-4`. A successful 5.2 request
does not validate other catalog models. The qTest audit log records qTest calls,
not AI gateway failures; check the failed task and backend console instead.

The Start Analysis page contains gateway credentials only; its connection check uses the
backend default model and does not select the model for analysis. Choose the
analysis model only in **Requirements wizard > Step 1: Application and model**, alongside
temperature and maximum output tokens. The diagnostic API
`POST /api/v1/connections/gateway/check` remains available, but is not exposed in
the wizard. It sends one synthetic JSON request using the existing verified
session and exact requested settings, without sending source files or creating
an analysis. It accepts the model-setting fields plus `confirmed: true` to
acknowledge the possible usage charge; source/evidence fields are rejected.
The check does not change saved credentials or the model used by another task.
A passing small request is not proof that a full analysis will succeed or that the upstream provider applied
every setting. Checks do not silently retry, remove parameters, or switch models.
Connection drops are reported as `RemoteProtocolError`, distinct from an HTTP
500 response; neither alone proves a signing or parameter error.
Model responses may omit nullable evidence metadata (such as `symbol` and
`section`); these fields default to `null`, just as an explicit JSON null would.
Required source identities/descriptions and evidence validation remain enforced.

TIP supplies `Required_Output_Metadata` with the request. If the model omits
fixed document metadata or the input context, TIP restores those values from
the request. An omitted inventory becomes empty only when that source type was
not supplied. Nonempty inventories, requirements, summaries, and evidence are
never fabricated. Explicitly changed context, targets, or document constants
still fail validation.

If the model entirely omits `analysisScope`, TIP reconstructs a batch-only scope
from the supplied analysis mode and code paths. Report warnings and limitations
disclose the omission and the absence of model-reported exclusions or scope
limitations. This does not claim complete file or repository coverage. Final
counts are computed during backend aggregation. A present but malformed scope,
changed analysis mode, missing assumptions, or invalid evidence still fails
validation; requirements and evidence are never synthesized by this repair.

TIP can repair narrowly defined model field-placement mistakes with a report
warning. A valid, non-conflicting requirement `validationStatus` is renamed to
`evidenceStatus`. Misplaced diagram/design references are transferred to the
uniquely matched traceability row (or a row derived from the same requirement),
not discarded. Conflicting references or ambiguous IDs still require correction.
An evidence `lineOffset` is removed only when it agrees with the matching supplied
artifact metadata; original line values then pass through normal citation
validation. Unknown fields, invalid statuses, mismatched offsets, and missing
evidence descriptions are not silently accepted.

Inventory status spelling is normalized only for whitespace/case differences
that resolve to an allowed status. Unknown values such as `PROCESSED` are not
silently treated as `ANALYZED`. Repairs are logged and recorded in report warnings.
For remaining validation errors, at most two correction requests include the
failed JSON and the complete original input. If the previous output cannot fit
the context budget, only that generated-output feedback is omitted, with a
warning; original evidence is never truncated. Reports are published only after
schema and evidence validation succeed.

The wizard retains entered values on Back navigation and validates before
advancing. Its analysis prompt guides synthesis across every eligible source
file; it does not select or exclude source files. Explicit selected subdirectories
remain scope controls. Internal citations and canonical evidence are retained and
validated; requirement lists, description fields, and DOCX requirement sections
do not print evidence-path blocks. Canonical JSON remains an audit artifact.

## Integration Boundaries

The UML schema supports component, class, sequence, package, activity, deployment,
state-machine, and use-case diagrams. Sequence, activity, and state-machine entries
can contain multiple diagrams. The model generates applicable types from the
supplied evidence; the current UI does not offer a diagram-type picker. A report
is not guaranteed to include all eight types. The final document embeds entries
marked as generated after local rendering, rather than inventing unsupported designs.

Mermaid diagrams are rendered locally using Node.js and the frontend dependencies.
`svgdom` supplies SVG measurements, `@resvg/resvg-js` converts SVG to PNG, and
`sharp` checks the PNG for blank output. The local renderer has a separate
45-second process limit; changing the model request timeout does not change it.
Missing renderer dependencies are reported before code analysis starts.

Main TIP model access uses AI Gateway. Service URLs require actual
administrator-provided endpoints; the model catalog does not supply AI Gateway,
qTest, or Jira URLs. The optional imported platform keeps its own provider
configuration and mock/disabled-adapter boundaries, described in its guide.

## Verification

Run from the repository root with the documented dependencies installed:

```sh
./.venv/Scripts/python.exe -m pytest backend/tests -q
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run lint
```

The existing Kuzu-specific test requires the optional `graph` extra. For an
explicit SQLite-only test run, use `-k 'not kuzu'`; do not treat that as Kuzu
certification. Tests use synthetic credentials and mocked upstream services,
never live customer credentials or real qTest uploads. Some legacy workflow tests
explicitly disable session gating to inject mock gateways; connection/security
tests explicitly enable the production default.

The root GitLab CI configuration currently includes a SAST template; it does not
establish that all commands above ran automatically. Use the platform integration
guide for its separate pytest/Ruff/mypy gates. Broad legacy core lint/type findings
and npm audit findings must be assessed separately; passing workflow tests is not
security or live-provider certification.

The documentation pass validated local links, npm script names, Postman JSON
structure, and CLI help. Recent targeted runs verified 135 connection/Jira tests
and 283 batching/workflow tests. Those are scoped checks, not a claim that every
optional browser/Kuzu/SQL Server test or real external account was certified.

### Recovery and Operational Notes

- **Jira setup prompt after an update**: restart the backend and refresh the
	frontend to load the preconfigured enterprise server and two-field account/token
	form. A remaining HTTP 403 requires checking the service account's token, REST
	API permissions, and Jira access policy; it is not a verified connection.
- **Review-source consolidation failure**: new analyses have up to two bounded
	review-only correction attempts. Restart after code changes and submit a new
	analysis. Existing failed tasks are not rewritten into successful reports.
- **Model output or token-budget failure**: inspect the error and supplied scope.
	The backend must not publish incomplete evidence as a successful report.
- **qTest permission or partial-upload failure**: preserve the upload ledger and
	inspect confirmed remote records before retrying. Do not guess missing mappings.
- **Different data after startup**: check the working directory and `TIP_DATA_DIR`.
	Do not erase existing databases as a troubleshooting shortcut.
- **Port conflicts**: use the existing server or choose an approved unused port.
	Backend/Frontend startup remains explicit and owned by the user running it.
