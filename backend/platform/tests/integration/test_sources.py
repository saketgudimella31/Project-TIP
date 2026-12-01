import base64
import hashlib
import io
import zipfile
from uuid import UUID, uuid4

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from app.db.models import SourceFile
from app.db.session import Database


async def project_id(client: AsyncClient) -> str:
    return (await client.post("/api/v1/projects", json={"name": "Source tests"})).json()["data"][
        "id"
    ]


async def test_file_upload_inventory_partial_report_and_private_content(
    project_client: AsyncClient,
    project_application: FastAPI,
    database: Database,
) -> None:
    project = await project_id(project_client)
    raw = b'from fastapi import FastAPI\napi_key = "secret-canary"\n'
    response = await project_client.post(
        f"/api/v1/projects/{project}/sources/files",
        files=[
            ("files", ("app/main.py", raw, "text/plain")),
            ("files", ("app/copy.py", raw, "text/plain")),
            ("files", ("tool.exe", b"bad", "application/octet-stream")),
            ("files", ("image.py", b"\x89PNG\r\n\x1a\n", "text/plain")),
        ],
    )
    assert response.status_code == 202, response.text
    receipt = response.json()["data"]
    await project_application.state.job_runner.drain()
    job = await project_client.get(f"/api/v1/jobs/{receipt['job']['id']}")
    assert job.json()["data"]["status"] == "PARTIALLY_SUCCEEDED"
    source_path = f"/api/v1/projects/{project}/sources/{receipt['source']['id']}"
    source = (await project_client.get(source_path)).json()["data"]
    assert source["accepted_file_count"] == 2
    assert source["rejected_file_count"] == 2
    assert source["duplicate_file_count"] == 1
    files = (await project_client.get(source_path + "/files")).json()["data"]
    assert len(files) == 2 and any(file["duplicate_of_file_id"] for file in files)
    assert all("content" not in file and "staged_id" not in file for file in files)
    inventory = (
        await project_client.get(f"/api/v1/projects/{project}/inventory?kind=FILE&language=python")
    ).json()
    assert inventory["pagination"]["total_items"] == 2
    assert inventory["data"][0]["uncertainty"]
    report = await project_client.get(source_path + "/report?severity=REJECTED&page_size=1")
    assert report.json()["pagination"]["total_items"] == 2
    assert "secret-canary" not in report.text
    async with database.session() as session:
        stored = await session.scalar(
            select(SourceFile).where(SourceFile.project_id == UUID(project))
        )
        assert stored is not None and "secret-canary" not in stored.content
    assert not (project_application.state.upload_storage.root / UUID(source["id"]).hex).exists()


