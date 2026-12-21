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
from cloudpilot.models import (
    AuditEvent,
    AuthSession,
    Identity,
    Membership,
    Organization,
    Project,
    User,
)
from cloudpilot.projects import router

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
    ):
        table.create(engine)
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


def _seed_user(engine: Engine, email: str) -> tuple[UUID, str]:
    now = datetime.now(UTC)
    token = f"proj-{uuid4().hex}"
    with Session(engine) as db:
        user = User(email=email, display_name=email.split("@")[0])
        db.add(user)
        db.flush()
        identity = Identity(
            user_id=user.id,
            issuer="https://accounts.example.test",
            subject=uuid4().hex,
            email=email,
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
        db.commit()
        return user.id, token


def _seed_org(engine: Engine, slug: str, members: list[tuple[UUID, str]]) -> UUID:
    with Session(engine) as db:
        org = Organization(name=slug.title(), slug=slug)
        db.add(org)
        db.flush()
        for user_id, role in members:
            db.add(Membership(organization_id=org.id, user_id=user_id, role=role))
        db.commit()
        return org.id


def _auth_headers(token: str, origin_url: str = BASE_URL) -> dict[str, str]:
    return {"origin": origin_url, "x-csrf-token": csrf_token(token)}


def test_projects_auth_origin_csrf_and_tenant_isolation(
    env: tuple[Engine, TestClient],
) -> None:
    engine, client = env
    alice_id, alice_token = _seed_user(engine, "alice@example.test")
    bob_id, bob_token = _seed_user(engine, "bob@example.test")
    org_a = _seed_org(engine, "org-a", [(alice_id, "owner")])
    org_b = _seed_org(engine, "org-b", [(bob_id, "owner")])

    url_a = f"/api/v1/organizations/{org_a}/projects"
    url_b = f"/api/v1/organizations/{org_b}/projects"

    assert client.get(url_a).status_code == 401
    assert client.post(url_a, json={"slug": "web"}).status_code == 403  # missing Origin

    client.cookies.set(SESSION, alice_token)
    assert client.post(url_a, json={"slug": "web"}, headers={"origin": BASE_URL}).status_code == 403
    assert (
        client.post(
            url_a,
            json={"slug": "web"},
            headers=_auth_headers(alice_token, "https://evil.example"),
        ).status_code
        == 403
    )

    created = client.post(
        url_a,
        json={"slug": "web", "config": {"NODE_ENV": "production"}},
        headers=_auth_headers(alice_token),
    )
    assert created.status_code == 201
    project_a_id = created.json()["id"]

    # Bob cannot list, create, update, or archive Alice's org/project
    client.cookies.set(SESSION, bob_token)
    assert client.get(url_a).status_code == 404
    assert (
        client.post(url_a, json={"slug": "other"}, headers=_auth_headers(bob_token)).status_code
        == 404
    )
    assert (
        client.patch(
            f"{url_a}/{project_a_id}",
            json={"slug": "hijack"},
            headers=_auth_headers(bob_token),
        ).status_code
        == 404
    )
    # Foreign project_id under Bob's own org is also 404
    assert (
        client.patch(
            f"{url_b}/{project_a_id}",
            json={"slug": "hijack"},
            headers=_auth_headers(bob_token),
        ).status_code
        == 404
    )
    assert (
        client.post(f"{url_b}/{project_a_id}/archive", headers=_auth_headers(bob_token)).status_code
        == 404
    )

    # Same slug is allowed in a separate organization
    bob_created = client.post(url_b, json={"slug": "web"}, headers=_auth_headers(bob_token))
    assert bob_created.status_code == 201


@pytest.mark.parametrize("role", ["viewer", "developer", "admin", "owner"])
def test_projects_role_matrix(env: tuple[Engine, TestClient], role: str) -> None:
    engine, client = env
    user_id, token = _seed_user(engine, f"{role}@example.test")
    org_id = _seed_org(engine, f"role-{role}", [(user_id, role)])
    base = f"/api/v1/organizations/{org_id}/projects"
    client.cookies.set(SESSION, token)

    assert client.get(base).status_code == 200
    resp = client.post(base, json={"slug": "svc"}, headers=_auth_headers(token))
    if role in ("viewer", "developer"):
        assert resp.status_code == 403
    else:
        assert resp.status_code == 201


def test_project_lifecycle_archive_and_audit(env: tuple[Engine, TestClient]) -> None:
    engine, client = env
    old_seen = datetime.now(UTC) - timedelta(minutes=10)
    user_id, token = _seed_user(engine, "owner@example.test")
    with Session(engine) as db:
        db.query(AuthSession).one().last_seen = old_seen
        db.commit()
    org_id = _seed_org(engine, "studio", [(user_id, "owner")])
    base = f"/api/v1/organizations/{org_id}/projects"
    headers = _auth_headers(token)
    client.cookies.set(SESSION, token)

    created = client.post(
        base, json={"slug": "api-svc", "config": {"PORT": "8000"}}, headers=headers
    )
    assert created.status_code == 201
    project_id = created.json()["id"]

    # Duplicate slug rejected
    assert client.post(base, json={"slug": "api-svc"}, headers=headers).status_code == 409

    # Validation errors rejected
    for bad in (
        {"slug": "Bad_Slug"},
        {"slug": "ok", "config": {"bad key": "val"}},
        {"slug": "ok", "config": {"KEY": "line\nbreak"}},
        {"slug": "ok", "extra": "nope"},
    ):
        assert client.post(base, json=bad, headers=headers).status_code == 422

    # Empty patch rejected
    assert client.patch(f"{base}/{project_id}", json={}, headers=headers).status_code == 422

    # Update succeeds
    updated = client.patch(
        f"{base}/{project_id}",
        json={"slug": "api-v2", "config": {"PORT": "8080"}},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["slug"] == "api-v2"
    assert updated.json()["config"] == {"PORT": "8080"}

    # Archive succeeds once, then rejects repeats and edits
    archived = client.post(f"{base}/{project_id}/archive", headers=headers)
    assert archived.status_code == 200
    archived_at = archived.json()["archived_at"]
    assert archived_at is not None

    assert client.post(f"{base}/{project_id}/archive", headers=headers).status_code == 409
    assert (
        client.patch(f"{base}/{project_id}", json={"slug": "api-v3"}, headers=headers).status_code
        == 409
    )

    with Session(engine) as db:
        project = db.get_one(Project, UUID(project_id))
        assert project.archived_at is not None
        assert project.slug == "api-v2"
        actions = list(
            db.scalars(
                select(AuditEvent.action).where(AuditEvent.target_id == UUID(project_id))
            ).all()
        )
        assert actions == ["project.created", "project.updated", "project.archived"]
        assert db.query(AuthSession).one().last_seen.replace(tzinfo=UTC) > old_seen
