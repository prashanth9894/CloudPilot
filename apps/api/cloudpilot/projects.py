"""Organization-scoped project CRUD and archive endpoints (no deployment execution)."""

import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cloudpilot.auth.access import require_permission
from cloudpilot.auth.routes import SESSION, Actor, Service
from cloudpilot.models import Installation, Project

SLUG_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
CONFIG_KEY_PATTERN = re.compile(r"^[a-zA-Z0-9_.-]{1,64}$")
MAX_CONFIG_ENTRIES = 32
MAX_CONFIG_VALUE_LENGTH = 512

router = APIRouter(prefix="/api/v1/organizations/{organization_id}/projects", tags=["Projects"])


def _validate_config(value: dict[str, str]) -> dict[str, str]:
    if len(value) > MAX_CONFIG_ENTRIES:
        raise ValueError("Too many configuration entries.")
    for key, entry in value.items():
        if not CONFIG_KEY_PATTERN.fullmatch(key):
            raise ValueError("Invalid configuration key.")
        if len(entry) > MAX_CONFIG_VALUE_LENGTH or any(
            ord(ch) < 0x20 or ord(ch) == 0x7F for ch in entry
        ):
            raise ValueError("Invalid configuration value.")
    return value


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    slug: str = Field(min_length=1, max_length=63, pattern=SLUG_PATTERN.pattern)
    config: dict[str, str] = Field(default_factory=dict)

    @field_validator("config")
    @classmethod
    def check_config(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_config(value)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    slug: str | None = Field(
        default=None, min_length=1, max_length=63, pattern=SLUG_PATTERN.pattern
    )
    config: dict[str, str] | None = None

    @field_validator("config")
    @classmethod
    def check_config(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        return None if value is None else _validate_config(value)


class ProjectView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    slug: str
    config: dict[str, str]
    created_at: datetime
    archived_at: datetime | None


class RepositoryBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    repository_id: int = Field(gt=0, le=9_223_372_036_854_775_807)
    full_name: str = Field(
        min_length=3, max_length=201, pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"
    )
    default_branch: str = Field(min_length=1, max_length=255, pattern=r"^[^\x00-\x1F\x7F\s]+$")


def _get_owned_project(service: Service, organization_id: UUID, project_id: UUID) -> Project:
    stmt = select(Project).where(
        Project.id == project_id,
        Project.organization_id == organization_id,
    )
    if service.db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    project = service.db.scalar(stmt)
    if project is None:
        raise HTTPException(404, "Project not found.")
    return project


@router.get("", response_model=list[ProjectView])
def list_projects(organization_id: UUID, request: Request, service: Service) -> list[ProjectView]:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    rows = service.db.scalars(
        select(Project)
        .where(Project.organization_id == organization_id)
        .order_by(Project.created_at, Project.slug)
    ).all()
    service.db.commit()
    return [ProjectView.model_validate(row) for row in rows]


@router.post("", response_model=ProjectView, status_code=201)
def create_project(
    organization_id: UUID, body: ProjectCreate, actor: Actor, service: Service
) -> ProjectView:
    require_permission(service.db, actor, organization_id, "project.manage")
    project = Project(
        organization_id=organization_id,
        slug=body.slug,
        config=dict(body.config),
    )
    service.db.add(project)
    try:
        service.db.flush()
    except IntegrityError:
        service.db.rollback()
        raise HTTPException(409, "Project slug is already in use.") from None
    service.audit("project.created", actor.user.id, project.id)
    service.db.commit()
    return ProjectView.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectView)
def update_project(
    organization_id: UUID,
    project_id: UUID,
    body: ProjectUpdate,
    actor: Actor,
    service: Service,
) -> ProjectView:
    require_permission(service.db, actor, organization_id, "project.manage")
    if body.slug is None and body.config is None:
        raise HTTPException(422, "Provide at least one field to update.")
    project = _get_owned_project(service, organization_id, project_id)
    if project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    if body.slug is not None:
        project.slug = body.slug
    if body.config is not None:
        project.config = dict(body.config)
    try:
        service.db.flush()
    except IntegrityError:
        service.db.rollback()
        raise HTTPException(409, "Project slug is already in use.") from None
    service.audit("project.updated", actor.user.id, project.id)
    service.db.commit()
    return ProjectView.model_validate(project)


@router.post("/{project_id}/archive", response_model=ProjectView)
def archive_project(
    organization_id: UUID,
    project_id: UUID,
    actor: Actor,
    service: Service,
) -> ProjectView:
    require_permission(service.db, actor, organization_id, "project.manage")
    project = _get_owned_project(service, organization_id, project_id)
    if project.archived_at is not None:
        raise HTTPException(409, "Project is already archived.")
    project.archived_at = datetime.now(UTC)
    service.audit("project.archived", actor.user.id, project.id)
    service.db.commit()
    return ProjectView.model_validate(project)


@router.put("/{project_id}/repository", response_model=ProjectView)
def bind_repository(
    organization_id: UUID,
    project_id: UUID,
    body: RepositoryBinding,
    actor: Actor,
    service: Service,
) -> ProjectView:
    require_permission(service.db, actor, organization_id, "project.manage")
    project = _get_owned_project(service, organization_id, project_id)
    if project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    active_install = service.db.scalar(
        select(Installation.id).where(
            Installation.organization_id == organization_id,
            Installation.revoked_at.is_(None),
        )
    )
    if active_install is None:
        raise HTTPException(409, "GitHub installation is not active.")
    updated = dict(project.config)
    updated["github_repository_id"] = str(body.repository_id)
    updated["github_repository_full_name"] = body.full_name
    updated["github_default_branch"] = body.default_branch
    project.config = _validate_config(updated)
    service.audit("project.repository_bound", actor.user.id, project.id)
    service.db.commit()
    return ProjectView.model_validate(project)
