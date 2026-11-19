"""Task services; legacy workers are initialized only when explicitly selected."""

from importlib import import_module

_EXPORTS = {
    "LocalTaskQueue": ".task_queue", "TaskQueue": ".task_queue",
    "task_queue": ".task_queue", "TaskStatus": ".task_queue",
    "SQLiteTaskView": ".task_storage", "TaskStorage": ".task_storage",
    "TaskType": ".task_storage", "TaskProcessor": ".task_processors",
    "LocalPipelineProcessor": ".task_processors", "processor_registry": ".task_processors",
}

__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    value = getattr(import_module(_EXPORTS[name], __name__), name)
    globals()[name] = value
    return value