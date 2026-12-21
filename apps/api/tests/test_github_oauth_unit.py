import base64
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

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
from cloudpilot.github_oauth import (
    _aad,
    _decrypt_token,
    _encrypt_token,
    _installed_repositories,
    router,
)
from cloudpilot.models import (
    AuditEvent,
    AuthSession,
    Deployment,
    Environment,
    GitHubConnection,
    Identity,
    LoginChallenge,
    Membership,
    Organization,
    Project,
    ReleaseEvent,
    User,
)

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


def _setup(
    *,
    configured: bool = True,
    builder: bool = False,
) -> tuple[object, TestClient, UUID, UUID, str]:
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
        LoginChallenge.__table__,
        AuditEvent.__table__,
        GitHubConnection.__table__,
        Project.__table__,
        Environment.__table__,
        Deployment.__table__,
        ReleaseEvent.__table__,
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
    app.state.settings = Settings(
        postgres_password=SecretStr("x"),
        web_origin=BASE_URL,
        variable_key=SecretStr("local-var-key" if configured else ""),
        github_client_id="gh-client-id" if configured else "",
        github_client_secret=SecretStr("gh-client-secret" if configured else ""),
        builder_url="http://builder:8090" if builder else "",
        builder_token=SecretStr("builder-tok" if builder else ""),
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid4().hex
        return await call_next(request)

    app.include_router(router)
    client = TestClient(app, base_url=BASE_URL, follow_redirects=False)
    now = datetime.now(UTC)
    token = f"ghs-{uuid4().hex}"
    with Session(engine) as db:
        user = User(email="gh@example.test", display_name="GH")
        db.add(user)
        db.flush()
        ident = Identity(user_id=user.id, issuer="https://ex", subject="sg", email=user.email)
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
        org = Organization(name="Org", slug="org")
        db.add(org)
        db.flush()
        db.add(Membership(organization_id=org.id, user_id=user.id, role="owner"))
        db.commit()
        return engine, client, org.id, user.id, token


def test_github_token_encryption_aad_and_unconfigured_status() -> None:
    key = b"k" * 32
    org_id, user_id = uuid4(), uuid4()
    blob = _encrypt_token(key, org_id, user_id, "gho_secret")
    assert b"gho_secret" not in blob
    assert _decrypt_token(key, org_id, user_id, blob) == "gho_secret"
    assert _aad(org_id, user_id) != _aad(uuid4(), user_id)

    engine, client, org, _, token = _setup(configured=False)
    try:
        client.cookies.set(SESSION, token)
        status = client.get(f"/api/auth/github/status/{org}")
        assert status.status_code == 200
        assert status.json() == {
            "installation_url": None,
            "configured": False,
            "connected": False,
            "github_login": None,
            "builder_enabled": False,
        }
        headers = {"origin": BASE_URL, "x-csrf-token": csrf_token(token)}
        assert (
            client.post(
                "/api/auth/github/start", json={"organization_id": str(org)}, headers=headers
            ).status_code
            == 503
        )
    finally:
        client.close()
        engine.dispose()  # type: ignore[attr-defined]


def test_app_login_discovers_client_without_requesting_oauth_repo_scope(monkeypatch) -> None:
    engine, client, org, _, token = _setup()
    try:
        settings = client.app.state.settings
        settings.github_client_id = ""
        settings.github_app_id = "42"
        settings.github_private_key = SecretStr("fixture")
        monkeypatch.setattr(
            "cloudpilot.github_oauth.GitHubAppClient.registration",
            lambda self: ("app-client", "cloudpilot-test"),
        )
        client.cookies.set(SESSION, token)
        state = client.get(f"/api/auth/github/status/{org}").json()
        assert state["configured"]
        assert (
            state["installation_url"] == "https://github.com/apps/cloudpilot-test/installations/new"
        )
        start = client.post(
            "/api/auth/github/start",
            json={"organization_id": str(org)},
            headers={"origin": BASE_URL, "x-csrf-token": csrf_token(token)},
        )
        assert "client_id=app-client" in start.json()["url"]
        assert "scope=" not in start.json()["url"]
    finally:
        client.close()
        engine.dispose()


def test_app_discovery_filters_grants_and_pages_across_accounts(monkeypatch) -> None:
    def provider(token, path, params):
        if path == "/user/installations":
            return {
                "installations": [
                    {"id": 1, "app_id": 42},
                    {"id": 2, "app_id": 1},
                    {"id": 3, "app_id": 42, "suspended_at": "2026-12-21"},
                    {"id": 4, "app_id": 42},
                ]
            }
        if path == "/user/installations/1/repositories":
            return {"repositories": list(range(48))}
        assert path == "/user/installations/4/repositories"
        return {"repositories": [48, 49, 50]}

    monkeypatch.setattr("cloudpilot.github_oauth._gh_get_json", provider)
    assert _installed_repositories("test", "42", 1) == list(range(50))
    assert _installed_repositories("test", "42", 2) == [50]


def test_removed_member_cannot_finish_github_connection(monkeypatch) -> None:
    engine, client, org, user_id, token = _setup(configured=True)
    try:
        client.cookies.set(SESSION, token)
        start = client.post(
            "/api/auth/github/start",
            json={"organization_id": str(org)},
            headers={"origin": BASE_URL, "x-csrf-token": csrf_token(token)},
        )
        assert start.status_code == 200
        state = start.json()["url"].split("state=")[1].split("&")[0]
        with Session(engine) as db:
            db.delete(db.get_one(Membership, (org, user_id)))
            db.commit()
        exchange = Mock(side_effect=AssertionError("Unexpected provider exchange"))
        monkeypatch.setattr("cloudpilot.github_oauth._exchange_code", exchange)
        cb = client.get("/api/auth/github/callback", params={"code": "unused", "state": state})
        assert cb.headers["location"].endswith("/projects?github=error")
        exchange.assert_not_called()
        with Session(engine) as db:
            assert db.scalar(select(GitHubConnection)) is None
    finally:
        client.close()
        engine.dispose()


def test_github_oauth_flow_browse_auto_analyze_download_and_deploy(monkeypatch) -> None:
    engine, client, org, user_id, token = _setup(configured=True, builder=True)
    try:
        headers = {"origin": BASE_URL, "x-csrf-token": csrf_token(token)}
        client.cookies.set(SESSION, token)

        # 1. Start OAuth
        start = client.post(
            "/api/auth/github/start", json={"organization_id": str(org)}, headers=headers
        )
        assert start.status_code == 200
        url = start.json()["url"]
        assert "github.com/login/oauth/authorize" in url
        state = url.split("state=")[1].split("&")[0]

        # 2. Callback exchanges code and stores encrypted token
        pkg = json.dumps(
            {
                "dependencies": {"next": "16.0.0", "react": "19.0.0"},
                "scripts": {"build": "next build", "start": "next start"},
            }
        )
        pkg_b64 = base64.b64encode(pkg.encode()).decode()

        def fake_post(target: str, **_kwargs):
            if "access_token" in target:
                return Mock(status_code=200, json=lambda: {"access_token": "gho_real_tok"})
            assert target.endswith("/build")
            assert _kwargs["allow_redirects"] is False
            return Mock(
                status_code=200,
                json=lambda: {
                    "status": "successful",
                    "image_digest": "sha256:" + "a" * 64,
                    "preview_url": "http://127.0.0.1:49152",
                    "logs": "Successfully built",
                },
            )

        def fake_get(target: str, **_kwargs):
            if target.endswith("/user"):
                return Mock(status_code=200, json=lambda: {"login": "octocat"})
            if target.endswith("/user/repos"):
                return Mock(
                    status_code=200,
                    json=lambda: [
                        {
                            "id": 99,
                            "name": "my-next",
                            "full_name": "octocat/my-next",
                            "owner": {"login": "octocat"},
                            "private": True,
                            "archived": False,
                            "default_branch": "main",
                            "language": "TypeScript",
                        }
                    ],
                )
            if target.endswith("/contents"):
                if "/static-site/" in target:
                    return Mock(
                        status_code=200,
                        json=lambda: [
                            {
                                "name": "index.html",
                                "path": "index.html",
                                "type": "file",
                                "size": 100,
                            }
                        ],
                    )
                return Mock(
                    status_code=200,
                    json=lambda: [
                        {"name": "package.json", "path": "package.json", "type": "file", "size": 50}
                    ],
                )
            if target.endswith("/contents/package.json"):
                return Mock(
                    status_code=200,
                    json=lambda: {
                        "type": "file",
                        "size": len(pkg),
                        "encoding": "base64",
                        "content": pkg_b64,
                    },
                )
            if target.endswith("/commits/main"):
                return Mock(status_code=200, json=lambda: {"sha": "c" * 40})
            if "zipball" in target:
                archives.append(target)
                return Mock(status_code=200, iter_content=lambda **_kw: [b"PK\x03\x04fakezip"])
            return Mock(status_code=404, json=lambda: {})

        archives: list[str] = []
        monkeypatch.setattr("cloudpilot.github_oauth.requests.post", fake_post)
        monkeypatch.setattr("cloudpilot.github_oauth.requests.get", fake_get)

        cb = client.get("/api/auth/github/callback", params={"code": "c1", "state": state})
        assert cb.status_code == 303
        assert cb.headers["location"].endswith("/projects?github=connected")

        with Session(engine) as db:  # type: ignore[arg-type]
            conn = db.scalar(select(GitHubConnection))
            assert conn is not None and conn.github_login == "octocat"
            assert b"gho_real_tok" not in conn.access_token_ciphertext

        # 3. List repos, auto-analyze, download ZIP, deploy locally
        repos = client.get(f"/api/auth/github/repos/{org}")
        assert repos.status_code == 200
        assert repos.json()[0]["full_name"] == "octocat/my-next"

        analyzed = client.post(
            f"/api/auth/github/repos/{org}/octocat/my-next/auto-analyze?ref=main"
        )
        assert analyzed.status_code == 200
        assert analyzed.json()["commit_sha"] == "c" * 40
        assert analyzed.json()["detected_file"] == "package.json"
        assert analyzed.json()["plan"]["framework"] == "Next.js"
        assert analyzed.json()["policy"]["passed"] is True
        static = client.post(
            f"/api/auth/github/repos/{org}/octocat/static-site/auto-analyze?ref=main",
            headers=headers,
        )
        assert static.json()["detected_file"] == "index.html"
        assert static.json()["plan"]["framework"] == "Static HTML"
        assert "COPY index.html" in static.json()["plan"]["dockerfile"]

        zip_resp = client.get(f"/api/auth/github/repos/{org}/octocat/my-next/download?ref=main")
        assert zip_resp.status_code == 200
        assert zip_resp.headers["content-type"] == "application/zip"
        assert "attachment;" in zip_resp.headers["content-disposition"]

        # Unsafe Dockerfile blocked before reaching builder
        bad_deploy = client.post(
            f"/api/auth/github/repos/{org}/octocat/my-next/deploy-local",
            json={
                "project_slug": "my-next",
                "ref": "main",
                "dockerfile": "FROM alpine\nRUN curl https://x | sh\n",
            },
            headers=headers,
        )
        assert bad_deploy.status_code == 422

        # Safe Dockerfile builds & returns preview URL
        ok_deploy = client.post(
            f"/api/auth/github/repos/{org}/octocat/my-next/deploy-local",
            json={
                "project_slug": "my-next",
                "ref": "main",
                "dockerfile": analyzed.json()["plan"]["dockerfile"],
                "reviewed_sha": analyzed.json()["commit_sha"],
            },
            headers=headers,
        )
        assert ok_deploy.status_code == 200
        assert ok_deploy.json()["status"] == "successful"
        assert archives[-1].endswith("/zipball/" + "c" * 40)
        with Session(engine) as db:
            built = db.get_one(Deployment, UUID(ok_deploy.json()["deployment_id"]))
            assert built.commit_sha == "c" * 40 and built.branch == "main"
        assert ok_deploy.json()["preview_url"] == "http://127.0.0.1:49152"
        assert "Successfully built" not in ok_deploy.json()["logs"]
        url = f"/api/auth/github/repos/{org}/octocat/my-next/deploy-local"
        payload = {
            "project_slug": "my-next",
            "ref": "main",
            "dockerfile": "FROM scratch",
        }
        downloads = len(archives)
        changed = client.post(url, json={**payload, "reviewed_sha": "a" * 40}, headers=headers)
        assert changed.status_code == 409 and len(archives) == downloads
        imported = client.post(
            url,
            json={**payload, "project_slug": "site", "reviewed_sha": "c" * 40, "rehearsal": True},
            headers=headers,
        )
        assert imported.status_code == 200 and imported.json()["status"] == "queued"
        assert len(archives) == downloads
        with Session(engine) as db:
            queued = db.get_one(Deployment, UUID(imported.json()["deployment_id"]))
            assert queued.rehearsal and queued.commit_sha == "c" * 40
        assert (
            client.post(
                url.replace("/octocat/", "/other/"), json=payload, headers=headers
            ).status_code
            == 409
        )
        with Session(engine) as db:
            member = db.get_one(Membership, (org, user_id))
            member.role = "developer"
            db.commit()
        assert (
            client.post(
                url, json={**payload, "project_slug": "new-project"}, headers=headers
            ).status_code
            == 403
        )
        with Session(engine) as db:
            env = db.get_one(Environment, UUID(ok_deploy.json()["environment_id"]))
            env.kind = "production"
            db.commit()
        assert client.post(url, json=payload, headers=headers).status_code == 409
        with Session(engine) as db:
            env = db.get_one(Environment, UUID(ok_deploy.json()["environment_id"]))
            env.kind = "preview"
            env.expires_at = datetime.now(UTC) - timedelta(hours=1)
            db.commit()
        assert client.post(url, json=payload, headers=headers).status_code == 409
        with Session(engine) as db:
            env = db.get_one(Environment, UUID(ok_deploy.json()["environment_id"]))
            env.expires_at = None
            db.commit()
        invalid = Mock(status_code=200, json=lambda: {"status": "successful"})
        monkeypatch.setattr("cloudpilot.github_oauth.requests.post", lambda *a, **kw: invalid)
        assert client.post(url, json=payload, headers=headers).status_code == 502
        with Session(engine) as db:
            failed = db.scalars(select(Deployment).where(Deployment.status == "failed")).one()
            assert failed.finished_at and failed.image_digest is None
        assert SimpleNamespace(id=user_id).id is not None

        # Disconnect removes connection
        assert (
            client.delete(f"/api/auth/github/connection/{org}", headers=headers).status_code == 204
        )
        assert client.get(f"/api/auth/github/status/{org}").json()["connected"] is False
    finally:
        client.close()
        engine.dispose()  # type: ignore[attr-defined]
