"""Verified credentials retained only in this local backend process."""

import json
import threading
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from .config import Settings
from .extraction import Extractor, JiraStoryError, jira_request_auth, jira_stories
from .gateway import Gateway, GatewayError
from .models import GenerationOptions, StoryEvidence
from .qtest import (
    QTestError, check_import_access, create_qtest_module, list_qtest_applications,
    list_qtest_modules, resolve_qtest_module,
)
from .qtest_logging import qtest_request


class GatewayConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str | None = Field(default=None, min_length=1, max_length=200)
    consumer_key: SecretStr = Field(min_length=1, max_length=4096)
    hmac_secret: SecretStr = Field(min_length=1, max_length=4096)


class GatewayModelCheck(GenerationOptions):
    model: str = Field(min_length=1, max_length=200)
    confirmed: bool = Field(default=False, strict=True)


def verify_gateway(config: Settings, *, max_output_tokens: int | None = None) -> None:
    gateway = Gateway(config)
    try:
        kwargs = {"max_output_tokens": max_output_tokens} if max_output_tokens is not None else {}
        result = gateway.complete_json(
            'Connection check only. Return {"connected": true} as JSON.',
            {"connection_check": True},
            **kwargs,
        )
        if result.get("connected") is not True:
            raise HTTPException(502, "Gateway returned an invalid connection-check response")
    except GatewayError as error:
        code = error.status_code
        raise HTTPException(
            502,
            error.public_message or (
                f"AI Gateway connection check failed{f' (HTTP {code})' if code else ''}. "
                "Verify model access and the gateway's request contract. No settings were changed."
            ),
        ) from None
    except httpx.TimeoutException:
        raise HTTPException(504, "AI Gateway check timed out. No settings were changed or retried.") from None
    except httpx.RequestError:
        raise HTTPException(502, "Could not reach the configured AI Gateway. Check network/proxy/VPN connectivity.") from None
    except ValueError:
        raise HTTPException(400, "Gateway signing or model configuration is invalid") from None
    finally:
        gateway.close()


class QTestConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: int = Field(strict=True, gt=0)
    module_id: int | None = Field(default=None, strict=True, gt=0)
    token: SecretStr = Field(min_length=1, max_length=4096)

    @field_validator("token")
    @classmethod
    def bearer_token(cls, value: SecretStr):
        token = value.get_secret_value().strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        if not token or any(ord(char) < 33 or ord(char) > 126 for char in token):
            raise ValueError("Provide a valid qTest API token")
        return SecretStr(token)


class QTestModuleLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: int = Field(strict=True, gt=0, le=9007199254740991)
    reference: str = Field(min_length=1, max_length=2048)
    reference_type: Literal["requirement", "module", "url"] = "url"


