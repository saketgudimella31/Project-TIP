# TIP Frontend

The React and TypeScript application for the local Quality Engineering Studio.
It uses Vite, TanStack Router, TanStack Query, Tailwind CSS, and Lucide icons.

See the [repository guide](../README.md) for backend setup, security boundaries,
and the complete requirements-generation workflow.

## Prerequisites

- Node.js 22.12 or newer and npm.
- The TIP backend running on `http://127.0.0.1:8000`.
- A configured AI Gateway for generating requirements.
- Optional Jira access for fetching story evidence and qTest access for uploading
  reviewed output. Neither is required for local file uploads.

## Install and Run

From the repository root:

```bash
npm --prefix frontend ci
npm --prefix frontend run dev -- --port 3001
```

Open `http://127.0.0.1:3001/`. Start the backend separately; Vite does not start it.
The frontend sends API requests through the local `/api` proxy to port 8000.
If the port is occupied, use another port rather than stopping someone else's
server. Check backend origin restrictions before using a nonstandard port.

From inside this directory, omit `--prefix frontend`:

```bash
npm ci
npm run dev -- --port 3001
```

## Pages and Workflow

| Page | Route | Purpose |
| --- | --- | --- |
| Start Analysis | `/` | Verify AI Gateway credentials and enter the wizard. |
| Requirements | `/repositories` | Application/model, source/evidence, and review/generate. |
| Analysis results | `/requirements?task=<task-id>` | Poll status, cancel a running analysis, download artifacts, and upload reviewed output to qTest. |
| Tasks | `/tasks` | Search saved task history, inspect outputs, download reports, and cancel eligible tasks. |
| Metrics | `/metrics` | Display backend health and reported metrics. |

Navigation order is Start Analysis, Requirements, Tasks, Metrics. Other pages
require a freshly verified Gateway session. This is a local workflow gate, not
multi-user authentication.

The Start Analysis page keeps the wizard's Continue action below the credential fields.
It stays disabled until Gateway verification succeeds.

### Requirements Wizard

1. **Model and scope**: select scope and model, and
   optionally adjust supported model parameters. User-entered temperature values must be whole
   numbers or have at most one decimal place and stay within the model's range;
   out-of-range entries are rejected or marked while being completed.
   The configured default is shown as a placeholder and remains unchanged unless
   edited. Unverified models retain Gateway
   defaults unless the user explicitly enables a manual override. There is no Back
   button or draft-memory project field on this step.
2. **Source and supporting evidence**: use the checkboxes to open a centered
   configuration dialog for uploaded code, Git, and supporting evidence.
   When both are selected, the source and evidence panels share equal width on
   wide screens and stack on smaller screens. The dialog's content scrolls
   independently so the Done button remains visible.
   Choose either uploaded code or Git, optionally with supporting evidence;
   supporting evidence can also be used alone. Selecting a different code source
   switches the active choice while retaining entered details. An enabled
   server directory remains available as a code source. The dialog retains
   selected files when closed. Jira stories support local files or authenticated
   fetching by issue key. Optional guidance adds to the existing default prompt.
   Additional instructions appears to the right of Source in an equal-width
   panel on wide screens and stacks below Source on smaller screens.
   Shared upload limits, the combined selection count, and the processing budget
   appear once beside the Step 2 description on desktop and below it on smaller
   screens. The limits apply across both upload sections and remain visible for
   repository/server sources.
3. **Review and generate**: review inputs and confirm submission. The warning
   appears in a styled in-app dialog and explains that input steps 1-3 cannot be
   revisited for this run. Cancel keeps the inputs editable. The application
   opens separate status/results with those input steps locked.
   Results can be reopened from Tasks; New analysis starts a fresh wizard.
