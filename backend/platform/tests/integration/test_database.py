import asyncio
import os
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import inspect, select, text
from sqlalchemy.dialects import mssql, sqlite
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.schema import CreateTable

from app.application import create_app
from app.core.config import Settings
from app.core.exceptions import DatabaseConfigurationError
from app.db import SCHEMA_REVISION
from app.db.base import Base, UTCDateTime
from app.db.models import AuditEvent, User
from app.db.session import Database, connection_url
from app.repositories.health_repository import HealthRepository

type ClientFactory = Callable[[FastAPI], AbstractAsyncContextManager[AsyncClient]]


def migration_config(settings: Settings) -> Config:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    config.attributes["settings"] = settings
    return config


async def test_transactions_persist_across_engine_restarts(migrated_settings: Settings) -> None:
    database = Database(migrated_settings)
    user = User(identity_provider="development", external_subject="tester", display_name="Tester")
    async with database.transaction() as session:
        session.add(user)
    await database.dispose()

    restarted = Database(migrated_settings)
    try:
        async with restarted.session() as session:
            persisted = await session.get(User, user.id)
            assert persisted is not None
            assert persisted.version == 1
            assert persisted.created_at.tzinfo == UTC
            assert persisted.updated_at.tzinfo == UTC
            await HealthRepository(session).verify_schema()
    finally:
        await restarted.dispose()


async def test_failed_unit_of_work_is_rolled_back(migrated_settings: Settings) -> None:
    database = Database(migrated_settings)
    try:
        with pytest.raises(RuntimeError, match="rollback"):
            async with database.transaction() as session:
                session.add(
                    User(
                        identity_provider="development",
                        external_subject="rollback",
                        display_name="Tester",
                    )
                )
                await session.flush()
                raise RuntimeError("rollback")
        async with database.session() as session:
            assert (await session.scalars(select(User))).all() == []
    finally:
        await database.dispose()


async def test_optimistic_concurrency_prevents_overwrite(migrated_settings: Settings) -> None:
    database = Database(migrated_settings)
    try:
        async with database.transaction() as session:
            user = User(
                identity_provider="development",
                external_subject="versioned",
                display_name="Initial",
            )
            session.add(user)
        async with database.session() as first, database.session() as second:
            first_copy = await first.get(User, user.id)
            second_copy = await second.get(User, user.id)
            assert first_copy is not None and second_copy is not None
            first_copy.display_name = "First edit"
            await first.commit()
            second_copy.display_name = "Conflicting edit"
            with pytest.raises(StaleDataError):
                await second.commit()
            await second.rollback()
    finally:
        await database.dispose()


async def test_audit_events_cannot_be_mutated_through_orm(migrated_settings: Settings) -> None:
    database = Database(migrated_settings)
    try:
        async with database.transaction() as session:
            audit = AuditEvent(
                event_type="FOUNDATION_TEST", entity_type="system", request_id=uuid4()
            )
            session.add(audit)
        with pytest.raises(ValueError, match="append-only"):
            async with database.transaction() as session:
                persisted = await session.get(AuditEvent, audit.id)
                assert persisted is not None
                persisted.event_type = "MODIFIED"
        with pytest.raises(ValueError, match="append-only"):
            async with database.transaction() as session:
                persisted = await session.get(AuditEvent, audit.id)
                assert persisted is not None
                await session.delete(persisted)
    finally:
        await database.dispose()


async def test_migration_matches_model_metadata(migrated_settings: Settings) -> None:
    database = Database(migrated_settings)
    assert database.engine is not None
    try:
        async with database.engine.connect() as connection:
            differences = await connection.run_sync(
                lambda sync_connection: compare_metadata(
                    MigrationContext.configure(sync_connection), Base.metadata
                )
            )
            assert differences == []
    finally:
        await database.dispose()


def test_migrations_can_downgrade_and_upgrade(migrated_settings: Settings) -> None:
    config = migration_config(migrated_settings)
    command.downgrade(config, "base")

    async def table_names() -> list[str]:
        database = Database(migrated_settings)
        assert database.engine is not None
        try:
            async with database.engine.connect() as connection:
                return await connection.run_sync(
                    lambda sync_connection: inspect(sync_connection).get_table_names()
                )
        finally:
            await database.dispose()

    assert asyncio.run(table_names()) == ["alembic_version"]
    command.upgrade(config, "head")
    assert set(asyncio.run(table_names())) == {"alembic_version", *Base.metadata.tables}


