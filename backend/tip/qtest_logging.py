"""Bounded, credential-free runtime diagnostics for qTest API requests."""

import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

import httpx


def qtest_validation_error(response: httpx.Response) -> dict[str, str]:
    try:
        body = response.json()
    except ValueError:
        body = None
    messages = []
    if isinstance(body, dict):
        for key in ("title", "message", "detail", "error"):
            if isinstance(body.get(key), str):
                messages.append(body[key][:4000])
        errors = body.get("errors")
        if isinstance(errors, list):
            for error in errors[:20]:
                if isinstance(error, dict):
                    for key in ("message", "defaultMessage", "detail"):
                        if isinstance(error.get(key), str):
                            messages.append(error[key][:1000])
    text = " ".join(messages).lower()
    if re.search(r"\b(parent[_ ]?id|module|destination)\b", text) and re.search(
        r"\b(required|missing|invalid|not found|does not exist)\b", text,
    ):
        return {"error_category": "destination_validation", "validation_hint": (
            "qTest rejected the destination. Resolve and save the intended folder URL, then confirm "
            "the saved destination before importing."
        )}
    if re.search(r"\b(required|mandatory|must not be null|cannot be null|must not be blank|missing)\b", text):
        return {"error_category": "required_value_missing", "validation_hint": (
            "qTest reported a missing required value. The Name/Description-only fallback cannot satisfy "
            "mandatory custom fields without usable defaults. Obtain administrator-approved requirement "
            "field definitions and required values, or have the administrator configure valid defaults. "
            "Preserving a workbook value in Description does not populate its required qTest field."
        )}
    if re.search(r"\b(too long|maximum length|max length|length must|exceeds.{0,30}length)\b", text):
        return {"error_category": "value_length_exceeded", "validation_hint": (
            "qTest rejected a value's length. Check the project field limits and shorten the source value "
            "before regenerating the workbook; TIP will not silently truncate requirement data."
        )}
    if re.search(r"\b(duplicate|already exists)\b", text):
        return {"error_category": "duplicate_value", "validation_hint": (
            "qTest reported a duplicate value. Check existing requirements and project uniqueness rules "
            "before retrying; TIP will not rename or overwrite records automatically."
        )}
    if re.search(r"\b(invalid|not allowed|not valid|unsupported)\b", text) and re.search(
        r"\b(field|value|property|properties)\b", text,
    ):
        return {"error_category": "invalid_field_value", "validation_hint": (
            "qTest rejected a field or value. Verify the project's writable field definitions and allowed "
            "values; readable fields are not necessarily writable. No replacement values were guessed."
        )}
    return {"error_category": "unclassified_validation", "validation_hint": (
        "qTest did not provide a recognized validation reason. Ask the qTest administrator for the "
        "validation details for this request; HTTP 400 alone does not identify the rejected field. "
        "No automatic retry was made."
    )}


class QTestAudit:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.logger = logging.Logger("tip.qtest.audit", level=logging.INFO)
        self.logger.propagate = False
        self.handler = RotatingFileHandler(path, maxBytes=2 * 1024 * 1024, backupCount=3,
                                           encoding="utf-8", delay=True)
        self.handler.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(self.handler)

    def _write(self, **fields):
        self.logger.info(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(), **fields},
                                    ensure_ascii=True, separators=(",", ":")))

    def request(self, client, method, url, *, operation, project_id, task_id=None, **kwargs):
        parsed = httpx.URL(url)
        context = {"request_id": str(uuid.uuid4()), "operation": operation,
                   "project_id": project_id, "method": method, "host": parsed.host,
                   "path": parsed.path}
        if task_id is not None:
            context["task_id"] = task_id
        self._write(event="request_started", **context)
        started = time.monotonic()
        try:
            response = client.request(method, url, **kwargs)
        except httpx.RequestError as error:
            self._write(event="request_failed", **context,
                        elapsed_ms=round((time.monotonic() - started) * 1000),
                        error_type=type(error).__name__)
            raise
        try:
            body = response.json()
            response_format = "JSON"
        except ValueError:
            body = None
            response_format = "HTML" if "text/html" in response.headers.get("content-type", "").lower() else "non-JSON"
        details = {"http_status": response.status_code, "response_format": response_format,
                   "elapsed_ms": round((time.monotonic() - started) * 1000)}
        if parsed.path.endswith("/user-profiles/current") and isinstance(body, dict):
            flags = {}
            for group, names in (("requirement", ("view", "create", "import")), ("project_setting", ("manage",))):
                values = body.get(group)
                if isinstance(values, dict):
                    for name in names:
                        if type(values.get(name)) is bool:
                            flags[f"{group}.{name}"] = values[name]
            details["permission_flags"] = flags
        if operation == "module_create":
            details["module_management"] = "tip_managed_or_manual"
        if response.status_code >= 400:
            category = "unknown"
            if isinstance(body, dict):
                message = " ".join(body.get(key, "")[:2000] for key in ("title", "message")
                                   if isinstance(body.get(key), str)).lower()
                if any(word in message for word in ("proxy", "firewall", "waf", "policy")):
                    category = "policy_or_proxy_mentioned"
                elif any(word in message for word in ("permission", "privilege", "access denied", "forbidden")):
                    category = "permission_denial_mentioned"
                elif any(word in message for word in ("expired token", "invalid token", "unauthenticated")):
                    category = "authentication_mentioned"
            details["error_category"] = category
            if response.status_code == 400:
                details.update(qtest_validation_error(response))
        self._write(event="response_received", **context, **details)
        return response

    def close(self):
        self.logger.removeHandler(self.handler)
        self.handler.close()


def qtest_request(client, method, url, *, audit=None, operation, project_id, task_id=None, **kwargs):
    if audit is None:
        return client.request(method, url, **kwargs)
    return audit.request(client, method, url, operation=operation, project_id=project_id,
                         task_id=task_id, **kwargs)
