from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from cryptography.exceptions import InvalidTag
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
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
    Environment,
    Identity,
    Membership,
    Organization,
    Project,
    User,
    Variable,
)
from cloudpilot.variables import MASKED_VALUE, decrypt_value, encrypt_value, router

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
def env() -> Iterator[tuple[Engine, TestClient, FastAPI]]:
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
        Variable.__table__,
    ):
        table.create(engine)
    app = FastAPI()
    app.state.engine = engine
    app.state.redis = _FakeRedis()
    app.state.settings = SimpleNamespace(
        web_origin=BASE_URL, variable_key=SecretStr("local-test-variable-key-material")
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid4().hex
        return await call_next(request)

    app.include_router(router)
    client = TestClient(app, base_url=BASE_URL)
    try:
        yield engine, client, app
    finally:
        client.close()
        engine.dispose()


def _seed(engine: Engine, role: str, *, archived: bool = False) -> tuple[UUID, UUID, UUID, str]:
    now = datetime.now(UTC)
    token = f"var-{uuid4().hex}"
    with Session(engine) as db:
        user = User(email=f"{uuid4().hex}@example.test", display_name="User")
        db.add(user)
        db.flush()
        ident = Identity(
            user_id=user.id,
            issuer="https://accounts.example.test",
            subject=uuid4().hex,
            email=user.email,
        )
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
        org = Organization(name="Org", slug=uuid4().hex[:12])
        db.add(org)
        db.flush()
        db.add(Membership(organization_id=org.id, user_id=user.id, role=role))
        project = Project(organization_id=org.id, slug="app", archived_at=now if archived else None)
        db.add(project)
        db.flush()
        environment = Environment(project_id=project.id, name="prod", kind="production")
        db.add(environment)
        db.commit()
        return org.id, project.id, environment.id, token


def _headers(token: str) -> dict[str, str]:
    return {"origin": BASE_URL, "x-csrf-token": csrf_token(token)}


def test_variables_encrypt_mask_rotate_delete_and_audit(
    env: tuple[Engine, TestClient, FastAPI],
) -> None:
    engine, client, app = env
    org_id, project_id, env_id, token = _seed(engine, "owner")
    base = f"/api/v1/organizations/{org_id}/projects/{project_id}/environments/{env_id}/variables"
    client.cookies.set(SESSION, token)
    headers = _headers(token)

    secret = "super-sensitive-db-password"
    put_resp = client.put(f"{base}/DATABASE_URL", json={"value": secret}, headers=headers)
    assert put_resp.status_code == 200
    assert put_resp.json()["name"] == "DATABASE_URL"
    assert put_resp.json()["masked"] == MASKED_VALUE
    assert secret not in put_resp.text

    listed = client.get(base)
    assert listed.status_code == 200
    assert secret not in listed.text
    assert listed.json()[0]["masked"] == MASKED_VALUE

    with Session(engine) as db:
        row = db.scalar(select(Variable).where(Variable.name == "DATABASE_URL"))
        assert row is not None
        assert secret.encode() not in row.ciphertext
        first_blob = row.ciphertext

    # Rotation updates ciphertext cleanly
    rotated = "rotated-secret-value"
    assert (
        client.put(f"{base}/DATABASE_URL", json={"value": rotated}, headers=headers).status_code
        == 200
    )
    with Session(engine) as db:
        row = db.scalar(select(Variable).where(Variable.name == "DATABASE_URL"))
        assert row is not None
        assert row.ciphertext != first_blob
        assert rotated.encode() not in row.ciphertext
        audit_actions = list(db.scalars(select(AuditEvent.action)).all())
        assert audit_actions == ["variable.rotated", "variable.rotated"]

    # Delete removes variable
    assert client.delete(f"{base}/DATABASE_URL", headers=headers).status_code == 204
    assert client.delete(f"{base}/DATABASE_URL", headers=headers).status_code == 404
    assert client.get(base).json() == []

    # Missing encryption key fails closed with 503
    app.state.settings.variable_key = SecretStr("   ")
    assert client.put(f"{base}/API_KEY", json={"value": "abc"}, headers=headers).status_code == 503


def test_variables_rbac_and_archived_project_blocked(
    env: tuple[Engine, TestClient, FastAPI],
) -> None:
    engine, client, _ = env
    for role in ("viewer", "developer"):
        org_id, project_id, env_id, token = _seed(engine, role)
        base = (
            f"/api/v1/organizations/{org_id}/projects/{project_id}/environments/{env_id}/variables"
        )
        client.cookies.set(SESSION, token)
        assert client.get(base).status_code == 403
        assert (
            client.put(f"{base}/TOKEN", json={"value": "abc"}, headers=_headers(token)).status_code
            == 403
        )

    arch_org, arch_proj, arch_env, arch_token = _seed(engine, "admin", archived=True)
    client.cookies.set(SESSION, arch_token)
    arch_base = (
        f"/api/v1/organizations/{arch_org}/projects/{arch_proj}/environments/{arch_env}/variables"
    )
    assert (
        client.put(
            f"{arch_base}/TOKEN", json={"value": "abc"}, headers=_headers(arch_token)
        ).status_code
        == 409
    )


def test_aes_gcm_aad_prevents_cross_environment_transplant() -> None:
    key = b"k" * 32
    org_a, env_a, env_b = uuid4(), uuid4(), uuid4()
    blob = encrypt_value(key, org_a, env_a, "API_KEY", "secret-123")
    assert decrypt_value(key, org_a, env_a, "API_KEY", blob) == "secret-123"
    with pytest.raises(InvalidTag):
        decrypt_value(key, org_a, env_b, "API_KEY", blob)
    with pytest.raises(InvalidTag):
        decrypt_value(key, org_a, env_a, "OTHER_KEY", blob)
