import hashlib
from pathlib import PurePosixPath

from pydantic import BaseModel, Field

from app.analyzers.base import AnalysisResult


class ChunkDraft(BaseModel):
    start_line: int
    end_line: int
    chunk_number: int
    content: str
    content_hash: str
    parent_module: str
    component_type: str
    related_symbol: str | None = None
    related_endpoint: str | None = None
    token_estimate: int
    limitations: list[str] = Field(default_factory=list)


def append_chunk(
    chunks: list[ChunkDraft],
    content: str,
    start: int,
    end: int,
    module: str,
    kind: str,
    symbol: str | None,
    endpoint: str | None,
    split: bool,
) -> None:
    if content:
        chunks.append(
            ChunkDraft(
                start_line=start,
                end_line=end,
                chunk_number=len(chunks) + 1,
                content=content,
                content_hash=hashlib.sha256(content.encode()).hexdigest(),
                parent_module=module,
                component_type=kind,
                related_symbol=symbol,
                related_endpoint=endpoint,
                token_estimate=max(1, (len(content.encode()) + 3) // 4),
                limitations=["Oversized logical unit split to respect the chunk budget."]
                if split
                else [],
            )
        )


def chunk_source(
    content: str, relative_path: str, analysis: AnalysisResult, max_characters: int = 6000
) -> list[ChunkDraft]:
    if max_characters < 64:
        raise ValueError("Chunk size must be at least 64 characters.")
    lines = content.splitlines(keepends=True)
    if not lines:
        return []
    units = sorted(
        (
            item
            for item in analysis.components
            if item.kind
            in {
                "class",
                "pydantic_model",
                "function",
                "endpoint",
                "sql_statement",
                "configuration_section",
            }
        ),
        key=lambda item: (item.start_line, -item.end_line, item.kind != "endpoint"),
    )
    boundaries: list[tuple[int, int, str, str | None, str | None]] = []
    cursor = 1
    for unit in units:
        if unit.start_line < cursor:
            continue
        if unit.start_line > cursor:
            boundaries.append((cursor, unit.start_line - 1, "module", None, None))
        endpoint = unit.details.get("path")
        boundaries.append(
            (
                unit.start_line,
                min(unit.end_line, len(lines)),
                unit.kind,
                unit.name,
                endpoint if isinstance(endpoint, str) else None,
            )
        )
        cursor = unit.end_line + 1
    if cursor <= len(lines):
        boundaries.append(
            (cursor, len(lines), "text" if analysis.language != "python" else "module", None, None)
        )
    chunks: list[ChunkDraft] = []
    module = str(PurePosixPath(relative_path).with_suffix("")).replace("/", ".")
    for start, end, kind, symbol, endpoint in boundaries:
        whole = "".join(lines[start - 1 : end])
        split = len(whole) > max_characters
        buffer = ""
        buffer_start = start
        buffer_end = start

        for number in range(start, end + 1):
            line = lines[number - 1]
            if buffer and len(buffer) + len(line) > max_characters:
                append_chunk(
                    chunks, buffer, buffer_start, buffer_end, module, kind, symbol, endpoint, split
                )
                buffer = ""
            while len(line) > max_characters:
                buffer, buffer_start, buffer_end = line[:max_characters], number, number
                append_chunk(
                    chunks, buffer, buffer_start, buffer_end, module, kind, symbol, endpoint, split
                )
                buffer = ""
                line = line[max_characters:]
            if not buffer:
                buffer_start = number
            buffer += line
            buffer_end = number
        append_chunk(
            chunks, buffer, buffer_start, buffer_end, module, kind, symbol, endpoint, split
        )
    return chunks