async def test_chunk_upload_is_resumable_idempotent_and_checks_completion(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project = await project_id(project_client)
    endpoint = f"/api/v1/projects/{project}/sources/chunks"
    raw = 'title = "caf\u00e9"\n'.encode()
    boundary = raw.index(b"\xc3") + 1
    chunks = [raw[:boundary], raw[boundary:]]
    first_payload = {
        "relative_path": "app/example.py",
        "chunk_index": 1,
        "total_chunks": 2,
        "content_base64": base64.b64encode(chunks[1]).decode(),
        "expected_file_hash": hashlib.sha256(raw).hexdigest(),
    }
    headers = {"Idempotency-Key": str(uuid4())}
    first = await project_client.post(endpoint, json=first_payload, headers=headers)
    assert first.status_code == 200, first.text
    source_id = first.json()["data"]["source"]["id"]
    assert (await project_client.post(endpoint, json=first_payload, headers=headers)).json()[
        "data"
    ]["duplicate"]
    source_path = f"/api/v1/projects/{project}/sources/{source_id}"
    incomplete = await project_client.post(source_path + "/complete", json={})
    assert incomplete.status_code == 409
    assert incomplete.json()["error"]["code"] == "UPLOAD_INCOMPLETE"
    conflict = {
        **first_payload,
        "source_id": source_id,
        "content_base64": base64.b64encode(b"changed").decode(),
    }
    assert (await project_client.post(endpoint, json=conflict)).status_code == 409
    second = {
        **first_payload,
        "source_id": source_id,
        "chunk_index": 0,
        "content_base64": base64.b64encode(chunks[0]).decode(),
    }
    assert (await project_client.post(endpoint, json=second)).status_code == 200
    parts = (await project_client.get(source_path + "/chunks")).json()["data"]
    assert [part["chunk_index"] for part in parts] == [0, 1]
    completed = await project_client.post(
        source_path + "/complete", json={"expected_file_count": 1, "expected_total_bytes": len(raw)}
    )
    assert completed.status_code == 202, completed.text
    job_id = completed.json()["data"]["job"]["id"]
    await project_application.state.job_runner.drain()
    assert (await project_client.get(f"/api/v1/jobs/{job_id}")).json()["data"][
        "status"
    ] == "SUCCEEDED"
    repeated = await project_client.post(source_path + "/complete", json={})
    assert repeated.json()["data"]["job"]["id"] == job_id
    assert repeated.json()["data"]["duplicate"]
    files = (await project_client.get(source_path + "/files")).json()["data"]
    assert files[0]["content_hash"] == hashlib.sha256(raw).hexdigest()


async def test_zip_upload_uses_normalized_ingestion(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project = await project_id(project_client)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("app/main.py", "value = 1\n")
        archive.writestr("docs/README.md", "# Application\n")
    response = await project_client.post(
        f"/api/v1/projects/{project}/sources/zip",
        files={"file": ("project.zip", stream.getvalue(), "application/zip")},
    )
    assert response.status_code == 202, response.text
    await project_application.state.job_runner.drain()
    receipt = response.json()["data"]
    assert (await project_client.get(f"/api/v1/jobs/{receipt['job']['id']}")).json()["data"][
        "status"
    ] == "SUCCEEDED"
    paths = (
        await project_client.get(
            f"/api/v1/projects/{project}/sources/{receipt['source']['id']}/files"
        )
    ).json()["data"]
    assert {file["relative_path"] for file in paths} == {"app/main.py", "docs/README.md"}


async def test_upload_idempotency_and_cross_project_isolation(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project, other = await project_id(project_client), await project_id(project_client)
    endpoint = f"/api/v1/projects/{project}/sources/files"
    headers = {"Idempotency-Key": str(uuid4())}
    first = await project_client.post(
        endpoint, files={"files": ("one.py", b"value = 1")}, headers=headers
    )
    await project_application.state.job_runner.drain()
    second = await project_client.post(
        endpoint, files={"files": ("one.py", b"value = 1")}, headers=headers
    )
    assert second.json()["data"]["duplicate"]
    source_id = first.json()["data"]["source"]["id"]
    assert second.json()["data"]["source"]["id"] == source_id
    assert (
        await project_client.post(
            endpoint, files={"files": ("one.py", b"different")}, headers=headers
        )
    ).status_code == 409
    isolated = await project_client.get(f"/api/v1/projects/{other}/sources/{source_id}/files")
    assert isolated.status_code == 404
    assert (
        await project_client.get(f"/api/v1/projects/{other}/inventory?source_id={source_id}")
    ).status_code == 404
    sources = (await project_client.get(f"/api/v1/projects/{project}/sources?kind=FILES")).json()
    assert sources["pagination"]["total_items"] == 1
    assert sources["data"][0]["job_id"] == first.json()["data"]["job"]["id"]


async def test_unsafe_zip_is_a_safe_failed_job(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project = await project_id(project_client)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("../escape.py", "sensitive-source-canary")
    response = await project_client.post(
        f"/api/v1/projects/{project}/sources/zip", files={"file": ("unsafe.zip", stream.getvalue())}
    )
    assert response.status_code == 202
    await project_application.state.job_runner.drain()
    job = await project_client.get(f"/api/v1/jobs/{response.json()['data']['job']['id']}")
    assert job.json()["data"]["status"] == "FAILED"
    assert job.json()["data"]["error_code"] in {"UNSAFE_ARCHIVE", "UNSAFE_FILE_PATH"}
    assert "canary" not in job.text
