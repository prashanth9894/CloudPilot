"""Local-only catalog response contract; no provider is configured here."""

from pydantic import BaseModel, ConfigDict, Field


class CatalogRepository(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: int = Field(gt=0, le=9223372036854775807)
    name: str = Field(min_length=1, max_length=100)
    full_name: str = Field(min_length=3, max_length=201)
    private: bool
    archived: bool
    default_branch: str | None = Field(min_length=1, max_length=255)


class CatalogPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    repositories: list[CatalogRepository] = Field(max_length=100)
    next_cursor: str | None = Field(min_length=1, max_length=512)


class CatalogBranch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=255)
    protected: bool


class CatalogBranchesPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    branches: list[CatalogBranch] = Field(max_length=100)
    next_cursor: str | None = Field(min_length=1, max_length=512)
