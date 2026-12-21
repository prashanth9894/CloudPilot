from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from cloudpilot.auth.routes import SESSION
from cloudpilot.auth.service import csrf_token
from cloudpilot.auth.store import LIFETIME, digest
from cloudpilot.models import (
    AuditEvent,
    AuthSession,
    Deployment,
    Environment,
    Identity,
    Installation,
    Membership,
    Organization,
    Project,
    User,
    Variable,
)
from cloudpilot.operations import router

BASE_URL = "https://testserver"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "JSON"


class _FakePipe:
    def __enter__(self) -> "_FakePipe":
        return self

    def __exit__(self, *_args: object) -> None:
        pass

    def incr(self, _k: str) -> None:
        pass

    def expire(self, _k: str, _t: int) -> None:
        pass

    def execute(self) -> tuple[int, bool]:
        return 1, True


class _FakeRedis:
    def pipeline(self) -> _FakePipe:
        return _FakePipe()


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
        Installation.__table__,
        Project.__table__,
        Environment.__table__,
        Deployment.__table__,
        Variable.__table__,
    ):
        table.create(engine)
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


def _seed_org_state(engine: Engine, slug: str, role: str) -> tuple[UUID, UUID, str]:
    now = datetime.now(UTC)
    token = f"ops-{uuid4().hex}"
    with Session(engine) as db:
        user = User(email=f"{slug}@example.test", display_name=slug)
        db.add(user)
        db.flush()
        ident = Identity(user_id=user.id, issuer="https://ex", subject=slug, email=user.email)
        db.add(ident)
        db.flush()
        db.add(
            AuthSession(
                identity_id=ident.id,
                handle_digest=digest(token),
                last_seen=now,
                expires_at=now + LIFETIME,
            )
        )
        org = Organization(name=slug.title(), slug=slug)
        db.add(org)
        db.flush()
        db.add(Membership(organization_id=org.id, user_id=user.id, role=role))
        db.add(Installation(organization_id=org.id, external_id=int(uuid4().int % 100000) + 1))
        project = Project(organization_id=org.id, slug="web")
        db.add(project)
        db.flush()
        prod = Environment(project_id=project.id, name="prod", kind="production")
        expired_prev = Environment(
            project_id=project.id,
            name="pr-1",
            kind="preview",
            expires_at=now - timedelta(hours=2),
        )
        db.add_all([prod, expired_prev])
        db.flush()
        db.add(
            Deployment(
                environment_id=prod.id,
                request_key=uuid4(),
                commit_sha="abcdef1",
                status="successful",
                finished_at=now,
            )
        )
        db.add(
            AuditEvent(
                actor_id=user.id,
                action="project.created",
                target_id=project.id,
                request_id=uuid4().hex,
            )
        )
        db.commit()
        return org.id, expired_prev.id, token


def test_operations_summary_notifications_cleanup_and_audit(
    env: tuple[Engine, TestClient],
) -> None:
    engine, client = env
    org_a, expired_id, owner_token = _seed_org_state(engine, "ops-a", "owner")
    org_b, _, viewer_token = _seed_org_state(engine, "ops-b", "viewer")

    client.cookies.set(SESSION, owner_token)
    summary = client.get(f"/api/v1/organizations/{org_a}/summary")
    assert summary.status_code == 200
    assert summary.json() == {
        "organization_id": str(org_a),
        "github_connected": True,
        "projects_active": 1,
        "projects_archived": 0,
        "environments_production": 1,
        "environments_preview": 1,
        "previews_expired": 1,
        "deployments_by_status": {"successful": 1},
    }

    notifications = client.get(f"/api/v1/organizations/{org_a}/notifications")
    assert notifications.status_code == 200
    assert len(notifications.json()) == 1
    assert notifications.json()[0]["status"] == "successful"

    audit = client.get(f"/api/v1/organizations/{org_a}/audit")
    assert audit.status_code == 200
    assert audit.json()[0]["action"] == "project.created"

    headers = {"origin": BASE_URL, "x-csrf-token": csrf_token(owner_token)}
    cleanup = client.post(f"/api/v1/organizations/{org_a}/previews/cleanup", headers=headers)
    assert cleanup.status_code == 200
    assert cleanup.json() == {
        "expired_count": 1,
        "expired_environment_ids": [str(expired_id)],
    }

    # Outsider cannot read org B
    assert client.get(f"/api/v1/organizations/{org_b}/summary").status_code == 404

    # Viewer can read summary/notifications but NOT audit or cleanup
    client.cookies.set(SESSION, viewer_token)
    assert client.get(f"/api/v1/organizations/{org_b}/summary").status_code == 200
    assert client.get(f"/api/v1/organizations/{org_b}/audit").status_code == 403
    assert (
        client.post(
            f"/api/v1/organizations/{org_b}/previews/cleanup",
            headers={"origin": BASE_URL, "x-csrf-token": csrf_token(viewer_token)},
        ).status_code
        == 403
    )
