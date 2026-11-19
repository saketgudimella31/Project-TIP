"""MCP SSE transport backed by the running TIP API, not a second database."""

from starlette.applications import Starlette

from codebase_rag.server.local_mcp import create_server


def create_mcp_sse_app(api_url: str = "http://127.0.0.1:8000/api/v1") -> Starlette:
    return create_server(api_url).sse_app()