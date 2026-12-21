from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from cloudpilot.github_installations import active_installation, record_delivery
from cloudpilot.models import Delivery, Installation, Organization, User


@pytest.fixture
def db() -> Iterator[Session]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    for table in (
        User.__table__,
        Organization.__table__,
        Installation.__table__,
        Delivery.__table__,
    ):
        table.create(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_active_installation_is_scoped_and_revocation_blocks(db: Session) -> None:
    first = Organization(name="One", slug="one")
    second = Organization(name="Two", slug="two")
    db.add_all([first, second])
    db.flush()
    installation = Installation(organization_id=first.id, external_id=42)
    db.add(installation)
    db.flush()
    assert active_installation(db, first.id, 42) is installation
    assert active_installation(db, second.id, 42) is None
    assert active_installation(db, first.id, 43) is None
    installation.revoked_at = datetime.now(UTC)
    db.flush()
    assert active_installation(db, first.id, 42) is None


def test_duplicate_delivery_id_is_global(db: Session) -> None:
    first = Organization(name="One", slug="one")
    second = Organization(name="Two", slug="two")
    db.add_all([first, second])
    db.flush()
    one = Installation(organization_id=first.id, external_id=42)
    two = Installation(organization_id=second.id, external_id=43)
    db.add_all([one, two])
    db.flush()
    delivery_id = uuid4()
    assert record_delivery(db, one.id, delivery_id, "installation")
    assert not record_delivery(db, one.id, delivery_id, "installation")
    assert not record_delivery(db, two.id, delivery_id, "installation")
    rows = db.scalars(select(Delivery)).all()
    assert len(rows) == 1
    assert rows[0].installation_id == one.id


def test_other_integrity_errors_propagate_and_session_remains_usable(db: Session) -> None:
    from sqlalchemy.exc import IntegrityError

    org = Organization(name="One", slug="one")
    db.add(org)
    db.flush()
    installation = Installation(organization_id=org.id, external_id=42)
    db.add(installation)
    db.flush()
    with pytest.raises(IntegrityError):
        record_delivery(db, installation.id, uuid4(), None)  # type: ignore[arg-type]
    assert record_delivery(db, installation.id, uuid4(), "installation")


def test_webhook_signature_requires_exact_hmac() -> None:
    import hashlib
    import hmac

    from cloudpilot.github_installations import valid_webhook_signature

    body = b"hello"
    secret = b"test-only-secret"
    signature = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    assert valid_webhook_signature(secret, body, signature)
    assert not valid_webhook_signature(secret, body + b"!", signature)
    assert not valid_webhook_signature(b"", body, signature)
    assert not valid_webhook_signature(secret, body, "sha256=" + "0" * 64)
    for invalid in (None, "", "sha1=" + signature[7:], "sha256=é"):
        assert not valid_webhook_signature(secret, body, invalid)


def test_revoke_is_scoped_idempotent_and_rollbackable(db: Session) -> None:
    from cloudpilot.github_installations import revoke_installation

    first = Organization(name="One", slug="one")
    second = Organization(name="Two", slug="two")
    db.add_all([first, second])
    db.flush()
    installation = Installation(organization_id=first.id, external_id=42)
    db.add(installation)
    db.commit()

    assert not revoke_installation(db, second.id, 42)
    assert not revoke_installation(db, first.id, 43)
    assert active_installation(db, first.id, 42) is not None
    assert revoke_installation(db, first.id, 42)
    revoked_at = installation.revoked_at
    assert revoked_at is not None
    assert active_installation(db, first.id, 42) is None
    assert not revoke_installation(db, first.id, 42)
    assert installation.revoked_at == revoked_at
    db.rollback()
    assert active_installation(db, first.id, 42) is not None
