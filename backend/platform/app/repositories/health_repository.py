from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DatabaseSchemaNotReadyError
from app.db import SCHEMA_REVISION


class HealthRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def verify_schema(self) -> None:
        await self.session.execute(text("SELECT 1"))
        connection = await self.session.connection()
        has_revision_table = await connection.run_sync(
            lambda sync_connection: inspect(sync_connection).has_table("alembic_version")
        )
        if not has_revision_table:
            raise DatabaseSchemaNotReadyError()
        revisions = (
            (await self.session.execute(text("SELECT version_num FROM alembic_version")))
            .scalars()
            .all()
        )
        if revisions != [SCHEMA_REVISION]:
            raise DatabaseSchemaNotReadyError()
