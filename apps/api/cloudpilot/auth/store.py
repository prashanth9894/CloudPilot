import hashlib
import secrets
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from cloudpilot.models import AuthSession, LoginChallenge

IDLE = timedelta(hours=1)
LIFETIME = timedelta(days=7)
CHALLENGE_TTL = timedelta(minutes=10)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def issue_challenge(
    db: Session, link_session_id: UUID | None, now: datetime, *, binding: str = ""
) -> tuple[str, str, str]:
    state, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(3))
    db.execute(delete(LoginChallenge).where(LoginChallenge.expires_at <= now))
    db.add(
        LoginChallenge(
            state_digest=digest(state),
            verifier_digest=digest(binding + verifier),
            nonce=nonce,
            expires_at=now + CHALLENGE_TTL,
            link_session_id=link_session_id,
        )
    )
    db.flush()
    return state, verifier, nonce


def consume_challenge(
    db: Session, state: str, verifier: str, now: datetime, *, binding: str = ""
) -> tuple[str, UUID | None] | None:
    row = db.execute(
        delete(LoginChallenge)
        .where(
            LoginChallenge.state_digest == digest(state),
            LoginChallenge.verifier_digest == digest(binding + verifier),
            LoginChallenge.expires_at > now,
        )
        .returning(LoginChallenge.nonce, LoginChallenge.link_session_id)
    ).one_or_none()
    return (row[0], row[1]) if row else None


def active_session(db: Session, handle: str, now: datetime) -> AuthSession | None:
    if not handle:
        return None
    return db.scalar(
        select(AuthSession)
        .where(
            AuthSession.handle_digest == digest(handle),
            AuthSession.revoked_at.is_(None),
            AuthSession.last_seen > now - IDLE,
            AuthSession.expires_at > now,
        )
        .with_for_update()
    )