4. **Upload to qTest (optional)**: this step stays disabled until generation
   succeeds. Open it from the progress navigation or **Continue to qTest upload**.
   The dedicated step contains connection, report review, and upload controls,
   without a second yes/no prompt. Select an active, unambiguous Application
   from the connected qTest project before reviewing and uploading; it is
   assigned to each uploaded requirement and names the new qTest folder. Reports
   generated before selecting an application explicitly show it as not selected;
   the downloaded workbook is not modified. Previously generated reports retain
   their existing folder naming. Retries must use the same selected Application.
   Back to generated files
   returns to downloads.

The file-count and combined-byte allowances apply to source uploads and supporting
evidence together, not separately to each panel. Supporting evidence also has a
per-file byte cap, enforced by the browser and backend before queuing. These
transport caps differ from extraction limits: uploaded code and code inside ZIPs
have a decoded-character ceiling, ZIP entries are limited per archive, and source
ZIP files share a processed-file allowance and an uploaded/expanded-content budget.
All displayed values come from backend configuration.

The scope and model controls share one panel; model and scope
appear side by side on wider screens and stack on mobile. Only Step 1 uses a sticky action row; evidence and review actions stay
in normal flow so they cannot cover input fields.

### Service Connections

- **AI Gateway** is configured on the backend and verified on Start Analysis.
  An in-app confirmation explains that verification makes a small model request
  and can incur a charge. No request is sent until **Verify and connect** is
  confirmed. Confirmation dialogs focus Cancel initially, support Escape/close,
  and return focus to the action that opened them.
  A connected session shows a compact status with secondary **Change connection**
  and **Disconnect** actions; Continue remains the primary Start Analysis action.
  Cancel changes discards unverified edits without replacing the saved session.
  Successfully verified values remain masked while navigating this browser
  session. They are held only in volatile memory outside the query cache, and
  are cleared when the backend reports disconnection. Reloading the browser
  clears the visible copies without retrieving secrets from the backend.
- **Jira** authentication is in a popup opened from supporting evidence, not on Start Analysis.
  The backend preconfigures `https://enterprise-jira.onefiserv.net` with API v2
  and Bearer authentication. The popup displays the server as read-only text
  and asks only for **Jira service-account name** and **Jira bearer token**.
  Supplying an account name does not switch the Bearer token to Basic auth.
  An explicit administrator Basic configuration remains supported.
  Verification and story fetching use the same authentication mode. Reconnect
  after a backend restart; no tokens are saved in browser storage or
  configuration files. A Jira HTTP 403 remains an error requiring token/account
  REST API permissions or access-policy checks, not a successful connection.
- **qTest** is optional in wizard Step 4 after successful generation. Connect the
  project and confirm report review before uploading. Each new report creates a
  fresh folder directly under qTest Requirements, using the exact saved
  **Target application** name. No timestamp is appended and no shared TIP folder
  is used for new uploads. A different report creates a different folder even
  for the same application. Retrying the same report reuses its saved folder,
  including after a backend restart. Earlier uploaded reports retain their
  original destinations; existing requirements are not moved.
  Connecting alone never creates a folder or uploads requirements.
  Pending connection/project edits block upload.

The qTest results workspace combines **Connection** and **Report review** in one
panel. Connection controls remain visible without
an expandable disclosure. Upload feedback shows the outcome with
a status icon and links confirmed requirements to their qTest records. Failure
and partial-upload warnings remain visible. Backend duplicate tracking is unchanged.
Backend error guidance is shown once. Interrupted network requests explicitly
warn users to check qTest before retrying, and are never retried automatically.
Project IDs and requirement counts come from the current session and report;
no account-specific values are built in.

### Task History

Tasks use a searchable, paginated table with task name, type, creation time,
status/progress, output, and actions. Names are derived from saved application or
repository metadata, including older tasks. Search and status filtering run on
the backend across saved history, not just the current page. Summary counts cover
all tasks; the pagination count covers matching tasks. Full report bodies are
not downloaded for the table. Failed tasks show errors rather than download links.
Task IDs and full errors are available under **Task details**. Result actions
follow the status: **View progress**, **View failure**, or **Open results**.
Requirements stays highlighted while viewing results and qTest upload.

