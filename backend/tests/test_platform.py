from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from tip.app import create_app
from tip.config import Settings
from tip.platform import platform_settings


def test_platform_mount_initializes_services_without_replacing_tip(tmp_path, monkeypatch):
    monkeypatch.setenv("TIP_PLATFORM_APP_ENV", "test")
    monkeypatch.setenv("TIP_PLATFORM_LLM_PROVIDER", "mock")
    monkeypatch.delenv("TIP_PLATFORM_DATABASE_URL", raising=False)
    config = Settings(
        _env_file=None, data_dir=tmp_path, platform_enabled=True,
        platform_env_file=tmp_path / "absent.env",
    )
    with TestClient(create_app(config)) as client:
        assert client.get("/api/v1/health").status_code == 200
        schema = client.get("/platform/openapi.json")
        assert schema.status_code == 200
        paths = schema.json()["paths"]
        assert "/api/v1/projects" in paths
        assert any("training" in path for path in paths)
        assert any("coverage" in path for path in paths)
        assert client.app.state.platform.state.job_runner is not None
        assert client.app.state.platform.state.settings.storage_path == str(tmp_path / "platform")
        assert client.get("/api/v1/configuration").json()["platform_enabled"] is True
        assert client.get("/platform/docs", headers={"host": "remote.example"}).status_code == 403


def test_platform_configuration_is_separate_and_opt_in(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "not-a-connection-string")
    config = Settings(_env_file=None, data_dir=tmp_path, platform_env_file=tmp_path / "absent.env")
    assert config.platform_enabled is False
    assert platform_settings(config).database_url is None
    with TestClient(create_app(config)) as client:
        assert client.get("/platform/openapi.json").status_code == 404
        assert client.get("/api/v1/configuration").json()["platform_enabled"] is False


def test_mounted_platform_persists_projects_requirements_and_review_history(tmp_path, monkeypatch):
    monkeypatch.setenv("TIP_PLATFORM_APP_ENV", "test")
    monkeypatch.setenv("TIP_PLATFORM_DATABASE_URL", f"sqlite+aiosqlite:///{(tmp_path / 'platform.db').as_posix()}")
    config = Settings(
        _env_file=None, data_dir=tmp_path / "tip", platform_enabled=True,
        platform_env_file=tmp_path / "absent.env",
    )
    migrations = Config(str(Path(__file__).resolve().parents[1] / "platform" / "alembic.ini"))
    migrations.attributes["settings"] = platform_settings(config)
    command.upgrade(migrations, "head")
    with TestClient(create_app(config)) as client:
        project = client.post("/platform/api/v1/projects", json={"name": "Integrated project"})
        assert project.status_code == 201, project.text
        project_id = project.json()["data"]["id"]
        requirement = client.post(f"/platform/api/v1/projects/{project_id}/requirements", json={
            "title": "<strong>Account retrieval</strong>",
            "description": "Retrieve the supplied account.",
            "acceptance_criteria": ["When requested, return the supplied account."],
        })
        assert requirement.status_code == 201, requirement.text
        candidate = requirement.json()["data"]
        assert candidate["title"] == "Account retrieval"
        reviewed = client.post(f"/platform/api/v1/requirements/{candidate['id']}/review", json={
            "expected_version": candidate["version"], "action": "APPROVE",
        })
        assert reviewed.status_code == 200, reviewed.text
        history = client.get(f"/platform/api/v1/requirements/{candidate['id']}/history")
        assert history.status_code == 200, history.text
        assert history.json()["pagination"]["total_items"] == 2
        assert client.get("/api/v1/health").status_code == 200
    with TestClient(create_app(config)) as restarted:
        assert restarted.get(f"/platform/api/v1/projects/{project_id}").status_code == 200