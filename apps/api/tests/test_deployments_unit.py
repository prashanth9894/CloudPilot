from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from cloudpilot.auth.routes import SESSION
from cloudpilot.auth.service import csrf_token
from cloudpilot.auth.store import LIFETIME, digest
from cloudpilot.deployments import router
from cloudpilot.models import (
    AuditEvent,
    AuthSession,
    Deployment,
    Environment,
    Identity,
    Membership,
    Organization,
    Project,
    ReleaseEvent,
    User,
)
from cloudpilot.rehearsal import advance_rehearsals

BASE_URL = "https://testserver"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "JSON"


class _FakePipeline:
    def __init__(self, store: dict[str, int]) -> None:
        self._store = store
        self._last_key = ""

    def __enter__(self) -> "_FakePipeline":
        return self

    def __exit__(self, *_args: object) -> None:
        pass

    def incr(self, key: str) -> None:
        self._last_key = key
        self._store[key] = self._store.get(key, 0) + 1

    def expire(self, _key: str, _ttl: int) -> None:
        pass

    def execute(self) -> tuple[int, bool]:
        return self._store[self._last_key], True


class _FakeRedis:
    def __init__(self) -> None:
        self._store: dict[str, int] = {}

    def pipeline(self) -> _FakePipeline:
        return _FakePipeline(self._store)


@pytest.fixture
def env() -> Iterator[tuple[Engine, TestClient]]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in (
        User.__table__,
        Organization.__table__,
        Membership.__table__,
        Identity.__table__,
        AuthSession.__table__,
        AuditEvent.__table__,
        Project.__table__,
        Environment.__table__,
        Deployment.__table__,
        ReleaseEvent.__table__,
    ):
        table.create(engine)
    # SQLAlchemy ignores postgresql_where on SQLite; recreate as a SQLite partial index.
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP INDEX IF EXISTS one_production_per_project")
        conn.exec_driver_sql(
            "CREATE UNIQUE INDEX one_production_per_project ON environments (project_id) "
            "WHERE kind = 'production'"
        )
    app = FastAPI()
    app.state.engine = engine
    app.state.redis = _FakeRedis()
    app.state.settings = SimpleNamespace(web_origin=BASE_URL)

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid4().hex
        return await call_next(request)

    app.include_router(router)
    client = TestClient(app, base_url=BASE_URL)
    try:
        yield engine, client
    finally:
        client.close()
        engine.dispose()


def _seed(engine: Engine, role: str, *, archived: bool = False) -> tuple[UUID, UUID, str]:
    now = datetime.now(UTC)
    token = f"dep-{uuid4().hex}"
    with Session(engine) as db:
        user = User(email=f"{uuid4().hex}@example.test", display_name="User")
        db.add(user)
        db.flush()
        identity = Identity(
            user_id=user.id,
            issuer="https://accounts.example.test",
            subject=uuid4().hex,
            email=user.email,
        )
        db.add(identity)
        db.flush()
        db.add(
            AuthSession(
                identity_id=identity.id,
                handle_digest=digest(token),
                last_seen=now,
                expires_at=now + LIFETIME,
            )
        )
        org = Organization(name="Org", slug=uuid4().hex[:12])
        db.add(org)
        db.flush()
        db.add(Membership(organization_id=org.id, user_id=user.id, role=role))
        project = Project(
            organization_id=org.id,
            slug="app",
            archived_at=now if archived else None,
        )
        db.add(project)
        db.commit()
        return org.id, project.id, token


def _headers(token: str) -> dict[str, str]:
    return {"origin": BASE_URL, "x-csrf-token": csrf_token(token)}


def test_environment_creation_constraints_and_archived_block(
    env: tuple[Engine, TestClient],
) -> None:
    engine, client = env
    org_id, project_id, token = _seed(engine, "owner")
    base = f"/api/v1/organizations/{org_id}/projects/{project_id}/environments"
    client.cookies.set(SESSION, token)
    headers = _headers(token)

    prod = client.post(base, json={"name": "prod", "kind": "production"}, headers=headers)
    assert prod.status_code == 201
    # Only one production environment per project
    assert (
        client.post(base, json={"name": "prod2", "kind": "production"}, headers=headers).status_code
        == 409
    )
    # Production cannot expire
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    assert (
        client.post(
            base,
            json={"name": "prod3", "kind": "production", "expires_at": future},
            headers=headers,
        ).status_code
        == 422
    )
    # Preview with past expiry rejected
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert (
        client.post(
            base, json={"name": "pr-1", "kind": "preview", "expires_at": past}, headers=headers
        ).status_code
        == 422
    )
    # Valid preview succeeds
    prev = client.post(
        base, json={"name": "pr-1", "kind": "preview", "expires_at": future}, headers=headers
    )
    assert prev.status_code == 201
    assert len(client.get(base).json()) == 2

    # Archived project blocks environment creation
    arch_org, arch_proj, arch_token = _seed(engine, "owner", archived=True)
    client.cookies.set(SESSION, arch_token)
    assert (
        client.post(
            f"/api/v1/organizations/{arch_org}/projects/{arch_proj}/environments",
            json={"name": "prod", "kind": "production"},
            headers=_headers(arch_token),
        ).status_code
        == 409
    )


