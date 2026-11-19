"""Local configuration plus explicitly selected legacy provider configuration."""

from importlib import import_module

from .settings import Settings, get_local_settings


class _LegacySettings:
    def __getattr__(self, name):
        module = import_module(".settings", __name__)
        return getattr(module.settings, name)


settings = _LegacySettings()

__all__ = [
    "Settings", "settings", "get_local_settings", "validate_local_backends", "get_local_model_info",
    "validate_neo4j_connection", "validate_ollama_connection",
    "validate_openai_connection", "validate_gemini_connection",
    "validate_openrouter_connection", "get_current_model_info",
]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    value = getattr(import_module(".validation", __name__), name)
    globals()[name] = value
    return value