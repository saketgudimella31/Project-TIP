import configparser
import json
import re
from pathlib import PurePosixPath
from xml.etree.ElementTree import ParseError

import yaml
from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

from app.analyzers.base import AnalysisResult, Component


class ConfigurationAnalyzer:
    def analyze(self, content: str, relative_path: str) -> AnalysisResult:
        extension = PurePosixPath(relative_path).suffix.lower()
        language = {".json": "json", ".yaml": "yaml", ".yml": "yaml", ".xml": "xml"}.get(
            extension, "text"
        )
        result = AnalysisResult(
            language=language,
            limitations=["Artifact structure only; business behavior is not inferred."],
        )
        if len(content) > 2_000_000:
            result.limitations.append(
                "Artifact exceeds the bounded parser size; retain text evidence."
            )
            return result
        details: dict[str, object] = {}
        try:
            if language == "json":
                value = json.loads(content)
                details["keys"] = list(value)[:100] if isinstance(value, dict) else []
            elif language == "yaml":
                if (
                    sum(isinstance(token, yaml.tokens.AliasToken) for token in yaml.scan(content))
                    > 32
                ):
                    raise ValueError("Alias limit")
                value = yaml.safe_load(content)
                details["keys"] = (
                    [str(key) for key in value][:100] if isinstance(value, dict) else []
                )
            elif language == "xml":
                root = fromstring(
                    content, forbid_dtd=True, forbid_entities=True, forbid_external=True
                )
                details["root"] = root.tag
            elif extension in {".ini", ".cfg"}:
                parser = configparser.ConfigParser(interpolation=None)
                parser.read_string(content)
                details["sections"] = parser.sections()[:100]
        except (
            ValueError,
            RecursionError,
            yaml.YAMLError,
            ParseError,
            DefusedXmlException,
            configparser.Error,
        ):
            result.limitations.append(
                "Artifact could not be safely parsed; text evidence is retained."
            )
        result.components.append(
            Component(
                kind="artifact",
                name=relative_path,
                start_line=1,
                end_line=max(1, len(content.splitlines())),
                details=details,
            )
        )
        if language == "yaml" or extension in {".ini", ".cfg"}:
            sections = list(re.finditer(r"(?m)^(?:\[[^\]\r\n]+\]|[A-Za-z_][\w.-]*:)\s*", content))[
                :100
            ]
            for index, match in enumerate(sections):
                start = content[: match.start()].count("\n") + 1
                end = (
                    content[: sections[index + 1].start()].count("\n")
                    if index + 1 < len(sections)
                    else max(1, len(content.splitlines()))
                )
                result.components.append(
                    Component(
                        kind="configuration_section",
                        name=match.group().strip(),
                        start_line=start,
                        end_line=max(start, end),
                    )
                )
        return result
