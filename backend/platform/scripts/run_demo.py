import argparse
from pathlib import Path

import uvicorn
from alembic.config import Config

from alembic import command
from app.application import create_app
from app.core.config import Settings
from app.core.constants import Environment


def demo_settings(data_directory: Path) -> Settings:
    directory = data_directory.resolve()
    return Settings(
        _env_file=None,
        app_name="Test Intelligence Platform - Mock Demo",
        app_env=Environment.TEST,
        debug=False,
        auth_enabled=False,
        database_url="sqlite+aiosqlite:///" + (directory / "demo.db").as_posix(),
        database_echo=False,
        storage_path=str(directory / "uploads"),
        llm_provider="mock",
        embeddings_enabled=False,
        jira_enabled=False,
        github_enabled=False,
        gitlab_enabled=False,
        api_v1_prefix="/api/v1",
        docs_enabled=True,
        ingestion_workers=1,
    )


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Run the isolated, explicitly mocked TIP demo.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data-dir", type=Path, default=root / "storage" / "mock-demo")
    arguments = parser.parse_args()
    if not 1024 <= arguments.port <= 65535:
        parser.error("Use an unprivileged port between 1024 and 65535.")
    settings = demo_settings(arguments.data_dir)
    arguments.data_dir.mkdir(parents=True, exist_ok=True)
    migration = Config(str(root / "alembic.ini"))
    migration.attributes["settings"] = settings
    command.upgrade(migration, "head")
    print(
        "Mock demo only: local test database and mocked integrations; no live APIs are contacted."
    )
    uvicorn.run(
        create_app(settings),
        host="127.0.0.1",
        port=arguments.port,
        workers=1,
        access_log=False,
        server_header=False,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
