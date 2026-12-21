import base64
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from cloudpilot.auth.routes import SESSION
from cloudpilot.auth.service import csrf_token
from cloudpilot.auth.store import LIFETIME, digest
from cloudpilot.config import Settings
from cloudpilot.github_app import (
    GitHubAppClient,
    GitHubAppError,
    ManifestSnapshot,
    create_app_jwt,
    is_github_app_configured,
)
from cloudpilot.github_catalog import manifest_provider
from cloudpilot.github_catalog import router as catalog_router
from cloudpilot.models import (
    AuditEvent,
    AuthSession,
    Identity,
    Installation,
    Membership,
    Organization,
    Project,
    User,
)
from cloudpilot.projects import router as projects_router

BASE_URL = "https://testserver"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "JSON"


def _make_rsa_pem() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    pub = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return priv, pub


class _FakePipeline:
    def __init__(self, store: dict[str, int]) -> None:
        self._store = store
        self._last = ""

    def __enter__(self) -> "_FakePipeline":
        return self

    def __exit__(self, *_args: object) -> None:
        pass

    def incr(self, key: str) -> None:
        self._last = key
        self._store[key] = self._store.get(key, 0) + 1

    def expire(self, _key: str, _ttl: int) -> None:
        pass

    def execute(self) -> tuple[int, bool]:
        return self._store[self._last], True


class _FakeRedis:
    def __init__(self) -> None:
        self._store: dict[str, int] = {}

    def pipeline(self) -> _FakePipeline:
        return _FakePipeline(self._store)


def test_app_jwt_and_configured_check() -> None:
    priv, pub = _make_rsa_pem()
    now = datetime.now(UTC)
    token = create_app_jwt("12345", priv, now=now)
    claims = jwt.decode(token, pub, algorithms=["RS256"])
    assert claims["iss"] == "12345"
    assert claims["exp"] - claims["iat"] == 600

    # Escaped \n PEM format (as commonly placed in .env) signs identically
    escaped_priv = priv.replace("\n", "\\n")
    escaped_token = create_app_jwt("12345", escaped_priv, now=now)
    assert jwt.decode(escaped_token, pub, algorithms=["RS256"])["iss"] == "12345"

    with pytest.raises(GitHubAppError):
        create_app_jwt("12345", "not-a-pem")

    empty = Settings(postgres_password=SecretStr("x"))
    assert not is_github_app_configured(empty)
    configured = Settings(
        postgres_password=SecretStr("x"),
        github_app_id="12345",
        github_private_key=SecretStr(priv),
    )
    assert is_github_app_configured(configured)


def test_github_client_lists_repos_branches_and_manifest() -> None:
    priv, _ = _make_rsa_pem()
    session = Mock()
    pkg = json.dumps({"dependencies": {"fastapi": "1"}, "scripts": {"start": "node app.js"}})
    encoded = base64.b64encode(pkg.encode()).decode()

    token_resp = Mock(status_code=201, json=lambda: {"token": "ghs_secret_install_token"})
    repos_resp = Mock(
        status_code=200,
        content=b"{}",
        headers={"Link": '<https://api.github.com/installation/repositories?page=2>; rel="next"'},
        json=lambda: {
            "repositories": [
                {
                    "id": 42,
                    "name": "web",
                    "full_name": "acme/web",
                    "private": True,
                    "archived": False,
                    "default_branch": "main",
                }
            ]
        },
    )
    repo_check_resp = Mock(
        status_code=200,
        content=b"{}",
        headers={},
        json=lambda: {"id": 42, "full_name": "acme/web"},
    )
    branches_resp = Mock(
        status_code=200,
        content=b"[]",
        headers={},
        json=lambda: [{"name": "main", "protected": True}],
    )
    manifest_resp = Mock(
        status_code=200,
        content=b"{}",
        headers={},
        json=lambda: {
            "type": "file",
            "size": len(pkg),
            "encoding": "base64",
            "content": encoded,
        },
    )
    session.post.return_value = token_resp
    client = GitHubAppClient("12345", priv, session=session)

    session.get.return_value = repos_resp
    page = client.list_repositories(99)
    assert page.next_cursor == "2"
    assert page.repositories[0].full_name == "acme/web"

    session.get.side_effect = [repo_check_resp, branches_resp]
    branches = client.list_branches(99, 42)
    assert branches.branches[0].name == "main"

    session.get.side_effect = [repo_check_resp, manifest_resp]
    snapshot = client.fetch_manifest(99, 42, "main", "package.json")
    assert snapshot.filename == "package.json"
    assert "fastapi" in snapshot.content

    with pytest.raises(GitHubAppError):
        client.fetch_manifest(99, 42, "../bad", "package.json")
    with pytest.raises(GitHubAppError):
        client.fetch_manifest(99, 42, "main", ".env")  # type: ignore[arg-type]

    # Token failure is sanitized
    session.post.return_value = Mock(status_code=401, text="secret-token")
    with pytest.raises(GitHubAppError) as err:
        client.list_repositories(99)
    assert "secret-token" not in str(err.value)


