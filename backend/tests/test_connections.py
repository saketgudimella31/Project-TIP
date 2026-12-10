import json
import io
import threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from docx import Document
import openpyxl

from tip.app import create_app
from tip.config import ModelProfile, Settings
from tip.gateway import Gateway, GatewayError, model_body
from tip.models import AnalysisOptions
from tip.outputs import _plain_description, canonical_requirements, create_final_document, create_qtest_workbook
from tip.service import Upload

from .test_workflow import input_context
from .fixtures import sample_result
from tip.extraction import Extractor, jira_stories


def configured(tmp_path, **overrides):
    profiles = overrides.pop("gateway_models", [ModelProfile(
        id="test-model", input_token_budget=64000, output_token_reserve=12000,
        context_token_limit=76000,
    )])
    return Settings(
        _env_file=None, data_dir=tmp_path, require_connection_sessions=True,
        gateway_url="https://gateway.example/completions",
        qtest_base_url="https://qtest.example", jira_base_url="https://jira.example",
        gateway_models=profiles,
        **overrides,
    )


def test_supplied_catalog_profiles_and_request_identifiers(tmp_path):
    config = Settings(_env_file=None, data_dir=tmp_path,
                      gateway_models_file=Path(__file__).parents[1] / "tip" / "model_profiles.json")
    profiles = config.model_profiles()
    assert len(profiles) == 12
    assert len({profile.id for profile in profiles}) == 12
    assert all("embedding" not in profile.id and profile.id != "mock" for profile in profiles)
    assert all(not profile.supports_temperature for profile in profiles)
    assert all(profile.request_model == profile.id for profile in profiles)
    assert all(profile.input_token_budget + profile.output_token_reserve == profile.context_token_limit for profile in profiles)
    selected = config.for_analysis("azure-openai-4o-east-2024-08-06", None)
    assert selected.gateway_model == "azure-openai-4o-east-2024-08-06"
    assert selected.gateway_temperature is None
    assert selected.model_input_token_budget == 120000
    assert selected.model_output_token_reserve == 8000
    assert selected.for_analysis("azure-openai-4o-east-2024-08-06", None).gateway_model == "azure-openai-4o-east-2024-08-06"
    assert config.for_analysis("azure-openai-5-2", None).model_input_token_budget == 272000
    assert config.model_copy(update={"gateway_models": []}).model_profiles() == []
    with TestClient(create_app(config)) as client:
        response = client.get("/api/v1/models")
        assert response.status_code == 200
        assert len(response.json()["models"]) == 12


def test_gateway_verification_uses_selected_catalog_model(tmp_path, monkeypatch):
    config = configured(tmp_path, gateway_models=[
        ModelProfile(id="deployment-a", request_model="request-a", input_token_budget=120000,
                     output_token_reserve=8000, context_token_limit=128000, supports_temperature=False),
        ModelProfile(id="deployment-b", request_model="request-b", input_token_budget=96000,
                     output_token_reserve=32000, context_token_limit=128000, supports_temperature=False),
    ])
    seen = []
    def verify(gateway, *args):
        seen.append(gateway.settings.gateway_model)
        return {"connected": True}
    monkeypatch.setattr(Gateway, "complete_json", verify)
    with TestClient(create_app(config)) as client:
        body = {"consumer_key": "key", "hmac_secret": "secret", "model": "deployment-b"}
        assert client.post("/api/v1/connections/gateway", json=body).status_code == 200
        assert seen == ["request-b"]
        body["model"] = "not-configured"
        assert client.post("/api/v1/connections/gateway", json=body).status_code == 400
        assert seen == ["request-b"]


@pytest.mark.parametrize("manual", [False, True])
@pytest.mark.parametrize("profile", json.loads(
    (Path(__file__).parents[1] / "tip" / "model_profiles.json").read_text(encoding="utf-8"),
), ids=lambda profile: profile["id"])
def test_catalog_models_preserve_selected_settings_on_wire(tmp_path, profile, manual):
    config = configured(
        tmp_path,
        gateway_models=[ModelProfile(id="other", input_token_budget=100,
                                     output_token_reserve=50, context_token_limit=150),
                        ModelProfile.model_validate(profile)],
        gateway_app_consumer_key="synthetic-key", gateway_hmac_secret="synthetic-secret",
    )
    parameters = {
        "temperature": 0.4, "top_p": 0.7, "reasoning_effort": "high", "verbosity": "low",
    } if manual else {}
    selected = config.for_analysis(
        profile["id"], parameters.get("temperature"), top_p=parameters.get("top_p"),
        reasoning_effort=parameters.get("reasoning_effort"), verbosity=parameters.get("verbosity"),
        max_output_tokens=2000, request_timeout_seconds=75, allow_unverified_parameters=manual,
    )
    artifacts = Extractor(selected).extract("orders.py", b"def order_status(): pass")
    expected = sample_result("Orders", input_context(), artifacts)
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"content": expected.model_dump_json()}}],
        })

    gateway = Gateway(selected)
    gateway.client.close()
    gateway.client = httpx.Client(transport=httpx.MockTransport(handle), timeout=selected.gateway_timeout)
    try:
        assert gateway.analyze("Orders", input_context(), artifacts) == expected
        gateway.complete_json("Return JSON", {"input": "synthetic"})
    finally:
        gateway.close()
    assert len(requests) == 2
    for request in requests:
        body = json.loads(request.content)
        assert body["model"] == profile["request_model"]
        token_parameter = profile.get("output_token_parameter", "max_tokens")
        assert body[token_parameter] == 2000
        assert {"max_tokens", "max_completion_tokens"}.intersection(body) == {token_parameter}
        assert {key: body[key] for key in (
            "temperature", "top_p", "reasoning_effort", "verbosity",
        ) if key in body} == parameters
        assert request.extensions["timeout"]["read"] == 75


@pytest.mark.parametrize("token_parameter", ["max_tokens", "max_completion_tokens"])
def test_custom_gateway_token_parameter_preserved_across_selection(tmp_path, token_parameter):
    config = configured(tmp_path, gateway_models=[ModelProfile(
        id="reasoning", request_model="custom-route", input_token_budget=64000,
        output_token_reserve=32000, context_token_limit=96000,
        output_token_parameter=token_parameter, supports_temperature=False,
    )])
    selected = config.for_analysis("reasoning", None, max_output_tokens=1234)
    assert selected.gateway_output_token_parameter == token_parameter
    artifacts = Extractor(selected).extract("orders.py", b"def order_status(): pass")
    request = json.loads(model_body("Orders", input_context(), artifacts, selected))
    assert request[token_parameter] == 1234
    assert selected.for_analysis("reasoning", None).gateway_output_token_parameter == token_parameter
    assert selected.for_analysis("reasoning", None).model_output_token_reserve == 32000


def mock_http(monkeypatch, handler):
    client = httpx.Client
    monkeypatch.setattr(
        "tip.connections.httpx.Client",
        lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs),
    )


@pytest.mark.parametrize("outcome", ["success", "forbidden", "disconnect", "reconnect", "wrong-project", "not-connected"])
def test_application_catalog_requires_current_project_session(tmp_path, monkeypatch, outcome):
    from tip.connections import QTestConnection
    from tip.qtest import QTestError

    app = create_app(configured(tmp_path))
    sessions = app.state.connections
    candidate = QTestConnection(project_id=232, token=SecretStr("synthetic-private-token"))
    if outcome != "not-connected":
        sessions.verified("qtest", candidate, sessions.begin("qtest"))
    calls = []

    def lookup(base_url, project_id, token, **kwargs):
        calls.append((base_url, project_id, token))
        if outcome == "forbidden":
            raise QTestError("qTest application lookup returned HTTP 403.")
        if outcome == "disconnect":
            sessions.clear()
        elif outcome == "reconnect":
            sessions.verified("qtest", candidate, sessions.begin("qtest"))
        return {"project_id": project_id, "field_id": 299,
                "applications": [{"label": "APM0001453|ERESXPRESS|ACH", "value": "71"}]}

    monkeypatch.setattr("tip.connections.list_qtest_applications", lookup)
    with TestClient(app) as client:
        response = client.get("/api/v1/connections/qtest/applications", params={
            "project_id": 233 if outcome == "wrong-project" else 232,
        })
    assert "synthetic-private-token" not in response.text
    if outcome == "success":
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["applications"][0]["label"] == "APM0001453|ERESXPRESS|ACH"
    elif outcome in {"disconnect", "reconnect"}:
        assert response.status_code == 409
    elif outcome == "forbidden":
        assert response.status_code == 502
        assert "HTTP 403" in response.json()["detail"]
    else:
        assert response.status_code == 400
        assert calls == []
    if calls:
        assert calls == [("https://qtest.example", 232, "synthetic-private-token")]