Operational errors show a short recovery instruction with expandable technical
details. Application-name lookup failures do not prevent manual application entry.

Jira and qTest tokens are cleared from their input fields after verification.
Gateway values remain masked in volatile UI memory as described above; the
backend retains verified credentials only in process memory. Do not put
credentials in frontend environment files, browser storage, query-cache data,
source code, or screenshots. Backend restart or disconnect requires reconnecting.

### Workflow Metrics

Metrics prioritizes completed/failed analyses, success rate, and recorded generation
time across saved history. Cancelled runs are excluded
from success rate. Average generation time uses only successful runs with a
recorded duration. Missing data is never presented as a zero success rate or
zero-second processing time. Storage, graph, and raw Prometheus
data remain available under **System diagnostics**.

## Development Map

| Location | Responsibility |
| --- | --- |
| [src/main.tsx](src/main.tsx) | React application bootstrap. |
| [src/routes/__root.tsx](src/routes/__root.tsx) | Shared shell, navigation, and Gateway session gate. |
| [src/routes/index.tsx](src/routes/index.tsx) | Start Analysis page. |
| [src/routes/repositories.tsx](src/routes/repositories.tsx) | Wizard route and navigation to results. |
| [src/routes/requirements.tsx](src/routes/requirements.tsx) | Wizard validation, submission, and analysis results. |
| [src/components/connection-settings.tsx](src/components/connection-settings.tsx) | Shared service connection controls. |
| [src/components/supporting-evidence.tsx](src/components/supporting-evidence.tsx) | Local/Jira story selection and evidence fetching. |
| [src/components/document-download.tsx](src/components/document-download.tsx) | User-initiated artifact downloads and reviewed qTest upload. |
| [src/lib/requirements-api.ts](src/lib/requirements-api.ts) | Typed TIP API client. |
| [src/lib/platform-api.ts](src/lib/platform-api.ts) | Health, task, and metrics client. |
| [src/styles.css](src/styles.css) | Shared typography, colors, layout, and status styles. |

[src/routeTree.gen.ts](src/routeTree.gen.ts) is generated by the router tooling;
do not manually maintain the route tree. Files with historical alternative
package/index/config names are not the application entry point. Use the scripts
in [package.json](package.json).

## Validation

From the repository root:

```bash
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run lint
```

Run focused tests during changes, for example:

```bash
npm --prefix frontend test -- src/routes/requirements.test.tsx
```

`build` runs TypeScript project checks and creates the Vite production output.
`test` runs Vitest once. Check any repository-wide lint findings separately from
the files changed in a task. Never claim real Jira, Gateway, or qTest access from
tests that mock those services.

## UI Conventions

- Keep full-width page alignment and shared headings consistent across tabs.
- Use the bundled Source Sans 3 font; no external font service is required.
- Preserve readable labels, accessible names, keyboard focus, and mobile layouts.
- Keep project IDs, module IDs, models, URLs, and connection status data-driven.
- Do not reintroduce qTest controls on Start Analysis or the removed saved-analysis panel.
- Preserve explicit report review and duplicate/uncertain-upload handling.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| API requests fail | Backend on port 8000, Vite proxy, and the backend Host/Origin checks. |
| Wizard is locked | Verify the Gateway on Start Analysis; refresh errors intentionally lock protected pages. |
| Jira says it is not configured | Set the backend environment variable and restart the backend, then reconnect. Changing frontend code will not configure Jira. |
| qTest controls are missing | Open a successfully generated analysis result; they are not on Start Analysis. |
| Model list is empty | Backend model profiles and configuration diagnostics. Never invent model IDs in the UI. |
| Downloads are unavailable | Check task status and error details; failed validation does not publish artifacts. |
| A dependency audit reports issues | Review advisories before changing versions. Do not run forceful automatic upgrades as part of an unrelated UI fix. |