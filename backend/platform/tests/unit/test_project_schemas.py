import pytest
from pydantic import ValidationError

from app.schemas.project import ProjectCreate, ProjectQuery, ProjectUpdate


def test_project_name_is_trimmed() -> None:
    assert ProjectCreate(name="  Customer Portal  ").name == "Customer Portal"


@pytest.mark.parametrize("name", ["", "   ", "x" * 201])
def test_invalid_project_names_are_rejected(name: str) -> None:
    with pytest.raises(ValidationError):
        ProjectCreate(name=name)


def test_update_requires_version_and_a_non_null_change() -> None:
    for value in (
        {"name": "Changed"},
        {"expected_version": 1},
        {"expected_version": 1, "name": None},
    ):
        with pytest.raises(ValidationError):
            ProjectUpdate.model_validate(value)
    assert ProjectUpdate(expected_version=1, description="").description == ""


def test_project_query_uses_allowlisted_sorting_and_bounded_pagination() -> None:
    assert ProjectQuery().page_size == 20
    with pytest.raises(ValidationError):
        ProjectQuery.model_validate({"sort_by": "name; DROP TABLE users"})
    with pytest.raises(ValidationError):
        ProjectQuery(page_size=101)
