from typing import Literal, Protocol
from uuid import NAMESPACE_URL, uuid5

from fastapi import Request

from app.core.config import Settings
from app.core.constants import Environment
from app.core.exceptions import AuthenticationConfigurationError
from app.schemas.identity import Identity


class AuthenticationProvider(Protocol):
    @property
    def mode(self) -> Literal["development", "enterprise"]: ...

    async def authenticate(self, request: Request) -> Identity: ...


class DevelopmentAuthenticationProvider:
    def __init__(self, settings: Settings) -> None:
        if settings.auth_enabled or settings.app_env not in {Environment.LOCAL, Environment.TEST}:
            raise AuthenticationConfigurationError()
        self._identity = Identity(
            id=uuid5(NAMESPACE_URL, f"tip:development:{settings.development_user_id}"),
            subject=settings.development_user_id,
            display_name=settings.development_user_name,
            roles=(settings.development_user_role,),
            authentication_mode="development",
        )

    @property
    def mode(self) -> Literal["development"]:
        return "development"

    async def authenticate(self, request: Request) -> Identity:
        # Client-supplied identity/role headers never override server-side development identity.
        return self._identity


def resolve_authentication_provider(
    settings: Settings, provider: AuthenticationProvider | None
) -> AuthenticationProvider:
    if provider is None:
        if settings.auth_enabled:
            raise AuthenticationConfigurationError()
        return DevelopmentAuthenticationProvider(settings)
    if provider.mode == "development" and (
        settings.auth_enabled or settings.app_env not in {Environment.LOCAL, Environment.TEST}
    ):
        raise AuthenticationConfigurationError()
    return provider
