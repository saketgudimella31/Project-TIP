"""Code analysis and ingestion services."""

from importlib import import_module

from codebase_rag.services.code.pack_builder import PackBuilder, pack_builder

__all__ = ["CodeIngestor", "get_code_ingestor", "Neo4jGraphService", "PackBuilder", "graph_service", "pack_builder"]


def __getattr__(name):
    if name in {"CodeIngestor", "get_code_ingestor"}:
        module = import_module(".code_ingestor", __name__)
        names = ("CodeIngestor", "get_code_ingestor")
    elif name in {"Neo4jGraphService", "graph_service"}:
        module = import_module(".graph_service", __name__)
        names = ("Neo4jGraphService", "graph_service")
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    for member in names:
        globals()[member] = getattr(module, member)
    return globals()[name]
