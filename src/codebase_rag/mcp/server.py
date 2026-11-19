"""Canonical MCP entry point using TIP's local REST services."""

from codebase_rag.server.local_mcp import create_server, main

__all__ = ["create_server", "main"]


if __name__ == "__main__":
    main("http://127.0.0.1:8000/api/v1")