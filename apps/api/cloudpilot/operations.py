"""Phase 12 local operations: summary metrics, notifications, preview expiry, and audit log."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from cloudpilot.auth.access import require_permission
from cloudpilot.auth.routes import SESSION, Actor, Service
from cloudpilot.models import (
    AuditEvent,
    Deployment,
    Environment,
    Installation,
    Membership,
    Project,
    Variable,
)

router = APIRouter(prefix="/api/v1/organizations/{organization_id}", tags=["Operations"])


class OrganizationSummary(BaseModel):
    organization_id: UUID
    github_connected: bool
    projects_active: int
    projects_archived: int
    environments_production: int
    environments_preview: int
    previews_expired: int
    deployments_by_status: dict[str, int]


class NotificationView(BaseModel):
    dedupe_key: str
    deployment_id: UUID
    project_slug: str
    environment_name: str
    environment_kind: str
    operation: str
    status: str
    commit_sha: str
    rehearsal: bool
    timestamp: datetime


class AuditEventView(BaseModel):
    id: UUID
    actor_id: UUID | None
    action: str
    target_id: UUID | None
    request_id: str
    created_at: datetime


class PreviewCleanupResult(BaseModel):
    expired_count: int
    expired_environment_ids: list[UUID]


def _is_expired(expires_at: datetime | None, now: datetime) -> bool:
    if expires_at is None:
        return False
    ts = expires_at if expires_at.tzinfo is not None else expires_at.replace(tzinfo=UTC)
    return ts <= now


@router.get("/summary", response_model=OrganizationSummary)
def organization_summary(
    organization_id: UUID, request: Request, service: Service
) -> OrganizationSummary:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    now = datetime.now(UTC)

    github_connected = (
        service.db.scalar(
            select(Installation.id).where(
                Installation.organization_id == organization_id,
                Installation.revoked_at.is_(None),
            )
        )
        is not None
    )
    projects = service.db.scalars(
        select(Project).where(Project.organization_id == organization_id)
    ).all()
    project_ids = [p.id for p in projects]
    projects_active = sum(1 for p in projects if p.archived_at is None)
    projects_archived = len(projects) - projects_active

    environments: list[Environment] = []
    if project_ids:
        environments = list(
            service.db.scalars(
                select(Environment).where(Environment.project_id.in_(project_ids))
            ).all()
        )
    env_prod = sum(1 for e in environments if e.kind == "production")
    env_prev = sum(1 for e in environments if e.kind == "preview")
    previews_expired = sum(
        1 for e in environments if e.kind == "preview" and _is_expired(e.expires_at, now)
    )

    deployments_by_status: dict[str, int] = {}
    env_ids = [e.id for e in environments]
    if env_ids:
        rows = service.db.execute(
            select(Deployment.status, func.count())
            .where(Deployment.environment_id.in_(env_ids))
            .group_by(Deployment.status)
        ).all()
        deployments_by_status = {str(status): int(count) for status, count in rows}

    service.db.commit()
    return OrganizationSummary(
        organization_id=organization_id,
        github_connected=github_connected,
        projects_active=projects_active,
        projects_archived=projects_archived,
        environments_production=env_prod,
        environments_preview=env_prev,
        previews_expired=previews_expired,
        deployments_by_status=deployments_by_status,
    )


@router.get("/notifications", response_model=list[NotificationView])
def list_notifications(
    organization_id: UUID,
    request: Request,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[NotificationView]:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")

    rows = service.db.execute(
        select(Deployment, Environment, Project)
        .join(Environment, Environment.id == Deployment.environment_id)
        .join(Project, Project.id == Environment.project_id)
        .where(
            Project.organization_id == organization_id,
            Deployment.status.in_(("successful", "failed", "cancelled")),
        )
        .order_by(Deployment.finished_at.desc(), Deployment.created_at.desc())
        .limit(limit)
    ).all()

    seen: set[str] = set()
    items: list[NotificationView] = []
    for dep, env, project in rows:
        dedupe_key = f"deployment:{dep.id}:{dep.status}"
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        items.append(
            NotificationView(
                dedupe_key=dedupe_key,
                deployment_id=dep.id,
                project_slug=project.slug,
                environment_name=env.name,
                environment_kind=env.kind,
                operation=dep.operation,
                status=dep.status,
                commit_sha=dep.commit_sha,
                rehearsal=dep.rehearsal,
                timestamp=dep.finished_at or dep.created_at,
            )
        )
    service.db.commit()
    return items


@router.get("/audit", response_model=list[AuditEventView])
def list_audit_events(
    organization_id: UUID,
    request: Request,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AuditEventView]:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "project.manage")

    project_ids = list(
        service.db.scalars(
            select(Project.id).where(Project.organization_id == organization_id)
        ).all()
    )
    env_ids: list[UUID] = []
    dep_ids: list[UUID] = []
    var_ids: list[UUID] = []
    if project_ids:
        env_ids = list(
            service.db.scalars(
                select(Environment.id).where(Environment.project_id.in_(project_ids))
            ).all()
        )
    if env_ids:
        dep_ids = list(
            service.db.scalars(
                select(Deployment.id).where(Deployment.environment_id.in_(env_ids))
            ).all()
        )
        var_ids = list(
            service.db.scalars(
                select(Variable.id).where(Variable.environment_id.in_(env_ids))
            ).all()
        )
    member_ids = list(
        service.db.scalars(
            select(Membership.user_id).where(Membership.organization_id == organization_id)
        ).all()
    )
    targets = {organization_id, *project_ids, *env_ids, *dep_ids, *var_ids}
    rows = service.db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.target_id.in_(targets)
            | ((AuditEvent.actor_id.in_(member_ids)) & AuditEvent.target_id.is_(None))
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
    ).all()
    service.db.commit()
    return [
        AuditEventView(
            id=row.id,
            actor_id=row.actor_id,
            action=row.action,
            target_id=row.target_id,
            request_id=row.request_id,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/previews/cleanup", response_model=PreviewCleanupResult)
def cleanup_expired_previews(
    organization_id: UUID,
    actor: Actor,
    service: Service,
) -> PreviewCleanupResult:
    """Identify expired preview environments and audit the cleanup check."""
    require_permission(service.db, actor, organization_id, "project.manage")
    now = datetime.now(UTC)
    project_ids = list(
        service.db.scalars(
            select(Project.id).where(Project.organization_id == organization_id)
        ).all()
    )
    expired_ids: list[UUID] = []
    if project_ids:
        previews = service.db.scalars(
            select(Environment).where(
                Environment.project_id.in_(project_ids),
                Environment.kind == "preview",
                Environment.expires_at.is_not(None),
            )
        ).all()
        expired_ids = [env.id for env in previews if _is_expired(env.expires_at, now)]
    service.audit("previews.cleanup_checked", actor.user.id, organization_id)
    service.db.commit()
    return PreviewCleanupResult(
        expired_count=len(expired_ids),
        expired_environment_ids=expired_ids,
    )
