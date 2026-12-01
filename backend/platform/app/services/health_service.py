import asyncio

from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.core.config import Settings
from app.core.exceptions import DatabaseConfigurationError, DatabaseUnavailableError
from app.db.session import Database
from app.repositories.health_repository import HealthRepository
from app.schemas.health import HealthStatus


class HealthService:
    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database

    def liveness(self) -> HealthStatus:
        return HealthStatus(
            status="UP",
            service=self.settings.app_name,
            version=__version__,
            checks={"application": "up"},
        )

    async def readiness(self) -> HealthStatus:
        if not self.database.configured:
            raise DatabaseConfigurationError()
        try:
            async with asyncio.timeout(self.settings.readiness_timeout_seconds):
                async with self.database.session() as session:
                    await HealthRepository(session).verify_schema()
        except (SQLAlchemyError, TimeoutError):
            raise DatabaseUnavailableError() from None
        return HealthStatus(
            status="READY",
            service=self.settings.app_name,
            version=__version__,
            checks={"database": "ready", "schema": "current"},
        )