@pytest.mark.parametrize("outcome", ["success", "forbidden", "disconnect", "reconnect", "wrong-project", "not-connected"])
@pytest.mark.parametrize("url_only", [False, True])
def test_resolve_module_saves_verified_destination_without_upstream_writes(tmp_path, monkeypatch, outcome, url_only):
    from tip.connections import QTestConnection

    app = create_app(configured(tmp_path))
    sessions = app.state.connections
    candidate = QTestConnection(project_id=71, module_id=12, token=SecretStr("synthetic-private-token"))
    if outcome != "not-connected":
        sessions.verified("qtest", candidate, sessions.begin("qtest"))
    requests = []

    def handle(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer synthetic-private-token"
        if outcome == "forbidden":
            return httpx.Response(403, text="private-upstream-body")
        if request.url.path.endswith("/requirements/81"):
            if outcome == "disconnect":
                sessions.clear()
            elif outcome == "reconnect":
                sessions.verified("qtest", candidate.model_copy(update={"module_id": 44}), sessions.begin("qtest"))
            return httpx.Response(200, json={"id": 81, "parent_id": 69})
        return httpx.Response(200, json={"id": 69, "parent_id": 12, "name": "Destination"})

    mock_http(monkeypatch, handle)
    with TestClient(app) as client:
        response = client.post("/api/v1/connections/qtest/resolve-module", json={
            "project_id": 72 if outcome == "wrong-project" else 71,
            **({"reference": "https://qtest.example/p/71/portal/project#tab=requirements&object=5&id=81"}
               if url_only else {"reference": "81", "reference_type": "requirement"}),
        })
        assert "synthetic-private-token" not in response.text and "private-upstream-body" not in response.text
        if outcome == "success":
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            assert response.json()["module_id"] == 69
            assert response.json()["connection"]["qtest_module_id"] == 69
            assert sessions.qtest_destination(71) == ("synthetic-private-token", 69)
            assert len(requests) == 2
        elif outcome in {"disconnect", "reconnect"}:
            assert response.status_code == 409
            assert sessions.qtest is None if outcome == "disconnect" else sessions.qtest.module_id == 44
        else:
            assert response.status_code == 400
            assert sessions.qtest is None if outcome == "not-connected" else sessions.qtest.module_id == 12
            if outcome != "forbidden":
                assert requests == []


def test_module_catalog_and_explicit_destination_selection(tmp_path, monkeypatch):
    from tip.connections import QTestConnection

    app = create_app(configured(tmp_path))
    sessions = app.state.connections
    sessions.verified("qtest", QTestConnection(project_id=71, token=SecretStr("synthetic-token")), sessions.begin("qtest"))
    requests = []

    def handle(request):
        requests.append(request)
        assert request.method == "GET"
        if request.url.path.endswith("/modules"):
            assert request.url.params["expand"] == "descendants"
            return httpx.Response(200, json=[
                {"id": 12, "name": "Payments", "parent_id": 0, "children": [
                    {"id": 69, "name": "Rules", "parent_id": 12},
                ]},
            ])
        assert request.url.path.endswith("/modules/69")
        return httpx.Response(200, json={"id": 69, "name": "Rules", "parent_id": 12})

    mock_http(monkeypatch, handle)
    with TestClient(app) as client:
        catalog = client.get("/api/v1/connections/qtest/modules", params={"project_id": 71})
        assert catalog.status_code == 200
        assert catalog.headers["cache-control"] == "no-store"
        assert [module["path"] for module in catalog.json()["modules"]] == ["Payments", "Payments / Rules"]
        assert sessions.qtest.module_id is None
        selected = client.post("/api/v1/connections/qtest/destination", json={"project_id": 71, "module_id": 69})
        assert selected.status_code == 200
        assert selected.json()["connection"]["qtest_module_id"] == 69
        root = client.post("/api/v1/connections/qtest/destination", json={"project_id": 71, "module_id": None})
        assert root.status_code == 200 and root.json()["connection"]["qtest_module_id"] is None
        assert len(requests) == 2
        assert client.get("/api/v1/connections/qtest/modules", params={"project_id": 72}).status_code == 400
        assert len(requests) == 2


@pytest.mark.parametrize("outcome", ["denied", "invalid", "disconnected"])
def test_module_catalog_rejects_errors_and_stale_sessions(tmp_path, monkeypatch, outcome):
    from tip.connections import QTestConnection

    app = create_app(configured(tmp_path))
    sessions = app.state.connections
    sessions.verified("qtest", QTestConnection(project_id=71, token=SecretStr("synthetic-token")), sessions.begin("qtest"))

    def handle(request):
        if outcome == "denied":
            return httpx.Response(403, text="private-upstream-body")
        if outcome == "disconnected":
            sessions.clear()
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[{"id": 12, "name": "Payments", "children": [
            {"id": 12, "name": "Duplicate"},
        ]}])

    mock_http(monkeypatch, handle)
    with TestClient(app) as client:
        response = client.get("/api/v1/connections/qtest/modules", params={"project_id": 71})
    assert response.status_code == (409 if outcome == "disconnected" else 502)
    assert "synthetic-token" not in response.text and "private-upstream-body" not in response.text


