from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from cloudpilot.auth.routes import SESSION, Service
from cloudpilot.auth.service import Principal
from cloudpilot.models import Membership

READ = frozenset({"organization.read"})
DEVELOP = READ | {"preview.deploy"}
MANAGE = DEVELOP | {"project.manage", "production.promote", "member.invite"}
PERMISSIONS = {
    "viewer": READ,
    "developer": DEVELOP,
    "admin": MANAGE,
    "owner": MANAGE | {"ownership.transfer"},
}


class Access(BaseModel):
    organization_id: UUID
    role: str
    permissions: list[str]


def require_permission(
    db: Session, actor: Principal, organization_id: UUID, permission: str
) -> Access:
    membership = db.get(Membership, (organization_id, actor.user.id))
    if membership is None:
        raise HTTPException(404, "Workspace not found.")
    granted = PERMISSIONS.get(membership.role, frozenset())
    if permission not in granted:
        raise HTTPException(403, "Permission denied.")
    return Access(
        organization_id=organization_id, role=membership.role, permissions=sorted(granted)
    )


router = APIRouter(prefix="/api/v1/organizations", tags=["Access"])


@router.get("/{organization_id}/access")
def access(organization_id: UUID, request: Request, service: Service) -> Access:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    result = require_permission(service.db, actor, organization_id, "organization.read")
    service.db.commit()
    return result