def test_sql_server_ddl_and_offline_migration() -> None:
    ddl = str(CreateTable(User.__table__).compile(dialect=mssql.dialect()))
    assert "UNIQUEIDENTIFIER" in ddl
    assert "DATETIMEOFFSET" in ddl
    assert "NVARCHAR" in ddl
    settings = Settings(
        _env_file=None,
        database_url="mssql+aioodbc://user:credential-canary@server/tip?driver=ODBC+Driver+18+for+SQL+Server",
    )
    config = migration_config(settings)
    output = StringIO()
    config.output_buffer = output
    command.upgrade(config, "head", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE users" in sql
    assert "CREATE TABLE audit_events" in sql
    assert SCHEMA_REVISION in sql
    assert "credential-canary" not in sql


def test_sql_server_connections_default_to_verified_encryption() -> None:
    settings = Settings(
        _env_file=None,
        database_url="mssql+aioodbc://server/tip?driver=ODBC+Driver+18+for+SQL+Server",
    )
    query = connection_url(settings).query
    assert query["Encrypt"] == "yes"
    assert query["TrustServerCertificate"] == "no"


async def test_database_can_be_unconfigured_but_cannot_open_a_session() -> None:
    database = Database(Settings(_env_file=None))
    assert not database.configured
    with pytest.raises(DatabaseConfigurationError):
        async with database.session():
            pytest.fail("A session must not be created without configuration.")
    await database.dispose()


def test_utc_type_rejects_naive_values_and_normalizes_offsets() -> None:
    column_type = UTCDateTime()
    with pytest.raises(ValueError, match="timezone"):
        column_type.process_bind_param(datetime(2026, 1, 1), sqlite.dialect())
    value = datetime(2026, 1, 1, 12, tzinfo=timezone(timedelta(hours=5)))
    assert column_type.process_bind_param(value, sqlite.dialect()) == datetime(
        2026, 1, 1, 7, tzinfo=UTC
    )


async def test_ready_endpoint_checks_a_migrated_database(
    migrated_settings: Settings, client_factory: ClientFactory
) -> None:
    application = create_app(migrated_settings, configure_app_logging=False)
    async with client_factory(application) as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "READY"
    assert response.json()["data"]["checks"] == {"database": "ready", "schema": "current"}


async def test_ready_endpoint_rejects_an_unmigrated_database(client_factory: ClientFactory) -> None:
    settings = Settings(_env_file=None, app_env="test", database_url="sqlite+aiosqlite:///:memory:")
    application = create_app(settings, configure_app_logging=False)
    async with client_factory(application) as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_SCHEMA_NOT_READY"


async def test_ready_endpoint_rejects_an_outdated_migration(
    migrated_settings: Settings, client_factory: ClientFactory
) -> None:
    database = Database(migrated_settings)
    try:
        async with database.transaction() as session:
            await session.execute(
                text("UPDATE alembic_version SET version_num = :revision"), {"revision": "outdated"}
            )
    finally:
        await database.dispose()
    async with client_factory(create_app(migrated_settings, configure_app_logging=False)) as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_SCHEMA_NOT_READY"


async def test_database_failure_is_sanitized(
    monkeypatch: pytest.MonkeyPatch, client_factory: ClientFactory
) -> None:
    failure = OperationalError("confidential-query", {}, RuntimeError("password-canary"))
    monkeypatch.setattr(HealthRepository, "verify_schema", AsyncMock(side_effect=failure))
    settings = Settings(_env_file=None, app_env="test", database_url="sqlite+aiosqlite:///:memory:")
    async with client_factory(create_app(settings, configure_app_logging=False)) as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "password-canary" not in response.text
    assert "confidential-query" not in response.text


async def test_database_readiness_has_a_bounded_deadline(
    monkeypatch: pytest.MonkeyPatch, client_factory: ClientFactory
) -> None:
    async def never_completes() -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(HealthRepository, "verify_schema", AsyncMock(side_effect=never_completes))
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        readiness_timeout_seconds=0.01,
    )
    async with client_factory(create_app(settings, configure_app_logging=False)) as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"


async def test_live_endpoint_does_not_connect_even_when_sql_server_is_configured(
    monkeypatch: pytest.MonkeyPatch, client_factory: ClientFactory
) -> None:
    connect = AsyncMock(side_effect=AssertionError("Liveness must not access SQL Server."))
    monkeypatch.setattr("aioodbc.connect", connect)
    settings = Settings(
        _env_file=None,
        database_url="mssql+aioodbc://server/tip?driver=ODBC+Driver+18+for+SQL+Server",
    )
    async with client_factory(create_app(settings, configure_app_logging=False)) as client:
        assert (await client.get("/api/v1/health/live")).status_code == 200
    connect.assert_not_called()


@pytest.mark.sqlserver
async def test_opt_in_live_sql_server_round_trip() -> None:
    url = os.environ.get("TIP_TEST_SQLSERVER_URL")
    if not url:
        pytest.skip("Set TIP_TEST_SQLSERVER_URL to run the explicitly opt-in SQL Server check.")
    settings = Settings(_env_file=None, app_env="test", database_url=SecretStr(url))
    assert connection_url(settings).get_backend_name() == "mssql"
    database = Database(settings)
    try:
        async with database.session() as session:
            await HealthRepository(session).verify_schema()
            user = User(
                identity_provider="test",
                external_subject=str(uuid4()),
                display_name="Transient test identity",
            )
            session.add(user)
            await session.flush()
            await session.refresh(user)
            assert user.created_at.tzinfo == UTC
            assert user.version == 1
            await session.rollback()
    finally:
        await database.dispose()