@pytest.mark.parametrize("parent_id", [None, 12])
@pytest.mark.parametrize("outcome", ["success", "denied", "unconfirmed", "disconnect", "timeout", "invalid-response"])
def test_create_module_requires_confirmation_and_never_uploads_requirements(tmp_path, monkeypatch, parent_id, outcome):
    from tip.connections import QTestConnection

    app = create_app(configured(tmp_path))
    sessions = app.state.connections
    sessions.verified("qtest", QTestConnection(project_id=71, module_id=7, token=SecretStr("synthetic-token")), sessions.begin("qtest"))
    requests = []

    def handle(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer synthetic-token"
        if request.method == "GET":
            if request.url.path == "/api/v3/projects/71/modules/69":
                return httpx.Response(200, json={"id": 69, "name": "New requirements", "parent_id": parent_id or 0})
            assert request.url.path == "/api/v3/projects/71/modules/12"
            return httpx.Response(200, json={"id": 12, "name": "Parent"})
        assert request.method == "POST" and request.url.path == "/api/v3/projects/71/modules"
        assert json.loads(request.content) == {"name": "New requirements"}
        assert dict(request.url.params) == ({"parentId": "12"} if parent_id else {})
        if outcome == "denied":
            return httpx.Response(403, text="private-upstream-body")
        if outcome == "timeout":
            raise httpx.ReadTimeout("Timed out", request=request)
        if outcome == "invalid-response":
            return httpx.Response(201, json={"id": "not-a-numeric-id", "name": "New requirements"})
        if outcome == "disconnect":
            sessions.clear()
        return httpx.Response(201, json={"id": 69, "name": "New requirements", "parent_id": parent_id or 0})

    mock_http(monkeypatch, handle)
    with TestClient(app) as client:
        response = client.post("/api/v1/connections/qtest/modules", json={
            "project_id": 71, "name": " New requirements ", "parent_id": parent_id,
            "confirmed": outcome != "unconfirmed",
        })
        saved_destination = sessions.qtest.module_id if sessions.qtest is not None else None
    assert "synthetic-token" not in response.text and "private-upstream-body" not in response.text
    assert not sessions.qtest_module_creation_in_progress
    if outcome == "success":
        assert response.status_code == 201
        assert response.json()["connection"]["qtest_module_id"] == 69
        assert response.headers["cache-control"] == "no-store"
    elif outcome == "unconfirmed":
        assert response.status_code == 400 and requests == []
        assert saved_destination == 7
    elif outcome == "disconnect":
        assert response.status_code == 409 and sessions.qtest is None
        assert "may have been created" in response.text
    else:
        assert response.status_code == 502 and saved_destination == 7
        assert "HTTP 403" in response.text if outcome == "denied" else "check qtest before retrying" in response.text.lower()
    if outcome != "unconfirmed":
        assert sum(request.method == "POST" for request in requests) == 1


def test_model_check_uses_existing_session_and_exact_settings(tmp_path, monkeypatch):
    config = configured(tmp_path, gateway_models=[ModelProfile(
        id="selected", request_model="wire-model", input_token_budget=64000,
        output_token_reserve=8000, context_token_limit=72000, supports_temperature=False,
    )])
    app = create_app(config)
    session = app.state.connections
    candidate = config.model_copy(update={"gateway_app_consumer_key": SecretStr("synthetic-key"),
                                          "gateway_hmac_secret": SecretStr("synthetic-secret")})
    session.verified("gateway", candidate, session.begin("gateway"))
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"content": '{"connected": true}'}}],
        })

    mock_http(monkeypatch, handle)
    with TestClient(app) as client:
        response = client.post("/api/v1/connections/gateway/check", json={
            "model": "selected", "confirmed": True, "allow_unverified_parameters": True,
            "temperature": 0.4, "top_p": 0.7, "reasoning_effort": "high", "verbosity": "low",
            "max_output_tokens": 6000, "request_timeout_seconds": 75,
        })
        assert response.status_code == 200
        assert len(requests) == 1
        sent = json.loads(requests[0].content)
        assert sent["model"] == "wire-model"
        assert response.json()["parameters"] == {
            "max_tokens": 6000, "temperature": 0.4, "top_p": 0.7,
            "reasoning_effort": "high", "verbosity": "low",
        }
        for key, value in response.json()["parameters"].items():
            assert sent[key] == value
        assert requests[0].extensions["timeout"]["read"] == 75
        assert sent["messages"][1]["content"] == '{"connection_check": true}'
        assert "synthetic-key" not in response.text and "synthetic-secret" not in response.text
        assert session.gateway is candidate
        assert candidate.gateway_temperature == config.gateway_temperature


