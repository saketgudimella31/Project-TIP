import json
import logging
import logging.config
from contextvars import ContextVar
from typing import ClassVar

from app.core.time import utc_now

request_id_context: ContextVar[str | None] = ContextVar("request_id", default=None)
correlation_id_context: ContextVar[str | None] = ContextVar("correlation_id", default=None)


class SafeJsonFormatter(logging.Formatter):
    safe_events: ClassVar[frozenset[str]] = frozenset(
        {"request_completed", "request_failed", "application_started", "application_stopped"}
    )
    safe_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "project_id",
            "job_id",
            "integration",
            "endpoint",
            "http_status",
            "duration_ms",
            "error_code",
        }
    )

    def format(self, record: logging.LogRecord) -> str:
        event_name = getattr(record, "event", "log_record")
        payload: dict[str, object] = {
            "timestamp": utc_now().isoformat(),
            "level": record.levelname,
            "event": event_name if event_name in self.safe_events else "log_record",
            "request_id": request_id_context.get(),
            "correlation_id": correlation_id_context.get(),
        }
        # Never format arbitrary messages, SQL, exception text, headers, or upstream payloads.
        for name in self.safe_fields:
            value = getattr(record, name, None)
            if isinstance(value, (str, int, float, bool)):
                payload[name] = value
        return json.dumps(payload, ensure_ascii=True, allow_nan=False)


def configure_logging(level: str) -> None:
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {"safe_json": {"()": SafeJsonFormatter}},
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "stream": "ext://sys.stdout",
                    "formatter": "safe_json",
                }
            },
            "root": {"level": "WARNING", "handlers": ["console"]},
            "loggers": {
                "tip": {"level": level, "handlers": ["console"], "propagate": False},
                "uvicorn": {"level": "INFO", "handlers": ["console"], "propagate": False},
                "uvicorn.error": {"level": "INFO", "handlers": ["console"], "propagate": False},
                "uvicorn.access": {"level": "CRITICAL", "handlers": [], "propagate": False},
                "sqlalchemy": {"level": "CRITICAL", "handlers": [], "propagate": False},
                "httpx": {"level": "WARNING", "handlers": ["console"], "propagate": False},
                "httpcore": {"level": "WARNING", "handlers": ["console"], "propagate": False},
            },
        }
    )
