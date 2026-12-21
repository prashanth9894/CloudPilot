"""Organization-scoped environments, deployments, rollbacks, and release events.

Local rehearsal mode only: no builds, Docker sockets, or cloud deployments run here.
"""

import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cloudpilot.auth.access import require_permission
from cloudpilot.auth.routes import SESSION, Actor, Service
from cloudpilot.models import Deployment, Environment, Project, ReleaseEvent

ENV_NAME_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
COMMIT_PATTERN = re.compile(r"^[0-9a-fA-F]{7,64}$")
BRANCH_PATTERN = re.compile(r"^[^\x00-\x1F\x7F\s]{1,255}$")
TERMINAL_STATUSES = frozenset({"successful", "failed", "cancelled"})

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}/projects/{project_id}",
    tags=["Deployments"],
)


class EnvironmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=63, pattern=ENV_NAME_PATTERN.pattern)
    kind: Literal["production", "preview"]
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def check_expires_at(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("expires_at must include a timezone.")
        return value


class EnvironmentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    kind: str
    created_at: datetime
    expires_at: datetime | None


class DeploymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    request_key: UUID
    commit_sha: str = Field(min_length=7, max_length=64, pattern=COMMIT_PATTERN.pattern)
    branch: str = Field(
        default="main", min_length=1, max_length=255, pattern=BRANCH_PATTERN.pattern
    )


class RollbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_key: UUID


class DeploymentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    environment_id: UUID
    source_id: UUID | None
    request_key: UUID
    operation: str
    commit_sha: str
    branch: str
    image_digest: str | None
    status: str
    rehearsal: bool
    created_at: datetime
    finished_at: datetime | None


class ReleaseEventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deployment_id: UUID
    message: str
    created_at: datetime


def _get_project(service: Service, organization_id: UUID, project_id: UUID) -> Project:
    project = service.db.scalar(
        select(Project).where(Project.id == project_id, Project.organization_id == organization_id)
    )
    if project is None:
        raise HTTPException(404, "Project not found.")
    return project


def _get_environment(
    service: Service, organization_id: UUID, project_id: UUID, environment_id: UUID
) -> tuple[Project, Environment]:
    project = _get_project(service, organization_id, project_id)
    env = service.db.scalar(
        select(Environment).where(
            Environment.id == environment_id, Environment.project_id == project.id
        )
    )
    if env is None:
        raise HTTPException(404, "Environment not found.")
    return project, env


def _get_deployment(
    service: Service,
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    deployment_id: UUID,
    *,
    for_update: bool = False,
) -> tuple[Project, Environment, Deployment]:
    project, env = _get_environment(service, organization_id, project_id, environment_id)
    stmt = select(Deployment).where(
        Deployment.id == deployment_id, Deployment.environment_id == env.id
    )
    if for_update and service.db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    deployment = service.db.scalar(stmt)
    if deployment is None:
        raise HTTPException(404, "Deployment not found.")
    return project, env, deployment


def _deploy_permission(env: Environment) -> str:
    return "production.promote" if env.kind == "production" else "preview.deploy"


def _is_expired(env: Environment, now: datetime) -> bool:
    if env.expires_at is None:
        return False
    expires = (
        env.expires_at if env.expires_at.tzinfo is not None else env.expires_at.replace(tzinfo=UTC)
    )
    return expires <= now


@router.get("/environments", response_model=list[EnvironmentView])
def list_environments(
    organization_id: UUID, project_id: UUID, request: Request, service: Service
) -> list[EnvironmentView]:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    project = _get_project(service, organization_id, project_id)
    rows = service.db.scalars(
        select(Environment)
        .where(Environment.project_id == project.id)
        .order_by(Environment.kind, Environment.name)
    ).all()
    service.db.commit()
    return [EnvironmentView.model_validate(row) for row in rows]


@router.post("/environments", response_model=EnvironmentView, status_code=201)
def create_environment(
    organization_id: UUID,
    project_id: UUID,
    body: EnvironmentCreate,
    actor: Actor,
    service: Service,
) -> EnvironmentView:
    require_permission(service.db, actor, organization_id, "project.manage")
    project = _get_project(service, organization_id, project_id)
    if project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    if body.kind == "production":
        if body.expires_at is not None:
            raise HTTPException(422, "Production environments cannot expire.")
        existing_prod = service.db.scalar(
            select(Environment.id).where(
                Environment.project_id == project.id, Environment.kind == "production"
            )
        )
        if existing_prod is not None:
            raise HTTPException(409, "Project already has a production environment.")
    elif body.expires_at is not None and body.expires_at <= datetime.now(UTC):
        raise HTTPException(422, "Preview expiry must be in the future.")
    env = Environment(
        project_id=project.id, name=body.name, kind=body.kind, expires_at=body.expires_at
    )
    service.db.add(env)
    try:
        service.db.flush()
    except IntegrityError:
        service.db.rollback()
        raise HTTPException(
            409, "Environment name or kind conflicts with an existing one."
        ) from None
    service.audit("environment.created", actor.user.id, env.id)
    service.db.commit()
    return EnvironmentView.model_validate(env)


@router.get("/environments/{environment_id}/deployments", response_model=list[DeploymentView])
def list_deployments(
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    request: Request,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> list[DeploymentView]:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    _, env = _get_environment(service, organization_id, project_id, environment_id)
    rows = service.db.scalars(
        select(Deployment)
        .where(Deployment.environment_id == env.id)
        .order_by(Deployment.created_at.desc())
        .limit(limit)
    ).all()
    service.db.commit()
    return [DeploymentView.model_validate(row) for row in rows]


@router.post(
    "/environments/{environment_id}/deployments",
    response_model=DeploymentView,
    status_code=201,
)
def queue_deployment(
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    body: DeploymentCreate,
    response: Response,
    actor: Actor,
    service: Service,
) -> DeploymentView:
    project, env = _get_environment(service, organization_id, project_id, environment_id)
    require_permission(service.db, actor, organization_id, _deploy_permission(env))
    if project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    if env.kind == "preview" and _is_expired(env, datetime.now(UTC)):
        raise HTTPException(409, "Preview environment has expired.")
    existing = service.db.scalar(
        select(Deployment).where(
            Deployment.environment_id == env.id, Deployment.request_key == body.request_key
        )
    )
    if existing is not None:
        response.status_code = 200
        service.db.commit()
        return DeploymentView.model_validate(existing)
    deployment = Deployment(
        environment_id=env.id,
        request_key=body.request_key,
        operation="promote" if env.kind == "production" else "preview",
        commit_sha=body.commit_sha.lower(),
        branch=body.branch,
        status="queued",
        rehearsal=True,
    )
    service.db.add(deployment)
    try:
        service.db.flush()
    except IntegrityError:
        service.db.rollback()
        existing = service.db.scalar(
            select(Deployment).where(
                Deployment.environment_id == env.id, Deployment.request_key == body.request_key
            )
        )
        if existing is not None:
            response.status_code = 200
            return DeploymentView.model_validate(existing)
        raise HTTPException(409, "Deployment could not be queued.") from None
    service.db.add(
        ReleaseEvent(
            deployment_id=deployment.id,
            message=f"Queued local rehearsal {deployment.operation} for {deployment.branch}.",
        )
    )
    service.audit("deployment.queued", actor.user.id, deployment.id)
    service.db.commit()
    return DeploymentView.model_validate(deployment)


@router.post(
    "/environments/{environment_id}/deployments/{deployment_id}/cancel",
    response_model=DeploymentView,
)
def cancel_deployment(
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    deployment_id: UUID,
    actor: Actor,
    service: Service,
) -> DeploymentView:
    _, env, deployment = _get_deployment(
        service, organization_id, project_id, environment_id, deployment_id, for_update=True
    )
    require_permission(service.db, actor, organization_id, _deploy_permission(env))
    if deployment.status in TERMINAL_STATUSES:
        raise HTTPException(409, "Deployment is already finished.")
    deployment.status = "cancelled"
    deployment.finished_at = datetime.now(UTC)
    service.db.add(
        ReleaseEvent(deployment_id=deployment.id, message="Cancelled by authorized member.")
    )
    service.audit("deployment.cancelled", actor.user.id, deployment.id)
    service.db.commit()
    return DeploymentView.model_validate(deployment)


@router.post(
    "/environments/{environment_id}/deployments/{deployment_id}/rollback",
    response_model=DeploymentView,
    status_code=201,
)
def rollback_deployment(
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    deployment_id: UUID,
    body: RollbackCreate,
    response: Response,
    actor: Actor,
    service: Service,
) -> DeploymentView:
    project, env, target = _get_deployment(
        service, organization_id, project_id, environment_id, deployment_id
    )
    require_permission(service.db, actor, organization_id, _deploy_permission(env))
    if project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    if not target.rehearsal or target.status != "successful" or not target.image_digest:
        raise HTTPException(
            409, "Rollback requires a successful rehearsal with a release reference."
        )
    existing = service.db.scalar(
        select(Deployment).where(
            Deployment.environment_id == env.id, Deployment.request_key == body.request_key
        )
    )
    if existing is not None:
        response.status_code = 200
        service.db.commit()
        return DeploymentView.model_validate(existing)
    rollback = Deployment(
        environment_id=env.id,
        source_id=target.id,
        request_key=body.request_key,
        operation="rollback",
        commit_sha=target.commit_sha,
        branch=target.branch,
        image_digest=target.image_digest,
        status="queued",
        rehearsal=True,
    )
    service.db.add(rollback)
    service.db.flush()
    service.db.add(
        ReleaseEvent(
            deployment_id=rollback.id,
            message=f"Queued local rehearsal rollback to {target.commit_sha[:12]}.",
        )
    )
    service.audit("deployment.rollback_queued", actor.user.id, rollback.id)
    service.db.commit()
    return DeploymentView.model_validate(rollback)


@router.get(
    "/environments/{environment_id}/deployments/{deployment_id}/events",
    response_model=list[ReleaseEventView],
)
def list_release_events(
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    deployment_id: UUID,
    request: Request,
    service: Service,
) -> list[ReleaseEventView]:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    _, _, deployment = _get_deployment(
        service, organization_id, project_id, environment_id, deployment_id
    )
    rows = service.db.scalars(
        select(ReleaseEvent)
        .where(ReleaseEvent.deployment_id == deployment.id)
        .order_by(ReleaseEvent.created_at)
    ).all()
    service.db.commit()
    return [ReleaseEventView.model_validate(row) for row in rows]