def test_model_check_requires_confirmation_session_and_valid_settings(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    calls = []
    monkeypatch.setattr(Gateway, "complete_json", lambda *args, **kwargs: calls.append(args))
    with TestClient(app) as client:
        path = "/api/v1/connections/gateway/check"
        assert client.post(path, json={"model": "test-model"}).status_code == 400
        assert client.post(path, json={"model": "test-model", "confirmed": "true"}).status_code == 422
        assert client.post(path, json={"model": "test-model", "confirmed": True}).status_code == 401
        sessions = app.state.connections
        sessions.verified("gateway", sessions.settings, sessions.begin("gateway"))
        for overrides in [
            {"model": "unknown"}, {"temperature": 3}, {"max_output_tokens": 12001},
            {"top_p": 0.7}, {"request_timeout_seconds": 601}, {"source_code": "must not be sent"},
        ]:
            response = client.post(path, json={"model": "test-model", "confirmed": True, **overrides})
            assert response.status_code == 422
        assert calls == []


@pytest.mark.parametrize("failure", ["http500", "disconnect", "timeout", "invalid-json"])
def test_model_check_reports_failure_without_retry_or_secret_leak(tmp_path, monkeypatch, failure):
    config = configured(tmp_path, gateway_app_consumer_key="synthetic-key", gateway_hmac_secret="synthetic-secret")
    app = create_app(config)
    sessions = app.state.connections
    sessions.verified("gateway", config, sessions.begin("gateway"))
    calls = []

    def handle(request):
        calls.append(request)
        if failure == "disconnect":
            raise httpx.RemoteProtocolError("private-transport-details", request=request)
        if failure == "timeout":
            raise httpx.ReadTimeout("private-transport-details", request=request)
        if failure == "invalid-json":
            return httpx.Response(200, text="private-response")
        return httpx.Response(500, headers={"apim-request-id": "2ffd0b70-46a5-4012-b6f6-41e40c9bc326"},
                              json={"error": {"code": "unsupported_parameter", "param": "response_format",
                                              "message": "private-response"}})

    mock_http(monkeypatch, handle)
    with TestClient(app) as client:
        response = client.post("/api/v1/connections/gateway/check", json={"model": "test-model", "confirmed": True})
        assert response.status_code == (504 if failure == "timeout" else 502)
        assert len(calls) == 1
        assert sessions.gateway is config
        for secret in ("synthetic-key", "synthetic-secret", "private-response", "private-transport-details"):
            assert secret not in response.text
        if failure == "http500":
            assert "response_format" in response.text
            assert "2ffd0b70-46a5-4012-b6f6-41e40c9bc326" in response.text
        if failure == "disconnect":
            assert "RemoteProtocolError" in response.text


def test_model_check_does_not_report_success_after_disconnect(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    sessions = app.state.connections
    sessions.verified("gateway", sessions.settings, sessions.begin("gateway"))

    def complete(*args, **kwargs):
        sessions.clear()
        return {"connected": True}

    monkeypatch.setattr(Gateway, "complete_json", complete)
    with TestClient(app) as client:
        response = client.post("/api/v1/connections/gateway/check", json={"model": "test-model", "confirmed": True})
        assert response.status_code == 409
        assert sessions.gateway is None


def test_gateway_gate_verification_and_disconnect(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    seen = []

    def complete(gateway, system, payload):
        seen.append(gateway.settings.gateway_hmac_secret.get_secret_value())
        return {"connected": True}

    monkeypatch.setattr(Gateway, "complete_json", complete)
    with TestClient(app) as client:
        analysis = {"options": json.dumps({"target_application": "Orders"})}
        assert client.post("/api/v1/analysis", data=analysis).status_code == 401
        response = client.post("/api/v1/connections/gateway", json={
            "consumer_key": "private-key", "hmac_secret": "private-secret",
        })
        assert response.json()["gateway_connected"] is True
        assert seen == ["private-secret"]
        assert "private" not in response.text
        assert client.get("/api/v1/configuration").json()["gateway_auth_configured"]
        assert client.delete("/api/v1/connections/gateway").status_code == 200
        assert client.post("/api/v1/analysis", data=analysis).status_code == 401
    assert app.state.connections.settings.gateway_hmac_secret.get_secret_value() == ""


def test_invalid_gateway_does_not_replace_verified_session(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    monkeypatch.setattr(Gateway, "complete_json", lambda *args: {"connected": True})
    with TestClient(app) as client:
        request = {"consumer_key": "key", "hmac_secret": "valid-secret"}
        assert client.post("/api/v1/connections/gateway", json=request).status_code == 200

        def rejected(*args):
            raise GatewayError("sensitive upstream message", status_code=401)

        monkeypatch.setattr(Gateway, "complete_json", rejected)
        request["hmac_secret"] = "invalid-secret"
        response = client.post("/api/v1/connections/gateway", json=request)
        assert response.status_code == 502 and "401" in response.text
        assert "sensitive" not in response.text and "invalid-secret" not in response.text
        assert app.state.connections.gateway_settings().gateway_hmac_secret.get_secret_value() == "valid-secret"


def test_qtest_session_is_project_bound_and_never_returned(tmp_path, monkeypatch):
    from tip.outputs import create_qtest_workbook

    app = create_app(configured(tmp_path))
    task = app.state.store.create({"kind": "analysis"})
    workbook = create_qtest_workbook({
        "project": {"projectName": "Orders", "analysisMode": "FULL"}, "requirements": [],
    })
    app.state.store.complete(task["task_id"], {}, b"", canonical_json=b'{"requirements":[]}', qtest_xlsx=workbook)
    calls = []

    def handler(request):
        calls.append(request)
        assert request.method == "GET" and request.url.path == "/api/v3/projects/232"
        return httpx.Response(200, json={"id": 232})

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        response = client.post("/api/v1/connections/qtest", json={
            "project_id": 232, "token": "Bearer private-token",
        })
        assert response.status_code == 200
        assert len(calls) == 1
        assert "private-token" not in response.text
        assert calls[0].headers["Authorization"] == "Bearer private-token"
        seen = []
        monkeypatch.setattr("tip.app.upload_requirements", lambda *args, audit=None: seen.append(args) or {
            "success": True, "message": "No requirements to upload.", "created": [], "already_uploaded": [],
        })
        path = f"/api/v1/tasks/{task['task_id']}/qtest-upload"
        assert client.post(path, json={"project_id": 233, "confirmed": True}).status_code == 400
        assert client.post(path, json={"project_id": 232, "confirmed": True}).status_code == 200
        assert seen[0][4] == "private-token"
        client.delete("/api/v1/connections/qtest")
        assert client.post(path, json={"project_id": 232, "confirmed": True}).status_code == 400
        assert not app.state.connections.status()["qtest_connected"]


@pytest.mark.parametrize("service,body", [
    ("qtest", {"project_id": 232, "token": "private-token"}),
    ("jira", {"token": "private-token"}),
])
def test_rejected_connections_and_validation_do_not_leak_secrets(tmp_path, monkeypatch, service, body):
    app = create_app(configured(tmp_path))
    with TestClient(app) as client:
        mock_http(monkeypatch, lambda request: httpx.Response(401))
        response = client.post(f"/api/v1/connections/{service}", json=body)
        assert response.status_code == 502 and "401" in response.text
        assert "private-token" not in response.text
        assert not client.get("/api/v1/connections").json()[f"{service}_connected"]
        response = client.post(f"/api/v1/connections/{service}", json={**body, "token": "private-token\n"})
        # A trailing newline is stripped; embedded controls are invalid.
        response = client.post(f"/api/v1/connections/{service}", json={**body, "token": "private\ntoken"})
        assert response.status_code == 422 and "private" not in response.text


@pytest.mark.parametrize("status_code,expected", [
    (401, "rejected the credentials or project access"),
    (403, "Access to the selected project was forbidden"),
    (404, "selected project was not found"),
    (500, "service availability"),
    (302, "API base URL"),
])
def test_qtest_status_guidance_is_read_only_and_secret_safe(tmp_path, monkeypatch, status_code, expected):
    app = create_app(configured(tmp_path))
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status_code, text="private-token upstream-sensitive-content")

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        response = client.post("/api/v1/connections/qtest", json={"project_id": 232, "token": "private-token"})
        assert response.status_code == 502
        detail = response.json()["detail"]
        assert f"HTTP {status_code}" in detail and expected in detail
        assert "No requirements were uploaded" in detail
        assert "private-token" not in detail and "upstream-sensitive-content" not in detail
        assert len(requests) == 1
        assert all(request.method == "GET" for request in requests)
        assert requests[0].url.path == "/api/v3/projects/232"
        assert app.state.connections.qtest is None
        assert not client.get("/api/v1/connections").json()["qtest_connected"]
        if status_code != 401:
            assert "rejected the credentials" not in detail


@pytest.mark.parametrize("project_body", [
    {"id": 233}, {"id": "232"}, {"id": True}, [], {}, None,
])
def test_qtest_rejects_unconfirmed_project_identity(tmp_path, monkeypatch, project_body):
    app = create_app(configured(tmp_path))
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=project_body)

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        response = client.post("/api/v1/connections/qtest", json={"project_id": 232, "token": "private-token"})
        assert response.status_code == 502
        assert "project" in response.text
        assert "private-token" not in response.text
        assert [request.url.path for request in requests] == [
            "/api/v3/projects/232",
        ]
        assert all(request.method == "GET" for request in requests)
        assert all(request.headers["Authorization"] == "Bearer private-token" for request in requests)
        assert app.state.connections.qtest is None


@pytest.mark.parametrize("diagnostic,expected", [
    ("timeout", "Could not reach"),
    ("html", "invalid project response"),
    ("redirect", "HTTP 302"),
    ("unauthorized", "HTTP 401"),
])
def test_qtest_project_check_handles_transport_and_invalid_responses(tmp_path, monkeypatch, diagnostic, expected):
    app = create_app(configured(tmp_path))
    requests = []

    def handler(request):
        requests.append(request)
        if diagnostic == "timeout":
            raise httpx.ReadTimeout("private-token", request=request)
        if diagnostic == "html":
            return httpx.Response(200, text="<html>private-token</html>")
        if diagnostic == "redirect":
            return httpx.Response(302, headers={"Location": "https://other.example/private-token"})
        return httpx.Response(401, text="private-token")

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        response = client.post("/api/v1/connections/qtest", json={"project_id": 232, "token": "private-token"})
        assert response.status_code == 502
        assert expected in response.text
        assert "private-token" not in response.text
        assert len(requests) == 1
        assert all(request.url.host == "qtest.example" for request in requests)
        assert app.state.connections.qtest is None


@pytest.mark.parametrize("api_version", ["2", "3"])
@pytest.mark.parametrize("email,token,expected", [
    ("", "jira-secret", "Bearer jira-secret"),
    ("", "Bearer jira-secret", "Bearer jira-secret"),
    ("", "  bearer jira-secret  ", "Bearer jira-secret"),
    ("user@example.com", "jira-secret", "Basic dXNlckBleGFtcGxlLmNvbTpqaXJhLXNlY3JldA=="),
    ("svc_tip", "jira-secret", "Basic c3ZjX3RpcDpqaXJhLXNlY3JldA=="),
])
def test_jira_identity_and_story_credentials(tmp_path, monkeypatch, email, token, expected, api_version):
    app = create_app(configured(tmp_path, jira_api_version=api_version, jira_auth_method="auto"))
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"name": "svc_tip"} if api_version == "2" else {"accountId": "123"})

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        response = client.post("/api/v1/connections/jira", json={"email": email, "token": token})
        assert response.status_code == 200 and response.json()["jira_connected"]
        assert str(requests[0].url).endswith(f"/rest/api/{api_version}/myself")
        assert requests[0].headers["Authorization"] == expected
        assert app.state.connections.gateway_settings().jira_token.get_secret_value() == "jira-secret"
        client.delete("/api/v1/connections/jira")
        assert app.state.connections.gateway_settings().jira_token.get_secret_value() == ""


@pytest.mark.parametrize("api_version", ["2", "3"])
def test_jira_evidence_fetch_reuses_session_and_validates_uploads(tmp_path, monkeypatch, api_version):
    config = configured(tmp_path, jira_api_version=api_version, jira_acceptance_field="customfield_12345")
    app = create_app(config)
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/myself"):
            return httpx.Response(200, json={"name": "service-account"})
        return httpx.Response(200, json={"key": "TIP-123", "fields": {
            "summary": "Track orders", "description": {
                "type": "doc", "content": [{"type": "paragraph", "content": [
                    {"type": "text", "text": "Show the current order status"},
                ]}],
            },
            "customfield_12345": {"type": "doc", "content": [{"type": "paragraph", "content": [
                {"type": "text", "text": "The displayed status matches the selected order"},
            ]}]},
            "status": {"name": "In progress"}, "labels": ["account-evidence"],
            "priority": {"name": "High"}, "components": [{"name": "Orders"}],
        }})

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        assert client.post("/api/v1/connections/jira", json={"token": "private-token"}).status_code == 200
        response = client.post("/api/v1/connections/jira/evidence", json={"issue_keys": ["tip-123", "TIP-123"]})
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == "no-store"
        files = response.json()["files"]
        assert len(files) == 1 and "private-token" not in response.text
        artifacts = list(Extractor(config).extract(files[0]["name"], files[0]["content"].encode(), "JIRA_USER_STORY"))
        assert len(artifacts) == 1 and artifacts[0].sourceType == "JIRA_USER_STORY"
        assert "Track orders" in artifacts[0].content
        assert artifacts[0].externalId == "TIP-123"
        assert "In progress" in artifacts[0].content and "account-evidence" in artifacts[0].content
        assert "The displayed status matches the selected order" in artifacts[0].content
        assert "Show the current order status" in artifacts[0].content
        assert len(requests) == 2
        assert requests[1].url.path == f"/rest/api/{api_version}/issue/TIP-123"
        assert "customfield_12345" in requests[1].url.params["fields"]
        assert all(request.method == "GET" for request in requests)
        assert all(request.headers["Authorization"] == "Bearer private-token" for request in requests)


