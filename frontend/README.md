# TIP Frontend

The React and TypeScript application for the local Test Intelligence Platform.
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
| Dashboard | `/` | Verify AI Gateway credentials and enter the wizard. |
| Requirements | `/repositories` | Application/scope, source/evidence, and review/generate. |
| Analysis results | `/requirements?task=<task-id>` | Poll status, cancel a running analysis, download artifacts, and upload reviewed output to qTest. |
| Tasks | `/tasks` | Inspect current processing tasks and cancel eligible tasks. |
| Metrics | `/metrics` | Display backend health and reported metrics. |

Navigation order is Dashboard, Requirements, Tasks, Metrics. Non-dashboard pages
require a freshly verified Gateway session. This is a local workflow gate, not
multi-user authentication.

### Requirements Wizard

1. **Application and scope**: enter the application, select scope and model, and
   optionally adjust supported model parameters. The draft-memory project ID
   remains visible and is optional. No extra draft-memory heading or dropdown is used.
2. **Source and supporting evidence**: upload files, a folder, a ZIP archive, or
   use an authorized repository. Add design documents and existing requirements.
   Jira stories offer **Local upload** for JSON/TXT/MD or **Jira account** for
   authenticated fetching by issue key. Switching modes retains selected files.
3. **Review and generate**: review inputs and submit. The application opens the
   separate results page instead of rendering the report underneath the wizard.

The application and model controls share a two-column desktop layout. On mobile
they stack. Only Step 1 uses a sticky action row; evidence and review actions stay
in normal flow so they cannot cover input fields.

### Service Connections

- **AI Gateway** is configured on the backend and verified on the dashboard.
  Verification makes a small model request and can incur a charge.
- **Jira** authentication is inside supporting evidence, not on the dashboard.
  The backend must have `TIP_JIRA_BASE_URL` configured. Basic and Bearer/PAT
  behavior follows the backend's configured authentication mode.
- **qTest** authentication and destination selection are on successful analysis
  results, not on the dashboard or in evidence-source choices. Users must review
  the report before uploading. Connecting or resolving a destination does not
  create requirements.

The qTest results workspace shows **Connection** and **Report review** side by
side on desktop and stacked on mobile. Connection controls remain visible without
an expandable disclosure. Upload feedback shows the outcome with a status icon;
per-record IDs and created/previously-imported/remaining counters are not rendered.
Failure and partial-upload warnings remain visible. Backend tracking is unchanged.
All values come from the current session, report, and upload response; no
account-specific values are built in.

Credentials are cleared from input fields after verification and retained only
in backend process memory. Do not put credentials in frontend environment files,
browser storage, query-cache data, source code, or screenshots. Backend restart
or disconnect requires reconnecting.

## Development Map

| Location | Responsibility |
| --- | --- |
| [src/main.tsx](src/main.tsx) | React application bootstrap. |
| [src/routes/__root.tsx](src/routes/__root.tsx) | Shared shell, navigation, and Gateway session gate. |
| [src/routes/index.tsx](src/routes/index.tsx) | Dashboard. |
| [src/routes/repositories.tsx](src/routes/repositories.tsx) | Wizard route and navigation to results. |
| [src/routes/requirements.tsx](src/routes/requirements.tsx) | Wizard validation, submission, and analysis results. |
| [src/components/connection-settings.tsx](src/components/connection-settings.tsx) | Shared service connection controls. |
| [src/components/supporting-evidence.tsx](src/components/supporting-evidence.tsx) | Local/Jira story selection and evidence fetching. |
| [src/components/document-download.tsx](src/components/document-download.tsx) | Artifact links, automatic DOCX download, and reviewed qTest upload. |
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
- Do not reintroduce dashboard qTest controls or the removed saved-analysis panel.
- Preserve explicit report review and duplicate/uncertain-upload handling.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| API requests fail | Backend on port 8000, Vite proxy, and the backend Host/Origin checks. |
| Wizard is locked | Verify the Gateway on the dashboard; refresh errors intentionally lock protected pages. |
| Jira says it is not configured | Set the backend environment variable and restart the backend, then reconnect. Changing frontend code will not configure Jira. |
| qTest controls are missing | Open a successfully generated analysis result; they are not dashboard controls. |
| Model list is empty | Backend model profiles and configuration diagnostics. Never invent model IDs in the UI. |
| Downloads are unavailable | Check task status and error details; failed validation does not publish artifacts. |
| A dependency audit reports issues | Review advisories before changing versions. Do not run forceful automatic upgrades as part of an unrelated UI fix. |