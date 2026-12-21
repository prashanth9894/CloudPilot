"""Local persistence helpers; callers must authorize and verify requests."""

import hashlib
import hmac
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cloudpilot.models import Delivery, Installation


def active_installation(
    db: Session, organization_id: UUID, external_id: int
) -> Installation | None:
    """Lookup is scoped, but the caller must authorize the organization."""
    stmt = select(Installation).where(Installation.organization_id == organization_id)
    stmt = stmt.where(Installation.external_id == external_id)
    stmt = stmt.where(Installation.revoked_at.is_(None))
    return db.scalar(stmt)


def record_delivery(db: Session, installation_id: UUID, delivery_id: UUID, event: str) -> bool:
    """Return False for duplicates; caller verifies ownership and commits."""
    try:
        with db.begin_nested():
            db.add(Delivery(delivery_id=delivery_id, installation_id=installation_id, event=event))
            db.flush()
    except IntegrityError:
        if db.scalar(select(Delivery.id).where(Delivery.delivery_id == delivery_id)) is not None:
            return False
        raise
    return True


def valid_webhook_signature(secret: bytes, body: bytes, signature: str | None) -> bool:
    """Verify the raw bytes with the configured SHA-256 webhook secret."""
    if not secret or not signature or not signature.isascii():
        return False
    expected = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def revoke_installation(db: Session, organization_id: UUID, external_id: int) -> bool:
    """Revoke once within the organization scope; caller authorizes and commits."""
    stmt = (
        update(Installation)
        .where(
            Installation.organization_id == organization_id,
            Installation.external_id == external_id,
            Installation.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
        .returning(Installation.id)
    )
    return db.scalar(stmt) is not None
