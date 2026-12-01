import argparse
import asyncio
import csv
import io
import json
from time import monotonic
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx


class SmokeFailure(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def validate_target(value: str) -> str:
    parsed = urlsplit(value)
    try:
        valid_port = parsed.port is not None and 1024 <= parsed.port <= 65535
    except ValueError:
        valid_port = False
    require(
        parsed.scheme == "http"
        and parsed.hostname in {"127.0.0.1", "::1"}
        and valid_port
        and parsed.path in {"", "/"}
        and parsed.username is None
        and parsed.password is None
        and not parsed.query
        and not parsed.fragment,
        "Use an explicit loopback HTTP origin and unprivileged port for the mock demo.",
    )
    return value.rstrip("/")


async def verify_mock_target(client: httpx.AsyncClient) -> None:
    # Never run mutation checks against an ordinary or live-configured TIP server.
    response = await client.get("/api/v1/health/live")
    require(response.status_code == 200, "The demo liveness endpoint is unavailable.")
    require(
        response.json()["data"]["service"] == "Test Intelligence Platform - Mock Demo",
        "Refusing to modify a server not explicitly labelled as the TIP mock demo.",
    )
    response = await client.get("/api/v1/integrations?page_size=100")
    require(response.status_code == 200, "The demo integration inventory is unavailable.")
    slots = response.json()["data"]
    require(
        bool(slots)
        and all(item["mode"] in {"mock", "disabled"} and not item["connected"] for item in slots),
        "Refusing to run when any integration is live or connected.",
    )


class DemoSmoke:
    def __init__(self, client: httpx.AsyncClient, job_timeout: float = 60) -> None:
        self.client = client
        self.job_timeout = job_timeout

    async def call(
        self, method: str, path: str, expected: int = 200, **arguments: Any
    ) -> dict[str, Any]:
        response = await self.client.request(method, "/api/v1" + path, **arguments)
        require(response.status_code == expected, f"{method} {path}: unexpected HTTP status.")
        UUID(response.headers["X-Request-ID"])
        body: dict[str, Any] = response.json()
        return body

    async def resource(
        self, method: str, path: str, expected: int = 200, **arguments: Any
    ) -> dict[str, Any]:
        body = await self.call(method, path, expected, **arguments)
        result: dict[str, Any] = body["data"]
        return result

    async def items(self, path: str) -> list[dict[str, Any]]:
        body = await self.call("GET", path)
        result: list[dict[str, Any]] = body["data"]
        return result

    async def workflow(
        self, path: str, expected_job: str = "SUCCEEDED", **arguments: Any
    ) -> dict[str, Any]:
        receipt = await self.resource("POST", path, 202, **arguments)
        deadline = monotonic() + self.job_timeout
        while monotonic() < deadline:
            job = await self.resource("GET", "/jobs/" + receipt["job"]["id"])
            if job["status"] in {"SUCCEEDED", "PARTIALLY_SUCCEEDED", "FAILED", "CANCELLED"}:
                require(job["status"] == expected_job, f"Workflow {path} did not succeed.")
                return receipt
        raise SmokeFailure(f"Workflow {path} exceeded the smoke-check deadline.")

    async def coverage(self, prefix: str) -> dict[str, Any]:
        await self.workflow(prefix + "/coverage/calculate", json={})
        row = await self.resource("GET", prefix + "/coverage")
        result: dict[str, Any] = row["metrics"]
        return result

    async def run(self, keep_project: bool) -> None:
        await verify_mock_target(self.client)
        ready = await self.resource("GET", "/health/ready")
        require(ready["status"] == "READY", "The demo database is not migrated and ready.")
        schema = (await self.client.get("/openapi.json")).json()
        require(
            "/api/v1/projects/{project_id}/coverage" in schema["paths"], "OpenAPI is incomplete."
        )
        project = await self.resource(
            "POST",
            "/projects",
            201,
            json={
                "name": "Mock smoke " + str(uuid4()),
                "description": "Synthetic verification data.",
            },
        )
        prefix = "/projects/" + project["id"]
        print("Created a synthetic mock verification project.")

        metrics = await self.coverage(prefix)
        require(metrics["status"] == "NOT_CALCULABLE", "Empty coverage must not divide by zero.")
        source = (
            b"from fastapi import FastAPI\napp = FastAPI()\n"
            b"@app.get('/accounts')\ndef accounts():\n    return []\n"
        )
        uploaded = await self.workflow(
            prefix + "/sources/files", files={"files": ("main.py", source, "text/plain")}
        )
        analysis = await self.workflow(
            prefix + "/analysis", json={"source_ids": [uploaded["source"]["id"]]}
        )
        run = await self.resource("GET", "/analysis-runs/" + analysis["run_id"])
        require(run["status"] == "SUCCEEDED", "Static analysis failed.")
        chunks = await self.items(prefix + "/source-chunks?component_type=endpoint")
        require(bool(chunks), "Analysis did not preserve endpoint evidence.")
        await self.workflow(
            prefix + "/requirements/generate", json={"chunk_ids": [chunks[0]["id"]]}
        )
        candidate = (await self.items(prefix + "/requirements"))[0]
        require(candidate["status"] == "PENDING_REVIEW", "AI output was automatically approved.")
        require(candidate["generation_method"] == "MOCK", "Generation was not explicitly mocked.")
        evidence = await self.items("/requirements/" + candidate["id"] + "/evidence")
        require(bool(evidence), "Generated requirement lacks evidence.")
        approved = await self.resource(
            "POST",
            "/requirements/" + candidate["id"] + "/review",
            json={
                "expected_version": candidate["version"],
                "action": "APPROVE",
                "comments": "Synthetic tester review.",
            },
        )
        history = await self.call("GET", "/requirements/" + candidate["id"] + "/history")
        require(history["pagination"]["total_items"] == 2, "Requirement history was not preserved.")
        print("Upload -> analysis -> evidence -> mock generation -> explicit review: passed.")

        connection = await self.resource("POST", "/integrations/jira/test-connection")
        require(connection["mode"] == "mock" and not connection["connected"], "Jira is not mocked.")
        await self.workflow(prefix + "/jira/sync", json={"project_key": "MOCK"})
        issues = await self.call("GET", prefix + "/jira/issues?page_size=2")
        require(issues["pagination"]["total_items"] == 4, "Mock Jira normalization is incomplete.")
        print("Read-only mock Jira synchronization and pagination: passed.")

        manual_content = {
            "title": "Synthetic account lock rule",
            "description": "Lock the account after five failed login attempts.",
            "acceptance_criteria": ["Account is locked after the fifth failed attempt."],
        }
        manual = await self.resource("POST", prefix + "/requirements", 201, json=manual_content)
        await self.resource("POST", prefix + "/requirements", 201, json=manual_content)
        await self.workflow(prefix + "/requirements/compare", json={"include_jira": True})
        matches = await self.items(prefix + "/requirement-matches")
        exact = next((item for item in matches if item["similarity_score"] == 1), None)
        require(exact is not None, "Exact duplicate comparison was not suggested.")
        if exact is not None:
            await self.resource(
                "POST",
                "/requirement-matches/" + exact["id"] + "/review",
                json={"expected_version": exact["version"], "decision": "CONFIRM"},
            )
        require(
            len(await self.items(prefix + "/requirements")) == 3,
            "Comparison automatically merged data.",
        )
        manual = await self.resource(
            "POST",
            "/requirements/" + manual["id"] + "/review",
            json={"expected_version": manual["version"], "action": "APPROVE"},
        )
        print("Comparison suggests duplicates and records review without merging: passed.")

        case_payload = {
            "title": "Synthetic account endpoint test",
            "objective": "Retrieve account details.",
            "automation_status": "AUTOMATED",
            "requirement_references": [approved["id"]],
            "steps": [{"action": "Request accounts", "expected_result": "Accounts returned"}],
        }
        case = await self.resource("POST", prefix + "/test-cases", 201, json=case_payload)
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=["title", "steps", "external_id"])
        writer.writeheader()
        writer.writerow(
            {
                "title": "Imported smoke test",
                "steps": json.dumps(case_payload["steps"]),
                "external_id": "SMOKE-CSV",
            }
        )
        imported = await self.workflow(
            prefix + "/test-cases/import",
            files={"file": ("cases.csv", stream.getvalue().encode(), "text/csv")},
        )
        report = await self.resource("GET", "/test-case-imports/" + imported["run_id"])
        require(report["created"] == 1 and report["rejected"] == 0, "CSV import did not validate.")
        for provider in ("qtest", "tosca"):
            slot = await self.resource(
                "POST", f"/integrations/test-management/{provider}/test-connection"
            )
            require(
                slot["mode"] == "mock" and not slot["connected"],
                "Test-management slot claimed a live connection.",
            )
        await self.workflow(
            prefix + "/traceability/generate", json={"requirement_ids": [approved["id"]]}
        )
        mapping = (await self.items(prefix + "/traceability"))[0]
        require(mapping["approval_status"] == "SUGGESTED", "Mapping was automatically approved.")
        require(
            (await self.coverage(prefix))["coverage_percentage"] == 0,
            "Suggestion received coverage credit.",
        )
        mapping = await self.resource(
            "POST",
            "/traceability/" + mapping["id"] + "/review",
            json={"expected_version": mapping["version"], "decision": "APPROVE"},
        )
        metrics = await self.coverage(prefix)
        require(
            metrics["coverage_percentage"] == 50,
            "Only the confirmed requirement should be covered.",
        )
        require(
            metrics["automation_coverage_percentage"] == 50, "Automation coverage is inconsistent."
        )
        print("Manual/CSV tests, mapping review, and approved-only coverage: passed.")

        await self.workflow(
            prefix + "/coverage/gap-suggestions/generate",
            json={
                "requirement_id": manual["id"],
                "expected_requirement_version": manual["version"],
            },
        )
        gap = (await self.items(prefix + "/coverage/gap-suggestions"))[0]
        require(
            gap["generation_mode"] == "mock" and gap["review_status"] == "SUGGESTED",
            "Gap is not a mock suggestion.",
        )
        await self.resource(
            "POST",
            "/gap-suggestions/" + gap["id"] + "/review",
            json={"expected_version": gap["version"], "decision": "APPROVE"},
        )
        require(
            (await self.coverage(prefix))["coverage_percentage"] == 50,
            "Gap approval granted coverage.",
        )
        require(
            len(await self.items(prefix + "/test-cases")) == 2, "Gap approval created test cases."
        )

        for format_name in ("JSON", "CSV"):
            export = await self.workflow(
                prefix + "/exports", json={"format": format_name, "resource": "requirements"}
            )
            result = await self.resource("GET", "/exports/" + export["run_id"])
            require(result["download_available"], "Report export is unavailable.")
            download = await self.client.get("/api/v1/exports/" + export["run_id"] + "/download")
            require(
                download.status_code == 200 and bool(download.content), "Report download failed."
            )
        print("Reviewed gap suggestions give no coverage; JSON/CSV exports: passed.")

        require(
            not await self.items(prefix + "/training-records"),
            "Corrections were automatically curated.",
        )
        record = await self.resource(
            "POST",
            prefix + "/training-records",
            201,
            json={
                "source_kind": "REQUIREMENT",
                "source_id": approved["id"],
                "source_version": approved["version"],
                "dataset_version": "smoke-v1",
            },
        )
        require(not record["reviewer_approved"], "Curated data was automatically approved.")
        await self.call(
            "POST",
            "/training-records/" + record["id"] + "/review",
            409,
            json={"expected_version": record["version"], "decision": "APPROVE"},
        )
        await self.resource(
            "POST",
            "/training-records/" + record["id"] + "/review",
            json={
                "expected_version": record["version"],
                "decision": "APPROVE",
                "quality_confirmed": True,
                "redaction_confirmed": True,
            },
        )
        dataset = await self.workflow(
            prefix + "/training-datasets/export", json={"dataset_version": "smoke-v1"}
        )
        exported = await self.resource("GET", "/exports/" + dataset["run_id"])
        require(not exported["metadata"]["training_executed"], "Export must not execute training.")
        downloaded = await self.client.get("/api/v1/exports/" + dataset["run_id"] + "/download")
        require(downloaded.status_code == 200, "Curated dataset download failed.")
        rows = [json.loads(line) for line in downloaded.text.splitlines()]
        require(
            len(rows) == 1 and rows[0]["data_quality_status"] == "APPROVED",
            "Dataset contains unapproved data.",
        )
        print(
            "Explicit curation, quality/redaction review and JSONL export without training: passed."
        )

        await self.resource(
            "PATCH",
            "/test-cases/" + case["id"],
            json={
                "expected_version": case["version"],
                "content": {**case_payload, "objective": "Changed synthetic intent."},
            },
        )
        stale = await self.coverage(prefix)
        require(
            stale["coverage_percentage"] == 0 and stale["stale_mappings"] >= 1,
            "Changed evidence retained coverage credit.",
        )
        if not keep_project:
            current = await self.resource("GET", prefix)
            await self.resource("DELETE", prefix + "?expected_version=" + str(current["version"]))
            print("Changed evidence invalidated coverage; synthetic project archived.")
        else:
            print(
                "Changed evidence invalidated coverage; retained synthetic project: "
                + project["id"]
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the complete local TIP mock workflow.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--keep-project", action="store_true")
    arguments = parser.parse_args()

    async def execute() -> None:
        base_url = validate_target(arguments.base_url)
        async with httpx.AsyncClient(
            base_url=base_url, trust_env=False, timeout=15, follow_redirects=False
        ) as client:
            await DemoSmoke(client).run(arguments.keep_project)

    try:
        asyncio.run(execute())
    except (SmokeFailure, httpx.HTTPError, KeyError, ValueError, TypeError) as error:
        print(
            str(error)
            if isinstance(error, SmokeFailure)
            else "Smoke failed: server unavailable or response contract invalid."
        )
        return 1
    print("Complete mock workflow passed. No live integration or model training was executed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
