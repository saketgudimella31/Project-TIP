from collections.abc import Generator
from typing import Protocol

import httpx

from app.core.config import Settings
from app.integrations.jira.exceptions import JiraConfigurationError


class JiraAuthenticationStrategy(Protocol):
    def authentication(self) -> httpx.Auth: ...


class JiraServiceAccountAuthentication:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def authentication(self) -> httpx.Auth:
        username = self.settings.jira_service_account_username
        token = self.settings.jira_service_account_token
        if username is None or token is None:
            raise JiraConfigurationError()
        return httpx.BasicAuth(username.get_secret_value(), token.get_secret_value())


class JiraBearerTokenAuthentication:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def authentication(self) -> httpx.Auth:
        token = self.settings.jira_bearer_token
        if token is None:
            raise JiraConfigurationError()
        return _BearerAuth(token.get_secret_value())


def jira_authentication(settings: Settings) -> JiraAuthenticationStrategy:
    if settings.jira_auth_type == "bearer_token":
        return JiraBearerTokenAuthentication(settings)
    return JiraServiceAccountAuthentication(settings)


class _BearerAuth(httpx.Auth):
    def __init__(self, token: str) -> None:
        self.token = token

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        request.headers["Authorization"] = f"Bearer {self.token}"
        yield request