def test_github_client_error_and_boundary_branches() -> None:
    import requests

    from cloudpilot.github_app import MAX_MANIFEST_BYTES, MAX_RESPONSE_BYTES

    priv, _ = _make_rsa_pem()
    session = Mock()
    client = GitHubAppClient("12345", priv, session=session)

    # Network error during token exchange
    session.post.side_effect = requests.RequestException("boom")
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)
    session.post.side_effect = None

    # Invalid JSON token response & missing token field
    session.post.return_value = Mock(status_code=201, json=Mock(side_effect=ValueError))
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)
    session.post.return_value = Mock(status_code=201, json=lambda: {"token": ""})
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)

    # Invalid cursor rejected before HTTP call
    with pytest.raises(GitHubAppError):
        client.list_repositories(99, cursor="not-a-page")
    with pytest.raises(GitHubAppError):
        client.list_repositories(99, cursor="0")

    session.post.return_value = Mock(status_code=201, json=lambda: {"token": "ghs_tok"})

    # Network error, non-200, oversized body, invalid JSON on GET
    session.get.side_effect = requests.RequestException("net-down")
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)
    session.get.side_effect = None

    session.get.return_value = Mock(status_code=500, content=b"{}", headers={})
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)

    session.get.return_value = Mock(
        status_code=200, content=b"x" * (MAX_RESPONSE_BYTES + 1), headers={}
    )
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)

    session.get.return_value = Mock(
        status_code=200, content=b"{bad", headers={}, json=Mock(side_effect=ValueError)
    )
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)

    # Malformed repository list / item / branches
    session.get.return_value = Mock(status_code=200, content=b"{}", headers={}, json=lambda: {})
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)
    session.get.return_value = Mock(
        status_code=200, content=b"{}", headers={}, json=lambda: {"repositories": ["bad"]}
    )
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)
    session.get.return_value = Mock(
        status_code=200, content=b"{}", headers={}, json=lambda: {"repositories": [{"id": -1}]}
    )
    with pytest.raises(GitHubAppError):
        client.list_repositories(99)

    # Repo access mismatch & malformed branch response
    session.get.return_value = Mock(
        status_code=200, content=b"{}", headers={}, json=lambda: {"id": 999, "full_name": "a/b"}
    )
    with pytest.raises(GitHubAppError):
        client.list_branches(99, 42)
    session.get.side_effect = [
        Mock(
            status_code=200, content=b"{}", headers={}, json=lambda: {"id": 42, "full_name": "a/b"}
        ),
        Mock(status_code=200, content=b"{}", headers={}, json=lambda: {}),
    ]
    with pytest.raises(GitHubAppError):
        client.list_branches(99, 42)
    session.get.side_effect = None

    # Manifest non-file and oversized checks
    session.get.side_effect = [
        Mock(
            status_code=200, content=b"{}", headers={}, json=lambda: {"id": 42, "full_name": "a/b"}
        ),
        Mock(status_code=200, content=b"{}", headers={}, json=lambda: {"type": "dir"}),
    ]
    with pytest.raises(GitHubAppError):
        client.fetch_manifest(99, 42, "main", "Dockerfile")
    session.get.side_effect = [
        Mock(
            status_code=200, content=b"{}", headers={}, json=lambda: {"id": 42, "full_name": "a/b"}
        ),
        Mock(
            status_code=200,
            content=b"{}",
            headers={},
            json=lambda: {
                "type": "file",
                "size": MAX_MANIFEST_BYTES + 1,
                "encoding": "base64",
                "content": "",
            },
        ),
    ]
    with pytest.raises(GitHubAppError):
        client.fetch_manifest(99, 42, "main", "Dockerfile")


