import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from cloudpilot.database import Base


class Record:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )


class User(Record, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(sa.String(320), unique=True)
    display_name: Mapped[str] = mapped_column(sa.String(120))


class Organization(Record, Base):
    __tablename__ = "organizations"
    personal_owner_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id"), unique=True
    )
    slug: Mapped[str] = mapped_column(sa.String(63), unique=True)
    name: Mapped[str] = mapped_column(sa.String(120))


class Membership(Base):
    __tablename__ = "memberships"
    organization_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organizations.id"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(sa.String(16))
    __table_args__ = (
        sa.CheckConstraint(
            "role IN ('owner','admin','developer','viewer')", name="membership_role"
        ),
    )


class Project(Record, Base):
    __tablename__ = "projects"
    config: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")
    organization_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organizations.id"))
    slug: Mapped[str] = mapped_column(sa.String(63))
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (sa.UniqueConstraint("organization_id", "slug"),)


class Environment(Record, Base):
    __tablename__ = "environments"
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    project_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("projects.id"))
    name: Mapped[str] = mapped_column(sa.String(63))
    kind: Mapped[str] = mapped_column(sa.String(16))
    __table_args__ = (
        sa.UniqueConstraint("project_id", "name"),
        sa.CheckConstraint("kind IN ('production','preview')", name="environment_kind"),
        sa.Index(
            "one_production_per_project",
            "project_id",
            unique=True,
            postgresql_where=sa.text("kind = 'production'"),
        ),
    )


class Deployment(Record, Base):
    __tablename__ = "deployments"
    source_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("deployments.id"))
    operation: Mapped[str] = mapped_column(sa.String(16), server_default="preview")
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    branch: Mapped[str] = mapped_column(sa.String(255), server_default="main")
    rehearsal: Mapped[bool] = mapped_column(server_default=sa.true())
    environment_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("environments.id"))
    request_key: Mapped[uuid.UUID]
    commit_sha: Mapped[str] = mapped_column(sa.String(64))
    image_digest: Mapped[str | None] = mapped_column(sa.String(71))
    status: Mapped[str] = mapped_column(sa.String(16), server_default="queued")
    __table_args__ = (
        sa.UniqueConstraint("environment_id", "request_key"),
        sa.Index("deployment_history", "environment_id", "created_at"),
        sa.CheckConstraint(
            "status IN ('queued','analyzing','building','scanning','pushing','deploying',"
            "'verifying','successful','failed','cancelled')",
            name="deployment_status",
        ),
    )


class Identity(Record, Base):
    __tablename__ = "identities"
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"), index=True)
    issuer: Mapped[str] = mapped_column(sa.String(255))
    subject: Mapped[str] = mapped_column(sa.String(255))
    email: Mapped[str] = mapped_column(sa.String(320))
    __table_args__ = (sa.UniqueConstraint("issuer", "subject"),)


class AuthSession(Record, Base):
    __tablename__ = "auth_sessions"
    identity_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("identities.id", ondelete="CASCADE"), index=True
    )
    handle_digest: Mapped[str] = mapped_column(sa.String(64), unique=True)
    last_seen: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class LoginChallenge(Record, Base):
    __tablename__ = "login_challenges"
    state_digest: Mapped[str] = mapped_column(sa.String(64), unique=True)
    verifier_digest: Mapped[str] = mapped_column(sa.String(64))
    nonce: Mapped[str] = mapped_column(sa.String(64))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), index=True)
    link_session_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("auth_sessions.id", ondelete="CASCADE")
    )


class AuditEvent(Record, Base):
    __tablename__ = "audit_events"
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(sa.String(64))
    target_id: Mapped[uuid.UUID | None]
    request_id: Mapped[str] = mapped_column(sa.String(32))
    __table_args__ = (sa.Index("audit_actor_history", "actor_id", "created_at"),)


class Invitation(Record, Base):
    __tablename__ = "invitations"
    organization_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organizations.id"))
    recipient_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(sa.String(16))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    __table_args__ = (
        sa.UniqueConstraint("organization_id", "recipient_id"),
        sa.CheckConstraint("role IN ('admin','developer','viewer')", name="invitation_role"),
    )


class Installation(Record, Base):
    __tablename__ = "github_installations"
    organization_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("organizations.id"), unique=True
    )
    external_id: Mapped[int] = mapped_column(sa.BigInteger, unique=True)
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Delivery(Record, Base):
    __tablename__ = "github_deliveries"
    delivery_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    installation_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("github_installations.id"))
    event: Mapped[str] = mapped_column(sa.String(64))


class ReleaseEvent(Record, Base):
    __tablename__ = "release_events"
    deployment_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("deployments.id"), index=True)
    message: Mapped[str] = mapped_column(sa.String(255))


class Variable(Record, Base):
    __tablename__ = "environment_variables"
    environment_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("environments.id"))
    name: Mapped[str] = mapped_column(sa.String(128))
    ciphertext: Mapped[bytes]
    __table_args__ = (sa.UniqueConstraint("environment_id", "name"),)


class GitHubConnection(Record, Base):
    __tablename__ = "github_connections"
    organization_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("organizations.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id"), index=True)
    github_login: Mapped[str] = mapped_column(sa.String(100))
    access_token_ciphertext: Mapped[bytes] = mapped_column(sa.LargeBinary)
    __table_args__ = (sa.UniqueConstraint("organization_id", "user_id"),)
