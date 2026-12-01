from pathlib import Path

from pydantic_settings import SettingsConfigDict

from .config import Settings


def platform_settings(config: Settings):
    from app.core.config import Settings as PlatformSettings

    class IntegratedSettings(PlatformSettings):
        model_config = SettingsConfigDict(
            env_file=config.platform_env_file,
            env_prefix="TIP_PLATFORM_",
        )

    settings = IntegratedSettings()
    if settings.storage_path == "storage":
        settings = settings.model_copy(update={"storage_path": str(config.data_dir / "platform")})
    return settings


def create_platform_app(config: Settings):
    from app.application import create_app

    return create_app(platform_settings(config), configure_app_logging=False)


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    settings = platform_settings(Settings())
    if settings.database_url is None:
        raise ValueError("Set TIP_PLATFORM_DATABASE_URL before running platform migrations.")
    migration_config = Config(str(Path(__file__).resolve().parents[1] / "platform" / "alembic.ini"))
    migration_config.attributes["settings"] = settings
    command.upgrade(migration_config, "head")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Explicit platform database migrations")
    parser.add_argument("command", choices=["migrate"])
    parser.parse_args()
    migrate()