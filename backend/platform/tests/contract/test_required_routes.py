import pytest
from fastapi import FastAPI

REQUIRED_OPERATIONS = [
    ("GET", "/health"),
    ("GET", "/health/live"),
    ("GET", "/health/ready"),
    ("POST", "/projects"),
    ("GET", "/projects"),
    ("GET", "/projects/{project_id}"),
    ("PATCH", "/projects/{project_id}"),
    ("DELETE", "/projects/{project_id}"),
    ("POST", "/projects/{project_id}/sources/files"),
    ("POST", "/projects/{project_id}/sources/chunks"),
    ("POST", "/projects/{project_id}/sources/zip"),
    ("POST", "/projects/{project_id}/sources/{source_id}/complete"),
    ("GET", "/projects/{project_id}/sources"),
    ("POST", "/repositories/validate"),
    ("POST", "/repositories/tree"),
    ("POST", "/projects/{project_id}/sources/repository"),
    ("GET", "/projects/{project_id}/inventory"),
    ("POST", "/projects/{project_id}/analysis"),
    ("GET", "/projects/{project_id}/analysis-runs"),
    ("GET", "/analysis-runs/{analysis_run_id}"),
    ("POST", "/projects/{project_id}/requirements/generate"),
    ("POST", "/projects/{project_id}/requirements"),
    ("GET", "/projects/{project_id}/requirements"),
    ("GET", "/requirements/{requirement_id}"),
    ("PATCH", "/requirements/{requirement_id}"),
    ("POST", "/requirements/{requirement_id}/review"),
    ("POST", "/requirements/{requirement_id}/regenerate"),
    ("GET", "/requirements/{requirement_id}/evidence"),
    ("GET", "/requirements/{requirement_id}/history"),
    ("POST", "/integrations/jira/test-connection"),
    ("GET", "/integrations/jira/projects"),
    ("GET", "/integrations/jira/projects/{jira_project_key}/issue-types"),
    ("POST", "/projects/{project_id}/jira/sync"),
    ("POST", "/projects/{project_id}/jira/search"),
    ("GET", "/projects/{project_id}/jira/issues"),
    ("GET", "/projects/{project_id}/jira/issues/{issue_key}"),
    ("POST", "/projects/{project_id}/requirements/compare"),
    ("GET", "/projects/{project_id}/requirement-matches"),
    ("POST", "/requirement-matches/{match_id}/review"),
    ("POST", "/projects/{project_id}/test-cases"),
    ("POST", "/projects/{project_id}/test-cases/import"),
    ("GET", "/projects/{project_id}/test-cases"),
    ("GET", "/test-cases/{test_case_id}"),
    ("PATCH", "/test-cases/{test_case_id}"),
    ("POST", "/projects/{project_id}/traceability/generate"),
    ("POST", "/projects/{project_id}/traceability/manual"),
    ("GET", "/projects/{project_id}/traceability"),
    ("POST", "/traceability/{mapping_id}/review"),
    ("POST", "/projects/{project_id}/coverage/calculate"),
    ("GET", "/projects/{project_id}/coverage"),
    ("GET", "/projects/{project_id}/coverage/uncovered-requirements"),
    ("GET", "/jobs/{job_id}"),
    ("POST", "/jobs/{job_id}/cancel"),
    ("POST", "/projects/{project_id}/exports"),
    ("GET", "/projects/{project_id}/exports"),
    ("GET", "/exports/{export_id}"),
]


@pytest.mark.parametrize("method,path", REQUIRED_OPERATIONS)
def test_original_required_rest_operation_is_registered(
    application: FastAPI, method: str, path: str
) -> None:
    schema = application.openapi()
    assert method.lower() in schema["paths"]["/api/v1" + path]


def test_no_live_training_or_jira_mutation_route_is_exposed(application: FastAPI) -> None:
    paths = application.openapi()["paths"]
    assert not any(
        "/train-model" in path or "/deploy-model" in path or "/jira/create" in path
        for path in paths
    )
