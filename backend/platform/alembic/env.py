import asyncio
from typing import Literal

from alembic.autogenerate.api import AutogenContext
from alembic.util import CommandError
from sqlalchemy.engine import Connection

from alembic import context
from app.core.config import Settings
from app.core.exceptions import DatabaseConfigurationError
from app.db.base import UTCDateTime
from app.db.models import Base
from app.db.session import Database, connection_url

config = context.config
target_metadata = Base.metadata


def render_type(kind: str, item: object, context: AutogenContext) -> str | Literal[False]:
    if kind == "type" and isinstance(item, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def migration_settings() -> Settings:
    configured = config.attributes.get("settings")
    settings = configured if isinstance(configured, Settings) else Settings()
    if settings.database_url is None:
        raise CommandError("DATABASE_URL is required before running database migrations.")
    return settings


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_item=render_type,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    database = Database(migration_settings())
    if database.engine is None:
        raise DatabaseConfigurationError()
    try:
        async with database.engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await database.dispose()


if context.is_offline_mode():
    context.configure(
        url=connection_url(migration_settings()),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()
elif config.attributes.get("connection") is not None:
    run_migrations(config.attributes["connection"])
else:
    asyncio.run(run_async_migrations())
