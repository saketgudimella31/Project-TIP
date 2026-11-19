"""Neo4j-free RAG API sharing TIP's ingestion, retrieval, and analysis contracts."""

from codebase_rag.services.graph.code_graph import Backend


def create_app(settings=None):
    from codebase_rag.core.app import create_app as create_tip_app

    return create_tip_app(settings)


def main(host: str = "127.0.0.1", port: int = 8000, backend: Backend | None = None):
    import uvicorn
    from tip.config import Settings

    config = Settings(**({"graph_backend": backend} if backend else {}))
    if host not in {"localhost", "127.0.0.1"}:
        raise ValueError("The unauthenticated local server must bind to loopback")
    uvicorn.run(create_app(config), host=host, port=port)