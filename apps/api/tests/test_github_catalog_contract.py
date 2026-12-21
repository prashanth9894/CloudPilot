import pytest
from pydantic import ValidationError

from cloudpilot.github_catalog_contract import CatalogPage, CatalogRepository

REPO = dict(
    id=42, name="app", full_name="team/app", private=True, archived=False, default_branch="main"
)


def test_catalog_page_serializes_only_public_fields() -> None:
    page = CatalogPage.model_validate({"repositories": [REPO], "next_cursor": "opaque"})
    assert page.model_dump() == {"repositories": [REPO], "next_cursor": "opaque"}


@pytest.mark.parametrize("changes", [{"id": 0}, {"id": "42"}, {"private": 1}, {"name": ""}])
def test_repository_rejects_invalid_fields(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        CatalogRepository.model_validate(REPO | changes)


def test_page_is_bounded() -> None:
    with pytest.raises(ValidationError):
        CatalogPage.model_validate({"repositories": [REPO] * 101, "next_cursor": None})
    with pytest.raises(ValidationError):
        CatalogPage.model_validate({"repositories": [], "next_cursor": "x" * 513})


def test_repository_rejects_unexpected_data() -> None:
    with pytest.raises(ValidationError):
        CatalogRepository.model_validate(REPO | {"token": "secret"})


def test_branches_page_contract_and_bounds() -> None:
    from cloudpilot.github_catalog_contract import CatalogBranch, CatalogBranchesPage

    branch = {"name": "main", "protected": True}
    page = CatalogBranchesPage.model_validate({"branches": [branch], "next_cursor": "b2"})
    assert page.model_dump() == {"branches": [branch], "next_cursor": "b2"}
    with pytest.raises(ValidationError):
        CatalogBranch.model_validate({"name": "", "protected": False})
    with pytest.raises(ValidationError):
        CatalogBranchesPage.model_validate({"branches": [branch] * 101, "next_cursor": None})
    with pytest.raises(ValidationError):
        CatalogBranchesPage.model_validate(
            {"branches": [branch | {"sha": "abc"}], "next_cursor": None}
        )
