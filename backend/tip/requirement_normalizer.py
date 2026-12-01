import json
import re
from collections.abc import Iterable
from copy import deepcopy
from typing import Any

from .utils.text_sanitizer import sanitize_generated_text


def normalize_requirement_text(value: Any) -> str:
    return re.sub(r"\s+", " ", sanitize_generated_text(value)).strip().casefold()


def requirement_signature(requirement: dict[str, Any]) -> tuple[str, str]:
    return (
        normalize_requirement_text(
            requirement.get("name") or requirement.get("capability")
            or requirement.get("category") or requirement.get("title")
        ),
        normalize_requirement_text(
            requirement.get("requirement") or requirement.get("description")
            or requirement.get("statement")
        ),
    )


def _notes(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    return list(value or [])


def merge_exact_duplicate_candidates(requirements: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[tuple[Any, ...], dict[str, Any]] = {}
    for incoming in requirements:
        requirement = deepcopy(incoming)
        name, statement = requirement_signature(requirement)
        key: tuple[Any, ...] = (
            name, statement,
            normalize_requirement_text(requirement.get("acceptanceCriterion")),
            requirement.get("sourceGroup"), requirement.get("kind"),
            json.dumps(requirement.get("childRequirements", []), sort_keys=True),
        )
        if not name or not statement:
            key = (*key, len(merged))
        existing = merged.get(key)
        if existing is None:
            merged[key] = requirement
            continue
        evidence = existing.setdefault("sourceEvidence", [])
        known = {json.dumps(item, sort_keys=True) for item in evidence}
        for item in requirement.get("sourceEvidence") or []:
            fingerprint = json.dumps(item, sort_keys=True)
            if fingerprint not in known:
                evidence.append(item)
                known.add(fingerprint)
        notes = list(dict.fromkeys([
            *_notes(existing.get("validationNotes")), *_notes(requirement.get("validationNotes")),
        ]))
        if existing.get("priority") != requirement.get("priority"):
            existing["priority"] = None
            notes.append("Source priorities disagree or are unspecified; human review is required.")
        existing["validationNotes"] = (
            "\n".join(notes) if isinstance(existing.get("validationNotes"), str) else notes
        )
        if "PARTIALLY_EVIDENCED" in {existing.get("evidenceStatus"), requirement.get("evidenceStatus")}:
            existing["evidenceStatus"] = "PARTIALLY_EVIDENCED"
        statuses = {existing.get("implementationEvidenceStatus"), requirement.get("implementationEvidenceStatus")}
        if len(statuses) > 1:
            existing["implementationEvidenceStatus"] = (
                "IMPLEMENTATION_NOT_EVIDENCED"
                if statuses & {None, "NOT_APPLICABLE", "IMPLEMENTATION_NOT_EVIDENCED"}
                else "IMPLEMENTATION_PARTIALLY_EVIDENCED"
            )
        for field in ("candidateReferences",):
            if field in requirement:
                existing[field] = list(dict.fromkeys([*existing.get(field, []), *requirement[field]]))
    return list(merged.values())