import hashlib
import hmac
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from cloudpilot.github_webhook import router
from cloudpilot.models import Delivery, Installation, Organization, User


def test_signed_delivery_is_idempotent():
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    User.__table__.create(engine)
    Organization.__table__.create(engine)
    Installation.__table__.create(engine)
    Delivery.__table__.create(engine)
    db = Session(engine)
    org = Organization(name="One", slug="one")
    db.add(org)
    db.flush()
    db.add(Installation(organization_id=org.id, external_id=42))
    db.commit()
    db.close()
    app = FastAPI()
    app.state.engine = engine
    app.state.settings = SimpleNamespace(github_webhook_secret=SecretStr("test-secret"))
    app.include_router(router)
    client = TestClient(app)
    body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
    delivery = str(uuid4())
    headers = {"x-github-event": "installation", "x-github-delivery": delivery}
    path = "/api/github/webhook"
    assert client.post(path, content=body, headers=headers).status_code == 403
    db = Session(engine)
    assert db.scalar(select(Installation)).revoked_at is None
    assert db.scalar(select(Delivery)) is None
    db.close()
    headers["x-hub-signature-256"] = (
        "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    )
    assert client.post(path, content=body, headers=headers).json() == {"accepted": True}
    assert client.post(path, content=body, headers=headers).json() == {"accepted": False}
    db = Session(engine)
    assert db.scalar(select(Installation)).revoked_at is not None
    assert db.scalar(select(Delivery)).delivery_id == UUID(delivery)
    db.close()
    client.close()
    engine.dispose()


def _sign(secret: bytes, body: bytes) -> str:
    return "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()


def _make_app(secret: str = "test-secret"):
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in (
        User.__table__,
        Organization.__table__,
        Installation.__table__,
        Delivery.__table__,
    ):
        table.create(engine)
    app = FastAPI()
    app.state.engine = engine
    app.state.settings = SimpleNamespace(github_webhook_secret=SecretStr(secret))
    app.include_router(router)
    return engine, TestClient(app)


def _seed_installation(engine, slug: str, external_id: int, revoked_at=None) -> tuple[UUID, UUID]:
    with Session(engine) as db:
        org = Organization(name=slug.title(), slug=slug)
        db.add(org)
        db.flush()
        inst = Installation(
            organization_id=org.id,
            external_id=external_id,
            revoked_at=revoked_at,
        )
        db.add(inst)
        db.commit()
        return org.id, inst.id


def _assert_no_deliveries(engine) -> None:
    with Session(engine) as db:
        assert db.scalars(select(Delivery)).all() == []


def test_unconfigured_or_blank_secret_fails_closed() -> None:
    for secret in ("", "   \t\n  "):
        engine, client = _make_app(secret=secret)
        try:
            _seed_installation(engine, "one", 42)
            body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
            headers = {
                "x-github-event": "installation",
                "x-github-delivery": str(uuid4()),
                "x-hub-signature-256": _sign(b"test-secret", body),
            }
            response = client.post("/api/github/webhook", content=body, headers=headers)
            assert response.status_code == 503
            _assert_no_deliveries(engine)
            with Session(engine) as db:
                assert db.scalar(select(Installation)).revoked_at is None
        finally:
            client.close()
            engine.dispose()


def test_secret_preserves_exact_whitespace_bytes() -> None:
    raw_secret = "  exact-secret  "
    engine, client = _make_app(secret=raw_secret)
    try:
        _seed_installation(engine, "one", 42)
        body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
        trimmed_sig = _sign(raw_secret.strip().encode("utf-8"), body)
        exact_sig = _sign(raw_secret.encode("utf-8"), body)
        base = {"x-github-event": "installation", "x-github-delivery": str(uuid4())}
        bad = client.post(
            "/api/github/webhook",
            content=body,
            headers={**base, "x-hub-signature-256": trimmed_sig},
        )
        assert bad.status_code == 403
        assert raw_secret.strip() not in bad.text
        _assert_no_deliveries(engine)
        ok = client.post(
            "/api/github/webhook",
            content=body,
            headers={**base, "x-hub-signature-256": exact_sig},
        )
        assert ok.status_code == 200
        assert ok.json() == {"accepted": True}
    finally:
        client.close()
        engine.dispose()


def test_bad_missing_and_tampered_signatures_fail_before_json_and_db() -> None:
    secret = b"test-secret"
    engine, client = _make_app(secret="test-secret")
    try:
        _seed_installation(engine, "one", 42)
        body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
        valid_sig = _sign(secret, body)
        path = "/api/github/webhook"
        cases: list[tuple[bytes, dict[str, str]]] = [
            (body, {"x-github-event": "installation", "x-github-delivery": str(uuid4())}),
            (
                body,
                {
                    "x-github-event": "installation",
                    "x-github-delivery": str(uuid4()),
                    "x-hub-signature-256": "",
                },
            ),
            (
                body,
                {
                    "x-github-event": "installation",
                    "x-github-delivery": str(uuid4()),
                    "x-hub-signature-256": "sha1=" + valid_sig[7:],
                },
            ),
            (
                body,
                {
                    "x-github-event": "installation",
                    "x-github-delivery": str(uuid4()),
                    "x-hub-signature-256": _sign(b"other-secret", body),
                },
            ),
            (
                body + b" ",
                {
                    "x-github-event": "installation",
                    "x-github-delivery": str(uuid4()),
                    "x-hub-signature-256": valid_sig,
                },
            ),
            (
                b"{not-json",
                {
                    "x-github-event": "installation",
                    "x-github-delivery": "bad-delivery",
                    "x-hub-signature-256": valid_sig,
                },
            ),
        ]
        for payload, headers in cases:
            response = client.post(path, content=payload, headers=headers)
            assert response.status_code == 403
            assert "test-secret" not in response.text
        dup = client.post(
            path,
            content=body,
            headers=[
                ("x-github-event", "installation"),
                ("x-github-delivery", str(uuid4())),
                ("x-hub-signature-256", valid_sig),
                ("x-hub-signature-256", valid_sig),
            ],
        )
        assert dup.status_code == 403
        _assert_no_deliveries(engine)
        with Session(engine) as db:
            assert db.scalar(select(Installation)).revoked_at is None
    finally:
        client.close()
        engine.dispose()


def test_oversized_and_bad_content_length_rejected() -> None:
    from cloudpilot.github_webhook import MAX_BODY_BYTES

    engine, client = _make_app()
    try:
        _seed_installation(engine, "one", 42)
        huge = b"x" * (MAX_BODY_BYTES + 1)
        headers = {
            "x-github-event": "installation",
            "x-github-delivery": str(uuid4()),
            "x-hub-signature-256": _sign(b"test-secret", huge),
        }
        assert client.post("/api/github/webhook", content=huge, headers=headers).status_code == 413
        small = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
        base = {
            "x-github-event": "installation",
            "x-github-delivery": str(uuid4()),
            "x-hub-signature-256": _sign(b"test-secret", small),
        }
        assert (
            client.post(
                "/api/github/webhook",
                content=small,
                headers={**base, "content-length": str(MAX_BODY_BYTES + 1)},
            ).status_code
            == 413
        )
        assert (
            client.post(
                "/api/github/webhook",
                content=small,
                headers={**base, "content-length": "not-a-number"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/github/webhook",
                content=small,
                headers={**base, "content-length": "9" * 5000},
            ).status_code
            == 413
        )
        assert (
            client.post(
                "/api/github/webhook",
                content=small,
                headers={**base, "content-length": "0" * 5000 + "10"},
            ).status_code
            == 400
        )
        _assert_no_deliveries(engine)
    finally:
        client.close()
        engine.dispose()


def test_malformed_headers_rejected_after_signature() -> None:
    engine, client = _make_app()
    try:
        _seed_installation(engine, "one", 42)
        body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
        sig = _sign(b"test-secret", body)
        bad_headers: list[list[tuple[str, str]]] = [
            [("x-github-event", "installation"), ("x-hub-signature-256", sig)],
            [
                ("x-github-event", "installation"),
                ("x-github-delivery", "not-a-uuid"),
                ("x-hub-signature-256", sig),
            ],
            [
                ("x-github-event", "installation"),
                ("x-github-delivery", "{" + str(uuid4()) + "}"),
                ("x-hub-signature-256", sig),
            ],
            [
                ("x-github-event", "installation"),
                ("x-github-delivery", str(uuid4())),
                ("x-github-delivery", str(uuid4())),
                ("x-hub-signature-256", sig),
            ],
            [("x-github-delivery", str(uuid4())), ("x-hub-signature-256", sig)],
            [
                ("x-github-event", "a" * 65),
                ("x-github-delivery", str(uuid4())),
                ("x-hub-signature-256", sig),
            ],
            [
                ("x-github-event", "bad event!"),
                ("x-github-delivery", str(uuid4())),
                ("x-hub-signature-256", sig),
            ],
            [
                ("x-github-event", "installation"),
                ("x-github-event", "ping"),
                ("x-github-delivery", str(uuid4())),
                ("x-hub-signature-256", sig),
            ],
        ]
        for hdrs in bad_headers:
            response = client.post("/api/github/webhook", content=body, headers=hdrs)
            assert response.status_code == 400
        _assert_no_deliveries(engine)
    finally:
        client.close()
        engine.dispose()


def test_malformed_payload_rejected_after_signature() -> None:
    engine, client = _make_app()
    try:
        _seed_installation(engine, "one", 42)
        bad_bodies = [
            b"\xff\xfe",
            b"{invalid",
            b"[]",
            b'{"a":' * 100 + b"1" + b"}" * 100,
            b"[" * 5000 + b"]" * 5000,
            b'{"action":"deleted","installation":{"id":NaN}}',
            json.dumps({"action": 123, "installation": {"id": 42}}).encode(),
            json.dumps({"installation": {"id": 42}}).encode(),
            json.dumps({"action": "deleted"}).encode(),
            json.dumps({"action": "deleted", "installation": {"id": True}}).encode(),
            json.dumps({"action": "deleted", "installation": {"id": 42.0}}).encode(),
            json.dumps({"action": "deleted", "installation": {"id": "42"}}).encode(),
            json.dumps({"action": "deleted", "installation": {"id": 0}}).encode(),
            json.dumps({"action": "deleted", "installation": {"id": -5}}).encode(),
            json.dumps(
                {"action": "deleted", "installation": {"id": 9_223_372_036_854_775_808}}
            ).encode(),
        ]
        for body in bad_bodies:
            headers = {
                "x-github-event": "installation",
                "x-github-delivery": str(uuid4()),
                "x-hub-signature-256": _sign(b"test-secret", body),
            }
            response = client.post("/api/github/webhook", content=body, headers=headers)
            assert response.status_code == 400
            assert "test-secret" not in response.text
        _assert_no_deliveries(engine)
        with Session(engine) as db:
            assert db.scalar(select(Installation)).revoked_at is None
    finally:
        client.close()
        engine.dispose()


def test_unknown_installation_and_unsupported_events_do_not_write() -> None:
    engine, client = _make_app()
    try:
        _seed_installation(engine, "one", 42)
        cases = [
            ("installation", {"action": "deleted", "installation": {"id": 999}}),
            ("installation", {"action": "created", "installation": {"id": 42}}),
            ("ping", {"zen": "Keep it logically awesome."}),
            ("push", {"ref": "refs/heads/main"}),
        ]
        for event, payload in cases:
            body = json.dumps(payload).encode()
            headers = {
                "x-github-event": event,
                "x-github-delivery": str(uuid4()),
                "x-hub-signature-256": _sign(b"test-secret", body),
            }
            response = client.post("/api/github/webhook", content=body, headers=headers)
            assert response.status_code == 200
            assert response.json() == {"accepted": False}
        _assert_no_deliveries(engine)
        with Session(engine) as db:
            assert db.scalar(select(Installation)).revoked_at is None
    finally:
        client.close()
        engine.dispose()


def test_duplicate_delivery_is_global_across_installations() -> None:
    engine, client = _make_app()
    try:
        _, first_id = _seed_installation(engine, "one", 42)
        _seed_installation(engine, "two", 43)
        delivery_id = str(uuid4())
        body_one = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
        body_two = json.dumps({"action": "deleted", "installation": {"id": 43}}).encode()
        first = client.post(
            "/api/github/webhook",
            content=body_one,
            headers={
                "x-github-event": "installation",
                "x-github-delivery": delivery_id,
                "x-hub-signature-256": _sign(b"test-secret", body_one),
            },
        )
        second = client.post(
            "/api/github/webhook",
            content=body_two,
            headers={
                "x-github-event": "installation",
                "x-github-delivery": delivery_id,
                "x-hub-signature-256": _sign(b"test-secret", body_two),
            },
        )
        assert first.json() == {"accepted": True}
        assert second.json() == {"accepted": False}
        with Session(engine) as db:
            inst_one = db.scalar(select(Installation).where(Installation.external_id == 42))
            inst_two = db.scalar(select(Installation).where(Installation.external_id == 43))
            rows = db.scalars(select(Delivery)).all()
            assert inst_one is not None and inst_one.revoked_at is not None
            assert inst_two is not None and inst_two.revoked_at is None
            assert len(rows) == 1
            assert rows[0].installation_id == first_id
            assert rows[0].delivery_id == UUID(delivery_id)
    finally:
        client.close()
        engine.dispose()


def test_new_delivery_for_already_revoked_installation_preserves_timestamp() -> None:
    from datetime import UTC, datetime

    original = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    engine, client = _make_app()
    try:
        _seed_installation(engine, "one", 42, revoked_at=original)
        delivery_id = str(uuid4())
        body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
        response = client.post(
            "/api/github/webhook",
            content=body,
            headers={
                "x-github-event": "installation",
                "x-github-delivery": delivery_id,
                "x-hub-signature-256": _sign(b"test-secret", body),
            },
        )
        assert response.status_code == 200
        assert response.json() == {"accepted": True}
        with Session(engine) as db:
            inst = db.scalar(select(Installation).where(Installation.external_id == 42))
            assert inst is not None and inst.revoked_at is not None
            assert inst.revoked_at.replace(tzinfo=UTC) == original
            deliveries = db.scalars(select(Delivery)).all()
            assert len(deliveries) == 1
            assert deliveries[0].delivery_id == UUID(delivery_id)
    finally:
        client.close()
        engine.dispose()


def test_error_during_revoke_rolls_back_delivery_and_redacts_response(monkeypatch) -> None:
    import cloudpilot.github_webhook as webhook

    def boom(*_args, **_kwargs) -> bool:
        raise RuntimeError("sensitive-token-leak")

    monkeypatch.setattr(webhook, "revoke_installation", boom)
    engine, client = _make_app()
    try:
        _seed_installation(engine, "one", 42)
        body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
        response = client.post(
            "/api/github/webhook",
            content=body,
            headers={
                "x-github-event": "installation",
                "x-github-delivery": str(uuid4()),
                "x-hub-signature-256": _sign(b"test-secret", body),
            },
        )
        assert response.status_code == 500
        assert "sensitive-token-leak" not in response.text
        assert "Traceback" not in response.text
        assert "test-secret" not in response.text
        _assert_no_deliveries(engine)
        with Session(engine) as db:
            assert db.scalar(select(Installation)).revoked_at is None
    finally:
        client.close()
        engine.dispose()


def test_commit_failure_rolls_back_delivery_and_revocation(monkeypatch) -> None:
    engine, client = _make_app()
    try:
        _seed_installation(engine, "one", 42)
        real_commit = Session.commit
        committed_calls = 0

        def fail_commit(self: Session) -> None:
            nonlocal committed_calls
            committed_calls += 1
            # Verify both delivery and revocation are pending in the transaction
            # before commit fails (i.e., neither was released/committed early).
            assert self.scalar(select(Delivery)) is not None
            inst = self.scalar(select(Installation).where(Installation.external_id == 42))
            assert inst is not None and inst.revoked_at is not None
            raise RuntimeError("commit-secret-failure")

        monkeypatch.setattr(Session, "commit", fail_commit)
        body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
        response = client.post(
            "/api/github/webhook",
            content=body,
            headers={
                "x-github-event": "installation",
                "x-github-delivery": str(uuid4()),
                "x-hub-signature-256": _sign(b"test-secret", body),
            },
        )
        monkeypatch.setattr(Session, "commit", real_commit)
        assert committed_calls == 1
        assert response.status_code == 500
        assert "commit-secret-failure" not in response.text
        assert "Traceback" not in response.text
        assert "test-secret" not in response.text
        _assert_no_deliveries(engine)
        with Session(engine) as db:
            assert db.scalar(select(Installation)).revoked_at is None
    finally:
        client.close()
        engine.dispose()


def test_main_webhook_is_mounted_and_unconfigured_fails_closed(monkeypatch) -> None:
    from cloudpilot.main import app

    monkeypatch.setattr(
        app.state,
        "settings",
        SimpleNamespace(github_webhook_secret=SecretStr("")),
        raising=False,
    )
    client = TestClient(app)
    response = client.post("/api/github/webhook", content=b"{}")
    client.close()
    assert response.status_code == 503