@pytest.mark.parametrize("legacy_url", [None, "", "   "])
def test_preconfigured_jira_connects_and_fetches_with_account_and_bearer_token(tmp_path, monkeypatch, legacy_url):
    for name in ("TIP_JIRA_BASE_URL", "TIP_JIRA_API_VERSION", "TIP_JIRA_AUTH_METHOD"):
        monkeypatch.delenv(name, raising=False)
    if legacy_url is not None:
        monkeypatch.setenv("TIP_JIRA_BASE_URL", legacy_url)
    config = Settings(_env_file=None, data_dir=tmp_path)
    app = create_app(config)
    requests = []

    def handler(request):
        requests.append(request)
        assert request.url.host == "enterprise-jira.onefiserv.net"
        if request.url.path.endswith("/myself"):
            return httpx.Response(200, json={"name": "svc_tip"})
        return httpx.Response(200, json={"key": "TIP-123", "fields": {"summary": "Display order status"}})

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        status = client.get("/api/v1/connections").json()
        assert status["jira_configured"]
        assert status["jira_base_url"] == "https://enterprise-jira.onefiserv.net"
        assert status["jira_auth_method"] == "bearer"
        response = client.post("/api/v1/connections/jira", json={
            "email": "svc_tip", "token": "private-pat", "auth_method": "bearer",
        })
        assert response.status_code == 200, response.text
        assert response.json()["jira_configured"] and response.json()["jira_connected"]
        assert client.get("/api/v1/configuration").json()["jira_configured"]
        assert "private-pat" not in response.text
        evidence = client.post("/api/v1/connections/jira/evidence", json={"issue_keys": ["TIP-123"]})
        assert evidence.status_code == 200, evidence.text
        assert "Display order status" in evidence.json()["files"][0]["content"]
        assert [request.url.path for request in requests] == [
            "/rest/api/2/myself", "/rest/api/2/issue/TIP-123",
        ]
        assert all(request.method == "GET" for request in requests)
        assert all(request.headers["Authorization"] == "Bearer private-pat" for request in requests)
        client.delete("/api/v1/connections/jira")
        status = client.get("/api/v1/connections").json()
        assert not status["jira_connected"] and status["jira_configured"]
        assert app.state.connections.gateway_settings().jira_token.get_secret_value() == ""


def test_explicit_jira_bearer_does_not_become_basic_when_an_account_name_is_supplied(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path, jira_auth_method="auto"))
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer private-pat"
        return httpx.Response(200, json={"name": "svc_tip"} if request.url.path.endswith("/myself")
                              else {"key": "TIP-123", "fields": {"summary": "Display order status"}})

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        response = client.post("/api/v1/connections/jira", json={
            "email": "svc_tip", "token": "Bearer private-pat", "auth_method": "bearer",
        })
        assert response.status_code == 200, response.text
        config = app.state.connections.gateway_settings()
        assert config.jira_email == "svc_tip" and config.jira_auth_method == "bearer"
        assert len(jira_stories(["TIP-123"], config, Extractor(config))) == 1
        assert client.post("/api/v1/connections/jira/evidence", json={"issue_keys": ["TIP-123"]}).status_code == 200
        assert len(requests) == 3


@pytest.mark.parametrize("override", [
    {"base_url": "https://other.example"},
    {"api_version": "2"},
])
def test_jira_form_cannot_override_the_preconfigured_server(tmp_path, monkeypatch, override):
    app = create_app(configured(tmp_path, jira_api_version="3"))
    with TestClient(app) as client:
        mock_http(monkeypatch, lambda request: pytest.fail("A rejected override must not send credentials"))
        response = client.post("/api/v1/connections/jira", json={"token": "private-pat", **override})
        assert response.status_code == 422
        assert app.state.connections.jira is None


@pytest.mark.parametrize("status_code", [401, 403, 302])
def test_jira_form_does_not_verify_denied_access_or_retry_with_basic(tmp_path, monkeypatch, status_code):
    app = create_app(configured(tmp_path))
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status_code, headers={"Location": "https://other.example"}, text="private-pat")

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        response = client.post("/api/v1/connections/jira", json={
            "email": "svc_tip", "token": "private-pat", "auth_method": "bearer",
        })
        assert response.status_code == 502
        assert f"HTTP {status_code}" in response.json()["detail"]
        if status_code == 403:
            assert "REST API access" in response.json()["detail"]
        assert "private-pat" not in response.text
        assert len(requests) == 1
        assert requests[0].headers["Authorization"] == "Bearer private-pat"
        assert app.state.connections.jira is None
        assert not client.get("/api/v1/connections").json()["jira_connected"]


