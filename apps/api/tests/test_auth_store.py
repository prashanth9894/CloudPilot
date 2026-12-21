import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cloudpilot.main import app
from cloudpilot.models import User

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("RUN_INTEGRATION") != "1", reason="use Compose test profile"),
]


def test_identity_and_session_invariants() -> None:
    from cloudpilot.auth.store import active_session, digest
    from cloudpilot.models import AuthSession, Identity

    with TestClient(app), Session(app.state.engine) as db:
        now = datetime.now(UTC)
        user = User(email="account@example.org", display_name="Tester")
        db.add(user)
        db.flush()
        info = dict(
            user_id=user.id, issuer="https://accounts.google.com", subject="one", email=user.email
        )
        identity = Identity(**info)
        db.add(identity)
        db.flush()
        handle = uuid4().hex
        session = dict(
            identity_id=identity.id,
            handle_digest=digest(handle),
            expires_at=now + timedelta(days=1),
            last_seen=now,
        )
        row = AuthSession(**session)
        db.add(row)
        db.flush()
        for duplicate in [Identity(**info), AuthSession(**session)]:
            with pytest.raises(IntegrityError), db.begin_nested():
                db.add(duplicate)
                db.flush()
        assert active_session(db, handle, now) == row
        assert active_session(db, handle, now + timedelta(hours=2)) is None
        row.last_seen = row.expires_at
        assert active_session(db, handle, row.expires_at) is None
        row.revoked_at = now
        assert active_session(db, handle, now) is None


def test_state_is_bound_to_browser_single_use_and_expires() -> None:
    from cloudpilot.auth.store import consume_challenge, issue_challenge

    with TestClient(app), Session(app.state.engine) as db:
        now = datetime.now(UTC)
        state, verifier, nonce = issue_challenge(db, None, now)
        assert consume_challenge(db, state, "wrong", now) is None
        assert consume_challenge(db, state, verifier, now) == (nonce, None)
        assert consume_challenge(db, state, verifier, now) is None
        other, secret, _ = issue_challenge(db, None, now)
        assert consume_challenge(db, other, secret, now + timedelta(minutes=11)) is None
        binding = f"github:{uuid4()}:"
        state, verifier, nonce = issue_challenge(db, None, now, binding=binding)
        assert consume_challenge(db, state, verifier, now) is None
        assert consume_challenge(db, state, verifier, now, binding=f"github:{uuid4()}:") is None
        assert consume_challenge(db, state, verifier, now, binding=binding) == (nonce, None)
