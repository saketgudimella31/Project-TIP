"""Web entry point for the shared TIP/local RAG REST server."""

from codebase_rag.server.local import create_app, main

__all__ = ["create_app", "main"]


if __name__ == "__main__":
    main()