def test_deployment_rbac_idempotency_cancel_and_rollback(
    env: tuple[Engine, TestClient],
) -> None:
    engine, client = env
    org_id, project_id, owner_token = _seed(engine, "owner")
    base = f"/api/v1/organizations/{org_id}/projects/{project_id}/environments"
    client.cookies.set(SESSION, owner_token)
    prod_id = client.post(
        base, json={"name": "prod", "kind": "production"}, headers=_headers(owner_token)
    ).json()["id"]
    prev_id = client.post(
        base, json={"name": "pr-1", "kind": "preview"}, headers=_headers(owner_token)
    ).json()["id"]

    # Add a developer member to verify preview vs production permissions
    dev_token = f"dev-{uuid4().hex}"
    with Session(engine) as db:
        now = datetime.now(UTC)
        dev = User(email="dev@example.test", display_name="Dev")
        db.add(dev)
        db.flush()
        ident = Identity(
            user_id=dev.id,
            issuer="https://accounts.example.test",
            subject=uuid4().hex,
            email=dev.email,
        )
        db.add(ident)
        db.flush()
        db.add(
            AuthSession(
                identity_id=ident.id,
                handle_digest=digest(dev_token),
                last_seen=now,
                expires_at=now + LIFETIME,
            )
        )
        db.add(Membership(organization_id=org_id, user_id=dev.id, role="developer"))
        db.commit()

    # Developer can deploy preview but NOT production
    client.cookies.set(SESSION, dev_token)
    req_key = str(uuid4())
    prod_deploy = client.post(
        f"{base}/{prod_id}/deployments",
        json={"request_key": req_key, "commit_sha": "abcdef1"},
        headers=_headers(dev_token),
    )
    assert prod_deploy.status_code == 403

    first = client.post(
        f"{base}/{prev_id}/deployments",
        json={"request_key": req_key, "commit_sha": "ABCDEF1", "branch": "feat/login"},
        headers=_headers(dev_token),
    )
    assert first.status_code == 201
    dep_id = first.json()["id"]
    assert first.json()["commit_sha"] == "abcdef1"
    assert first.json()["rehearsal"] is True

    # Idempotent retry returns 200 and same deployment ID
    retry = client.post(
        f"{base}/{prev_id}/deployments",
        json={"request_key": req_key, "commit_sha": "abcdef1", "branch": "feat/login"},
        headers=_headers(dev_token),
    )
    assert retry.status_code == 200
    assert retry.json()["id"] == dep_id

    # Cancel active deployment succeeds; second cancel conflicts
    cancelled = client.post(
        f"{base}/{prev_id}/deployments/{dep_id}/cancel", headers=_headers(dev_token)
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert (
        client.post(
            f"{base}/{prev_id}/deployments/{dep_id}/cancel", headers=_headers(dev_token)
        ).status_code
        == 409
    )

    # Cannot rollback a cancelled deployment
    assert (
        client.post(
            f"{base}/{prev_id}/deployments/{dep_id}/rollback",
            json={"request_key": str(uuid4())},
            headers=_headers(dev_token),
        ).status_code
        == 409
    )

    # Owner rehearses a promotion and rolls it back.
    client.cookies.set(SESSION, owner_token)
    good = client.post(
        f"{base}/{prod_id}/deployments",
        json={"request_key": str(uuid4()), "commit_sha": "1234567890abcdef"},
        headers=_headers(owner_token),
    )
    assert good.status_code == 201
    good_id = good.json()["id"]
    with Session(engine) as db:
        for status in (
            "analyzing",
            "building",
            "scanning",
            "pushing",
            "deploying",
            "verifying",
            "successful",
        ):
            assert advance_rehearsals(db) == 1
            db.commit()
            assert db.get_one(Deployment, UUID(good_id)).status == status
        assert db.get_one(Deployment, UUID(dep_id)).status == "cancelled"
        assert advance_rehearsals(db) == 0

    rb_key = str(uuid4())
    rb = client.post(
        f"{base}/{prod_id}/deployments/{good_id}/rollback",
        json={"request_key": rb_key},
        headers=_headers(owner_token),
    )
    assert rb.status_code == 201
    assert rb.json()["operation"] == "rollback"
    assert rb.json()["source_id"] == good_id
    assert rb.json()["image_digest"] == f"rehearsal:{good_id}"

    # Idempotent rollback retry
    rb_retry = client.post(
        f"{base}/{prod_id}/deployments/{good_id}/rollback",
        json={"request_key": rb_key},
        headers=_headers(owner_token),
    )
    assert rb_retry.status_code == 200
    assert rb_retry.json()["id"] == rb.json()["id"]

    # Release events recorded
    events = client.get(f"{base}/{prod_id}/deployments/{rb.json()['id']}/events")
    assert events.status_code == 200
    assert len(events.json()) == 1
    with Session(engine) as db:
        for _ in range(3):
            assert advance_rehearsals(db) == 1
            db.commit()
        result = db.get_one(Deployment, UUID(rb.json()["id"]))
        assert result.status == "successful" and result.finished_at
        assert result.image_digest == f"rehearsal:{good_id}"

    # Expired preview rejects new deployments
    with Session(engine) as db:
        preview = db.get_one(Environment, UUID(prev_id))
        preview.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        expired = Deployment(
            environment_id=preview.id, request_key=uuid4(), commit_sha="deadbeef", rehearsal=True
        )
        real = Deployment(
            environment_id=preview.id, request_key=uuid4(), commit_sha="deadbeef", rehearsal=False
        )
        db.add_all([expired, real])
        db.commit()
        assert advance_rehearsals(db) == 1
        db.commit()
        assert expired.status == "failed" and expired.finished_at
        assert real.status == "queued"
    assert (
        client.post(
            f"{base}/{prev_id}/deployments",
            json={"request_key": str(uuid4()), "commit_sha": "deadbeef"},
            headers=_headers(owner_token),
        ).status_code
        == 409
    )

    with Session(engine) as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
        assert {
            "environment.created",
            "deployment.queued",
            "deployment.cancelled",
            "deployment.rollback_queued",
        }.issubset(actions)
