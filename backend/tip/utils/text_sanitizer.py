import html
import re
from typing import Any

from tip.text_utils import strip_html

_FENCE_RE = re.compile(r"^\s*```[^\n]*$", re.MULTILINE)
_PROVENANCE_FIELDS = {
    "sourceEvidence", "evidenceReferences", "mermaid", "inputContext", "documentInformation",
    "id", "requirementId", "parentRequirementId", "sourceName", "sourceFile", "filePath",
    "relativePath", "fileName", "sha256", "externalId", "symbol", "sourceSymbol",
    "includedFiles", "excludedFiles", "unsupportedFiles", "unreadableFiles", "excludedArtifacts",
}


def sanitize_generated_text(value: Any) -> str:
    """
    Convert model-generated or editor-generated rich text into plain text.

    This function removes formatting HTML and editor markup before content is
    written into DOCX, XLSX, JSON exports, or reviewer-facing UI fields.
    """
    if value is None:
        return ""

    text = html.unescape(str(value))
    text = _FENCE_RE.sub("", text)
    return strip_html(text)


def sanitize_analysis_text(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: item if key in _PROVENANCE_FIELDS else sanitize_analysis_text(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize_analysis_text(item) for item in value]
    if isinstance(value, str):
        return sanitize_generated_text(value)
    return value