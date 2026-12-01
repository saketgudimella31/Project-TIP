from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.core.exceptions import DatabaseConfigurationError


def connection_url(settings: Settings) -> URL:
    if settings.database_url is None:
        raise DatabaseConfigurationError()
    url = make_url(settings.database_url.get_secret_value())
    if url.get_backend_name() == "mssql":
        query = {
            ("driver" if key.lower() == "driver" else key): value
            for key, value in url.query.items()
        }
        normalized_keys = {key.lower() for key in query}
        if "encrypt" not in normalized_keys:
            query["Encrypt"] = "yes"
        if "trustservercertificate" not in normalized_keys:
            query["TrustServerCertificate"] = "no"
        url = url.set(query=query)
    return url


class Database:
    def __init__(self, settings: Settings) -> None:
        self.engine: AsyncEngine | None = None
        self._sessions: async_sessionmaker[AsyncSession] | None = None
        if settings.database_url is None:
            return
        url = connection_url(settings)
        if url.get_backend_name() == "mssql":
            self.engine = create_async_engine(
                url,
                echo=False,
                hide_parameters=True,
                pool_pre_ping=True,
                pool_size=settings.database_pool_size,
                max_overflow=settings.database_max_overflow,
                pool_timeout=settings.database_pool_timeout_seconds,
                pool_recycle=settings.database_pool_recycle_seconds,
                connect_args={"timeout": settings.database_connect_timeout_seconds},
            )
        else:
            self.engine = create_async_engine(url, echo=False, hide_parameters=True)
            event.listen(self.engine.sync_engine, "connect", enable_test_foreign_keys)
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

    @property
    def configured(self) -> bool:
        return self._sessions is not None

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        if self._sessions is None:
            raise DatabaseConfigurationError()
        async with self._sessions() as session:
            yield session

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        async with self.session() as session, session.begin():
            yield session

    async def dispose(self) -> None:
        if self.engine is not None:
            await self.engine.dispose()


def enable_test_foreign_keys(connection: Any, record: Any) -> None:
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
