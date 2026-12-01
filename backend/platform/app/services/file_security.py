import hashlib
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Protocol

from app.core.config import Settings
from app.core.source_errors import (
    BinaryFileError,
    FileTooLargeError,
    UnsafePathError,
    UnsupportedEncodingError,
    UnsupportedFileTypeError,
)
from app.core.source_types import RedactionStatus


def normalize_path(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value).replace("\\", "/")
    parts = normalized.split("/")
    if (
        not normalized
        or normalized.startswith("/")
        or len(normalized) > 1000
        or len(parts) > 32
        or any(unicodedata.category(character) in {"Cc", "Cf", "Cs"} for character in normalized)
        or any(character in normalized for character in '<>:"|?*')
        or any(
            part in {"", ".", ".."} or part != part.strip() or part.endswith(".") for part in parts
        )
        or any(
            re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])", part.split(".")[0])
            for part in parts
        )
    ):
        raise UnsafePathError()
    return normalized


def path_key(path: str) -> str:
    return hashlib.sha256(path.casefold().encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RedactionResult:
    text: str
    count: int


class SecretRedactor(Protocol):
    def redact(self, text: str) -> RedactionResult: ...


class PatternSecretRedactor:
    def redact(self, text: str) -> RedactionResult:
        count = 0

        def redact_match(match: re.Match[str]) -> str:
            nonlocal count
            count += 1
            # Keep newline locations unchanged so later evidence remains line-traceable.
            return "[REDACTED]" + "\n" * match.group(0).count("\n")

        sanitized = re.sub(
            r"-----BEGIN (?:[A-Z ]*PRIVATE KEY|CERTIFICATE)-----[\s\S]*?"
            r"(?:-----END [A-Z ]+-----|\Z)",
            redact_match,
            text,
        )
        sanitized = re.sub(
            r"(?i)\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bgh[pousr]_[a-zA-Z0-9]{20,}\b|"
            r"\bgithub_pat_[a-zA-Z0-9_]{20,}\b",
            redact_match,
            sanitized,
        )
        sanitized = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}", redact_match, sanitized)
        sanitized = re.sub(r"(?<=://)[^\s/@:]+:[^\s/@]+@", redact_match, sanitized)

        def redact_assignment(match: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return match.group("prefix") + '"[REDACTED]"'

        sanitized = re.sub(
            r"(?im)(?P<prefix>[\"']?\b(?:[\w-]*(?:password|passwd|api[_-]?key|access[_-]?token|"
            r"auth[_-]?token|client[_-]?secret|secret[_-]?key|connection[_-]?string|private[_-]?key|token|secret))"
            r"[\"']?\s*[:=]\s*)(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,#;\r\n]+)",
            redact_assignment,
            sanitized,
        )
        return RedactionResult(sanitized, count)


@dataclass(frozen=True)
class NormalizedFile:
    relative_path: str
    extension: str
    language: str
    mime_type: str
    size_bytes: int
    content_hash: str
    sanitized_hash: str
    content: str
    line_count: int
    redaction_status: RedactionStatus
    redaction_count: int
    category: str
    framework_indicators: tuple[str, ...]


class FileValidator:
    def __init__(self, settings: Settings, redactor: SecretRedactor | None = None) -> None:
        self.settings = settings
        self.redactor = redactor if redactor is not None else PatternSecretRedactor()

    def validate_path(self, path: str) -> tuple[str, str]:
        normalized = normalize_path(path)
        filename = PurePosixPath(normalized).name.lower()
        extension = PurePosixPath(filename).suffix
        if filename.startswith(".env"):
            if filename not in {".env.example", ".env.template", ".env.sample"}:
                raise UnsupportedFileTypeError()
            extension = ".env.template"
        elif extension not in {entry.lower() for entry in self.settings.allowed_file_extensions}:
            if filename not in {
                "dockerfile",
                "makefile",
                ".gitignore",
                ".dockerignore",
                ".editorconfig",
            }:
                raise UnsupportedFileTypeError()
            extension = ""
        return normalized, extension

    def normalize(self, path: str, data: bytes, declared_mime: str | None = None) -> NormalizedFile:
        normalized, extension = self.validate_path(path)
        if len(data) > self.settings.max_file_size_mb * 1024 * 1024:
            raise FileTooLargeError()
        if data.startswith(
            (
                b"\x89PNG",
                b"GIF87a",
                b"GIF89a",
                b"\xff\xd8\xff",
                b"%PDF-",
                b"\x7fELF",
                b"MZ\x90",
                b"PK\x03\x04",
            )
        ):
            raise BinaryFileError()
        encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        if encoding == "utf-8-sig" and b"\x00" in data:
            raise BinaryFileError()
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            raise UnsupportedEncodingError() from None
        if "\x00" in text or any(
            ord(character) < 32 and character not in "\r\n\t\f" for character in text
        ):
            raise BinaryFileError()
        result = self.redactor.redact(text)
        language, mime = {
            ".py": ("python", "text/x-python"),
            ".json": ("json", "application/json"),
            ".yaml": ("yaml", "application/yaml"),
            ".yml": ("yaml", "application/yaml"),
            ".xml": ("xml", "application/xml"),
            ".sql": ("sql", "application/sql"),
            ".md": ("markdown", "text/markdown"),
            ".toml": ("toml", "application/toml"),
            ".ini": ("ini", "text/plain"),
            ".cfg": ("configuration", "text/plain"),
            ".properties": ("properties", "text/plain"),
            ".env.template": ("environment", "text/plain"),
        }.get(extension, ("text", "text/plain"))
        path_lower = normalized.lower()
        filename = PurePosixPath(path_lower).name
        category = "source" if extension == ".py" else "configuration"
        if extension in {".md", ".txt"}:
            category = "documentation"
        if extension == ".sql":
            category = "database"
        if filename in {
            "pyproject.toml",
            "requirements.txt",
            "setup.py",
            "setup.cfg",
            "dockerfile",
            "makefile",
        }:
            category = "build_dependency"
        if (
            "/tests/" in f"/{path_lower}"
            or filename.startswith("test_")
            or filename.endswith("_test.py")
        ):
            category = "test"
        if any(marker in filename for marker in ("openapi", "swagger")):
            category = "api_specification"
        indicators = ("fastapi",) if re.search(r"\b(?:from|import)\s+fastapi\b", text) else ()
        return NormalizedFile(
            relative_path=normalized,
            extension=extension,
            language=language,
            mime_type=mime,
            size_bytes=len(data),
            content_hash=hashlib.sha256(data).hexdigest(),
            sanitized_hash=hashlib.sha256(result.text.encode("utf-8")).hexdigest(),
            content=result.text,
            line_count=len(result.text.splitlines()),
            redaction_status=RedactionStatus.REDACTED
            if result.count
            else RedactionStatus.NOT_DETECTED,
            redaction_count=result.count,
            category=category,
            framework_indicators=indicators,
        )
