import html
import io
import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tip import qtest
from tip.app import create_app
from tip.config import Settings
from tip.outputs import create_qtest_workbook
from tip.storage import Store


FIELDS = [
    {"id": 1, "label": "Description", "is_active": True},
    {"id": 2, "label": "Status", "allowed_values": [
        {"label": "New", "value": 11, "is_active": True},
    ]},
    {"id": 3, "label": "Type", "allowed_values": [
        {"label": "Functional", "value": 12, "is_active": True},
        {"label": "Non-functional", "value": 13, "is_active": True},
    ]},
    {"id": 4, "label": "Priority", "allowed_values": [
        {"label": "Must have", "value": 14, "is_active": True},
    ]},
]

WORKBOOK_FIELDS = FIELDS + [
    {"id": 10 + index, "label": label} for index, label in enumerate([
        "Application", "Requirement ID", "Testable", "Parent Requirement ID", "Requirement Level",
        "Evidence Status", "Source Reference", "Implementation Verified", "Review Required", "Project Details",
    ])
]


@pytest.mark.parametrize("parent_key", ["parent_id", "parentId"])
@pytest.mark.parametrize("parent_id, returned_parent", [(None, 0), (None, 987), (12, 12)])
def test_created_module_confirms_project_container_or_selected_parent(monkeypatch, parent_key, parent_id, returned_parent):
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path.endswith("/modules/12"):
            return httpx.Response(200, json={"id": 12, "name": "Requirements"})
        module = {"id": 69, "name": "TIP Generated Requirements", parent_key: returned_parent}
        if request.method == "POST":
            assert request.url.path == "/api/v3/projects/71/modules"
            assert dict(request.url.params) == ({"parentId": "12"} if parent_id else {})
            assert json.loads(request.content) == {"name": module["name"]}
            return httpx.Response(201, json=module)
        assert request.url.path == "/api/v3/projects/71/modules/69"
        return httpx.Response(200, json=module)

    original = httpx.Client
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: original(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    result = qtest.create_qtest_module(
        "https://qtest.example", 71, "test-token", " TIP Generated Requirements ", parent_id,
    )
    assert result == {"project_id": 71, "module_id": 69, "module_name": "TIP Generated Requirements"}
    assert [request.method for request in requests] == (["GET"] if parent_id else []) + ["POST", "GET"]


@pytest.mark.parametrize("parent_key", ["parent_id", "parentId"])
@pytest.mark.parametrize("parent_id, created_parent, confirmed_parent, confirmed_name", [
    (12, 13, 13, "TIP Generated Requirements"),
    (12, 12, 13, "TIP Generated Requirements"),
    (None, 987, 988, "TIP Generated Requirements"),
    (None, 987, 987, "Another module"),
])
def test_created_module_rejects_unconfirmed_destination_without_retry(
    monkeypatch, parent_key, parent_id, created_parent, confirmed_parent, confirmed_name,
):
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path.endswith("/modules/12"):
            return httpx.Response(200, json={"id": 12, "name": "Requirements"})
        if request.method == "POST":
            return httpx.Response(201, json={
                "id": 69, "name": "TIP Generated Requirements", parent_key: created_parent,
            })
        assert request.url.path.endswith("/modules/69")
        return httpx.Response(200, json={"id": 69, "name": confirmed_name, parent_key: confirmed_parent})

    original = httpx.Client
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: original(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    with pytest.raises(qtest.QTestError, match="Check qTest before retrying"):
        qtest.create_qtest_module("https://qtest.example", 71, "test-token", "TIP Generated Requirements", parent_id)
    assert sum(request.method == "POST" for request in requests) == 1
    assert all("/requirements" not in request.url.path for request in requests)


def test_managed_module_reuses_confirmed_project_container_module(monkeypatch):
    requests = []
    module = {"id": 69, "name": "TIP Generated Requirements", "parent_id": 987}
    created = False

    def handle(request):
        nonlocal created
        requests.append(request)
        if request.method == "POST":
            assert request.url.path.endswith("/modules")
            assert not request.url.params
            created = True
            return httpx.Response(201, json=module)
        if request.url.path.endswith("/modules"):
            return httpx.Response(200, json=[module] if created else [])
        assert request.url.path.endswith("/modules/69")
        return httpx.Response(200, json=module)

    original = httpx.Client
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: original(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    first = qtest.ensure_tip_managed_module("https://qtest.example", 71, "test-token")
    second = qtest.ensure_tip_managed_module("https://qtest.example", 71, "test-token")
    assert first == second == {"project_id": 71, "module_id": 69, "module_name": module["name"]}
    assert sum(request.method == "POST" for request in requests) == 1


def test_upload_endpoint_creates_application_folders_per_report_and_reuses_them_after_restart(tmp_path, monkeypatch):
    config = Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example")
    app = create_app(config)
    tasks = [app.state.store.create({"kind": "analysis", "target_application": "APM0001144"}) for _ in range(2)]
    records = [requirement("REQ-1")]
    for task in tasks:
        app.state.store.complete(
            task["task_id"], {}, b"",
            canonical_json=json.dumps({"project": {"projectName": "APM0001144"}, "requirements": records}).encode(),
            qtest_xlsx=workbook(records),
        )
    modules = {
        40: {"id": 40, "name": "TIP Generated Requirements", "parent_id": 987},
        41: {"id": 41, "name": "APM0001144", "parent_id": 987},
    }
    created_modules = []
    remote_records = {}
    requests = []

    def handle(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer synthetic-token"
        if request.url.path == "/api/v3/projects/71":
            return httpx.Response(200, json={"id": 71})
        if request.url.path.endswith("/modules"):
            assert request.method == "POST"
            assert not request.url.params
            assert json.loads(request.content) == {"name": "APM0001144"}
            identifier = 690 + len(created_modules)
            modules[identifier] = {"id": identifier, "name": "APM0001144", "parent_id": 987}
            created_modules.append(identifier)
            return httpx.Response(201, json=modules[identifier])
        if "/modules/" in request.url.path:
            return httpx.Response(200, json=modules[int(request.url.path.rsplit("/", 1)[-1])])
        if request.url.path.endswith("/settings/requirements/fields"):
            return httpx.Response(200, json=WORKBOOK_FIELDS)
        if "/requirements/" in request.url.path:
            return httpx.Response(200, json=remote_records[int(request.url.path.rsplit("/", 1)[-1])])
        assert request.method == "POST" and request.url.path.endswith("/requirements")
        parent = int(request.url.params["parentId"])
        assert parent in created_modules
        identifier = 101 + len(remote_records)
        remote_records[identifier] = {**json.loads(request.content), "id": identifier, "parent_id": parent}
        return httpx.Response(201, json=remote_records[identifier])

    with TestClient(app) as client:
        use_qtest_server(monkeypatch, handle)
        assert client.post("/api/v1/connections/qtest", json={
            "project_id": 71, "token": "synthetic-token",
        }).status_code == 200
        body = {"project_id": 71, "confirmed": True}
        for index, task in enumerate(tasks):
            first = client.post(f"/api/v1/tasks/{task['task_id']}/qtest-upload", json=body)
            assert first.status_code == 200, first.text
            assert first.json()["success"] and len(first.json()["created"]) == 1
            assert first.json()["destination"] == {
                "project_id": 71, "module_id": 690 + index, "module_name": "APM0001144",
            }
        path = f"/api/v1/tasks/{tasks[0]['task_id']}/qtest-upload"
        repeated = client.post(path, json=body)
        assert repeated.status_code == 200, repeated.text
        assert repeated.json()["success"] and len(repeated.json()["already_uploaded"]) == 1
        assert repeated.json()["destination"]["module_id"] == 690
    with TestClient(create_app(config)) as client:
        assert client.post("/api/v1/connections/qtest", json={
            "project_id": 71, "token": "synthetic-token",
        }).status_code == 200
        resumed = client.post(path, json=body)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["destination"]["module_id"] == 690
        assert len(resumed.json()["already_uploaded"]) == 1
    assert created_modules == [690, 691]
    assert len(remote_records) == 2
    assert not any(request.method == "GET" and request.url.path.endswith("/modules") for request in requests)


@pytest.mark.parametrize("deferred", [False, True])
def test_upload_selected_application_is_applied_and_locked_for_retries(tmp_path, monkeypatch, deferred):
    import importlib
    from tip.models import APPLICATION_PENDING
    app_module = importlib.import_module("tip.app")
    config = Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example")
    app = create_app(config)
    report_name = APPLICATION_PENDING if deferred else "APM0001144"
    task = app.state.store.create({"kind": "analysis", "target_application": report_name,
                                   "application_deferred": deferred})
    records = [requirement("REQ-1"), requirement("REQ-2")]
    app.state.store.complete(
        task["task_id"], {}, b"",
        canonical_json=json.dumps({"project": {"projectName": report_name}, "requirements": records}).encode(),
        qtest_xlsx=create_qtest_workbook({"project": {"projectName": report_name, "analysisMode": "FULL"},
                                          "requirements": records}),
    )
    monkeypatch.setattr(app_module, "list_qtest_applications", lambda *args, **kwargs: {
        "applications": [{"label": "Selected app", "value": "71"}, {"label": "Other app", "value": "72"}],
    })
    destinations = []
    def destination(*args, **kwargs):
        destinations.append(args[5])
        return {"project_id": 71, "module_id": 42, "module_name": args[5]}
    monkeypatch.setattr(app_module, "ensure_application_upload_module", destination)
    captured = []
    def upload(*args, **kwargs):
        captured.append([record["qtest_fields"]["Application"] for record in args[5]])
        return {"success": True, "created": [], "already_uploaded": []}
    monkeypatch.setattr(app_module, "upload_requirements", upload)
    with TestClient(app) as client:
        use_qtest_server(monkeypatch, lambda request: httpx.Response(200, json={"id": 71}))
        assert client.post("/api/v1/connections/qtest", json={"project_id": 71, "token": "synthetic-token"}).status_code == 200
        path = f"/api/v1/tasks/{task['task_id']}/qtest-upload"
        body = {"project_id": 71, "confirmed": True, "application": "Selected app"}
        if deferred:
            assert client.post(path, json={"project_id": 71, "confirmed": True}).status_code == 502
            assert client.post(f"/api/v1/tasks/{task['task_id']}/qtest-native-upload",
                               json={"project_id": 71, "confirmed": True}).status_code == 400
            assert not destinations
        assert client.post(path, json={**body, "application": "Not an active app"}).status_code == 502
        assert not captured
        response = client.post(path, json=body)
        assert response.status_code == 200, response.text
        assert captured == [["Selected app", "Selected app"]]
        assert destinations == ["Selected app" if deferred else "APM0001144"]
        assert client.post(path, json={**body, "application": "Other app"}).status_code == 502
        assert client.post(path, json={"project_id": 71, "confirmed": True}).status_code == 502
        assert len(captured) == 1


@pytest.mark.parametrize("failure", ["timeout", "server-error", "invalid-response"])
def test_application_folder_uncertain_creation_blocks_duplicate_retry(tmp_path, monkeypatch, failure):
    path = tmp_path / "tip.sqlite3"
    requests = []

    def handle(request):
        requests.append(request)
        assert request.method == "POST"
        if failure == "timeout":
            raise httpx.ReadTimeout("Synthetic timeout", request=request)
        return httpx.Response(500 if failure == "server-error" else 201, json={"id": "unknown"})

    use_qtest_server(monkeypatch, handle)
    with pytest.raises(qtest.QTestError):
        qtest.ensure_application_upload_module(Store(path), "https://qtest.example", "report", 71, "token", "Payments")
    with pytest.raises(qtest.QTestError, match="outcome is uncertain"):
        qtest.ensure_application_upload_module(Store(path), "https://qtest.example", "report", 71, "token", "Payments")
    assert len(requests) == 1


@pytest.mark.parametrize("status", [403, 409])
def test_application_folder_rejected_creation_can_be_retried_without_renaming(tmp_path, monkeypatch, status):
    store = Store(tmp_path / "tip.sqlite3")
    requests = []
    module = {"id": 69, "name": "Payments", "parent_id": 987}

    def handle(request):
        requests.append(request)
        if request.method == "POST":
            assert json.loads(request.content) == {"name": "Payments"}
            assert not request.url.params
            return httpx.Response(status if len(requests) == 1 else 201, json=module)
        return httpx.Response(200, json=module)

    use_qtest_server(monkeypatch, handle)
    with pytest.raises(qtest.QTestError, match=f"HTTP {status}"):
        qtest.ensure_application_upload_module(store, "https://qtest.example", "report", 71, "token", "Payments")
    result = qtest.ensure_application_upload_module(store, "https://qtest.example", "report", 71, "token", "Payments")
    assert result["module_id"] == 69
    assert qtest.ensure_application_upload_module(store, "https://qtest.example", "report", 71, "token", "Payments") == result
    assert sum(request.method == "POST" for request in requests) == 2


def test_application_folder_confirmation_retry_reuses_saved_id(tmp_path, monkeypatch):
    path = tmp_path / "tip.sqlite3"
    requests = []
    module = {"id": 69, "name": "Payments", "parent_id": 987}

    def handle(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=module)
        return httpx.Response(503 if len(requests) == 2 else 200, json=module)

    use_qtest_server(monkeypatch, handle)
    with pytest.raises(qtest.QTestError, match="Cannot verify qTest module"):
        qtest.ensure_application_upload_module(Store(path), "https://qtest.example", "report", 71, "token", "Payments")
    result = qtest.ensure_application_upload_module(Store(path), "https://qtest.example", "report", 71, "token", "Payments")
    assert result["module_id"] == 69
    assert [request.method for request in requests] == ["POST", "GET", "GET"]


def test_application_folder_concurrent_reservation_prevents_a_second_create(tmp_path, monkeypatch):
    path = tmp_path / "tip.sqlite3"
    first, second = Store(path), Store(path)
    requests = []
    module = {"id": 69, "name": "Payments", "parent_id": 987}

    def handle(request):
        requests.append(request)
        if request.method == "POST":
            with pytest.raises(qtest.QTestError, match="in progress"):
                qtest.ensure_application_upload_module(second, "https://qtest.example", "report", 71, "token", "Payments")
            return httpx.Response(201, json=module)
        return httpx.Response(200, json=module)

    use_qtest_server(monkeypatch, handle)
    result = qtest.ensure_application_upload_module(first, "https://qtest.example", "report", 71, "token", "Payments")
    assert result["module_id"] == 69
    assert sum(request.method == "POST" for request in requests) == 1


@pytest.mark.parametrize("module_id", [None, 42])
def test_application_folder_preserves_legacy_upload_destinations(tmp_path, monkeypatch, module_id):
    store = Store(tmp_path / "tip.sqlite3")
    with store.connect() as db:
        db.execute("INSERT INTO qtest_uploads VALUES (?, ?, ?, ?, 'created', ?)",
                   ("report", "https://qtest.example", 71, "REQ-1", "101"))
    requests = []

    def handle(request):
        requests.append(request)
        assert request.method == "GET"
        if request.url.path.endswith("/requirements/101"):
            return httpx.Response(200, json={"id": 101, "parent_id": module_id})
        assert request.url.path.endswith("/modules/42")
        return httpx.Response(200, json={"id": 42, "name": "Legacy folder"})

    use_qtest_server(monkeypatch, handle)
    destination = qtest.ensure_application_upload_module(store, "https://qtest.example", "report", 71, "token", "Payments")
    assert destination["module_id"] == module_id
    assert destination["module_name"] == ("Legacy folder" if module_id else "Requirements / Project root")
    assert qtest.ensure_application_upload_module(store, "https://qtest.example", "report", 71, "token", "Payments") == destination
    assert all(request.method == "GET" for request in requests)


def test_application_folder_does_not_replace_an_uncertain_legacy_upload(tmp_path, monkeypatch):
    store = Store(tmp_path / "tip.sqlite3")
    with store.connect() as db:
        db.execute("INSERT INTO qtest_uploads VALUES (?, ?, ?, ?, 'pending', NULL)",
                   ("report", "https://qtest.example", 71, "REQ-1"))
    requests = []
    use_qtest_server(monkeypatch, lambda request: requests.append(request))
    with pytest.raises(qtest.QTestError, match="earlier qTest upload has an uncertain outcome"):
        qtest.ensure_application_upload_module(store, "https://qtest.example", "report", 71, "token", "Payments")
    assert not requests


def test_application_catalog_uses_exact_active_field_and_all_pages(monkeypatch):
    requests = []
    first_page = [{"label": f"Inactive {index}", "value": index, "is_active": False} for index in range(100)]
    first_page[0] = {"label": "APM0001453|ERESXPRESS|ACH", "value": 71, "is_active": True}

    def handle(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.url.host == "qtest.example"
        assert request.headers["Authorization"] == "Bearer synthetic-token"
        if request.url.path.endswith("/settings/requirements/fields"):
            return httpx.Response(200, json=[
                {"id": 800, "label": "Application (unused)", "is_active": True},
                {"id": 801, "label": "Application", "is_active": False},
                {"id": 802, "label": "Application", "is_active": True,
                 "links": [{"rel": "allowed-values", "href": "https://qtest.example/api/v3/fields/requirements/299/allowed-values?page=1&pageSize=100"}]},
            ])
        assert request.url.path == "/api/v3/fields/requirements/299/allowed-values"
        assert request.url.params["pageSize"] == "100"
        return httpx.Response(200, json=first_page if request.url.params["page"] == "1" else [
            {"label": "APM0001144|FSAMS|DOMESTIC", "value": "72", "is_active": True},
            {"label": "Unnamed status", "value": 73},
            {"label": "Not boolean", "value": 74, "is_active": "true"},
            {"label": "   ", "value": 75, "is_active": True},
        ])

    client = httpx.Client
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    result = qtest.list_qtest_applications("https://qtest.example", 232, "synthetic-token")
    assert result == {"project_id": 232, "field_id": 802, "applications": [
        {"label": "APM0001144|FSAMS|DOMESTIC", "value": "72"},
        {"label": "APM0001453|ERESXPRESS|ACH", "value": "71"},
    ]}
    assert len(requests) == 3


@pytest.mark.parametrize("count", [0, 1, 100, 101])
def test_application_catalog_uses_inline_values_without_global_lookup(monkeypatch, count):
    requests = []
    values = [{"label": f"Application {index}", "value": index, "is_active": True} for index in range(count)]

    def handle(request):
        requests.append(request)
        assert request.url.path == "/api/v3/projects/232/settings/requirements/fields"
        return httpx.Response(200, json=[{
            "id": 40911, "label": "Application", "is_active": True,
            "allowed_values": values + [
                {"label": "Inactive", "value": 1000, "is_active": False},
                {"label": "Unknown status", "value": 1001},
                {"label": " ", "value": 1002, "is_active": True},
            ],
        }])

    client = httpx.Client
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    result = qtest.list_qtest_applications("https://qtest.example", 232, "synthetic-token")
    assert result["field_id"] == 40911
    assert len(result["applications"]) == count
    assert all(item["label"].startswith("Application ") for item in result["applications"])
    assert len(requests) == 1


@pytest.mark.parametrize("outcome", [
    "field-denied", "inactive-field", "unknown-field-status", "ambiguous-field", "invalid-json",
    "invalid-list", "later-page-denied", "repeated-page", "invalid-value", "exact-full-page",
])
def test_application_catalog_rejects_incomplete_or_ambiguous_results(monkeypatch, outcome):
    requests = []
    values = [{"label": f"Application {index}", "value": index, "is_active": True} for index in range(100)]

    def handle(request):
        requests.append(request)
        assert request.method == "GET"
        if request.url.path.endswith("/settings/requirements/fields"):
            if outcome == "field-denied":
                return httpx.Response(403, text="private-response-body")
            fields = [{"id": 299, "label": "Application", "is_active": True, "links": [{
                "rel": "allowed-values", "href": "/api/v3/fields/requirements/299/allowed-values",
            }]}]
            if outcome == "inactive-field":
                fields[0]["is_active"] = False
            elif outcome == "unknown-field-status":
                del fields[0]["is_active"]
            elif outcome == "ambiguous-field":
                fields.append({"id": 300, "label": "Application", "is_active": True})
            return httpx.Response(200, json=fields)
        if outcome == "invalid-json":
            return httpx.Response(200, text="private-response-body")
        if outcome == "invalid-list":
            return httpx.Response(200, json={"items": values})
        if outcome == "invalid-value":
            return httpx.Response(200, json=[{**values[0], "value": None}])
        if request.url.params["page"] == "1" or outcome == "repeated-page":
            return httpx.Response(200, json=values)
        if outcome == "later-page-denied":
            return httpx.Response(403, text="private-response-body")
        return httpx.Response(200, json=[])

    client = httpx.Client
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    if outcome == "exact-full-page":
        result = qtest.list_qtest_applications("https://qtest.example", 232, "synthetic-token")
        assert len(result["applications"]) == 100
        assert len(requests) == 3
    elif outcome == "field-denied":
        # 403 on field-settings now allows graceful fallback to manual entry
        result = qtest.list_qtest_applications("https://qtest.example", 232, "synthetic-token")
        assert result["applications"] == []
        assert result["field_id"] is None
        assert len(requests) == 1
    else:
        with pytest.raises(qtest.QTestError) as error:
            qtest.list_qtest_applications("https://qtest.example", 232, "synthetic-token")
        assert "private-response-body" not in str(error.value)
        assert "synthetic-token" not in str(error.value)
        assert len(requests) <= 3


@pytest.mark.parametrize("inline", [True, False])
def test_application_catalog_lists_duplicate_active_names_without_picking_an_id(monkeypatch, inline):
    label = "APM0001453|ERESXPRESS|ACH"
    first_page = [{"label": label, "value": 71, "is_active": True}] + [
        {"label": f"Inactive {index}", "value": index, "is_active": False} for index in range(99)
    ]
    second_page = [
        {"label": label, "value": 72, "is_active": True},
        {"label": label.lower(), "value": 73, "is_active": True},
        {"label": " " + label + " ", "value": 71, "is_active": True},
        {"label": "Active unique", "value": 74, "is_active": True},
        {"label": "Active unique", "value": 999, "is_active": False},
        {"label": "Active unique", "value": 1000, "is_active": "true"},
        {"label": "Unknown", "value": 1001},
    ]
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        if request.url.path.endswith("/settings/requirements/fields"):
            field = {"id": 40911, "label": "Application", "is_active": True}
            if inline:
                field["allowed_values"] = first_page + second_page
            else:
                field["links"] = [{"rel": "allowed-values", "href": "/api/v3/fields/requirements/299/allowed-values"}]
            return httpx.Response(200, json=[field])
        return httpx.Response(200, json=first_page if request.url.params["page"] == "1" else second_page)

    client = httpx.Client
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    result = qtest.list_qtest_applications("https://qtest.example", 232, "synthetic-token")
    assert result["applications"] == [
        {"label": "Active unique", "value": "74"}, {"label": label, "value": None},
    ]
    assert len(calls) == (1 if inline else 3)


def test_application_catalog_deduplication_does_not_weaken_upload_mapping():
    label = "APM0001453|ERESXPRESS|ACH"
    fields = [{"id": 40911, "label": "Application", "is_active": True, "allowed_values": [
        {"label": label, "value": 71, "is_active": True},
        {"label": label, "value": 72, "is_active": True},
    ]}]
    with pytest.raises(qtest.QTestError, match="does not allow"):
        qtest._properties(fields, {
            **requirement("HLR-001"), "qtest_fields": {"Application": label},
        })


@pytest.mark.parametrize("href", [
    None,
    "https://untrusted.example/api/v3/fields/requirements/299/allowed-values",
    "http://qtest.example/api/v3/fields/requirements/299/allowed-values",
    "https://qtest.example:8443/api/v3/fields/requirements/299/allowed-values",
    "https://user:password@qtest.example/api/v3/fields/requirements/299/allowed-values",
    "/api/v3/projects/999/settings/requirements/fields/299/allowed-values",
    "/api/v3/fields/requirements/299/allowed-values?redirect=https://untrusted.example",
    "/api/v3/fields/requirements/299/allowed-values#fragment",
    "/api/v3/fields/requirements/299/allowed-values?page=1&page=2",
    "/api/v3/fields/requirements/299/allowed-values?page=bad",
    "/api/v3/fields/requirements/299/allowed-values%2fother",
])
def test_application_catalog_rejects_untrusted_or_missing_link(monkeypatch, href):
    requests = []

    def handle(request):
        requests.append(request)
        assert request.url.path == "/api/v3/projects/232/settings/requirements/fields"
        return httpx.Response(200, json=[{
            "id": 40911, "label": "Application", "is_active": True,
            "links": [] if href is None else [{"rel": "allowed-values", "href": href}],
        }])

    client = httpx.Client
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    with pytest.raises(qtest.QTestError, match="allowed-values link"):
        qtest.list_qtest_applications("https://qtest.example", 232, "synthetic-token")
    assert len(requests) == 1


def workbook(records):
    return create_qtest_workbook({
        "project": {"projectName": "APM0001144", "analysisMode": "FULL"}, "requirements": records,
    })


def requirement(identifier, parent=None):
    return {
        "requirementId": identifier, "parentRequirementId": parent,
        "name": identifier, "description": "Ensure <b>safe</b> behavior",
        "type": "FUNCTIONAL", "priority": "Must have",
        "acceptanceCriteria": ["It works"], "evidenceReferences": [],
        "testable": True, "requirementLevel": "CHILD" if parent else "PARENT",
        "evidenceStatus": "IMPLEMENTATION_EVIDENCED", "implementationVerification": "YES",
    }


def test_deferred_application_column_is_highlighted_red():
    pending = "Not selected (choose during qTest upload)"
    pending_workbook = load_workbook(io.BytesIO(create_qtest_workbook({
        "project": {"projectName": pending, "analysisMode": "FULL"},
        "requirements": [requirement("REQ-1")],
    })))
    sheet = pending_workbook["Requirements"]

    for cell in (sheet["J1"], sheet["J2"]):
        assert cell.fill.fill_type == "solid"
        assert cell.fill.fgColor.rgb.endswith("C00000")
        assert cell.font.color.rgb.endswith("FFFFFF")

    regular = load_workbook(io.BytesIO(workbook([requirement("REQ-1")])))
    assert regular["Requirements"]["J2"].fill.fill_type is None


def screenshot_field_definitions():
    # Synthetic IDs and option codes deliberately differ from column/dropdown positions.
    fields = [
        {"id": 101, "label": "Description", "required": True},
        {"id": 207, "label": "Status", "allowed_values": [
            {"label": "New", "value": 509}, {"label": "Approved", "value": 803},
        ]},
        {"id": 313, "label": "Type", "allowed_values": [
            {"label": "Functional", "value": 907}, {"label": "Non-functional", "value": 911},
        ]},
        {"id": 419, "label": "Priority", "allowed_values": [
            {"label": label, "value": value} for label, value in zip(
                ("Must have", "Should have", "Nice to Have", "Low", "Medium", "High"),
                (311, 907, 83, 176, 529, 14),
            )
        ]},
        {"id": 523, "label": "Application"},
        {"id": 631, "label": "Testable", "allowed_values": [
            {"label": "Yes", "value": 61}, {"label": "No", "value": 73},
        ]},
        {"id": 739, "label": "Project Details"},
        {"id": 743, "label": "Sprint"},
        {"id": 751, "label": "Assigned To"},
        {"id": 757, "label": "Target Release/Build"},
        {"id": 863, "label": "Requirement ID", "required": True, "read_only": True},
    ]
    return [
        {"required": False, "is_active": True, "constrained": bool(field.get("allowed_values")),
         "allowed_values": [], **field}
        for field in fields
    ]


@pytest.mark.parametrize("priority", ["Must have", "Should have", "Nice to Have", "Low", "Medium", "High"])
@pytest.mark.parametrize("kind", ["FUNCTIONAL", "NON_FUNCTIONAL"])
@pytest.mark.parametrize("testable", [True, False])
@pytest.mark.parametrize("omit_unmapped", [False, True])
def test_api_maps_supplied_labels_and_preserves_metadata_without_setting_system_ids(
    tmp_path, monkeypatch, priority, kind, testable, omit_unmapped,
):
    fields = screenshot_field_definitions()
    record = {
        **requirement("HLR-001"),
        "priority": priority, "type": kind, "testable": testable,
        "description": "Amount < 10 & customer O'Reilly; ref A-123 / # + !",
        "module": "Payments v2 / A&B",
        "evidenceReferences": [{"sourceFile": "source<&>.txt", "sourceName": "source<&>.txt"}],
    }
    content = create_qtest_workbook({
        "project": {"projectName": "Application A | Domestic", "analysisMode": "FULL"},
        "requirements": [record],
    })
    parsed = qtest.workbook_requirements(content, [record])
    original = json.loads(json.dumps(parsed))
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, json=fields)
        return httpx.Response(201, json={"id": 10001, "pid": "RQ-1"})

    use_qtest_server(monkeypatch, handler)
    result = qtest.upload_requirements(
        Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232,
        "synthetic-token", parsed, 42, preserve_unmapped=not omit_unmapped, omit_unmapped=omit_unmapped,
    )
    assert result["success"] and result["created"] == [{"requirement_id": "HLR-001", "qtest_id": "10001"}]
    assert parsed == original
    assert [request.method for request in requests] == ["GET", "POST"]
    payload = json.loads(requests[-1].content)
    assert set(payload) == {"name", "properties"}
    assert requests[-1].url.params["parentId"] == "42"
    properties = {item["field_id"]: item["field_value"] for item in payload["properties"]}
    assert properties[207] == "509"
    assert properties[313] == ("907" if kind == "FUNCTIONAL" else "911")
    expected_priority = next(item["value"] for item in fields[3]["allowed_values"] if item["label"] == priority)
    assert properties[419] == str(expected_priority)
    assert properties[631] == ("61" if testable else "73")
    assert properties[523] == "Application A | Domestic"
    assert properties[739] == "Payments v2 / A&B"
    assert 863 not in properties
    assert all(field_id not in properties for field_id in (743, 751, 757))
    assert "Amount &lt; 10 &amp; customer O&#x27;Reilly" in properties[101]
    if omit_unmapped:
        assert properties[101] == html.escape(parsed[0]["qtest_fields"]["Description"]).replace("\n", "<br/>")
        assert "omitted from qTest" in result["warnings"][0]
        return
    assert "Requirement ID: HLR-001" in properties[101]
    assert "Source Reference: source&lt;&amp;&gt;.txt" in properties[101]
    assert "Requirement Level: Parent" in properties[101]
    assert "Evidence Status: IMPLEMENTATION_EVIDENCED" in properties[101]
    assert "Implementation Verified: YES" in properties[101]
    assert "Review Required: Yes" in properties[101]
    assert result["warnings"] and "Requirement ID" in result["warnings"][0]
    assert all(item["field_id"] in {field["id"] for field in fields} for item in payload["properties"])


@pytest.mark.parametrize("multiple", [False, True])
@pytest.mark.parametrize("option_code", [71, "71"])
def test_field_mapping_respects_qtest_option_cardinality(multiple, option_code):
    fields = [{
        "id": 40911, "label": "Application", "is_active": True, "constrained": True,
        "multiple": multiple, "attribute_type": "ArrayNumber" if multiple else "Number",
        "allowed_values": [{"label": "Application A", "value": option_code, "is_active": True}],
    }]
    record = {**requirement("HLR-001"), "qtest_fields": {"Application": "Application A"}}
    assert qtest._properties(fields, record) == [{
        "field_id": 40911, "field_value": "[71]" if multiple else "71",
    }]


def test_field_mapping_accepts_null_options_for_free_text():
    fields = [{"id": 40843, "label": "Description", "constrained": False, "allowed_values": None}]
    record = {**requirement("HLR-001"), "qtest_fields": {"Description": "Description only"}}
    assert qtest._properties(fields, record) == [{"field_id": 40843, "field_value": "Description only"}]


@pytest.mark.parametrize("source_mode", ["inline", "linked", "paged"])
@pytest.mark.parametrize("multiple", [False, True])
def test_upload_resolves_linked_application_values_before_creating(tmp_path, monkeypatch, source_mode, multiple):
    fields = screenshot_field_definitions()
    fields[0]["allowed_values"] = None
    application = fields[4]
    application.update(multiple=multiple, attribute_type="ArrayNumber" if multiple else "Number", constrained=True)
    options = [
        {"label": "APM0001144", "value": 70, "is_active": False},
        {"label": "APM0001144", "value": 72, "is_active": "true"},
        {"label": "APM0001144", "value": 73},
        {"label": "APM0001144", "value": 71, "is_active": True},
    ]
    del application["allowed_values"]
    if source_mode == "inline":
        application["allowed_values"] = options
    application["links"] = [{
        "rel": "allowed-values", "href": "/api/v3/fields/requirements/299/allowed-values",
    }]
    record = requirement("HLR-001")
    parsed = qtest.workbook_requirements(workbook([record]), [record])
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/settings/requirements/fields"):
            return httpx.Response(200, json=fields)
        if request.url.path.endswith("/299/allowed-values"):
            if source_mode == "paged" and request.url.params["page"] == "1":
                return httpx.Response(200, json=[
                    {"label": f"Inactive {index}", "value": index, "is_active": False}
                    for index in range(100)
                ])
            return httpx.Response(200, json=options)
        assert request.method == "POST"
        payload = json.loads(request.content)
        properties = {item["field_id"]: item["field_value"] for item in payload["properties"]}
        if properties[523] != ("[71]" if multiple else "71"):
            return httpx.Response(400, json={"message": "Invalid Application field value"})
        assert properties[101] == html.escape(parsed[0]["qtest_fields"]["Description"]).replace("\n", "<br/>")
        return httpx.Response(201, json={"id": 10001})

    use_qtest_server(monkeypatch, handler)
    result = qtest.upload_requirements(
        Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232,
        "synthetic-token", parsed, 42, omit_unmapped=True,
    )
    assert result["success"]
    get_count = {"inline": 1, "linked": 2, "paged": 3}[source_mode]
    assert [request.method for request in requests] == ["GET"] * get_count + ["POST"]
    if source_mode != "inline":
        assert dict(requests[1].url.params) == {"page": "1", "pageSize": "100"}
    assert requests[-1].url.params["parentId"] == "42"


@pytest.mark.parametrize("failure", [
    "unsafe-link", "empty", "inactive", "missing-active", "string-active", "ambiguous",
    "later-http", "repeated-page", "invalid-json", "invalid-list", "invalid-option", "malformed-inline",
])
def test_upload_blocks_unusable_linked_options_before_any_create(tmp_path, monkeypatch, failure):
    fields = screenshot_field_definitions()
    application = fields[4]
    del application["allowed_values"]
    application["links"] = [{
        "rel": "allowed-values", "href": "/api/v3/fields/requirements/299/allowed-values",
    }]
    if failure == "unsafe-link":
        application["links"][0]["href"] = "https://untrusted.example/api/v3/fields/requirements/299/allowed-values"
    if failure == "malformed-inline":
        application["allowed_values"] = {"label": "APM0001144", "value": 71}
    records = [requirement("HLR-001"), requirement("HLR-002")]
    parsed = qtest.workbook_requirements(workbook(records), records)
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.url.host == "qtest.example"
        if request.url.path.endswith("/settings/requirements/fields"):
            return httpx.Response(200, json=fields)
        assert request.url.path.endswith("/299/allowed-values")
        if failure in {"later-http", "repeated-page"}:
            if failure == "later-http" and request.url.params["page"] == "2":
                return httpx.Response(403, json={"message": "Forbidden"})
            return httpx.Response(200, json=[
                {"label": "APM0001144" if index == 0 else f"Other {index}", "value": index, "is_active": True}
                for index in range(100)
            ])
        if failure == "invalid-json":
            return httpx.Response(200, text="not json")
        if failure == "invalid-list":
            return httpx.Response(200, json={"values": []})
        values = [{"label": "APM0001144", "value": 71, "is_active": True}]
        if failure == "empty":
            values = []
        elif failure == "inactive":
            values[0]["is_active"] = False
        elif failure == "missing-active":
            del values[0]["is_active"]
        elif failure == "string-active":
            values[0]["is_active"] = "true"
        elif failure == "ambiguous":
            values.append({"label": " apm0001144 ", "value": 72, "is_active": True})
        elif failure == "invalid-option":
            values[0]["value"] = True
        return httpx.Response(200, json=values)

    use_qtest_server(monkeypatch, handler)
    with pytest.raises(qtest.QTestError):
        qtest.upload_requirements(
            Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232,
            "synthetic-token", parsed, 42, omit_unmapped=True,
        )
    assert all(request.method == "GET" for request in requests)
    assert len(requests) == (1 if failure in {"unsafe-link", "malformed-inline"}
                             else 3 if failure in {"later-http", "repeated-page"} else 2)


@pytest.mark.parametrize("message,category,hint", [
    ("Field Application is required; received secret-value", "required_value_missing", "mandatory custom fields"),
    ("parentId is required; secret-value", "destination_validation", "rejected the destination"),
    ("Invalid field value secret-value", "invalid_field_value", "rejected a field or value"),
    ("Name is too long secret-value", "value_length_exceeded", "will not silently truncate"),
    ("Duplicate name secret-value", "duplicate_value", "reported a duplicate"),
    ("Unrecognized secret-value", "unclassified_validation", "does not identify"),
])
def test_qtest_400_diagnostics_never_expose_response_values(message, category, hint):
    from tip.qtest_logging import qtest_validation_error

    response = httpx.Response(400, json={"message": message, "token": "private-token"})
    details = qtest_validation_error(response)
    assert details["error_category"] == category
    assert hint in details["validation_hint"]
    assert "secret-value" not in json.dumps(details)
    assert "private-token" not in json.dumps(details)


def test_qtest_400_audit_records_category_without_response_data(tmp_path):
    from tip.qtest_logging import QTestAudit

    log_path = tmp_path / "qtest.log"
    audit = QTestAudit(log_path)
    response = httpx.Response(400, json={
        "errors": [{"message": "Invalid field value private-value", "rejectedValue": "private-value"}],
        "token": "private-token",
    })
    try:
        with httpx.Client(transport=httpx.MockTransport(lambda request: response)) as client:
            audit.request(client, "POST", "https://qtest.example/api/v3/projects/71/requirements",
                          operation="requirement_create", project_id=71, task_id="task",
                          headers={"Authorization": "Bearer private-token"}, json={"name": "private-name"})
    finally:
        audit.close()
    content = log_path.read_text(encoding="utf-8")
    events = [json.loads(line) for line in content.splitlines()]
    assert events[-1]["error_category"] == "invalid_field_value"
    assert "rejected a field or value" in events[-1]["validation_hint"]
    assert all(secret not in content for secret in ("private-value", "private-token", "private-name"))


def test_project_defaults_400_explains_required_fields_without_retrying(tmp_path, monkeypatch):
    requests = []
    records = [requirement("HLR-001"), requirement("HLR-002")]
    parsed = qtest.workbook_requirements(workbook(records), records)

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/settings/requirements/fields"):
            return httpx.Response(403)
        if request.method == "GET":
            return httpx.Response(200, json=[{"properties": [
                {"field_id": 9876, "field_name": "Description"},
            ]}])
        return httpx.Response(400, json={"message": "Application is required; secret-value", "token": "private-token"})

    use_qtest_server(monkeypatch, handler)
    result = qtest.upload_requirements(Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 71,
                                      "synthetic-token", parsed, None, preserve_unmapped=True, allow_project_defaults=True)
    assert result["success"] is False
    assert result["created"] == [] and result["remaining_requirements"] == 2
    assert "mandatory custom fields" in result["message"]
    assert "secret-value" not in json.dumps(result) and "private-token" not in json.dumps(result)
    assert len([request for request in requests if request.method == "POST"]) == 1


def test_api_project_defaults_uploads_after_settings_403_without_guessing_field_ids(tmp_path, monkeypatch):
    requests = []
    saved = {}
    records = [requirement("HLR-001"), requirement("HLR-002", "HLR-001")]
    parsed = qtest.workbook_requirements(workbook(records), records)
    original = json.loads(json.dumps(parsed))

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/modules/69"):
            return httpx.Response(200, json={"id": 69})
        if request.url.path.endswith("/settings/requirements/fields"):
            return httpx.Response(403, json={"message": '"Manage Site Fields" permission is required.'})
        if request.method == "GET" and "/requirements/" in request.url.path:
            return httpx.Response(200, json=saved[int(request.url.path.rsplit("/", 1)[-1])])
        if request.method == "GET":
            assert dict(request.url.params) == {"page": "1", "size": "20"}
            return httpx.Response(200, json=[{"id": 90, "properties": [
                {"field_id": 9876, "field_name": "Description", "field_value": "Do not copy another record"},
                {"field_id": 8888, "field_name": "Status", "field_value": "345", "field_value_name": "Draft"},
            ]}])
        remote_id = 10000 + len(requests)
        saved[remote_id] = {**json.loads(request.content), "id": remote_id, "parent_id": 69}
        return httpx.Response(201, json={"id": remote_id})

    use_qtest_server(monkeypatch, handler)
    store = Store(tmp_path / "tip.sqlite")
    result = qtest.upload_requirements(store, "https://qtest.example", "task", 71, "synthetic-token",
                                      parsed, 69, preserve_unmapped=True, allow_project_defaults=True)
    assert result["success"] and len(result["created"]) == 2
    assert result["remaining_requirements"] == 0
    assert "Name and Description only" in result["warnings"][0]
    assert parsed == original
    posts = [request for request in requests if request.method == "POST"]
    for request, record in zip(posts, parsed):
        assert request.url.path == "/api/v3/projects/71/requirements"
        assert request.url.params["parentId"] == "69"
        payload = json.loads(request.content)
        assert payload["name"] == record["name"]
        assert len(payload["properties"]) == 1
        assert payload["properties"][0]["field_id"] == 9876
        text = payload["properties"][0]["field_value"]
        assert "Do not copy another record" not in text
        for label, value in record["qtest_fields"].items():
            assert qtest.html.escape(value).replace("\n", "<br/>") in text
            if label != record["qtest_description_label"]:
                assert qtest.html.escape(label) + ": " in text
    again = qtest.upload_requirements(store, "https://qtest.example", "task", 71, "synthetic-token",
                                     parsed, 69, preserve_unmapped=True, allow_project_defaults=True)
    assert again["success"] and len(again["already_uploaded"]) == 2
    assert len([request for request in requests if request.method == "POST"]) == 2


@pytest.mark.parametrize("problem", ["empty", "ambiguous", "invalid_id", "invalid_body", "forbidden", "timeout"])
def test_project_defaults_discovery_failures_make_no_writes(tmp_path, monkeypatch, problem):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/modules/69"):
            return httpx.Response(200, json={"id": 69})
        if request.url.path.endswith("/fields"):
            return httpx.Response(403, json={})
        if problem == "timeout":
            raise httpx.ReadTimeout("synthetic-token must not be exposed", request=request)
        if problem == "forbidden":
            return httpx.Response(403, json={"message": "synthetic-token"})
        fields = [{"field_id": 123, "field_name": "Description"}]
        if problem == "ambiguous":
            fields.append({"field_id": 456, "field_name": "Description"})
        if problem == "invalid_id":
            fields[0]["field_id"] = True
        body = [] if problem == "empty" else [{"properties": fields}]
        return httpx.Response(200, json={} if problem == "invalid_body" else body)

    use_qtest_server(monkeypatch, handler)
    records = [requirement("HLR-001")]
    with pytest.raises(qtest.QTestError) as failure:
        qtest.upload_requirements(Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 71,
                                  "synthetic-token", qtest.workbook_requirements(workbook(records), records), 69,
                                  preserve_unmapped=True, allow_project_defaults=True)
    assert "synthetic-token" not in str(failure.value)
    assert all(request.method == "GET" for request in requests)


@pytest.mark.parametrize("problem", ["create_denied", "create_timeout", "verify_denied", "description", "name", "module"])
def test_project_defaults_never_reports_rejected_or_unverified_records_as_success(tmp_path, monkeypatch, problem):
    requests = []
    saved = {}

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/modules/69"):
            return httpx.Response(200, json={"id": 69})
        if request.url.path.endswith("/fields"):
            return httpx.Response(403, json={})
        if request.method == "POST":
            if problem == "create_denied":
                return httpx.Response(403, json={"message": "synthetic-token"})
            if problem == "create_timeout":
                raise httpx.ReadTimeout("synthetic-token", request=request)
            saved.update(json.loads(request.content), id=900, parent_id=69)
            return httpx.Response(201, json={"id": 900})
        if request.url.path.endswith("/requirements"):
            return httpx.Response(200, json=[{"properties": [{"field_id": 123, "field_name": "Description"}]}])
        if problem == "verify_denied":
            return httpx.Response(403, json={"message": "synthetic-token"})
        if problem == "description":
            saved["properties"][0]["field_value"] = "truncated"
        if problem == "name":
            saved["name"] = "wrong record"
        if problem == "module":
            saved["parent_id"] = 70
        return httpx.Response(200, json=saved)

    use_qtest_server(monkeypatch, handler)
    records = [requirement("HLR-001"), requirement("HLR-002")]
    parsed = qtest.workbook_requirements(workbook(records), records)
    store = Store(tmp_path / "tip.sqlite")
    result = qtest.upload_requirements(store, "https://qtest.example", "task", 71, "synthetic-token",
                                      parsed, 69, preserve_unmapped=True, allow_project_defaults=True)
    assert not result["success"] and not result["created"]
    assert result["remaining_requirements"] == 2
    assert "synthetic-token" not in json.dumps(result)
    assert len([request for request in requests if request.method == "POST"]) == 1
    if problem != "create_denied":
        repeated = qtest.upload_requirements(store, "https://qtest.example", "task", 71, "synthetic-token",
                                            parsed, 69, preserve_unmapped=True, allow_project_defaults=True)
        assert not repeated["success"] and "uncertain" in repeated["message"]
        assert len([request for request in requests if request.method == "POST"]) == 1


@pytest.mark.parametrize("module_status,module_body", [(404, {}), (403, {}), (200, {"id": 70}), (200, [])])
def test_project_defaults_checks_selected_module_before_any_create(tmp_path, monkeypatch, module_status, module_body):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/fields"):
            return httpx.Response(403, json={})
        assert request.url.path == "/api/v3/projects/71/modules/69"
        return httpx.Response(module_status, json=module_body)

    use_qtest_server(monkeypatch, handler)
    records = [requirement("HLR-001")]
    with pytest.raises(qtest.QTestError, match="module"):
        qtest.upload_requirements(Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 71,
                                  "synthetic-token", qtest.workbook_requirements(workbook(records), records), 69,
                                  preserve_unmapped=True, allow_project_defaults=True)
    assert len(requests) == 2 and all(request.method == "GET" for request in requests)


@pytest.mark.parametrize("reference,kind,expected_paths", [
    ("https://qtest.example/p/71/portal/project#id=69&object=0&tab=requirements", "url", ["modules/69"]),
    ("https://qtest.example/p/71/portal/project#tab=requirements&object=5&id=81", "url", ["requirements/81", "modules/69"]),
    ("https://qtest.example/api/v3/projects/71/modules/69", "url", ["modules/69"]),
    ("81", "requirement", ["requirements/81", "modules/69"]),
    ("69", "module", ["modules/69"]),
    ("https://qtest.example/p/71/portal/project#tab=requirements&object=5&id=81", "module", ["requirements/81", "modules/69"]),
    ("https://qtest.example/api/v3/projects/71/modules/69", "requirement", ["modules/69"]),
    ("https://qtest.example/api/v3/projects/71/requirements/81", "module", ["requirements/81", "modules/69"]),
])
def test_resolve_qtest_module_reads_requirement_parent_or_keeps_module_itself(monkeypatch, reference, kind, expected_paths):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/requirements/81"):
            return httpx.Response(200, json={"id": 81, "parent_id": 69})
        return httpx.Response(200, json={"id": 69, "parent_id": 12, "name": "Selected folder"})

    use_qtest_server(monkeypatch, handler)
    result = qtest.resolve_qtest_module("https://qtest.example", 71, "synthetic-token", reference, kind)
    assert result["module_id"] == 69 and result["module_name"] == "Selected folder"
    assert [request.url.path for request in requests] == [f"/api/v3/projects/71/{path}" for path in expected_paths]
    assert all(request.method == "GET" for request in requests)
    assert "synthetic-token" not in json.dumps(result)


@pytest.mark.parametrize("reference", [
    "81", "https://other.example/api/v3/projects/71/modules/69",
    "https://qtest.example/api/v3/projects/72/modules/69",
    "https://qtest.example/p/71/portal/project#tab=requirements&object=5&id=81&id=82",
    "https://qtest.example/p/71/portal/project#id=69&object=0&object=5&tab=requirements",
    "https://qtest.example/p/71/portal/project#id=69&object=1&tab=requirements",
])
def test_resolve_qtest_module_url_rejects_invalid_destination_without_requests(monkeypatch, reference):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(500)

    use_qtest_server(monkeypatch, handler)
    with pytest.raises(qtest.QTestError):
        qtest.resolve_qtest_module("https://qtest.example", 71, "synthetic-token", reference, "url")
    assert requests == []


@pytest.mark.parametrize("problem", [None, "missing-option", "ambiguous-option", "ambiguous-id", "missing-value",
                                     "blank-priority", "blank-priority-no-definition"])
@pytest.mark.parametrize("omit_unmapped", [False, True])
def test_observed_core_properties_use_exact_project_values(problem, omit_unmapped):
    records = [requirement("HLR-001")]
    records[0]["description"] = 'Amount < 10 & customer "A"'
    if problem in {"blank-priority", "blank-priority-no-definition"}:
        records[0]["priority"] = None
    parsed = qtest.workbook_requirements(workbook(records), records)
    observed = [{"properties": [
        {"field_id": 101, "field_name": "Description", "field_value": "Do not copy"},
        {"field_id": 207, "field_name": "Status", "field_value": "509", "field_value_name": "New"},
        {"field_id": 313, "field_name": "Priority", "field_value": "83", "field_value_name": "Must have"},
        {"field_id": 419, "field_name": "Type", "field_value": "907", "field_value_name": "Functional"},
        {"field_id": 523, "field_name": "Application", "field_value": "[61]", "field_value_name": "[APM0001144|Application A]"},
        {"field_id": 631, "field_name": "Testable", "field_value": "73", "field_value_name": "Yes"},
    ]}]
    if problem == "missing-option":
        observed[0]["properties"][1]["field_value_name"] = "Draft"
    elif problem == "ambiguous-option":
        observed[0]["properties"].append({**observed[0]["properties"][1], "field_value": "999"})
    elif problem == "ambiguous-id":
        observed[0]["properties"].append({**observed[0]["properties"][1], "field_id": 999})
    elif problem == "missing-value":
        parsed[0]["qtest_fields"]["Status"] = ""
    elif problem == "blank-priority-no-definition":
        observed[0]["properties"] = [field for field in observed[0]["properties"] if field["field_name"] != "Priority"]
    if problem not in {None, "blank-priority", "blank-priority-no-definition"}:
        with pytest.raises(qtest.QTestError, match="[Nn]o requirements were uploaded"):
            qtest._observed_core_properties(observed, parsed, omit_unmapped=omit_unmapped)
        return
    result = qtest._observed_core_properties(observed, parsed, omit_unmapped=omit_unmapped)
    values = {item["field_id"]: item["field_value"] for item in result[0]}
    expected = {
        207: "509", 313: "83", 419: "907", 523: "[61]", 631: "73",
    }
    if problem in {"blank-priority", "blank-priority-no-definition"}:
        expected.pop(313)
    assert {key: value for key, value in values.items() if key != 101} == expected
    assert "Do not copy" not in values[101]
    assert "&lt;" in values[101] and "&amp;" in values[101]
    if omit_unmapped:
        assert values[101] == html.escape(parsed[0]["qtest_fields"]["Description"]).replace("\n", "<br/>")
    else:
        assert "Requirement ID:" in values[101]


@pytest.mark.parametrize("problem", [None, "missing-option", "changed-field", "discovery-forbidden",
                                     "blank-priority", "blank-priority-required", "beyond-limit", "exact-pages",
                                     "later-forbidden", "later-invalid-json", "later-invalid-shape",
                                     "repeated-page", "later-ambiguous"])
def test_observed_fields_fallback_maps_all_core_fields_before_writing(tmp_path, monkeypatch, problem):
    records = [requirement("HLR-001"), requirement("HLR-002")]
    if problem in {"blank-priority", "blank-priority-required"}:
        records[0]["priority"] = None
    parsed = qtest.workbook_requirements(workbook(records), records)
    observed = [{"properties": [
        {"field_id": 101, "field_name": "Description"},
        {"field_id": 207, "field_name": "Status", "field_value": "509", "field_value_name": "New"},
        {"field_id": 313, "field_name": "Priority", "field_value": "83", "field_value_name": "Must have"},
        {"field_id": 419, "field_name": "Type", "field_value": "907", "field_value_name": "Functional"},
        {"field_id": 523, "field_name": "Application", "field_value": "[61]", "field_value_name": "[APM0001144|Application A]"},
        {"field_id": 631, "field_name": "Testable", "field_value": "73", "field_value_name": "Yes"},
    ]}]
    if problem == "missing-option":
        parsed[1]["qtest_fields"]["Status"] = "Approved"
    requests = []
    saved = {}
    scanned_pages = []
    paginated = problem in {"beyond-limit", "exact-pages", "later-forbidden", "later-invalid-json",
                            "later-invalid-shape", "repeated-page", "later-ambiguous"}

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/settings/requirements/fields"):
            return httpx.Response(403)
        if request.url.path.endswith("/modules/69"):
            return httpx.Response(200, json={"id": 69})
        if request.method == "POST":
            payload = json.loads(request.content)
            if paginated:
                assert scanned_pages == list(range(1, 8 if problem == "exact-pages" else 7))
                assert request.url.params["parentId"] == "69"
                values = {field["field_id"]: field["field_value"] for field in payload["properties"]}
                assert values[523] == "[61]"
                source = next(item for item in parsed if item["name"] == payload["name"])
                assert values[101] == html.escape(source["qtest_fields"]["Description"]).replace("\n", "<br/>")
            blank_priority = problem in {"blank-priority", "blank-priority-required"} and payload["name"] == "HLR-001"
            values = {field["field_id"]: field["field_value"] for field in payload["properties"]}
            assert len(values) == (5 if blank_priority else 6)
            if blank_priority:
                assert 313 not in values
            else:
                assert values[313] == "83"
            if problem == "blank-priority-required":
                return httpx.Response(400, json={"message": "Priority is required"})
            remote_id = 1000 + len(saved)
            saved[remote_id] = {**payload, "id": remote_id, "parent_id": 69}
            return httpx.Response(201, json={"id": remote_id})
        if "/requirements/" in request.url.path:
            record = saved[int(request.url.path.rsplit("/", 1)[-1])]
            if problem == "changed-field":
                record["properties"][-1]["field_value"] = "changed"
            return httpx.Response(200, json=record)
        if paginated:
            assert request.method == "GET" and request.url.path == "/api/v3/projects/71/requirements"
            assert request.url.params["size"] == "100"
            page = int(request.url.params["page"])
            scanned_pages.append(page)
            assert page <= 7
            if page == 6 and problem == "later-forbidden":
                return httpx.Response(403)
            if page == 6 and problem == "later-invalid-json":
                return httpx.Response(200, text="invalid")
            if page == 6 and problem == "later-invalid-shape":
                return httpx.Response(200, json={"unexpected": []})
            if page == 7 and problem == "exact-pages":
                return httpx.Response(200, json=[])
            properties = [dict(field) for field in observed[0]["properties"]]
            if page < 6:
                properties[4].update(field_value="[99]", field_value_name="[APM0099999|Other app]")
            if page == 7 and problem == "later-ambiguous":
                properties[4]["field_value"] = "[62]"
            size = 100 if page < 6 or (page == 6 and problem in {"exact-pages", "later-ambiguous"}) else 1
            offset = 0 if problem == "repeated-page" else (page - 1) * 100
            return httpx.Response(200, json=[{"id": offset + index + 1, "properties": properties} for index in range(size)])
        return httpx.Response(403 if problem == "discovery-forbidden" else 200, json=observed)

    use_qtest_server(monkeypatch, handler)
    store = Store(tmp_path / "tip.sqlite")
    if problem in {"missing-option", "discovery-forbidden", "later-forbidden", "later-invalid-json",
                   "later-invalid-shape", "repeated-page", "later-ambiguous"}:
        with pytest.raises(qtest.QTestError, match="[Nn]o requirements were uploaded"):
            qtest.upload_requirements(store, "https://qtest.example", "task", 71, "synthetic-token",
                                      parsed, 69, preserve_unmapped=not paginated, omit_unmapped=paginated, allow_observed_fields=True)
        assert not any(request.method == "POST" for request in requests)
        if paginated:
            expected_pages = 2 if problem == "repeated-page" else (7 if problem == "later-ambiguous" else 6)
            assert scanned_pages == list(range(1, expected_pages + 1))
        return
    result = qtest.upload_requirements(store, "https://qtest.example", "task", 71, "synthetic-token",
                                      parsed, 69, preserve_unmapped=not paginated, omit_unmapped=paginated, allow_observed_fields=True)
    successful = problem in {None, "blank-priority", "beyond-limit", "exact-pages"}
    assert result["success"] == successful
    assert len(result["created"]) == (2 if successful else 0)
    assert len([request for request in requests if request.method == "POST"]) == (2 if successful else 1)
    assert "Status, Priority, Type, Application" in result["warnings"][0]
    if problem in {"blank-priority", "blank-priority-required"}:
        assert "Priority was unspecified for 1 requirement(s) and was not assigned" in result["warnings"][1]
    if problem == "blank-priority-required":
        assert "HTTP 400" in result["message"]
        assert result["remaining_requirements"] == 2
    if problem == "changed-field":
        with store.connect() as db:
            assert db.execute("SELECT state FROM qtest_uploads").fetchone()["state"] == "pending"


def test_project_defaults_requires_explicit_preservation_approval(tmp_path, monkeypatch):
    requests = []
    use_qtest_server(monkeypatch, lambda request: requests.append(request) or httpx.Response(403))
    with pytest.raises(qtest.QTestError, match="explicit approval"):
        qtest.upload_requirements(Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 71,
                                  "synthetic-token", [requirement("HLR-001")], None, allow_project_defaults=True)
    assert not requests


def test_api_metadata_preservation_requires_explicit_approval(tmp_path, monkeypatch):
    requests = []
    use_qtest_server(monkeypatch, lambda request: requests.append(request) or httpx.Response(
        200, json=screenshot_field_definitions(),
    ))
    records = [requirement("HLR-001")]
    with pytest.raises(qtest.QTestError, match="missing mappings"):
        qtest.upload_requirements(
            Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232, "token",
            qtest.workbook_requirements(workbook(records), records), None,
        )
    assert [request.method for request in requests] == ["GET"]


@pytest.mark.parametrize("problem", [
    "missing_application", "readonly_application", "invalid_priority", "missing_description", "readonly_description",
])
def test_metadata_preservation_does_not_bypass_core_field_validation(tmp_path, monkeypatch, problem):
    fields = screenshot_field_definitions()
    if problem == "missing_application":
        fields = [field for field in fields if field["label"] != "Application"]
    elif problem == "readonly_application":
        next(field for field in fields if field["label"] == "Application")["read_only"] = True
    elif problem == "invalid_priority":
        next(field for field in fields if field["label"] == "Priority")["allowed_values"] = [
            {"label": "High", "value": 123},
        ]
    elif problem == "missing_description":
        fields = [field for field in fields if field["label"] != "Description"]
    else:
        fields[0]["read_only"] = True
    records = [requirement("HLR-001")]
    requests = []
    use_qtest_server(monkeypatch, lambda request: requests.append(request) or httpx.Response(200, json=fields))
    with pytest.raises(qtest.QTestError):
        qtest.upload_requirements(
            Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232, "token",
            qtest.workbook_requirements(workbook(records), records), None, preserve_unmapped=True,
        )
    assert [request.method for request in requests] == ["GET"]


def test_api_preserves_renamed_metadata_but_retains_editable_custom_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("TIP_QTEST_FIELD_MAPPING_JSON", '{"Evidence Status":"Evidence review"}')
    records = [requirement("HLR-001")]
    parsed = qtest.workbook_requirements(workbook(records), records)
    fields = screenshot_field_definitions()
    next(field for field in fields if field["label"] == "Requirement ID").update(read_only=False, required=False)
    requests = []
    use_qtest_server(monkeypatch, lambda request: requests.append(request) or (
        httpx.Response(200, json=fields) if request.method == "GET" else httpx.Response(201, json={"id": 99})
    ))
    result = qtest.upload_requirements(
        Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232, "token",
        parsed, None, preserve_unmapped=True,
    )
    payload = json.loads(requests[-1].content)
    properties = {item["field_id"]: item["field_value"] for item in payload["properties"]}
    assert properties[863] == "HLR-001"
    assert "Requirement ID: HLR-001" not in properties[101]
    assert "Evidence review: IMPLEMENTATION_EVIDENCED" in properties[101]
    assert "Evidence review" in result["warnings"][0]


@pytest.mark.parametrize("write_status", [201, 403])
def test_approved_metadata_preservation_endpoint_enforces_session_and_qtest_permissions(tmp_path, monkeypatch, write_status):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example"))
    records = [requirement("HLR-001")]
    task = app.state.store.create({"kind": "analysis"})
    app.state.store.complete(task["task_id"], {}, b"", canonical_json=json.dumps({"requirements": records}).encode(),
                             qtest_xlsx=workbook(records))
    mapping = {
        "server_url": "https://qtest.example", "project_id": 232,
        "object_type": "requirements", "fields": screenshot_field_definitions(),
    }
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "GET":
            assert request.url.path == "/api/v3/projects/232"
            return httpx.Response(200, json={"id": 232})
        assert request.url.path == "/api/v3/projects/232/requirements"
        assert "TIP metadata" in request.content.decode()
        return httpx.Response(write_status, json={"id": 456, "pid": "RQ-123"})

    use_qtest_server(monkeypatch, handler)
    with TestClient(app) as client:
        path = f"/api/v1/tasks/{task['task_id']}/qtest-upload"
        body = {"project_id": 232, "confirmed": True, "preserve_unmapped": True, "field_mapping": mapping}
        assert client.post(path, json=body).status_code == 400 and not requests
        assert client.post("/api/v1/connections/qtest", json={"project_id": 232, "token": "synthetic-token"}).status_code == 200
        assert client.post(path, json={**body, "preserve_unmapped": "true"}).status_code == 422
        assert client.post(path, json={**body, "confirmed": False}).status_code == 400
        assert len(requests) == 1
        response = client.post(path, json=body)
        assert response.status_code == 200
        assert response.json()["success"] is (write_status == 201)
        assert response.json()["warnings"]
        assert len(requests) == 2
        if write_status == 403:
            assert response.json()["created"] == []
        else:
            assert response.json()["created"][0]["qtest_url"] == (
                "https://qtest.example/p/232/portal/project#tab=requirements&object=5&id=456"
            )
            assert response.json()["project_url"] == "https://qtest.example/p/232/portal/project#tab=requirements"


def test_native_workbook_preserves_metadata_only_with_approval():
    records = [requirement("HLR-001"), requirement("HLR-002")]
    original = workbook(records)
    targets = [{"label": label, "required": label in {"Requirement Name", "Application"}}
               for label in ["Requirement Id", "Requirement Name", "Description", "Application",
                             "Status", "Type", "Priority", "Requirement ID", "Testable"]]
    with pytest.raises(qtest.QTestError, match="Unmapped populated columns"):
        qtest.prepare_native_workbook(original, records, targets)
    prepared, mappings = qtest.prepare_native_workbook(original, records, targets, preserve_unmapped=True)
    assert mappings["Requirement Name"] == "Name"
    assert mappings["Requirement ID"] == "Requirement ID"
    assert "Requirement Id" not in mappings
    with io.BytesIO(prepared) as stream:
        result = load_workbook(stream)
        sheet = result["Requirements"]
        headers = [cell.value for cell in sheet[1]]
        for row in sheet.iter_rows(min_row=2, values_only=True):
            assert "Implementation Verified: YES" in row[headers.index("Description")]
            assert row[headers.index("Implementation Verified")] is None
        result.close()
    unchanged = load_workbook(io.BytesIO(original))
    assert unchanged["Requirements"].cell(2, headers.index("Implementation Verified") + 1).value == "YES"
    unchanged.close()


def test_native_workbook_rejects_missing_required_mapping():
    records = [requirement("HLR-001")]
    with pytest.raises(qtest.QTestError, match="requires a populated workbook column for New Field"):
        qtest.prepare_native_workbook(workbook(records), records,
                                      [{"label": "New Field", "required": True}], preserve_unmapped=True)


def test_native_workbook_targets_existing_folder_without_mapping_remote_id():
    records = [requirement("HLR-001")]
    targets = [{"label": label} for label in ["Requirement Id", "Requirement Name", "Description"]]
    content, mappings = qtest.prepare_native_workbook(
        workbook(records), records, targets, preserve_unmapped=True, sheet_name="MD-42 Selected folder",
    )
    prepared = load_workbook(io.BytesIO(content))
    assert prepared.sheetnames == ["MD-42 Selected folder"]
    assert "Requirement Id" not in mappings
    prepared.close()
    with pytest.raises(qtest.QTestError, match="sheet name"):
        qtest.prepare_native_workbook(workbook(records), records, targets,
                                     preserve_unmapped=True, sheet_name="MD-42 " + "a" * 32)


def test_native_routes_require_confirmation_and_reuse_saved_destination(tmp_path, monkeypatch):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example"))
    records = [requirement("HLR-001")]
    monkeypatch.setattr(app.state.store, "get", lambda task_id: {"status": "success"})
    monkeypatch.setattr(app.state.store, "canonical_json", lambda task_id: json.dumps({"requirements": records}).encode())
    monkeypatch.setattr(app.state.store, "qtest_xlsx", lambda task_id: workbook(records))
    calls = []

    def execute(operation, *args):
        calls.append((operation, args))
        if operation == "upload":
            args[-1]()
        return {"success": True, "message": "Verified.", "created": [], "already_uploaded": []}

    monkeypatch.setattr(app.state.qtest_browser, "call", execute)
    use_qtest_server(monkeypatch, lambda request: httpx.Response(200, json={"id": 7}))
    with TestClient(app) as client:
        route = "/api/v1/tasks/task/qtest-native-upload"
        assert client.post(route, json={"project_id": 7, "confirmed": True}).status_code == 400
        assert client.post("/api/v1/connections/qtest", json={"project_id": 7, "module_id": 42, "token": "test-token"}).status_code == 200
        assert client.post(route, json={"project_id": 7}).status_code == 400
        assert client.post(route, json={"project_id": 8, "confirmed": True}).status_code == 400
        assert client.post("/api/v1/connections/qtest/browser", json={"project_id": 7}).status_code == 200
        assert client.post(route, json={"project_id": 7, "confirmed": True, "preserve_unmapped": True}).status_code == 200
        assert calls[0] == ("open", (7,))
        assert calls[1][0] == "upload" and calls[1][1][:3] == ("task", 7, 42)
        assert calls[1][1][5] is True
        client.delete("/api/v1/connections/qtest")
        with pytest.raises(ValueError):
            calls[1][1][-1]()


@pytest.mark.parametrize("outcome", ["confirmed", "timeout", "existing", "connection_changed"])
def test_native_worker_tracks_confirmation_and_blocks_unsafe_retries(tmp_path, monkeypatch, outcome):
    from tip.qtest_browser import QTestBrowser

    store = Store(tmp_path / "native.sqlite3")
    browser = QTestBrowser("https://qtest.example", store)
    records = [requirement("HLR-001")]
    submitted = []

    class Dialog:
        def get_by_role(self, role, name, exact=True):
            self.name = name
            return self

        @property
        def last(self):
            return self

        def click(self):
            if self.name == "Import":
                submitted.append(True)

        def wait_for(self, **kwargs):
            if self.name == "OK & Refresh" and outcome == "timeout":
                raise TimeoutError("private-browser-information")

    browser.page = Dialog()
    monkeypatch.setattr(browser, "_get", lambda path: {"id": 7} if path.endswith("/7")
                        else {"id": 42, "pid": "MD-3", "name": "Selected"})
    monkeypatch.setattr(browser, "_stage", lambda *args: Dialog())
    monkeypatch.setattr(browser, "_targets", lambda dialog: [
        {"label": "Requirement Name", "required": True}, {"label": "Description", "required": False},
    ])
    monkeypatch.setattr(browser, "_map", lambda *args: None)
    monkeypatch.setattr(browser, "_records", lambda *args: (
        [{"id": 123, "name": "HLR-001"}] if submitted or outcome == "existing" else []
    ))

    def authorize():
        if outcome == "connection_changed":
            raise qtest.QTestError("The connection changed")

    try:
        arguments = ("task", 7, 42, workbook(records), records, True, authorize)
        if outcome == "confirmed":
            result = browser.call("upload", *arguments)
            assert result["created"] == [{"requirement_id": "HLR-001", "qtest_id": "123"}]
            assert browser.call("upload", *arguments)["already_uploaded"] == result["created"]
            assert len(submitted) == 1
        else:
            with pytest.raises(qtest.QTestError) as error:
                browser.call("upload", *arguments)
            assert "private-browser-information" not in str(error.value)
            with store.connect() as db:
                states = [row["state"] for row in db.execute("SELECT state FROM qtest_uploads")]
            assert states == (["pending"] if outcome == "timeout" else [])
            if outcome == "timeout":
                with pytest.raises(qtest.QTestError, match="previous or uncertain"):
                    browser.call("upload", *arguments)
                assert len(submitted) == 1
            else:
                assert not submitted
    finally:
        browser.close()


@pytest.mark.parametrize(("blocked", "cleanup_fails"), [(True, False), (False, False), (True, True)])
def test_native_browser_launch_reports_policy_denial_without_import(tmp_path, monkeypatch, caplog, blocked, cleanup_fails):
    from tip.qtest_browser import QTestBrowser
    playwright = pytest.importorskip("playwright.sync_api")
    runtime = Mock()
    detail = "DevTools remote debugging is disallowed by the system admin." if blocked else "Browser launch timed out."
    runtime.chromium.launch.side_effect = playwright.TimeoutError("private-browser-details " + detail)
    if cleanup_fails:
        runtime.stop.side_effect = playwright.Error("private-cleanup-details")
    monkeypatch.setattr("tip.qtest_browser.configure_browser_runtime", lambda: None)
    monkeypatch.setattr(playwright, "sync_playwright", lambda: Mock(start=Mock(return_value=runtime)))
    store = Store(tmp_path / "browser.sqlite3")
    worker = QTestBrowser("https://qtest.example", store)
    try:
        with pytest.raises(qtest.QTestError) as error:
            worker.call("open", 232)
        assert "No import was attempted" in str(error.value)
        if blocked:
            assert "blocked by your organization's Microsoft Edge policy" in str(error.value)
            assert "Ask IT" in str(error.value)
            assert "remote_debugging_blocked_by_policy" in caplog.text
        else:
            assert "desktop browser could not start" in str(error.value)
            assert "blocked by your organization" not in str(error.value)
        assert "private-browser-details" not in str(error.value) + caplog.text
        assert "private-cleanup-details" not in str(error.value) + caplog.text
        assert worker.browser is worker.runtime is worker.page is None
        runtime.stop.assert_called_once()
        runtime.chromium.launch.assert_called_once()
        with store.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM qtest_uploads").fetchone()[0] == 0
    finally:
        worker.close()


def test_native_browser_success_still_opens_the_requested_project(tmp_path, monkeypatch):
    from tip.qtest_browser import QTestBrowser
    playwright = pytest.importorskip("playwright.sync_api")
    runtime = Mock()
    engine = runtime.chromium.launch.return_value
    page = engine.new_page.return_value
    monkeypatch.setattr("tip.qtest_browser.configure_browser_runtime", lambda: None)
    monkeypatch.setattr(playwright, "sync_playwright", lambda: Mock(start=Mock(return_value=runtime)))
    worker = QTestBrowser("https://qtest.example", Store(tmp_path / "browser.sqlite3"))
    try:
        result = worker.call("open", 232)
        page.goto.assert_called_once_with("https://qtest.example/p/232/portal/project#tab=requirements", timeout=60000)
        assert "browser opened" in result["message"]
        runtime.stop.assert_not_called()
    finally:
        worker.close()
    engine.close.assert_called_once()
    runtime.stop.assert_called_once()


def test_native_mapping_controls_in_local_browser(tmp_path):
    from tip.qtest_browser import QTestBrowser, configure_browser_runtime
    playwright = pytest.importorskip("playwright.sync_api")
    import os

    configure_browser_runtime()
    with playwright.sync_playwright() as runtime:
        try:
            engine = runtime.chromium.launch(headless=True, timeout=20000, **({"channel": "msedge"} if os.name == "nt" else {}))
        except playwright.Error as error:
            pytest.skip("Local browser could not launch: " + str(error).splitlines()[0])
        worker = QTestBrowser("https://qtest.example", Store(tmp_path / "browser.sqlite3"))
        try:
            page = engine.new_page()
            page.set_default_timeout(5000)
            worker.page = page
            page.set_content('''<section role="dialog">
              <ul id="NotMappedFieldsRequirement"><li draggable="true" id="source">Description</li></ul>
              <div role="grid"><div role="row"><div role="gridcell">Description *</div>
                <div role="gridcell"><div role="list" id="target"></div></div></div></div>
              <label><input type="checkbox" checked>Send out notification emails</label>
              </section><script>
              const source = document.getElementById('source');
              const target = document.getElementById('target');
              source.addEventListener('dragstart', event => event.dataTransfer.setData('text/plain', source.id));
              target.style.cssText = 'min-width:200px;min-height:80px;border:1px solid black';
              target.addEventListener('dragover', event => event.preventDefault());
              target.addEventListener('drop', event => { event.preventDefault(); target.appendChild(source); });
              </script>''')
            dialog = page.get_by_role("dialog")
            assert worker._targets(dialog) == [{"label": "Description", "required": True}]
            worker._map(dialog, {"Description": "Description"})
            assert page.locator("#target").inner_text() == "Description"
            assert not page.get_by_role("checkbox").is_checked()
        finally:
            engine.close()
            worker.close()


def test_runtime_audit_records_403_permissions_and_never_logs_secrets(tmp_path, monkeypatch):
    from tip.qtest_logging import QTestAudit

    secret = "private-token-do-not-log"
    path = tmp_path / "logs" / "qtest.log"
    audit = QTestAudit(path)

    def handler(request):
        if request.url.path.endswith("/fields"):
            return httpx.Response(403, json={"title": "Forbidden", "message": secret + " permission denied"},
                                  headers={"Set-Cookie": secret, "X-Request-ID": secret})
        if request.url.path.endswith("/user-profiles/current"):
            return httpx.Response(200, json={"requirement": {"create": True, "import": True, "view": True},
                                            "project_setting": {"manage": False}, "token": secret})
        return httpx.Response(200, json={"id": 7, "secret": secret})

    use_qtest_server(monkeypatch, handler)
    try:
        result = qtest.check_import_access("https://qtest.example", 7, secret, audit=audit)
        assert result["project_accessible"] and not result["fields_readable"]
        text = path.read_text(encoding="utf-8")
        assert secret not in text and "Set-Cookie" not in text and "Authorization" not in text
        events = [json.loads(line) for line in text.splitlines()]
        assert len(events) == 8
        denied = events[-1]
        assert denied["http_status"] == 403 and denied["operation"] == "access_check"
        assert denied["path"] == "/api/v3/projects/7/settings/requirements/fields"
        assert denied["error_category"] == "permission_denial_mentioned"
        assert denied["request_id"] == events[-2]["request_id"]
        assert denied["elapsed_ms"] >= 0 and denied["timestamp"]
        permissions = next(event for event in events if "permission_flags" in event)
        assert permissions["permission_flags"]["project_setting.manage"] is False
        assert permissions["permission_flags"]["requirement.create"] is True
        assert audit.handler.maxBytes == 2 * 1024 * 1024 and audit.handler.backupCount == 3
    finally:
        audit.close()


def test_runtime_audit_records_transport_failure_without_exception_text(tmp_path):
    from tip.qtest_logging import QTestAudit

    path = tmp_path / "logs" / "qtest.log"
    audit = QTestAudit(path)

    def fail(request):
        raise httpx.ConnectError("private-token in a sensitive upstream URL", request=request)

    try:
        with httpx.Client(transport=httpx.MockTransport(fail)) as client:
            with pytest.raises(httpx.ConnectError):
                audit.request(client, "GET", "https://qtest.example/api/v3/projects/7",
                              operation="connect", project_id=7, headers={"Authorization": "Bearer private-token"})
        text = path.read_text(encoding="utf-8")
        assert "private-token" not in text and "sensitive upstream URL" not in text
        events = [json.loads(line) for line in text.splitlines()]
        assert [event["event"] for event in events] == ["request_started", "request_failed"]
        assert events[-1]["error_type"] == "ConnectError"
        assert events[0]["request_id"] == events[-1]["request_id"]
    finally:
        audit.close()


def use_qtest_server(monkeypatch, handler):
    client = httpx.Client
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(qtest.httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))


@pytest.mark.parametrize("fields_status, response_format", [(200, "JSON"), (403, "JSON"), (403, "HTML"),
                                                          (200, "HTML"), (302, "HTML"), (401, "JSON"), (None, None)])
def test_access_check_is_project_bound_read_only_and_never_exposes_upstream_data(
    tmp_path, monkeypatch, fields_status, response_format,
):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example"))
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer private-token"
        if request.url.path == "/api/v3/projects/232":
            return httpx.Response(200, json={"id": 232})
        if request.url.path.endswith("/fields"):
            if fields_status is None:
                raise httpx.ConnectError("private-token connection failure", request=request)
            if response_format == "HTML":
                return httpx.Response(fields_status, text="<html>private-token</html>",
                                      headers={"Content-Type": "text/html", "Location": "https://other.example/private-token"})
            return httpx.Response(fields_status, json=FIELDS if fields_status == 200 else {"error": "private-token"})
        return httpx.Response(200, json={"private": "private-token"})

    with TestClient(app) as client:
        use_qtest_server(monkeypatch, handler)
        path = "/api/v1/connections/qtest/access?project_id=232"
        assert client.get(path).status_code == 400 and not requests
        assert client.post("/api/v1/connections/qtest", json={"project_id": 232, "token": "private-token"}).status_code == 200
        requests.clear()
        assert client.get("/api/v1/connections/qtest/access?project_id=233").status_code == 400 and not requests
        result = client.get(path)
        assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
        assert "private-token" not in result.text and "other.example" not in result.text
        body = result.json()
        assert body["project_accessible"] is True
        assert body["fields_readable"] is (fields_status == 200 and response_format == "JSON")
        assert body["checks"][-1]["http_status"] == fields_status
        assert body["checks"][-1]["response_format"] == response_format
        assert "No import was attempted" in body["message"]
        assert "JSON file" not in body["message"]
        assert [request.url.path for request in requests] == [
            "/oauth/status", "/api/v3/projects/232", "/api/v3/projects/232/user-profiles/current",
            "/api/v3/projects/232/settings/requirements/fields",
        ]
        assert client.get("/api/v1/connections").json()["qtest_connected"] is True


def test_upload_maps_fields_keeps_parent_and_skips_duplicates(tmp_path, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, json=FIELDS)
        return httpx.Response(201, json={"id": 100 + len(requests)})

    store = Store(tmp_path / "tip.sqlite")
    use_qtest_server(monkeypatch, handler)
    records = [requirement("REQ-1"), requirement("REQ-1.1", "REQ-1")]
    result = qtest.upload_requirements(store, "https://qtest.example", "task", 7, "token-one", records, 5)
    posts = [request for request in requests if request.method == "POST"]
    assert result["success"] and len(result["created"]) == 2
    assert all(request.headers["Authorization"] == "Bearer token-one" for request in requests)
    assert posts[0].url.params["parentId"] == "5"
    properties = {item["field_id"]: item["field_value"] for item in json.loads(posts[1].content)["properties"]}
    assert properties[2] == "11" and properties[3] == "12" and properties[4] == "14"
    assert "TIP parent requirement: REQ-1" in properties[1]
    assert "&lt;b&gt;" not in properties[1]
    again = qtest.upload_requirements(store, "https://qtest.example", "task", 7, "token-two", records, 5)
    assert len(again["already_uploaded"]) == 2
    assert len([request for request in requests if request.method == "POST"]) == 2
    assert requests[-1].headers["Authorization"] == "Bearer token-two"
    with store.connect() as db:
        rows = [dict(row) for row in db.execute("SELECT * FROM qtest_uploads")]
    assert "token-one" not in repr(rows) and "token-two" not in repr(rows)


def test_preflight_invalid_fields_writes_nothing(tmp_path, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=FIELDS + [{"id": 5, "label": "Region", "required": True}])

    use_qtest_server(monkeypatch, handler)
    with pytest.raises(qtest.QTestError, match="Region"):
        qtest.upload_requirements(Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 1, "token", [requirement("REQ-1")], None)
    assert [request.method for request in requests] == ["GET"]


def test_all_49_workbook_requirements_upload_to_root_with_every_populated_field(tmp_path, monkeypatch):
    records = [requirement(f"HLR-{number:03}") for number in range(1, 39)]
    records += [requirement(f"HLR-019.{number}", "HLR-019") for number in range(1, 4)]
    records += [{**requirement(f"NFR-{number:03}"), "type": "NON_FUNCTIONAL"} for number in range(1, 9)]
    for record in records:
        record["evidenceReferences"] = [{"sourceFile": "src/report/Report.java", "sourceName": "Report.java"}]
        record["module"] = "Acquirer debit card activity"
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, json=WORKBOOK_FIELDS + [{"id": 50, "label": "Vera Approval Status"}])
        assert "parentId" not in request.url.params
        return httpx.Response(201, json={"id": 1000 + len(requests)})

    use_qtest_server(monkeypatch, handler)
    parsed = qtest.workbook_requirements(workbook(records), records)
    result = qtest.upload_requirements(Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232,
                                      "test-token", parsed, None)
    assert result["success"] and result["total_requirements"] == 49 and result["remaining_requirements"] == 0
    assert {entry["requirement_id"] for entry in result["created"]} == {record["requirementId"] for record in records}
    posts = [request for request in requests if request.method == "POST"]
    assert len(posts) == 49
    labels = {field["id"]: field["label"] for field in WORKBOOK_FIELDS}
    for record, request in zip(records, posts):
        payload = json.loads(request.content)
        assert payload["name"] == record["name"]
        assert all(item["field_id"] != 50 for item in payload["properties"])
        properties = {labels[item["field_id"]]: item["field_value"] for item in payload["properties"]}
        assert properties["Application"] == "APM0001144"
        assert properties["Requirement ID"] == record["requirementId"]
        assert properties["Review Required"] == "Yes" and properties["Testable"] == "Yes"
        assert properties["Source Reference"] == "src/report/Report.java"
        assert properties["Project Details"] == "Acquirer debit card activity"
        assert properties["Evidence Status"] == "IMPLEMENTATION_EVIDENCED"
        assert properties["Implementation Verified"] == "YES"
        assert properties["Status"] == "11"
        assert properties["Type"] == ("12" if record["type"] == "FUNCTIONAL" else "13")
        assert properties["Requirement Level"] == record["requirementLevel"].title()
        if record.get("parentRequirementId"):
            assert properties["Parent Requirement ID"] == "HLR-019"


def test_missing_workbook_field_mapping_blocks_all_writes(tmp_path, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=FIELDS)

    use_qtest_server(monkeypatch, handler)
    records = [requirement("HLR-001")]
    with pytest.raises(qtest.QTestError, match="application.*requirement id"):
        qtest.upload_requirements(Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232,
                                  "test-token", qtest.workbook_requirements(workbook(records), records), None)
    assert [request.method for request in requests] == ["GET"]


@pytest.mark.parametrize("change, message", [
    ("drop-row", "every report requirement"), ("duplicate-id", "IDs do not match"),
    ("formula", "invalid cells"), ("approval", "cannot update or approve"),
])
def test_workbook_preflight_rejects_incomplete_or_unauthorized_content(change, message):
    records = [requirement("HLR-001"), requirement("HLR-002")]
    document = load_workbook(io.BytesIO(workbook(records)))
    sheet = document["Requirements"]
    if change == "drop-row":
        sheet.delete_rows(3)
    elif change == "duplicate-id":
        sheet["K3"] = "HLR-001"
    elif change == "formula":
        sheet["F2"] = "=1+1"
    else:
        sheet["P2"] = "Approved"
    content = io.BytesIO()
    document.save(content)
    document.close()
    with pytest.raises(qtest.QTestError, match=message):
        qtest.workbook_requirements(content.getvalue(), records)


def test_workbook_uses_saved_column_mapping_and_defaults(monkeypatch):
    monkeypatch.setenv("TIP_QTEST_FIELD_MAPPING_JSON", '{"Application":"Application Code"}')
    monkeypatch.setenv("TIP_QTEST_DEFAULT_VALUES_JSON", '{"Sprint":"Sprint 12","Assigned To":"Reviewer"}')
    records = [requirement("HLR-001")]
    content = workbook(records)
    monkeypatch.delenv("TIP_QTEST_FIELD_MAPPING_JSON")
    monkeypatch.delenv("TIP_QTEST_DEFAULT_VALUES_JSON")
    parsed = qtest.workbook_requirements(content, records)
    assert parsed[0]["qtest_fields"]["Application Code"] == "APM0001144"
    assert parsed[0]["qtest_fields"]["Sprint"] == "Sprint 12"
    assert parsed[0]["qtest_fields"]["Assigned To"] == "Reviewer"


@pytest.mark.parametrize("reject_fields", [True, False])
def test_401_never_claims_success_or_creates_records(tmp_path, monkeypatch, reject_fields):
    requests = []
    def handler(request):
        requests.append(request)
        if request.method == "GET" and not reject_fields:
            return httpx.Response(200, json=FIELDS)
        return httpx.Response(401, text="private-token")
    use_qtest_server(monkeypatch, handler)
    store = Store(tmp_path / "tip.sqlite")
    if reject_fields:
        with pytest.raises(qtest.QTestError, match="rejected the credentials or project access") as error:
            qtest.upload_requirements(store, "https://qtest.example", "task", 1, "private-token", [requirement("REQ-1")], None)
        assert "private-token" not in str(error.value)
        assert [request.method for request in requests] == ["GET"]
    else:
        result = qtest.upload_requirements(store, "https://qtest.example", "task", 1, "private-token", [requirement("REQ-1")], None)
        assert not result["success"] and result["created"] == []
        assert "401" in result["message"] and "private-token" not in str(result)
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM qtest_uploads").fetchone()[0] == 0


def project_mapping():
    return {
        "server_url": "https://qtest.example", "project_id": 232, "object_type": "requirements",
        "fields": [{"required": False, "is_active": True, "constrained": bool(field.get("allowed_values")),
                    "allowed_values": [], **field} for field in WORKBOOK_FIELDS],
    }


def test_explicit_project_mapping_imports_workbook_without_settings_access(tmp_path, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "POST" and request.url.path == "/api/v3/projects/232/requirements"
        assert request.headers["Authorization"] == "Bearer test-token"
        return httpx.Response(201, json={"id": len(requests)})

    use_qtest_server(monkeypatch, handler)
    records = [requirement("REQ-1"), requirement("REQ-1.1", "REQ-1")]
    parsed = qtest.workbook_requirements(workbook(records), records)
    store = Store(tmp_path / "tip.sqlite")
    result = qtest.upload_requirements(store, "https://qtest.example", "task", 232, "test-token", parsed,
                                      None, field_mapping=project_mapping())
    assert result["success"] and len(result["created"]) == 2
    again = qtest.upload_requirements(store, "https://qtest.example", "task", 232, "test-token", parsed,
                                     None, field_mapping=project_mapping())
    assert len(again["already_uploaded"]) == 2 and len(requests) == 2


@pytest.mark.parametrize("change", ["server", "project", "object", "duplicate", "flags", "values", "missing"])
def test_invalid_supplied_mapping_makes_no_requests(tmp_path, monkeypatch, change):
    mapping = project_mapping()
    if change == "server":
        mapping["server_url"] = "https://other.example"
    elif change == "project":
        mapping["project_id"] = 233
    elif change == "object":
        mapping["object_type"] = "test-cases"
    elif change == "duplicate":
        mapping["fields"].append(mapping["fields"][0])
    elif change == "flags":
        mapping["fields"][0]["required"] = "false"
    elif change == "values":
        mapping["fields"][0]["allowed_values"] = ["invalid"]
    else:
        mapping["fields"] = mapping["fields"][:4]
    requests = []
    use_qtest_server(monkeypatch, lambda request: requests.append(request))
    records = [requirement("REQ-1")]
    with pytest.raises(qtest.QTestError):
        qtest.upload_requirements(Store(tmp_path / "tip.sqlite"), "https://qtest.example", "task", 232,
                                  "test-token", qtest.workbook_requirements(workbook(records), records),
                                  None, field_mapping=mapping)
    assert requests == []


@pytest.mark.parametrize("write_status", [201, 401, 403])
def test_mapping_endpoint_keeps_session_confirmation_and_creation_permissions(tmp_path, monkeypatch, write_status):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example"))
    records = [requirement("REQ-1")]
    task = app.state.store.create({"kind": "analysis"})
    app.state.store.complete(task["task_id"], {}, b"", canonical_json=json.dumps({"requirements": records}).encode(),
                             qtest_xlsx=workbook(records))
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer test-token"
        if request.method == "GET":
            assert request.url.path == "/api/v3/projects/232"
            return httpx.Response(200, json={"id": 232})
        assert request.url.path == "/api/v3/projects/232/requirements"
        return httpx.Response(write_status, json={"id": 99})

    use_qtest_server(monkeypatch, handler)
    with TestClient(app) as client:
        path = f"/api/v1/tasks/{task['task_id']}/qtest-upload"
        body = {"project_id": 232, "confirmed": True, "field_mapping": project_mapping()}
        assert client.post(path, json=body).status_code == 400 and not requests
        assert client.post("/api/v1/connections/qtest", json={"project_id": 232, "token": "test-token"}).status_code == 200
        assert client.post(path, json={**body, "confirmed": False}).status_code == 400
        assert len(requests) == 1
        response = client.post(path, json=body)
        assert response.status_code == 200
        assert response.json()["success"] is (write_status == 201)
        assert len(requests) == 2 and "test-token" not in response.text
        if write_status != 201:
            assert response.json()["created"] == [] and str(write_status) in response.json()["message"]


@pytest.mark.parametrize("workbook_state", ["ready", "missing", "oversized", "pending"])
def test_browser_import_prepares_saved_xlsx_without_qtest_field_lookup(tmp_path, monkeypatch, workbook_state):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example"))
    task = app.state.store.create({"kind": "analysis"})
    if workbook_state != "pending":
        app.state.store.complete(task["task_id"], {}, b"", qtest_xlsx=workbook([requirement("REQ-1")]))
    if workbook_state == "missing":
        monkeypatch.setattr(app.state.store, "qtest_xlsx", lambda task_id: None)
    elif workbook_state == "oversized":
        monkeypatch.setattr(app.state.store, "qtest_xlsx", lambda task_id: b"x" * (10 * 1024 * 1024 + 1))
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "GET" and request.url.path == "/api/v3/projects/232"
        return httpx.Response(200, json={"id": 232})

    use_qtest_server(monkeypatch, handler)
    with TestClient(app) as client:
        path = f"/api/v1/tasks/{task['task_id']}/qtest-browser-import"
        assert client.get(path, params={"project_id": 232}).status_code == 400 and not requests
        assert client.post("/api/v1/connections/qtest", json={
            "project_id": 232, "module_id": 811, "token": "private-token",
        }).status_code == 200
        assert client.get(path, params={"project_id": 233}).status_code == 400
        result = client.get(path, params={"project_id": 232})
        assert len(requests) == 1 and "private-token" not in result.text
        if workbook_state == "ready":
            assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
            assert result.json() == {
                "project_id": 232, "module_id": 811,
                "qtest_url": "https://qtest.example/p/232/portal/project#tab=requirements",
                "download_url": f"/api/v1/tasks/{task['task_id']}/qtest-xlsx",
            }
            download = client.get(result.json()["download_url"])
            assert download.status_code == 200 and download.content.startswith(b"PK")
        else:
            assert result.status_code == (400 if workbook_state == "oversized" else 409)
        with app.state.store.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM qtest_uploads").fetchone()[0] == 0


def test_requested_excel_columns_preserve_exact_order():
    document = load_workbook(io.BytesIO(workbook([requirement("REQ-1")])))
    try:
        columns = [cell.value for cell in document["Requirements"][1]]
        assert columns[10:] == [
            "Requirement ID", "Testable", "Project Details", "Sprint", "Vera Id", "Vera Approval Status",
            "Vera Pending Tasks", "Vera Revision", "Vera Approval Route", "Vera Rejection Reason",
            "Parent Requirement ID", "Requirement Level", "Evidence Status", "Source Reference",
            "Implementation Verified", "Review Required",
        ]
    finally:
        document.close()


def test_partial_upload_does_not_retry_uncertain_result(tmp_path, monkeypatch):
    posts = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json=FIELDS)
        posts.append(request)
        return httpx.Response(201, json={"id": 20}) if len(posts) == 1 else httpx.Response(500)

    use_qtest_server(monkeypatch, handler)
    store = Store(tmp_path / "tip.sqlite")
    records = [requirement("REQ-1"), requirement("REQ-2")]
    result = qtest.upload_requirements(store, "https://qtest.example", "task", 1, "token", records, None)
    assert not result["success"] and result["created"] == [{"requirement_id": "REQ-1", "qtest_id": "20"}]
    again = qtest.upload_requirements(store, "https://qtest.example", "task", 1, "token", records, None)
    assert not again["success"] and "uncertain" in again["message"]
    assert again["already_uploaded"] == [{"requirement_id": "REQ-1", "qtest_id": "20"}]
    assert len(posts) == 2


def test_endpoint_requires_confirmation_and_does_not_expose_tokens(tmp_path, monkeypatch):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example"))
    task = app.state.store.create({"kind": "analysis"})
    records = [requirement("REQ-1")]
    app.state.store.complete(task["task_id"], {}, b"", canonical_json=json.dumps({"requirements": records}).encode(), qtest_xlsx=workbook(records))
    seen = []

    def upload(store, base, task_id, project, token, records, module, *, audit=None):
        assert audit is not None
        assert module is None
        seen.append(token)
        return {"success": True, "message": "done", "created": [], "already_uploaded": []}

    monkeypatch.setattr("tip.app.upload_requirements", upload)
    with TestClient(app) as client:
        use_qtest_server(monkeypatch, lambda request: httpx.Response(200, json={"id": 1}))
        connected = client.post("/api/v1/connections/qtest", json={"project_id": 1, "token": "Bearer private-token"})
        assert connected.status_code == 200 and "private-token" not in connected.text
        path = f"/api/v1/tasks/{task['task_id']}/qtest-upload"
        rejected = client.post(path, json={"project_id": 1, "confirmed": False})
        assert rejected.status_code == 400 and "private-token" not in rejected.text and not seen
        response = client.post(path, json={"project_id": 1, "confirmed": True})
        assert response.status_code == 200 and "private-token" not in response.text
        assert seen == ["private-token"]
        assert client.post(path, json={"project_id": 1, "module_id": 5, "confirmed": True}).status_code == 400
        assert seen == ["private-token"]
        invalid = client.post(path, json={"project_id": 1, "token": "private-token\nother", "confirmed": True})
        assert invalid.status_code == 422 and "private-token" not in invalid.text


@pytest.mark.parametrize("fields_status,use_defaults,use_observed", [
    (200, False, False), (403, False, False), (403, True, False), (403, False, True), (200, False, True),
])
@pytest.mark.parametrize("omit_unmapped", [False, True])
def test_dashboard_session_publishes_generated_report_without_reentering_token(tmp_path, monkeypatch, fields_status, use_defaults, use_observed, omit_unmapped):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, qtest_base_url="https://qtest.example"))
    task = app.state.store.create({"kind": "analysis"})
    records = [requirement("REQ-1"), requirement("REQ-1.1", "REQ-1")]
    app.state.store.complete(task["task_id"], {}, b"", canonical_json=json.dumps({"requirements": records}).encode(), qtest_xlsx=workbook(records))
    parsed = qtest.workbook_requirements(workbook(records), records)
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer private-token"
        if request.url.path == "/api/v3/projects/232":
            assert request.method == "GET"
            return httpx.Response(200, json={"id": 232})
        if request.url.path.endswith("/settings/requirements/fields"):
            return httpx.Response(fields_status, json=WORKBOOK_FIELDS if fields_status == 200 else {})
        if request.url.path.endswith("/modules/5"):
            return httpx.Response(200, json={"id": 5})
        if request.method == "GET" and "/requirements/" in request.url.path:
            posted = next(previous for previous in requests if previous.method == "POST"
                          and str(requests.index(previous) + 1) == request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={**json.loads(posted.content),
                                            "id": int(request.url.path.rsplit("/", 1)[-1]), "parent_id": 5})
        if request.method == "GET" and request.url.path.endswith("/requirements"):
            return httpx.Response(200, json=[{"id": 90, "properties": [
                {"field_id": 1, "field_name": "Description", "field_value": ""},
                {"field_id": 2, "field_name": "Status", "field_value": "509", "field_value_name": "New"},
                {"field_id": 3, "field_name": "Type", "field_value": "907", "field_value_name": "Functional"},
                {"field_id": 4, "field_name": "Priority", "field_value": "83", "field_value_name": "Must have"},
                {"field_id": 5, "field_name": "Application", "field_value": "[61]", "field_value_name": "[APM0001144|Application A]"},
                {"field_id": 6, "field_name": "Testable", "field_value": "73", "field_value_name": "Yes"},
            ]}])
        assert request.method == "POST" and request.url.path == "/api/v3/projects/232/requirements"
        assert request.url.params["parentId"] == "5"
        payload = json.loads(request.content)
        description = next(item["field_value"] for item in payload["properties"] if item["field_id"] == 1)
        assert "It works" in description
        if omit_unmapped:
            source = next(item for item in parsed if item["name"] == payload["name"])
            assert description == html.escape(source["qtest_fields"][source["qtest_description_label"]]).replace("\n", "<br/>")
        return httpx.Response(201, json={"id": len(requests)})

    with TestClient(app) as client:
        use_qtest_server(monkeypatch, handler)
        connected = client.post("/api/v1/connections/qtest", json={"project_id": 232, "module_id": 5, "token": "Bearer private-token"})
        assert connected.status_code == 200 and connected.json()["qtest_connected"]
        assert connected.json()["qtest_module_id"] == 5
        assert len(requests) == 1
        path = f"/api/v1/tasks/{task['task_id']}/qtest-upload"
        body = {"project_id": 232, "confirmed": True}
        if use_defaults:
            body.update(preserve_unmapped=True, allow_project_defaults=True)
            assert client.post(path, json={**body, "allow_project_defaults": "true"}).status_code == 422
            assert client.post(path, json={**body, "confirmed": False}).status_code == 400
            assert len(requests) == 1
        if use_observed:
            body.update(preserve_unmapped=True, allow_observed_fields=True)
            assert client.post(path, json={**body, "allow_observed_fields": "true"}).status_code == 422
            assert client.post(path, json={**body, "confirmed": False}).status_code == 400
            assert client.post(path, json={**body, "allow_project_defaults": True}).status_code == 502
            assert client.post(path, json={**body, "preserve_unmapped": False}).status_code == 502
            assert len(requests) == 1
        if omit_unmapped:
            body.pop("preserve_unmapped", None)
            body["omit_unmapped"] = True
            assert client.post(path, json={**body, "omit_unmapped": "true"}).status_code == 422
            assert client.post(path, json={**body, "preserve_unmapped": True}).status_code == 502
            assert len(requests) == 1
        assert client.post(path, json={**body, "application_reference_url": "https://qtest.example/api/v3/projects/232/requirements/81"}).status_code == 422
        assert len(requests) == 1
        response = client.post(path, json=body)
        if fields_status == 403 and not (use_defaults or use_observed):
            assert response.status_code == 502 and "HTTP 403" in response.text
            assert "qTest administrator" in response.text
            assert "approved project field definitions" in response.text
            assert not any(request.method == "POST" for request in requests)
            log_text = (tmp_path / "logs" / "qtest.log").read_text(encoding="utf-8")
            assert "private-token" not in log_text
            events = [json.loads(line) for line in log_text.splitlines()]
            assert events[-1]["http_status"] == 403
            assert events[-1]["operation"] == "field_lookup"
            assert events[-1]["task_id"] == task["task_id"]
            assert not any(event["operation"] == "requirement_create" for event in events)
        else:
            assert response.status_code == 200 and response.json()["success"]
            if use_defaults:
                assert "Name and Description only" in response.json()["warnings"][0]
            if use_observed and fields_status == 403:
                assert "Status, Priority, Type, Application" in response.json()["warnings"][0]
            assert len(response.json()["created"]) == 2
            repeated = client.post(path, json=body)
            assert repeated.json()["success"] and len(repeated.json()["already_uploaded"]) == 2
            assert len([request for request in requests if request.method == "POST"]) == 2
        assert "private-token" not in response.text
        assert client.get("/api/v1/connections").json()["qtest_connected"]
        assert client.get("/api/v1/connections").json()["qtest_module_id"] == 5
        client.delete("/api/v1/connections/qtest")
        request_count = len(requests)
        assert client.post(path, json=body).status_code == 400
        assert len(requests) == request_count