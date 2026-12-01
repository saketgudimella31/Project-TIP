from collections.abc import Callable
from typing import cast

import sqlparse
from sqlparse.exceptions import SQLParseError

from app.analyzers.base import AnalysisResult, Component


class SQLAnalyzer:
    def analyze(self, content: str, relative_path: str) -> AnalysisResult:
        result = AnalysisResult(
            language="sql",
            limitations=[
                "SQL is parsed as text and never executed; "
                "dynamic SQL and schema semantics are unresolved."
            ],
        )
        if len(content) > 2_000_000:
            result.limitations.append("SQL input exceeds the bounded parser size.")
            return result
        try:
            cursor = 0
            for index, statement in enumerate(sqlparse.split(content), 1):
                if index > 1000:
                    result.limitations.append(
                        "SQL statement inventory was limited to 1000 entries."
                    )
                    break
                offset = content.find(statement, cursor)
                if offset < 0:
                    continue
                parsed = sqlparse.parse(statement)
                result.components.append(
                    Component(
                        kind="sql_statement",
                        name=f"statement_{index}",
                        start_line=content[:offset].count("\n") + 1,
                        end_line=content[: offset + len(statement)].count("\n") + 1,
                        details={
                            "operation": cast(Callable[[], str], parsed[0].get_type)()
                            if parsed
                            else "UNKNOWN"
                        },
                    )
                )
                cursor = offset + len(statement)
        except (SQLParseError, RecursionError, ValueError):
            result.limitations.append("SQL could not be safely parsed; retain text evidence.")
        return result