def test_jira_evidence_requires_a_verified_session(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    with TestClient(app) as client:
        mock_http(monkeypatch, lambda request: pytest.fail("Unauthenticated evidence fetch must not contact a service"))
        assert client.post("/api/v1/connections/jira/evidence", json={"issue_keys": ["TIP-123"]}).status_code == 400


@pytest.mark.parametrize("failure", ["unauthorized", "denied", "not-found", "rate-limit", "redirect", "invalid", "invalid-record", "invalid-title", "invalid-document", "timeout", "changed"])
def test_jira_evidence_fetch_rejects_failed_or_changed_responses(tmp_path, monkeypatch, failure):
    app = create_app(configured(tmp_path))
    requests = []
    codes = {"unauthorized": 401, "denied": 403, "not-found": 404, "rate-limit": 429}

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/myself"):
            return httpx.Response(200, json={"name": "service-account"})
        if failure in codes:
            return httpx.Response(codes[failure], text="private-token")
        if failure == "redirect":
            return httpx.Response(302, headers={"Location": "https://other.example/private-token"})
        if failure == "invalid":
            return httpx.Response(200, text="private-token")
        if failure == "invalid-record":
            return httpx.Response(200, json=[])
        if failure == "invalid-title":
            return httpx.Response(200, json={"fields": {"summary": ["private-token"]}})
        if failure == "invalid-document":
            return httpx.Response(200, json={"fields": {"summary": "Order status", "description": {"text": 42}}})
        if failure == "timeout":
            raise httpx.ReadTimeout("private-token", request=request)
        if failure == "changed":
            app.state.connections.clear()
        return httpx.Response(200, json={"key": "TIP-123", "fields": {"summary": "Order status"}})

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        assert client.post("/api/v1/connections/jira", json={"token": "private-token"}).status_code == 200
        response = client.post("/api/v1/connections/jira/evidence", json={"issue_keys": ["TIP-123"]})
        assert response.status_code == (409 if failure == "changed" else 504 if failure == "timeout" else 502)
        assert "private-token" not in response.text
        assert len(requests) == 2 and all(request.url.host == "jira.example" for request in requests)
        if failure in {"unauthorized", "denied", "not-found", "rate-limit"}:
            assert f"HTTP {codes[failure]}" in response.json()["detail"]


@pytest.mark.parametrize("identity,expected_status", [
    ({"accountId": True}, 502),
    ({"name": ["private-token"]}, 502),
    ({"name": " "}, 502),
    ({"name": "service-account", "active": False}, 403),
])
def test_jira_rejects_invalid_or_inactive_identity(tmp_path, monkeypatch, identity, expected_status):
    app = create_app(configured(tmp_path))
    with TestClient(app) as client:
        mock_http(monkeypatch, lambda request: httpx.Response(200, json=identity))
        response = client.post("/api/v1/connections/jira", json={"token": "private-token"})
        assert response.status_code == expected_status
        assert "private-token" not in response.text
        assert app.state.connections.jira is None


@pytest.mark.parametrize("issue_keys", [[], ["../TIP-1"], ["T" * 101 + "-1"], [f"TIP-{index}" for index in range(21)]])
def test_jira_evidence_validates_keys_before_network_access(tmp_path, monkeypatch, issue_keys):
    app = create_app(configured(tmp_path))
    with TestClient(app) as client:
        mock_http(monkeypatch, lambda request: pytest.fail("Invalid issue keys must not contact Jira"))
        response = client.post("/api/v1/connections/jira/evidence", json={"issue_keys": issue_keys})
        assert response.status_code == 422


def test_jira_evidence_returns_no_partial_files_when_a_later_story_fails(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/myself"):
            return httpx.Response(200, json={"name": "service-account"})
        if request.url.path.endswith("/TIP-1"):
            return httpx.Response(200, json={"key": "TIP-1", "fields": {"summary": "Readable story"}})
        return httpx.Response(403, text="private-token")

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        assert client.post("/api/v1/connections/jira", json={"token": "private-token"}).status_code == 200
        response = client.post("/api/v1/connections/jira/evidence", json={"issue_keys": ["TIP-1", "TIP-2"]})
        assert response.status_code == 502 and "HTTP 403" in response.json()["detail"]
        assert "files" not in response.json() and "private-token" not in response.text
        assert len(requests) == 3 and all(request.method == "GET" for request in requests)
        assert app.state.connections.jira is not None


def test_jira_evidence_enforces_combined_upload_limit(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path, max_upload_bytes=100))

    def handler(request):
        if request.url.path.endswith("/myself"):
            return httpx.Response(200, json={"name": "service-account"})
        return httpx.Response(200, json={"key": "TIP-1", "fields": {
            "summary": "Story", "description": "Evidenced description. " * 20,
        }})

    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        assert client.post("/api/v1/connections/jira", json={"token": "private-token"}).status_code == 200
        response = client.post("/api/v1/connections/jira/evidence", json={"issue_keys": ["TIP-1"]})
        assert response.status_code == 413 and "files" not in response.json()


def test_jira_connection_timeout_never_retains_credentials(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))

    def unavailable(request):
        raise httpx.ReadTimeout("private-token", request=request)

    with TestClient(app) as client:
        mock_http(monkeypatch, unavailable)
        response = client.post("/api/v1/connections/jira", json={"token": "private-token"})
        assert response.status_code == 504 and "private-token" not in response.text
        assert app.state.connections.jira is None


def test_jira_required_only_when_importing_stories(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    monkeypatch.setattr(Gateway, "complete_json", lambda *args: {"connected": True})
    with TestClient(app) as client:
        client.post("/api/v1/connections/gateway", json={"consumer_key": "key", "hmac_secret": "secret"})
        response = client.post("/api/v1/analysis", data={"options": json.dumps({
            "target_application": "Orders", "jira_issue_keys": ["TIP-1"],
        })})
        assert response.status_code == 401 and "Jira" in response.text
        response = client.post("/api/v1/analysis", data={"options": json.dumps({
            "target_application": "Orders",
        })})
        assert response.status_code == 422 and "NO_ANALYZABLE_INPUT" in response.text


def test_model_capacity_temperature_and_concurrent_isolation(tmp_path, monkeypatch):
    profiles = [
        ModelProfile(id="model-a", input_token_budget=64000, output_token_reserve=12000, context_token_limit=76000),
        ModelProfile(id="model-b", input_token_budget=64000, output_token_reserve=2000, context_token_limit=66000,
                     supports_temperature=False),
    ]
    config = configured(tmp_path, gateway_model="model-a", gateway_models=profiles)
    artifacts = Extractor(config).extract("requirements.txt", b"Display order status.", "RAW_REQUIREMENT")
    selected = config.for_analysis("model-a", 0.7)
    request = json.loads(model_body("Orders", input_context(), artifacts, selected))
    assert request["temperature"] == 0.7 and request["max_tokens"] == 12000
    selected = config.for_analysis("model-b", None)
    request = json.loads(model_body("Orders", input_context(), artifacts, selected))
    assert "temperature" not in request and request["max_tokens"] == 2000
    with pytest.raises(ValueError, match="administrator"):
        config.for_analysis("unknown", None)
    with pytest.raises(ValueError, match="does not support"):
        config.for_analysis("model-b", 0.2)
    with pytest.raises(ValidationError):
        AnalysisOptions(target_application="Orders", temperature=float("nan"))
    manager = create_app(config).state.manager
    monkeypatch.setattr(manager, "_analyze", lambda task, options, uploads, gateway, settings: (
        gateway.settings.gateway_model, settings.model_output_token_reserve,
    ))
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(manager.analyze, "task", AnalysisOptions(target_application="Orders", model=model), [])
                 for model in ["model-a", "model-b"]]
        assert [task.result() for task in tasks] == [("model-a", 12000), ("model-b", 2000)]
    manager.close()
    assert config.gateway_model == "model-a" and config.gateway_temperature == 0.1


def test_model_endpoint_reports_effective_defaults_without_credentials(tmp_path):
    config = configured(tmp_path, gateway_timeout=240, gateway_temperature=0.25,
                        gateway_top_p=0.8, gateway_reasoning_effort="high", gateway_verbosity="low",
                        gateway_hmac_secret="private-default-secret", gateway_models=[
        ModelProfile(id="advanced", input_token_budget=100, output_token_reserve=50, context_token_limit=150,
                     supports_top_p=True, reasoning_effort_options=["low", "high"], verbosity_options=["low", "high"]),
        ModelProfile(id="basic", input_token_budget=100, output_token_reserve=20, context_token_limit=120,
                     supports_temperature=False),
    ])
    with TestClient(create_app(config)) as client:
        response = client.get("/api/v1/models")
        assert response.status_code == 200
        assert "private-default-secret" not in response.text
        advanced, basic = response.json()["models"]
        assert advanced["defaults"] == {
            "temperature": 0.25, "top_p": 0.8, "reasoning_effort": "high", "verbosity": "low",
            "max_output_tokens": 50, "request_timeout_seconds": 240,
        }
        assert basic["defaults"] == {"max_output_tokens": 20, "request_timeout_seconds": 240}


@pytest.mark.parametrize("global_default", [None, 0.1])
def test_per_model_temperature_defaults_survive_session_model_changes(tmp_path, global_default):
    profiles = [
        ModelProfile(id="specific", input_token_budget=100, output_token_reserve=50, context_token_limit=150,
                     temperature_default=0.375),
        ModelProfile(id="global", input_token_budget=100, output_token_reserve=50, context_token_limit=150),
        ModelProfile(id="unsupported", input_token_budget=100, output_token_reserve=50, context_token_limit=150,
                     supports_temperature=False),
    ]
    config = configured(tmp_path, gateway_models=profiles, gateway_temperature=global_default)
    selected = config.for_analysis("specific", 0.75)
    assert selected.for_analysis("specific", None).gateway_temperature == 0.375
    assert selected.for_analysis("global", None).gateway_temperature == global_default
    assert selected.for_analysis("unsupported", None).gateway_temperature is None
    assert selected.for_analysis("unsupported", None).for_analysis("global", None).gateway_temperature == global_default
    with TestClient(create_app(config)) as client:
        models = client.get("/api/v1/models").json()["models"]
    assert models[0]["defaults"]["temperature"] == 0.375
    assert "temperature" not in models[2]["defaults"]
    assert config.gateway_temperature == global_default


