from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from cloudpilot.models import Invitation, Membership, Organization, User


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Create(Input):
    action: Literal["create"]
    name: str = Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1F\x7F]+$")


class Scoped(Input):
    space: UUID


Role = Literal["admin", "developer", "viewer"]


class Invite(Scoped):
    action: Literal["invite"]
    email: EmailStr
    role: Role


class Target(Scoped):
    action: Literal["accept", "decline", "cancel", "remove", "transfer"]
    target: UUID


class ChangeRole(Scoped):
    action: Literal["role"]
    target: UUID
    role: Role


Command = Annotated[Create | Invite | Target | ChangeRole, Field(discriminator="action")]


class Member(BaseModel):
    id: UUID
    name: str
    role: str
    me: bool


class Pending(BaseModel):
    id: UUID
    space: UUID
    name: str
    role: str
    expires_at: datetime


class Space(BaseModel):
    id: UUID
    name: str
    personal: bool
    role: str
    members: list[Member]
    pending: list[Pending]


class Directory(BaseModel):
    spaces: list[Space]
    invitations: list[Pending]


def create_space(db: Session, user: User, name: str, *, personal: bool = False) -> UUID:
    org = Organization(
        name=name,
        slug=("personal-" if personal else "team-") + uuid4().hex,
        personal_owner_id=user.id if personal else None,
    )
    db.add(org)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role="owner"))
    db.flush()
    return org.id


def directory(db: Session, user: User) -> Directory:
    now = datetime.now(UTC)
    spaces = {}
    for org, role in db.execute(
        select(Organization, Membership.role)
        .join(Membership)
        .where(Membership.user_id == user.id)
        .order_by(Organization.personal_owner_id.is_(None), Organization.created_at)
    ):
        spaces[org.id] = Space(
            id=org.id,
            name=org.name,
            personal=org.personal_owner_id is not None,
            role=role,
            members=[],
            pending=[],
        )
    for member, name in db.execute(
        select(Membership, User.display_name)
        .join(User)
        .where(Membership.organization_id.in_(spaces.keys()))
        .order_by(User.display_name)
    ):
        spaces[member.organization_id].members.append(
            Member(id=member.user_id, name=name, role=member.role, me=member.user_id == user.id)
        )
    managed = [s.id for s in spaces.values() if s.role in ("owner", "admin")]
    inbox = []
    for invite, recipient, team in db.execute(
        select(Invitation, User.email, Organization.name)
        .join(User, User.id == Invitation.recipient_id)
        .join(Organization, Organization.id == Invitation.organization_id)
        .where(
            Invitation.expires_at > now,
            (Invitation.recipient_id == user.id) | Invitation.organization_id.in_(managed),
        )
    ):
        mine = invite.recipient_id == user.id
        item = Pending(
            id=invite.id,
            space=invite.organization_id,
            name=team if mine else recipient,
            role=invite.role,
            expires_at=invite.expires_at,
        )
        if mine:
            inbox.append(item)
        else:
            spaces[invite.organization_id].pending.append(item)
    return Directory(spaces=list(spaces.values()), invitations=inbox)


def apply(db: Session, user: User, cmd: Command) -> UUID:
    if isinstance(cmd, Create):
        return create_space(db, user, cmd.name)
    # Serialize membership changes and invite consumption for this organization.
    org = db.get(Organization, cmd.space, with_for_update=True)
    if not org or org.personal_owner_id:
        raise HTTPException(404, "Team not found.")
    now = datetime.now(UTC)
    actor = db.get(Membership, (org.id, user.id))
    if cmd.action in ("accept", "decline", "cancel"):
        invitation = db.scalar(
            select(Invitation).where(
                Invitation.id == cmd.target,
                Invitation.organization_id == org.id,
                Invitation.expires_at > now,
            )
        )
        if not invitation:
            raise HTTPException(404, "Invitation expired or unavailable.")
        if cmd.action == "cancel":
            if not actor or actor.role not in ("owner", "admin"):
                raise HTTPException(403, "Only managers can cancel invitations.")
        elif invitation.recipient_id != user.id:
            raise HTTPException(404, "Invitation unavailable.")
        elif cmd.action == "accept" and not actor:
            db.add(Membership(organization_id=org.id, user_id=user.id, role=invitation.role))
        db.delete(invitation)
        return invitation.id
    if not actor:
        raise HTTPException(404, "Team not found.")
    if isinstance(cmd, Invite):
        if actor.role != "owner" and (actor.role != "admin" or cmd.role == "admin"):
            raise HTTPException(403, "You cannot invite this role.")
        recipient = db.scalar(select(User).where(User.email == cmd.email.lower()))
        if recipient is None or db.get(Membership, (org.id, recipient.id)) is not None:
            raise HTTPException(409, "Choose a registered account outside this team.")
        db.execute(
            delete(Invitation).where(
                Invitation.organization_id == org.id, Invitation.expires_at <= now
            )
        )
        if db.scalar(
            select(Invitation.id).where(
                Invitation.organization_id == org.id, Invitation.recipient_id == recipient.id
            )
        ):
            raise HTTPException(409, "An invitation is already pending.")
        invitation = Invitation(
            organization_id=org.id,
            recipient_id=recipient.id,
            role=cmd.role,
            expires_at=now + timedelta(days=7),
        )
        db.add(invitation)
        db.flush()
        return invitation.id
    if actor.role != "owner":
        raise HTTPException(403, "Only owners can manage members.")
    member = db.get(Membership, (org.id, cmd.target))
    if not member:
        raise HTTPException(404, "Member not found.")
    if member.role == "owner":
        raise HTTPException(409, "Transfer ownership first.")
    if isinstance(cmd, ChangeRole):
        member.role = cmd.role
    elif cmd.action == "transfer":
        member.role = "owner"
        actor.role = "admin"
    else:
        db.delete(member)
    return cmd.target
