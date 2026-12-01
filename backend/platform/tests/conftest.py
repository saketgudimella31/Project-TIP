import os
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.application import create_app
from app.core.config import Settings
from app.db.session import Database


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    names = {name.upper() for name in Settings.model_fields}
    for variable in list(os.environ):
        if variable.upper() in names:
            monkeypatch.delenv(variable)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, app_env="test")


@pytest.fixture
def application(settings: Settings) -> FastAPI:
    return create_app(settings, configure_app_logging=False)


@pytest.fixture
def client_factory() -> Callable[[FastAPI], AbstractAsyncContextManager[AsyncClient]]:
    @asynccontextmanager
    async def open_client(application: FastAPI) -> AsyncIterator[AsyncClient]:
        async with application.router.lifespan_context(application):
            async with AsyncClient(
                transport=ASGITransport(app=application, raise_app_exceptions=False),
                base_url="http://testserver",
            ) as test_client:
                yield test_client

    return open_client


@pytest.fixture
async def client(
    application: FastAPI,
    client_factory: Callable[[FastAPI], AbstractAsyncContextManager[AsyncClient]],
) -> AsyncIterator[AsyncClient]:
    async with client_factory(application) as test_client:
        yield test_client


@pytest.fixture
def migrated_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr(f"sqlite+aiosqlite:///{(tmp_path / 'tip.db').as_posix()}"),
        storage_path=str(tmp_path / "storage"),
    )
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["settings"] = settings
    command.upgrade(config, "head")
    return settings


@pytest.fixture
async def database(migrated_settings: Settings) -> AsyncIterator[Database]:
    database = Database(migrated_settings)
    try:
        yield database
    finally:
        await database.dispose()


@pytest.fixture
def project_application(migrated_settings: Settings) -> FastAPI:
    return create_app(migrated_settings, configure_app_logging=False)


@pytest.fixture
async def project_client(
    project_application: FastAPI,
    client_factory: Callable[[FastAPI], AbstractAsyncContextManager[AsyncClient]],
) -> AsyncIterator[AsyncClient]:
    async with client_factory(project_application) as client:
        yield client