def test_manual_model_overrides_require_opt_in_and_remain_bounded(tmp_path, monkeypatch):
    config = configured(tmp_path, gateway_models=[ModelProfile(
        id="restricted", input_token_budget=100, output_token_reserve=50, context_token_limit=150,
        supports_temperature=False,
    )])
    options = AnalysisOptions(target_application="Orders", model="restricted", temperature=0.4,
                              top_p=0.9, reasoning_effort="high", verbosity="low",
                              max_output_tokens=25, request_timeout_seconds=90, allow_unverified_parameters=True)
    selected = config.for_analysis(**options.model_settings())
    assert selected.generation_parameters() == {
        "temperature": 0.4, "top_p": 0.9, "reasoning_effort": "high", "verbosity": "low",
    }
    assert selected.model_output_token_reserve == 25 and selected.gateway_timeout == 90
    assert config.for_analysis("restricted", None).generation_parameters() == {}
    assert config.for_analysis("restricted", None, allow_unverified_parameters=True).generation_parameters() == {}
    assert not config.model_profiles()[0].supports_temperature
    manager = create_app(config).state.manager
    monkeypatch.setattr(manager, "_analyze", lambda task, options, uploads, gateway, settings: gateway.settings)
    try:
        assert manager.analyze("manual", options, []).generation_parameters() == selected.generation_parameters()
    finally:
        manager.close()
    for overrides in [
        {"temperature": 3}, {"top_p": 1.1}, {"top_p": float("nan")},
        {"reasoning_effort": "invented"}, {"verbosity": "invented"},
        {"max_output_tokens": 51}, {"request_timeout_seconds": 601},
    ]:
        with pytest.raises(ValueError):
            config.for_analysis(**{"model": "restricted", "temperature": None,
                                   "allow_unverified_parameters": True, **overrides})
    with pytest.raises(ValueError):
        config.for_analysis("restricted", 0.4)
    with pytest.raises(ValueError):
        AnalysisOptions(target_application="Orders", allow_unverified_parameters="true")


def test_model_generation_controls_are_validated_and_isolated(tmp_path):
    profiles = [
        ModelProfile(id="advanced", input_token_budget=100, output_token_reserve=50, context_token_limit=150,
                     supports_top_p=True, top_p_min=0.2, top_p_max=0.9,
                     reasoning_effort_options=["low", "high"], verbosity_options=["low", "high"]),
        ModelProfile(id="basic", input_token_budget=100, output_token_reserve=20, context_token_limit=120,
                     supports_temperature=False),
    ]
    config = configured(tmp_path, gateway_models=profiles)
    with ThreadPoolExecutor(max_workers=2) as pool:
        advanced = pool.submit(config.for_analysis, "advanced", 0.3, max_output_tokens=25,
                               request_timeout_seconds=90, top_p=0.7, reasoning_effort="high", verbosity="low")
        basic = pool.submit(config.for_analysis, "basic", None, max_output_tokens=10)
        advanced, basic = advanced.result(), basic.result()
    assert advanced.generation_parameters() == {
        "temperature": 0.3, "top_p": 0.7, "reasoning_effort": "high", "verbosity": "low",
    }
    assert advanced.gateway_timeout == 90 and advanced.model_output_token_reserve == 25
    assert basic.generation_parameters() == {} and basic.model_output_token_reserve == 10
    assert basic.gateway_timeout == config.gateway_timeout
    assert config.gateway_top_p is None and config.gateway_reasoning_effort is None
    assert config.gateway_verbosity is None and config.model_output_token_reserve == 12000
    assert config.for_analysis("advanced", None).model_output_token_reserve == 50
    for overrides in [
        {"max_output_tokens": 51}, {"max_output_tokens": 0}, {"max_output_tokens": True},
        {"request_timeout_seconds": 0}, {"request_timeout_seconds": 601},
        {"top_p": 0.1}, {"top_p": float("nan")}, {"reasoning_effort": "medium"}, {"verbosity": "medium"},
    ]:
        with pytest.raises(ValueError):
            config.for_analysis("advanced", None, **overrides)
    for overrides in [{"top_p": 0.5}, {"reasoning_effort": "low"}, {"verbosity": "low"}]:
        with pytest.raises(ValueError, match="not enabled"):
            config.for_analysis("basic", None, **overrides)


def test_analysis_controls_reach_gateway_requests_and_task_settings(tmp_path, monkeypatch):
    config = configured(tmp_path, gateway_models=[ModelProfile(
        id="advanced", input_token_budget=64000, output_token_reserve=12000, context_token_limit=76000,
        supports_top_p=True, reasoning_effort_options=["low", "high"], verbosity_options=["low", "high"],
    )])
    options = AnalysisOptions(target_application="Orders", model="advanced", temperature=0.4,
                              max_output_tokens=6000, request_timeout_seconds=75,
                              top_p=0.8, reasoning_effort="high", verbosity="low")
    manager = create_app(config).state.manager
    monkeypatch.setattr(manager, "_analyze", lambda task, options, uploads, gateway, settings: gateway.settings)
    try:
        selected = manager.analyze("task", options, [])
    finally:
        manager.close()
    artifacts = Extractor(config).extract("requirements.txt", b"Display order status.", "RAW_REQUIREMENT")
    request = json.loads(model_body("Orders", input_context(), artifacts, selected))
    assert request["max_tokens"] == 6000 and request["temperature"] == 0.4
    assert request["top_p"] == 0.8 and request["reasoning_effort"] == "high" and request["verbosity"] == "low"
    assert selected.gateway_timeout == 75
    assert selected.model_input_token_budget == 64000 and selected.model_context_token_limit == 76000
    gateway = Gateway(selected)
    monkeypatch.setattr(gateway, "_send", lambda body: json.loads(body))
    try:
        completion = gateway.complete_json("Return JSON", {"input": "Orders"})
        assert gateway.client.timeout.read == 75
    finally:
        gateway.close()
    assert completion["max_tokens"] == 4096
    for key, value in selected.generation_parameters().items():
        assert completion[key] == value
    assert completion["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("overrides", [
    {"max_output_tokens": 12001}, {"max_output_tokens": 0}, {"max_output_tokens": True},
    {"request_timeout_seconds": 601}, {"request_timeout_seconds": 1.5},
    {"top_p": 0.5}, {"reasoning_effort": "high"}, {"verbosity": "high"},
])
def test_analysis_rejects_invalid_or_unavailable_model_controls(tmp_path, monkeypatch, overrides):
    app = create_app(configured(tmp_path))
    monkeypatch.setattr(Gateway, "complete_json", lambda *args: {"connected": True})
    with TestClient(app) as client:
        assert client.post("/api/v1/connections/gateway", json={"consumer_key": "key", "hmac_secret": "secret"}).status_code == 200
        response = client.post("/api/v1/analysis", data={"options": json.dumps({
            "target_application": "Orders", "model": "test-model", **overrides,
        })}, files={"design_files": ("design.txt", b"Display order status.", "text/plain")})
        assert response.status_code == 422
        assert app.state.store.list_tasks(None, 10)["total_count"] == 0


def test_display_description_omits_paths_but_retains_internal_evidence():
    requirement = {
        "description": "Display order status", "acceptanceCriteria": ["Status is visible"],
        "evidenceReferences": [{"sourceName": "src/Application.java"}],
    }
    description = _plain_description(requirement)
    assert "Status is visible" in description
    assert "Evidence:" not in description and "Application.java" not in description
    assert requirement["evidenceReferences"] == [{"sourceName": "src/Application.java"}]


def test_profiles_require_explicit_capacity_and_temperature_range(tmp_path):
    config = Settings(_env_file=None, data_dir=tmp_path, require_connection_sessions=True)
    assert config.model_profiles() == []
    with pytest.raises(ValueError, match="administrator"):
        config.for_analysis(None, None)
    config = configured(tmp_path, gateway_models=[ModelProfile(
        id="restricted", input_token_budget=100, output_token_reserve=20,
        context_token_limit=120, temperature_min=0, temperature_max=0.5,
    )])
    for value in [-0.1, 0.6, float("nan")]:
        with pytest.raises(ValueError, match="range"):
            config.for_analysis("restricted", value)
    assert config.for_analysis("restricted", 0.4).gateway_temperature == 0.4


