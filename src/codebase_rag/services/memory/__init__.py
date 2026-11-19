"""Memory adapters; Neo4j storage is never imported by the local runtime."""

from importlib import import_module

__all__ = ["LocalMemoryExtractor", "MemoryStore", "memory_store", "MemoryExtractor", "memory_extractor"]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    module = ".memory_store" if name in {"MemoryStore", "memory_store"} else ".memory_extractor"
    value = getattr(import_module(module, __name__), name)
    globals()[name] = value
    return value