def test_repo_analyze_and_project_repository_binding() -> None:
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
    ):
        table.create(engine)

    app = FastAPI()
    app.state.engine = engine
    app.state.redis = _FakeRedis()
    app.state.settings = SimpleNamespace(
        web_origin=BASE_URL, github_app_id="", github_private_key=SecretStr("")
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid4().hex
        return await call_next(request)

    app.include_router(catalog_router)
    app.include_router(projects_router)
    client = TestClient(app, base_url=BASE_URL)
    try:
        now = datetime.now(UTC)
        token = f"tok-{uuid4().hex}"
        with Session(engine) as db:
            user = User(email="a@example.test", display_name="A")
            db.add(user)
            db.flush()
            ident = Identity(user_id=user.id, issuer="https://ex", subject="s", email=user.email)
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
            org = Organization(name="Acme", slug="acme")
            db.add(org)
            db.flush()
            db.add(Membership(organization_id=org.id, user_id=user.id, role="owner"))
            db.add(Installation(organization_id=org.id, external_id=500))
            project = Project(organization_id=org.id, slug="web")
            db.add(project)
            db.commit()
            org_id, project_id = org.id, project.id

        # Unconfigured provider -> 503
        client.cookies.set(SESSION, token)
        req = {"repository_id": 42, "ref": "main", "filename": "requirements.txt"}
        assert client.post(f"/api/auth/catalog/{org_id}/analyze", json=req).status_code == 503

        # With injected manifest fixture -> full analysis plan
        def fake_manifest(ext_id: int, repo_id: int, ref: str, filename: str) -> ManifestSnapshot:
            assert (ext_id, repo_id, ref, filename) == (500, 42, "main", "requirements.txt")
            return ManifestSnapshot(
                filename="requirements.txt",
                content="fastapi>=0.119\nuvicorn>=0.35\n",
                repository_id=repo_id,
                ref=ref,
            )

        app.dependency_overrides[manifest_provider] = lambda: fake_manifest
        resp = client.post(f"/api/auth/catalog/{org_id}/analyze", json=req)
        assert resp.status_code == 200
        assert resp.json()["framework"] == "FastAPI"
        assert "USER 10001" in resp.json()["dockerfile"]

        # Bind repository to project
        headers = {"origin": BASE_URL, "x-csrf-token": csrf_token(token)}
        bind = client.put(
            f"/api/v1/organizations/{org_id}/projects/{project_id}/repository",
            json={"repository_id": 42, "full_name": "acme/web", "default_branch": "main"},
            headers=headers,
        )
        assert bind.status_code == 200
        assert bind.json()["config"]["github_repository_full_name"] == "acme/web"
        with Session(engine) as db:
            assert (
                db.scalar(
                    select(AuditEvent.action).where(AuditEvent.action == "project.repository_bound")
                )
                == "project.repository_bound"
            )
    finally:
        client.close()
        engine.dispose()


def test_bind_installation_verifies_and_prevents_cross_org_hijack() -> None:
    from cloudpilot.github_catalog import install_verifier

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
    ):
        table.create(engine)

    app = FastAPI()
    app.state.engine = engine
    app.state.redis = _FakeRedis()
    app.state.settings = SimpleNamespace(
        web_origin=BASE_URL, github_app_id="", github_private_key=SecretStr("")
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid4().hex
        return await call_next(request)

    app.include_router(catalog_router)
    client = TestClient(app, base_url=BASE_URL)
    try:
        now = datetime.now(UTC)
        tok_a, tok_b = f"a-{uuid4().hex}", f"b-{uuid4().hex}"
        with Session(engine) as db:
            ua = User(email="ua@example.test", display_name="UA")
            ub = User(email="ub@example.test", display_name="UB")
            db.add_all([ua, ub])
            db.flush()
            ia = Identity(user_id=ua.id, issuer="https://ex", subject="sa", email=ua.email)
            ib = Identity(user_id=ub.id, issuer="https://ex", subject="sb", email=ub.email)
            db.add_all([ia, ib])
            db.flush()
            db.add_all(
                [
                    AuthSession(
                        identity_id=ia.id,
                        handle_digest=digest(tok_a),
                        last_seen=now,
                        expires_at=now + LIFETIME,
                    ),
                    AuthSession(
                        identity_id=ib.id,
                        handle_digest=digest(tok_b),
                        last_seen=now,
                        expires_at=now + LIFETIME,
                    ),
                ]
            )
            oa = Organization(name="OA", slug="oa")
            ob = Organization(name="OB", slug="ob")
            db.add_all([oa, ob])
            db.flush()
            db.add_all(
                [
                    Membership(organization_id=oa.id, user_id=ua.id, role="owner"),
                    Membership(organization_id=ob.id, user_id=ub.id, role="owner"),
                ]
            )
            db.commit()
            org_a, org_b = oa.id, ob.id

        ha = {"origin": BASE_URL, "x-csrf-token": csrf_token(tok_a)}
        hb = {"origin": BASE_URL, "x-csrf-token": csrf_token(tok_b)}
        client.cookies.set(SESSION, tok_a)
        assert (
            client.post(
                f"/api/auth/catalog/{org_a}/install", json={"installation_id": 700}, headers=ha
            ).status_code
            == 503
        )

        verified: list[int] = []
        app.dependency_overrides[install_verifier] = lambda: verified.append
        ok = client.post(
            f"/api/auth/catalog/{org_a}/install", json={"installation_id": 700}, headers=ha
        )
        assert ok.status_code == 200
        assert ok.json() == {"organization_id": str(org_a), "connected": True}
        assert verified == [700]

        # Org B cannot hijack installation 700
        client.cookies.set(SESSION, tok_b)
        hijack = client.post(
            f"/api/auth/catalog/{org_b}/install", json={"installation_id": 700}, headers=hb
        )
        assert hijack.status_code == 409
    finally:
        client.close()
        engine.dispose()
