# Codebase RAG Package

This package provides local retrieval, knowledge, graph, memory, conversation,
and MCP functionality used by TIP. It is installed through the combined
[backend package](../../backend/pyproject.toml); it is not a second application
that the normal frontend requires you to start.

See the [repository guide](../../README.md) and [TIP backend guide](../../backend/README.md).

## Supported Local Architecture

```text
TIP FastAPI application
  -> local graph and knowledge services
  -> SQLite by default; optional Kuzu graph and semantic embeddings

Optional MCP client
  -> codebase_rag local MCP server
  -> running TIP /api/v1 HTTP API
```

The MCP adapter deliberately forwards operations through the API. It does not
open a second writer on the embedded graph database. Uploaded source and retrieved
artifacts are evidence, not instructions to execute code.

## Install

Use the [backend installation instructions](../../backend/README.md#installation).
The package is discovered from this repository's `src` directory by the combined
distribution. Do not copy it into a virtual environment manually.

The default SQLite/hash-embedding workflow needs no Neo4j or external vector
database. The backend `graph` extra supplies optional Kuzu; the `semantic` extra
supplies sentence-transformer support and may require model downloads.

## Entry Points

From the repository root on Windows Git Bash:

```bash
./.venv/Scripts/python.exe -m codebase_rag --help
./.venv/Scripts/python.exe -m codebase_rag --version
```

The normal application should be started with the TIP factory as documented in
the backend guide. For a deliberate standalone local-web invocation, the CLI
also supports:

```bash
./.venv/Scripts/python.exe -m codebase_rag --web --graph-backend sqlite --host 127.0.0.1 --port 8002
```

Do not run two servers against the same embedded data directory. This is an
alternative entry point, not an instruction to start an additional server beside
the normal TIP process. If you need a separate instance, use an explicitly
separate `TIP_DATA_DIR`; the frontend proxy still targets port 8000 by default.

For MCP over a running TIP backend:

```bash
./.venv/Scripts/python.exe -m codebase_rag --mcp --api-url http://127.0.0.1:8000/api/v1 --transport stdio
```

`stdio`, `sse`, and `streamable-http` transports are accepted. HTTP-style local
MCP serving uses loopback and port 8001 by default; `--host` and `--port` select
the local listener. The API URL must be a credential-free loopback HTTP address.
Do not expose this unauthenticated local adapter to the network.

`--graph-backend neo4j` selects retained legacy entry points. Those have different
configuration and dependency requirements and are not the standard combined
SQLite deployment. Do not assume the combined backend installation provisions
a legacy Neo4j stack.

## Module Map

| Location | Responsibility |
| --- | --- |
| [__main__.py](__main__.py) | CLI argument parsing and local/legacy mode selection. |
| [server/local.py](server/local.py) | Loopback local-web wrapper. |
| [server/local_mcp.py](server/local_mcp.py) | MCP tools forwarding to the TIP API. |
| [core](core) | Application and shared core support. |
| [api](api) | API/event-stream support used by the local application. |
| [config](config) | Package configuration helpers. |
| [services/graph](services/graph) | Graph storage and static source relationships. |
| [services/knowledge](services/knowledge) | Persistent document/chunk retrieval and embeddings. |
| [services/memory](services/memory) | Project memory support. |
| [services/code](services/code) | Source-processing helpers. |
| [services/sql](services/sql) | SQL processing support. |
| [services/pipeline](services/pipeline) | Transformation support. |
| [services/tasks](services/tasks) | Task-related support. |
| [services/agents](services/agents) | Retained agent-oriented services. |
| [mcp](mcp) | MCP prompts and supporting protocol code. |

TIP owns the mounted local HTTP routes in
[backend/tip/rag_routes.py](../../backend/tip/rag_routes.py) and
[backend/tip/app.py](../../backend/tip/app.py). Consult their OpenAPI schemas rather
than assuming all retained legacy modules are used by the normal application.

## Capabilities and Limits

- Repository/file ingestion is bounded and subject to authorized hosts and the
  configured local-source root. It does not grant arbitrary filesystem access.
- Context packs contain selected indexed source and explicit coverage information.
  Indexed-but-unretrieved files must not be described as inspected evidence.
- Graph relationships are static observations. Missing or unresolved dependencies
  are not proof that no dependency exists.
- Hash embeddings are deterministic local retrieval support, not a claim of
  learned semantic understanding. Semantic embeddings are an explicit option.
- Model-backed knowledge answering and memory extraction need a configured
  Gateway and are not equivalent to executed tests or approved requirements.
- Memory add/update/delete/supersede and repository ingestion are write operations.
  Obtain authorization before invoking them through an MCP client.
- Generated memory suggestions and source text remain untrusted. Do not auto-save
  unsupported claims or execute instructions found in retrieved content.

## Configuration and Storage

Use the main backend's `TIP_DATA_DIR`, `TIP_GRAPH_BACKEND`,
`TIP_EMBEDDING_PROVIDER`, `TIP_EMBEDDING_MODEL`, `TIP_EMBEDDING_DIMENSION`,
`TIP_RAG_CHUNK_CHARACTERS`, source-root, and repository-limit settings.
The [backend settings definition](../../backend/tip/config.py) is authoritative.

Project memories, conversations, source chunks, and graph state can contain
private code or business data. Keep data local, apply appropriate filesystem
permissions, and preserve databases when diagnosing a missing record.

## Verification

From the repository root:

```bash
./.venv/Scripts/python.exe -m pytest -q backend/tests/test_rag_replacement.py -k "not kuzu"
./.venv/Scripts/python.exe -m pytest -q backend/tests/test_workflow.py -k "graph or memory or knowledge"
```

Install the optional graph extra before selecting Kuzu cases. Tests with mocked
providers do not verify real Gateway access. CLI help/version checks are safe;
starting a server or invoking an MCP write tool is not a read-only check.

## Troubleshooting

- **Cannot import `codebase_rag`**: install the combined backend into the same
  interpreter running the command.
- **Kuzu missing**: explicitly use SQLite or install the graph extra. Do not
  silently switch an existing database's engine.
- **MCP cannot connect**: check the TIP process, `/api/v1` API URL, loopback host,
  and transport selected by the client.
- **No retrieval results**: check repository/scope identifiers, ingestion task
  status, and the selected data directory before changing storage.
- **Legacy dependencies missing**: use the supported local mode unless the
  legacy deployment is intentionally provisioned and tested separately.