class QTestDestination(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: int = Field(strict=True, gt=0, le=9007199254740991)
    module_id: int | None = Field(default=None, strict=True, gt=0, le=9007199254740991)


class QTestModuleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_id: int = Field(strict=True, gt=0, le=9007199254740991)
    name: str = Field(min_length=1, max_length=500)
    parent_id: int | None = Field(default=None, strict=True, gt=0, le=9007199254740991)
    confirmed: bool = Field(default=False, strict=True)


class JiraConnection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(default="", max_length=320)
    token: SecretStr = Field(min_length=1, max_length=4096)
    auth_method: Literal["basic", "bearer"] | None = None

    @field_validator("token")
    @classmethod
    def api_token(cls, value: SecretStr):
        token = value.get_secret_value().strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        if not token or any(ord(char) < 33 or ord(char) > 126 for char in token):
            raise ValueError("Provide a valid Jira API token")
        return SecretStr(token)


class JiraEvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    issue_keys: list[Annotated[str, Field(max_length=100, pattern=r"^[A-Za-z][A-Za-z0-9_]*-\d+$")]] = Field(min_length=1, max_length=20)


class ConnectionSessions:
    def __init__(self, settings: Settings, audit=None):
        self.settings = settings
        self.audit = audit
        self.lock = threading.RLock()
        self.gateway: Settings | None = None
        self.qtest: QTestConnection | None = None
        self.jira: JiraConnection | None = None
        self.revisions = {"gateway": 0, "qtest": 0, "jira": 0}
        self.qtest_module_creation_in_progress = False

    def begin(self, service: str) -> int:
        with self.lock:
            self.revisions[service] += 1
            return self.revisions[service]

    def verified(self, service: str, value, revision: int):
        with self.lock:
            if self.revisions[service] != revision:
                raise HTTPException(409, "Connection check was superseded or disconnected; credentials were not retained")
            setattr(self, service, value)

    def clear(self):
        with self.lock:
            self.gateway = None
            self.qtest = None
            self.jira = None
            for service in self.revisions:
                self.revisions[service] += 1

    def gateway_settings(self) -> Settings:
        with self.lock:
            config = self.gateway or self.settings
            if self.jira is not None:
                config = config.model_copy(update={
                    "jira_email": self.jira.email, "jira_token": self.jira.token,
                    "jira_auth_method": self.jira.auth_method or config.jira_auth_method,
                })
            return config

    def analysis_settings(self, *, uses_jira: bool) -> Settings:
        with self.lock:
            if self.settings.require_connection_sessions:
                if self.gateway is None:
                    raise ValueError("Verify and connect AI Gateway on the dashboard before analysis")
                if uses_jira and self.jira is None:
                    raise ValueError("Verify and connect Jira in Supporting evidence before importing stories")
            return self.gateway_settings()

    def qtest_token(self, project_id: int) -> str:
        return self.qtest_destination(project_id)[0]

    def qtest_destination(self, project_id: int) -> tuple[str, int | None]:
        with self.lock:
            if self.qtest is None or self.qtest.project_id != project_id:
                raise ValueError("Connect qTest for this project before continuing")
            return self.qtest.token.get_secret_value(), self.qtest.module_id

    def status(self):
        with self.lock:
            return {
                "gateway_connected": self.gateway is not None,
                "gateway_configured": bool(self.settings.gateway_url),
                "qtest_connected": self.qtest is not None,
                "qtest_configured": bool(self.settings.qtest_base_url),
                "qtest_project_id": self.qtest.project_id if self.qtest else None,
                "qtest_module_id": self.qtest.module_id if self.qtest else None,
                "qtest_connection_revision": self.revisions["qtest"],
                "jira_configured": bool(self.settings.jira_base_url),
                "jira_base_url": self.settings.jira_base_url,
                "jira_connected": self.jira is not None,
                "jira_auth_method": self.jira.auth_method if self.jira is not None else self.settings.jira_auth_method,
                "require_connection_sessions": self.settings.require_connection_sessions,
            }


def connection_router(sessions: ConnectionSessions, on_qtest_disconnect=None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/connections", tags=["connections"])

    def evidence_response(files: list[dict], response: Response):
        sizes = [len(item["content"].encode("utf-8")) for item in files]
        config = sessions.settings
        if (len(files) > config.max_files or sum(sizes) > config.max_upload_bytes
                or any(size > config.max_supporting_file_bytes for size in sizes)
                or any(len(item["content"]) > config.max_artifact_characters for item in files)):
            raise HTTPException(413, "The selected evidence exceeds the analysis input limits; fetch fewer records.")
        response.headers["Cache-Control"] = "no-store"
        return {"files": files}

    @router.get("")
    def status():
        return sessions.status()

    @router.get("/qtest/access")
    def qtest_access(response: Response, project_id: int = Query(gt=0)):
        response.headers["Cache-Control"] = "no-store"
        try:
            token = sessions.qtest_token(project_id)
            return check_import_access(sessions.settings.qtest_base_url, project_id, token, audit=sessions.audit)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    @router.get("/qtest/applications")
    def qtest_applications(response: Response, project_id: int = Query(gt=0, le=9007199254740991)):
        response.headers["Cache-Control"] = "no-store"
        with sessions.lock:
            candidate = sessions.qtest
            revision = sessions.revisions["qtest"]
            if candidate is None or candidate.project_id != project_id:
                raise HTTPException(400, "Connect qTest for this project before loading applications.")
        try:
            result = list_qtest_applications(
                sessions.settings.qtest_base_url, project_id, candidate.token.get_secret_value(),
                audit=sessions.audit,
            )
        except QTestError as error:
            raise HTTPException(502, str(error)) from None
        with sessions.lock:
            if sessions.qtest is not candidate or sessions.revisions["qtest"] != revision:
                raise HTTPException(409, "qTest connection changed; reload the application list.")
        return result

    @router.post("/jira/evidence")
    def jira_evidence(body: JiraEvidenceRequest, response: Response):
        with sessions.lock:
            candidate = sessions.jira
            revision = sessions.revisions["jira"]
            if candidate is None:
                raise HTTPException(400, "Connect Jira in Supporting evidence before fetching stories.")
            config = sessions.gateway_settings()
        try:
            artifacts = jira_stories(body.issue_keys, config, Extractor(config))
            files = []
            for artifact in artifacts:
                record = json.loads(artifact.content)
                story = StoryEvidence(id=artifact.externalId, title=record["title"], description=artifact.content)
                files.append({"name": f"jira-{artifact.externalId}.json",
                              "content": json.dumps([story.model_dump(mode="json")], ensure_ascii=False)})
        except httpx.TimeoutException:
            raise HTTPException(504, "The Jira story request timed out. No evidence was added.") from None
        except httpx.RequestError:
            raise HTTPException(502, "Could not reach the configured Jira server. No evidence was added.") from None
        except JiraStoryError as error:
            raise HTTPException(502, f"{error} No evidence was added.") from None
        except ValueError:
            raise HTTPException(502, "Jira stories could not be fetched. Check issue keys, access, and evidence size limits.") from None
        with sessions.lock:
            if sessions.jira is not candidate or sessions.revisions["jira"] != revision:
                raise HTTPException(409, "Jira connection changed; fetch the stories again.")
            return evidence_response(files, response)

    @router.get("/qtest/modules")
    def qtest_modules(response: Response, project_id: int = Query(gt=0, le=9007199254740991)):
        response.headers["Cache-Control"] = "no-store"
        with sessions.lock:
            candidate = sessions.qtest
            if candidate is None or candidate.project_id != project_id:
                raise HTTPException(400, "Connect qTest for this project before selecting a module.")
            revision = sessions.revisions["qtest"]
        try:
            result = list_qtest_modules(
                sessions.settings.qtest_base_url, project_id, candidate.token.get_secret_value(), audit=sessions.audit,
            )
        except QTestError as error:
            raise HTTPException(502, str(error)) from None
        with sessions.lock:
            if sessions.qtest is not candidate or sessions.revisions["qtest"] != revision:
                raise HTTPException(409, "qTest connection changed. Refresh the module list.")
            return result

    @router.post("/qtest/destination")
    def select_qtest_destination(body: QTestDestination, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with sessions.lock:
            candidate = sessions.qtest
            if candidate is None or candidate.project_id != body.project_id:
                raise HTTPException(400, "Connect qTest for this project before selecting a module.")
            revision = sessions.begin("qtest")
        try:
            result = resolve_qtest_module(
                sessions.settings.qtest_base_url, body.project_id, candidate.token.get_secret_value(),
                str(body.module_id), "module", audit=sessions.audit,
            ) if body.module_id is not None else {
                "project_id": body.project_id, "module_id": None, "module_name": "Requirements / Project root",
            }
        except QTestError as error:
            raise HTTPException(400, str(error)) from None
        with sessions.lock:
            sessions.verified("qtest", candidate.model_copy(update={"module_id": body.module_id}), revision)
            return {**result, "connection": sessions.status()}

    @router.post("/qtest/modules", status_code=201)
    def add_qtest_module(body: QTestModuleCreate, response: Response):
        response.headers["Cache-Control"] = "no-store"
        if not body.confirmed:
            raise HTTPException(400, "Confirm creation of a module in qTest before continuing.")
        with sessions.lock:
            candidate = sessions.qtest
            if candidate is None or candidate.project_id != body.project_id:
                raise HTTPException(400, "Connect qTest for this project before creating a module.")
            if sessions.qtest_module_creation_in_progress:
                raise HTTPException(409, "A qTest module is already being created. Wait for its outcome.")
            sessions.qtest_module_creation_in_progress = True
            revision = sessions.begin("qtest")
        try:
            def authorize():
                with sessions.lock:
                    if sessions.qtest is not candidate or sessions.revisions["qtest"] != revision:
                        raise HTTPException(409, "qTest connection changed. No module was created.")

            result = create_qtest_module(
                sessions.settings.qtest_base_url, body.project_id, candidate.token.get_secret_value(),
                body.name, body.parent_id, audit=sessions.audit, authorize=authorize,
            )
            with sessions.lock:
                if sessions.qtest is not candidate or sessions.revisions["qtest"] != revision:
                    raise HTTPException(409, "qTest connection changed. A module may have been created; check qTest before retrying. The destination was not changed.")
                sessions.verified("qtest", candidate.model_copy(update={"module_id": result["module_id"]}), revision)
                return {**result, "connection": sessions.status()}
        except QTestError as error:
            raise HTTPException(502, str(error)) from None
        finally:
            with sessions.lock:
                sessions.qtest_module_creation_in_progress = False

    @router.post("/qtest/resolve-module")
    def resolve_module(body: QTestModuleLookup, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with sessions.lock:
            candidate = sessions.qtest
            if candidate is None or candidate.project_id != body.project_id:
                raise HTTPException(400, "Connect qTest for this project before resolving a module")
            revision = sessions.begin("qtest")
        try:
            resolved = resolve_qtest_module(
                sessions.settings.qtest_base_url, body.project_id, candidate.token.get_secret_value(),
                body.reference, body.reference_type, audit=sessions.audit,
            )
        except QTestError as error:
            raise HTTPException(400, str(error)) from None
        except ValueError:
            raise HTTPException(400, "Invalid qTest reference. The destination was not changed.") from None
        with sessions.lock:
            sessions.verified("qtest", candidate.model_copy(update={"module_id": resolved["module_id"]}), revision)
            return {**resolved, "connection": sessions.status()}

    @router.post("/gateway/check")
    def check_gateway_model(body: GatewayModelCheck):
        if not body.confirmed:
            raise HTTPException(400, "Confirm the model check; it sends a billable synthetic request")
        with sessions.lock:
            if sessions.gateway is None:
                raise HTTPException(401, "Verify and connect AI Gateway on the dashboard first")
            connected = sessions.gateway
            revision = sessions.revisions["gateway"]
        try:
            selected = connected.for_analysis(**body.model_settings())
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        verify_gateway(selected, max_output_tokens=selected.model_output_token_reserve)
        with sessions.lock:
            if revision != sessions.revisions["gateway"] or sessions.gateway is not connected:
                raise HTTPException(409, "Gateway connection changed during the check; verify again")
        return {
            "model": body.model,
            "request_model": selected.gateway_model,
            "parameters": {
                **selected.generation_parameters(),
                selected.gateway_output_token_parameter: selected.model_output_token_reserve,
            },
            "request_timeout_seconds": selected.gateway_timeout,
            "message": (
                "Synthetic JSON check passed for these settings. This does not guarantee "
                "full analysis success or prove that the provider applied every setting."
            ),
        }

    @router.post("/gateway")
    def connect_gateway(body: GatewayConnection):
        revision = sessions.begin("gateway")
        config = sessions.settings
        if not config.gateway_url:
            raise HTTPException(400, "Configure TIP_GATEWAY_URL on the backend first")
        if not config.model_profiles():
            raise HTTPException(400, "Configure administrator model profiles and token budgets before connecting")
        try:
            candidate = config.model_copy(update={
                "gateway_api_key": body.consumer_key,
                "gateway_app_consumer_key": body.consumer_key,
                "gateway_hmac_secret": body.hmac_secret,
            }).for_analysis(body.model, None)
        except ValueError:
            raise HTTPException(400, "Gateway model configuration is invalid") from None
        verify_gateway(candidate)
        sessions.verified("gateway", candidate, revision)
        return sessions.status()

    @router.post("/qtest")
    def connect_qtest(body: QTestConnection):
        revision = sessions.begin("qtest")
        if not sessions.settings.qtest_base_url:
            raise HTTPException(400, "Configure TIP_QTEST_BASE_URL on the backend first")
        project_url = f"{sessions.settings.qtest_base_url}/api/v3/projects/{body.project_id}"
        headers = {
            "Authorization": f"Bearer {body.token.get_secret_value()}",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(timeout=30, follow_redirects=False) as client:
                response = qtest_request(client, "GET", project_url, headers=headers,
                                         audit=sessions.audit, operation="connect", project_id=body.project_id)
        except httpx.RequestError:
            raise HTTPException(502, "Could not reach the configured qTest server") from None
        if response.status_code != 200:
            if response.status_code == 401:
                explanation = (
                    "qTest rejected the credentials or project access. "
                    "Verify the API token, project ID, and privileges. "
                )
            elif response.status_code == 403:
                explanation = (
                    "Access to the selected project was forbidden. Check the token account's "
                    "project access and any proxy restrictions. "
                )
            elif response.status_code == 404:
                explanation = "The selected project was not found. Check the project ID and qTest instance base URL. "
            else:
                explanation = (
                    "The project check failed. Verify the qTest API base URL "
                    "and service availability with your administrator. "
                )
            raise HTTPException(
                502, f"qTest connection check returned HTTP {response.status_code}. "
                f"{explanation}No requirements were uploaded.",
            )
        try:
            project = response.json()
        except ValueError:
            raise HTTPException(502, "qTest returned an invalid project response") from None
        if not isinstance(project, dict) or type(project.get("id")) is not int or project["id"] != body.project_id:
            raise HTTPException(502, "qTest did not confirm the selected project")
        # A previously selected module is not trusted for the managed upload flow.
        sessions.verified("qtest", body.model_copy(update={"module_id": None}), revision)
        return sessions.status()

    @router.post("/jira")
    def connect_jira(body: JiraConnection):
        revision = sessions.begin("jira")
        config = sessions.settings
        if not config.jira_base_url:
            raise HTTPException(400, "Restart the backend to load the preconfigured Jira server.")
        if config.jira_api_version not in {"2", "3"}:
            raise HTTPException(400, "TIP_JIRA_API_VERSION must be 2 or 3")
        if body.auth_method and config.jira_auth_method not in {"auto", body.auth_method}:
            raise HTTPException(400, "The requested Jira authentication method conflicts with the administrator configuration.")
        config = config.model_copy(update={
            "jira_email": body.email, "jira_token": body.token,
            "jira_auth_method": body.auth_method or config.jira_auth_method,
        })
        try:
            auth, headers = jira_request_auth(config)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        try:
            with httpx.Client(timeout=30, follow_redirects=False, auth=auth, headers=headers) as client:
                response = client.get(
                    f"{config.jira_base_url}/rest/api/{config.jira_api_version}/myself",
                )
        except httpx.TimeoutException:
            raise HTTPException(504, "The Jira connection check timed out. Credentials were not changed.") from None
        except httpx.RequestError:
            raise HTTPException(502, "Could not reach the configured Jira server") from None
        if response.status_code != 200:
            explanation = (
                "Jira denied REST API access. Check this service account's token permissions and Jira access policy."
                if response.status_code == 403
                else "Verify the token and the configured authentication method."
            )
            raise HTTPException(
                502, f"Jira connection check returned HTTP {response.status_code}. {explanation}",
            )
        try:
            identity = response.json()
        except ValueError:
            raise HTTPException(502, "Jira returned an invalid identity response") from None
        if not isinstance(identity, dict) or not any(
            isinstance(identity.get(field), str) and identity[field].strip() for field in ("accountId", "name")
        ):
            raise HTTPException(502, "Jira did not return an authenticated user")
        if identity.get("active") is False:
            raise HTTPException(403, "The Jira account is inactive. Credentials were not changed.")
        sessions.verified("jira", body.model_copy(update={"auth_method": "basic" if auth is not None else "bearer"}), revision)
        return sessions.status()

    @router.delete("/{service}")
    def disconnect(service: str):
        with sessions.lock:
            if service == "gateway":
                sessions.gateway = None
            elif service == "qtest":
                sessions.qtest = None
            elif service == "jira":
                sessions.jira = None
            else:
                raise HTTPException(404, "Unknown connection")
            sessions.revisions[service] += 1
        if service == "qtest" and on_qtest_disconnect is not None:
            on_qtest_disconnect()
        return sessions.status()

    return router
