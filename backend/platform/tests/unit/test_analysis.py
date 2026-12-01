import hashlib
from pathlib import Path

from app.analyzers.base import AnalysisResult
from app.analyzers.chunking import chunk_source
from app.analyzers.configuration_analyzer import ConfigurationAnalyzer
from app.analyzers.python_analyzer import PythonAnalyzer
from app.analyzers.sql_analyzer import SQLAnalyzer


def test_python_fastapi_analysis_is_static_and_traceable(tmp_path: Path) -> None:
    marker = tmp_path / "must-not-exist"
    content = (
        "from fastapi import APIRouter, HTTPException\n"
        "from pydantic import BaseModel\n"
        "from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('never execute')\n"
        "router = APIRouter(prefix='/accounts')\n"
        "class Account(BaseModel):\n    id: int\n"
        "@router.get('/{account_id}', response_model=Account)\n"
        "async def account(account_id: int):\n"
        "    if account_id < 1:\n        raise HTTPException(status_code=400)\n"
        "    return await service.lookup(account_id)\n"
    )
    result = PythonAnalyzer().analyze(content, "app/accounts.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    assert endpoint.details["path"] == "/accounts/{account_id}"
    assert endpoint.details["http_methods"] == ["GET"]
    assert endpoint.details["path_parameters"] == ["account_id"]
    assert endpoint.details["response_model"] == "Account"
    assert endpoint.start_line == 8
    assert any(item.kind == "pydantic_model" for item in result.components)
    assert not marker.exists()
    chunks = chunk_source(content, "app/accounts.py", result)
    assert "".join(chunk.content for chunk in chunks) == content
    assert any(chunk.related_endpoint == "/accounts/{account_id}" for chunk in chunks)
    for chunk in chunks:
        assert chunk.content_hash == hashlib.sha256(chunk.content.encode()).hexdigest()
        assert chunk.token_estimate > 0


def test_aliases_and_dynamic_route_uncertainty() -> None:
    content = (
        "from fastapi import FastAPI as API\napp = API()\n"
        "@app.get(dynamic_path)\ndef run():\n    return 1\n"
    )
    result = PythonAnalyzer().analyze(content, "main.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    assert endpoint.details["path"] is None
    assert result.limitations


def test_same_file_router_inclusion_resolves_the_effective_endpoint_path() -> None:
    content = (
        "from fastapi import FastAPI, APIRouter\n"
        "app = FastAPI()\n"
        "router = APIRouter(prefix='/accounts')\n"
        "@router.get('/{account_id}')\n"
        "def account(account_id: int):\n    return account_id\n"
        "app.include_router(router, prefix='/api/v1')\n"
    )
    result = PythonAnalyzer().analyze(content, "main.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    assert endpoint.details["path"] == "/api/v1/accounts/{account_id}"
    assert endpoint.details["path_scope"] == "application"
    chunks = chunk_source(content, "main.py", result)
    assert any(chunk.related_endpoint == "/api/v1/accounts/{account_id}" for chunk in chunks)
    assert "".join(chunk.content for chunk in chunks) == content


def test_dynamic_router_prefix_does_not_create_a_false_concrete_path() -> None:
    content = (
        "from fastapi import APIRouter\n"
        "router = APIRouter(prefix=configured_prefix)\n"
        "@router.get('/accounts')\n"
        "def accounts():\n    return []\n"
    )
    result = PythonAnalyzer().analyze(content, "routes.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    assert endpoint.details["path"] is None
    assert endpoint.details["path_scope"] == "unresolved"


def test_nested_and_multiple_router_mounts_preserve_all_known_paths() -> None:
    content = (
        "from fastapi import FastAPI, APIRouter\n"
        "app = FastAPI()\nparent = APIRouter(prefix='/v1')\n"
        "child = APIRouter(prefix='/accounts')\n"
        "@child.get('/{account_id}')\n"
        "def account(account_id: int):\n    return account_id\n"
        "parent.include_router(child, prefix='/public')\n"
        "app.include_router(parent, prefix='/api')\n"
        "app.include_router(parent, prefix='/alternate')\n"
    )
    result = PythonAnalyzer().analyze(content, "main.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    assert endpoint.details["path"] is None
    assert endpoint.details["path_scope"] == "multiple"
    registrations = endpoint.details["registered_paths"]
    assert isinstance(registrations, list)
    assert {item["path"] for item in registrations} == {
        "/api/v1/public/accounts/{account_id}",
        "/alternate/v1/public/accounts/{account_id}",
    }


def test_router_inclusion_before_definition_does_not_claim_an_application_route() -> None:
    content = (
        "from fastapi import FastAPI, APIRouter\napp = FastAPI()\n"
        "router = APIRouter(prefix='/accounts')\n"
        "app.include_router(router, prefix='/api')\n"
        "@router.get('/later')\ndef later():\n    return []\n"
    )
    result = PythonAnalyzer().analyze(content, "main.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    assert endpoint.details["path"] == "/accounts/later"
    assert endpoint.details["path_scope"] == "router"


def test_fastapi_parameters_distinguish_explicit_and_inferred_bindings() -> None:
    content = (
        "from typing import Annotated\n"
        "from fastapi import FastAPI, Query as Q, Body, Header, Cookie, Depends, Security\n"
        "from pydantic import BaseModel\n"
        "app = FastAPI()\nclass Payload(BaseModel):\n    name: str\n"
        "@app.post('/items/{item_id}')\n"
        "def submit(item_id: int, payload: Annotated[Payload, Body()], "
        "user: Annotated[str, Depends(get_current_user)], "
        "token: Annotated[str, Security(get_token)], "
        "search: str | None = None, limit: int = Q(20, ge=1), "
        "trace: str = Header(default='', alias='X-Trace'), "
        "session: str = Cookie(default='')):\n    return payload\n"
    )
    result = PythonAnalyzer().analyze(content, "main.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    parameters = endpoint.details["request_parameters"]
    assert isinstance(parameters, list)
    by_name = {item["name"]: item for item in parameters}
    assert by_name["item_id"]["source"] == "path"
    assert by_name["payload"]["source"] == "body"
    assert by_name["payload"]["required"] is True
    assert by_name["search"]["source"] == "query"
    assert by_name["search"]["required"] is False
    assert by_name["limit"]["source"] == "query"
    assert by_name["limit"]["default"] == "20"
    assert by_name["trace"]["source"] == "header"
    assert by_name["trace"]["alias"] == "X-Trace"
    assert by_name["session"]["source"] == "cookie"
    assert by_name["user"]["source"] == "dependency"
    assert by_name["user"]["dependency"] == "get_current_user"
    assert by_name["token"]["source"] == "security"
    assert "get_current_user" in endpoint.details["authentication_candidates"]
    assert "get_token" in endpoint.details["authentication_candidates"]


def test_fastapi_infers_local_models_but_keeps_unknown_annotations_uncertain() -> None:
    content = (
        "from fastapi import FastAPI\nfrom pydantic import BaseModel\n"
        "app = FastAPI()\nclass Payload(BaseModel):\n    name: str\n"
        "@app.post('/items')\ndef create(payload: Payload, service: ImportedType):\n"
        "    return payload\n"
    )
    result = PythonAnalyzer().analyze(content, "main.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    parameters = endpoint.details["request_parameters"]
    assert isinstance(parameters, list)
    by_name = {item["name"]: item for item in parameters}
    assert by_name["payload"]["source"] == "body"
    assert by_name["payload"]["basis"] == "local_pydantic_model"
    assert by_name["service"]["source"] == "unknown"


def test_parameters_introduced_by_router_mounts_are_path_parameters() -> None:
    content = (
        "from fastapi import FastAPI, APIRouter\napp = FastAPI()\n"
        "router = APIRouter(prefix='/items')\n"
        "@router.get('/{item_id}')\n"
        "def item(tenant_id: int, item_id: int):\n    return item_id\n"
        "app.include_router(router, prefix='/tenants/{tenant_id}')\n"
    )
    result = PythonAnalyzer().analyze(content, "main.py")
    endpoint = next(item for item in result.components if item.kind == "endpoint")
    parameters = endpoint.details["request_parameters"]
    assert isinstance(parameters, list)
    assert {item["name"]: item["source"] for item in parameters} == {
        "tenant_id": "path",
        "item_id": "path",
    }


def test_syntax_failure_keeps_text_evidence_and_large_lines_are_bounded() -> None:
    invalid = "def broken(:\n"
    result = PythonAnalyzer().analyze(invalid, "broken.py")
    assert not result.components
    assert "could not be parsed" in result.limitations[-1]
    assert chunk_source(invalid, "broken.py", result)[0].content == invalid
    content = "a" * 200 + "\n" + "b" * 80
    chunks = chunk_source(content, "notes.txt", AnalysisResult(language="text"), 64)
    assert all(len(chunk.content) <= 64 for chunk in chunks)
    assert "".join(chunk.content for chunk in chunks) == content
    assert all(chunk.limitations for chunk in chunks)


def test_small_function_is_not_split() -> None:
    content = (
        "def validate(value):\n    if not value:\n"
        "        raise ValueError('required')\n    return value\n"
    )
    result = PythonAnalyzer().analyze(content, "service.py")
    chunks = chunk_source(content, "service.py", result, 200)
    assert len(chunks) == 1
    assert chunks[0].related_symbol == "validate"


def test_sql_parser_preserves_statements_with_quoted_semicolons() -> None:
    content = "SELECT ';' AS value;\nUPDATE accounts SET active = 1;\n"
    result = SQLAnalyzer().analyze(content, "schema.sql")
    assert [component.details["operation"] for component in result.components] == [
        "SELECT",
        "UPDATE",
    ]
    assert (
        "".join(chunk.content for chunk in chunk_source(content, "schema.sql", result)) == content
    )


def test_configuration_parser_rejects_entities_and_keeps_uncertainty() -> None:
    analyzer = ConfigurationAnalyzer()
    result = analyzer.analyze(
        '<!DOCTYPE data [<!ENTITY entity SYSTEM "file:///not-read">]><data>&entity;</data>',
        "design.xml",
    )
    assert "could not be safely parsed" in result.limitations[-1]
    assert analyzer.analyze('{"openapi":"3.1.0"}', "api.json").components[0].details["keys"] == [
        "openapi"
    ]
    yaml_result = analyzer.analyze(
        "service:\n  name: tip\nlogging:\n  level: INFO\n", "config.yaml"
    )
    assert (
        len([item for item in yaml_result.components if item.kind == "configuration_section"]) == 2
    )
