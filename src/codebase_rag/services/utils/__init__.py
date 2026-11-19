"""Utility services for git, ranking, and metrics."""

from importlib import import_module

__all__ = ["GitUtils", "Ranker", "MetricsCollector", "git_utils", "ranker", "metrics_service"]


def __getattr__(name):
    modules = {
        "GitUtils": (".git_utils", "GitUtils"), "git_utils": (".git_utils", "git_utils"),
        "Ranker": (".ranker", "Ranker"), "ranker": (".ranker", "ranker"),
        "MetricsCollector": (".metrics", "MetricsCollector"),
        "metrics_service": (".metrics", "metrics_service"),
    }
    if name not in modules:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, member = modules[name]
    value = getattr(import_module(module_name, __name__), member)
    globals()[name] = value
    return value
