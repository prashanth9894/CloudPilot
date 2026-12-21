import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from cloudpilot.auth.google import ISSUER, GoogleProfile, ProviderError
from cloudpilot.auth.schemas import Account, LinkedIdentity, SessionView
from cloudpilot.auth.store import IDLE, LIFETIME, active_session, digest
from cloudpilot.models import AuditEvent, AuthSession, Identity, User
from cloudpilot.workspaces import create_space

FRESH = timedelta(minutes=5)


def csrf_token(handle: str) -> str:
    return hmac.digest(handle.encode(), b"cloudpilot/csrf/v1", "sha256").hex()


@dataclass
class Principal:
    session: AuthSession
    user: User

    def fresh(self) -> bool:
        return self.session.created_at > datetime.now(UTC) - FRESH

    def require_fresh(self) -> None:
        if not self.fresh():
            raise HTTPException(403, "Sign out and sign back in before changing linked accounts.")


@dataclass
class Accounts:
    db: Session
    request_id: str

    def audit(self, action: str, actor: UUID | None = None, target: UUID | None = None) -> None:
        self.db.add(
            AuditEvent(action=action, actor_id=actor, target_id=target, request_id=self.request_id)
        )

    def resolve(self, handle: str) -> Principal | None:
        now = datetime.now(UTC)
        current = active_session(self.db, handle, now)
        if current is None:
            return None
        user = self.db.scalars(
            select(User).join(Identity).where(Identity.id == current.identity_id)
        ).one()
        current.last_seen = now
        return Principal(current, user)

    def require(self, handle: str, csrf: str) -> Principal:
        current = self.resolve(handle)
        if current is None:
            raise HTTPException(401, "Sign in to continue.")
        if not secrets.compare_digest(csrf.encode(), csrf_token(handle).encode()):
            raise HTTPException(403, "Refresh this page before continuing.")
        return current

    def describe(self, current: Principal, handle: str) -> Account:
        now = datetime.now(UTC)
        identities = self.db.scalars(
            select(Identity)
            .where(Identity.user_id == current.user.id)
            .order_by(Identity.created_at)
        ).all()
        rows = self.db.scalars(
            select(AuthSession)
            .join(Identity)
            .where(
                Identity.user_id == current.user.id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
                AuthSession.last_seen > now - IDLE,
            )
            .order_by(AuthSession.created_at.desc())
        ).all()
        return Account(
            display_name=current.user.display_name,
            email=current.user.email,
            csrf=csrf_token(handle),
            fresh=current.fresh(),
            identities=[
                LinkedIdentity(id=i.id, email=i.email, current=i.id == current.session.identity_id)
                for i in identities
            ],
            sessions=[
                SessionView(
                    id=s.id,
                    created_at=s.created_at,
                    last_seen=s.last_seen,
                    current=s.id == current.session.id,
                )
                for s in rows
            ],
        )

    def complete(self, profile: GoogleProfile, handle: str, link_id: UUID | None) -> str | None:
        now = datetime.now(UTC)
        current = self.resolve(handle)
        existing = self.db.scalar(
            select(Identity)
            .where(Identity.issuer == ISSUER, Identity.subject == profile.sub)
            .with_for_update()
        )
        if link_id is not None:
            if (
                not current
                or current.session.id != link_id
                or not current.fresh()
                or existing is not None
            ):
                raise ProviderError
            user_id = current.user.id
        elif existing:
            user_id = existing.user_id
        else:
            user = User(
                email=profile.email,
                display_name=(profile.name or profile.email.split("@")[0])[:120],
            )
            self.db.add(user)
            self.db.flush()
            user_id = user.id
            personal = create_space(self.db, user, "Personal", personal=True)
            self.audit("workspace.personal", user.id, personal)
        if existing is None:
            # A matching email does not authorize a merge.
            conflict = self.db.scalar(
                select(User.id).where(func.lower(User.email) == profile.email, User.id != user_id)
            )
            if conflict:
                raise ProviderError
            existing = Identity(
                user_id=user_id, issuer=ISSUER, subject=profile.sub, email=profile.email
            )
            self.db.add(existing)
            self.db.flush()
            self.audit("identity.linked", user_id, existing.id)
        if link_id is not None:
            return None
        if current:
            current.session.revoked_at = now
        token = secrets.token_urlsafe(32)
        session = AuthSession(
            identity_id=existing.id,
            handle_digest=digest(token),
            last_seen=now,
            expires_at=now + LIFETIME,
        )
        self.db.add(session)
        self.db.flush()
        self.audit("session.started", user_id, session.id)
        return token

    def revoke(self, current: Principal, session_id: UUID) -> None:
        row = self.db.scalar(
            select(AuthSession)
            .join(Identity)
            .where(
                Identity.user_id == current.user.id,
                AuthSession.id == session_id,
                AuthSession.revoked_at.is_(None),
            )
            .with_for_update(of=AuthSession)
        )
        if row is None:
            raise HTTPException(404, "Session not found.")
        row.revoked_at = datetime.now(UTC)
        self.audit("session.revoked", current.user.id, row.id)

    def disconnect(self, current: Principal, identity_id: UUID) -> None:
        current.require_fresh()
        if identity_id == current.session.identity_id:
            raise HTTPException(409, "Keep the account used by this session connected.")
        identity = self.db.scalar(
            select(Identity)
            .where(Identity.user_id == current.user.id, Identity.id == identity_id)
            .with_for_update()
        )
        if identity is None:
            raise HTTPException(404, "Account not found.")
        if identity.email == current.user.email:
            primary = self.db.get_one(Identity, current.session.identity_id)
            current.user.email = primary.email
        self.db.delete(identity)
        self.audit("identity.disconnected", current.user.id, identity_id)