def test_final_exports_omit_evidence_blocks_without_mutating_canonical(tmp_path):
    config = configured(tmp_path)
    artifacts = Extractor(config).extract("private-evidence.txt", b"Display order status", "RAW_REQUIREMENT")
    result = sample_result("Orders", input_context(), artifacts)
    canonical = canonical_requirements(result)
    before = json.dumps(canonical)
    document = Document(io.BytesIO(create_final_document(result, canonical, {})))
    paragraphs = [paragraph.text for paragraph in document.paragraphs]
    assert "Evidence" not in paragraphs
    assert not any("private-evidence.txt" in paragraph for paragraph in paragraphs)
    workbook = openpyxl.load_workbook(io.BytesIO(create_qtest_workbook(canonical)))
    assert "Evidence:" not in str(list(workbook.active.values))
    assert canonical["requirements"][0]["evidenceReferences"]
    assert json.dumps(canonical) == before


def test_session_secrets_never_enter_status_storage_logs_and_restart_clears(tmp_path, monkeypatch, caplog):
    config = configured(tmp_path)
    app = create_app(config)
    monkeypatch.setattr(Gateway, "complete_json", lambda *args: {"connected": True})
    with TestClient(app) as client:
        mock_http(monkeypatch, lambda request: httpx.Response(200, json={"accountId": "id"} if "myself" in str(request.url) else {"id": 7}))
        requests = [
            ("gateway", {"consumer_key": "secret-consumer", "hmac_secret": "secret-hmac"}),
            ("qtest", {"project_id": 7, "token": "secret-qtest"}),
            ("jira", {"token": "secret-jira"}),
        ]
        for service, body in requests:
            response = client.post(f"/api/v1/connections/{service}", json=body)
            assert response.status_code == 200 and "secret-" not in response.text
        for path in ["connections", "configuration", "health", "tasks", "models"]:
            assert "secret-" not in client.get(f"/api/v1/{path}").text
        with app.state.store.connect() as db:
            assert "secret-" not in "\n".join(db.iterdump())
        assert "secret-" not in caplog.text
    assert app.state.connections.gateway is None
    assert app.state.connections.jira is None and app.state.connections.qtest is None
    with TestClient(create_app(config)) as restarted:
        status = restarted.get("/api/v1/connections").json()
        assert not any(status[key] for key in ["gateway_connected", "jira_connected", "qtest_connected"])


@pytest.mark.parametrize("service,body", [
    ("gateway", {"consumer_key": "private-key", "hmac_secret": "private-secret"}),
    ("qtest", {"project_id": 7, "token": "private-token"}),
    ("jira", {"token": "private-token"}),
])
def test_unreachable_connections_never_verify_or_echo_request(tmp_path, monkeypatch, service, body):
    app = create_app(configured(tmp_path))
    def unavailable(request):
        raise httpx.ConnectError("private-token private-key private-secret", request=request)
    with TestClient(app) as client:
        mock_http(monkeypatch, unavailable)
        response = client.post(f"/api/v1/connections/{service}", json=body)
        assert response.status_code == 502 and "private-" not in response.text
        assert not app.state.connections.status()[f"{service}_connected"]


@pytest.mark.parametrize("method,email", [("basic", "user@example.com"), ("bearer", ""), ("bearer", "svc_tip")])
def test_configured_jira_auth_is_used_for_actual_issue_import(tmp_path, monkeypatch, method, email):
    app = create_app(configured(tmp_path, jira_auth_method=method))
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"accountId": "id"} if "myself" in str(request.url)
                              else {"key": "TIP-123", "fields": {"summary": "Display order status"}})
    with TestClient(app) as client:
        mock_http(monkeypatch, handler)
        assert client.post("/api/v1/connections/jira", json={"email": email, "token": "jira-private"}).status_code == 200
        config = app.state.connections.gateway_settings()
        stories = jira_stories(["TIP-123"], config, Extractor(config))
        assert len(stories) == 1 and stories[0].externalId == "TIP-123"
        assert seen[0].headers["Authorization"] == seen[1].headers["Authorization"]
        assert seen[0].headers["Authorization"].startswith("Basic " if method == "basic" else "Bearer ")
        invalid = {"email": ""} if method == "basic" else {"auth_method": "basic", "email": "svc_tip"}
        assert client.post("/api/v1/connections/jira", json={**invalid, "token": "jira-private"}).status_code == 400


def test_concurrent_analysis_batches_use_their_own_request_bodies(tmp_path, monkeypatch):
    from .fixtures import SyntheticConsolidationGateway

    monkeypatch.setattr(Gateway, "complete_json", SyntheticConsolidationGateway.complete_json)
    config = configured(tmp_path, analysis_cache_enabled=False, gateway_models=[
        ModelProfile(id="model-a", input_token_budget=64000, output_token_reserve=12000, context_token_limit=76000),
        ModelProfile(id="model-b", input_token_budget=64000, output_token_reserve=2000, context_token_limit=66000, supports_temperature=False),
    ])
    app = create_app(config)
    barrier = threading.Barrier(2)
    seen = []
    def analyze(gateway, target, context, artifacts, coverage=None):
        barrier.wait(timeout=10)
        seen.append(json.loads(model_body(target, context, artifacts, gateway.settings, coverage)))
        return sample_result(target, context, artifacts)
    monkeypatch.setattr(Gateway, "analyze", analyze)
    with TestClient(app), ThreadPoolExecutor(max_workers=2) as pool:
        tasks = []
        for model, temperature in [("model-a", 0.8), ("model-b", None)]:
            task = app.state.store.create({"kind": "analysis"})
            tasks.append(pool.submit(app.state.manager.analyze, task["task_id"],
                AnalysisOptions(target_application="Orders", model=model, temperature=temperature),
                [Upload("requirements.txt", b"Display order status", "RAW_REQUIREMENT")]))
        for task in tasks:
            task.result()
    by_model = {request["model"]: request for request in seen}
    assert by_model["model-a"]["temperature"] == 0.8
    assert by_model["model-a"]["max_tokens"] == 12000
    assert "temperature" not in by_model["model-b"]
    assert by_model["model-b"]["max_tokens"] == 2000
    assert config.gateway_temperature == 0.1


def test_disconnect_cannot_be_undone_by_inflight_verification(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    started = threading.Event()
    release = threading.Event()
    def verify(*args):
        started.set()
        assert release.wait(timeout=10)
        return {"connected": True}
    monkeypatch.setattr(Gateway, "complete_json", verify)
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, "/api/v1/connections/gateway",
                             json={"consumer_key": "key", "hmac_secret": "private-secret"})
        assert started.wait(timeout=10)
        try:
            assert client.delete("/api/v1/connections/gateway").status_code == 200
        finally:
            release.set()
        assert future.result().status_code == 409
        assert not app.state.connections.status()["gateway_connected"]


def test_knowledge_query_uses_verified_gateway_and_stops_after_disconnect(tmp_path, monkeypatch):
    app = create_app(configured(tmp_path))
    seen = []
    def complete(gateway, system, payload):
        seen.append(gateway.settings.gateway_hmac_secret.get_secret_value())
        if payload.get("connection_check"):
            return {"connected": True}
        return {"answer": "Order status is visible", "citations": [payload["sources"][0]["id"]]}
    monkeypatch.setattr(Gateway, "complete_json", complete)
    with TestClient(app) as client:
        client.post("/api/v1/knowledge/documents", json={"scope": "orders", "title": "Order status", "content": "Display order status"})
        query = {"scope": "orders", "question": "order status", "mode": "keyword"}
        assert client.post("/api/v1/knowledge/query", json=query).status_code == 401
        assert client.post("/api/v1/connections/gateway", json={"consumer_key": "key", "hmac_secret": "session-private"}).status_code == 200
        assert client.post("/api/v1/knowledge/query", json=query).status_code == 200
        assert seen == ["session-private", "session-private"]
        client.delete("/api/v1/connections/gateway")
        assert client.post("/api/v1/knowledge/query", json=query).status_code == 401