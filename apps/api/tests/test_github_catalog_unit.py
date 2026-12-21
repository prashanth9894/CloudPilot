from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from cloudpilot.auth.routes import SESSION
from cloudpilot.github_catalog import router
from cloudpilot.models import (
    AuthSession,
    Identity,
    Installation,
    Membership,
    Organization,
    User,
)

BASE_URL = "https://testserver"
CATALOG_PATH = "/api/auth/catalog/"


def _setup_app() -> tuple[Engine, TestClient, list[str]]:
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
        Installation.__table__,
    ):
        table.create(engine)
    sql_log: list[str] = []

    def record_sql(_conn: object, _cursor: object, statement: str, *_args: object) -> None:
        sql_log.append(statement)

    event.listen(engine, "before_cursor_execute", record_sql)
    app = FastAPI()
    app.state.engine = engine

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid4().hex
        return await call_next(request)

    app.include_router(router)
    return engine, TestClient(app, base_url=BASE_URL), sql_log


def _seed_user_session(
    engine: Engine,
    email: str,
    *,
    last_seen: datetime | None = None,
    expires_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> tuple[UUID, str]:
    from cloudpilot.auth.store import LIFETIME, digest

    now = datetime.now(UTC)
    token = f"session-{uuid4().hex}"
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
                last_seen=last_seen or now,
                expires_at=expires_at or (now + LIFETIME),
                revoked_at=revoked_at,
            )
        )
        db.commit()
        return user.id, token


def _seed_org(
    engine: Engine,
    slug: str,
    *,
    member: tuple[UUID, str] | None = None,
    external_id: int | None = None,
    revoked_at: datetime | None = None,
) -> UUID:
    with Session(engine) as db:
        org = Organization(name=slug.title(), slug=slug)
        db.add(org)
        db.flush()
        if member is not None:
            user_id, role = member
            db.add(Membership(organization_id=org.id, user_id=user_id, role=role))
        if external_id is not None:
            db.add(
                Installation(
                    organization_id=org.id,
                    external_id=external_id,
                    revoked_at=revoked_at,
                )
            )
        db.commit()
        return org.id


@pytest.fixture
def env() -> Iterator[tuple[Engine, TestClient, list[str]]]:
    engine, client, sql_log = _setup_app()
    try:
        yield engine, client, sql_log
    finally:
        client.close()
        engine.dispose()


def _has_table_query(sql_log: list[str], table_name: str) -> bool:
    return any(table_name in stmt.lower() for stmt in sql_log)


def test_signed_out_and_invalid_sessions_return_401_before_authz(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    engine, client, sql_log = env
    now = datetime.now(UTC)
    _, revoked = _seed_user_session(engine, "revoked@example.test", revoked_at=now)
    _, expired = _seed_user_session(
        engine, "expired@example.test", expires_at=now - timedelta(minutes=1)
    )
    _, idle = _seed_user_session(engine, "idle@example.test", last_seen=now - timedelta(hours=2))
    org_id = _seed_org(engine, "one", external_id=42)

    for cookie in (None, "unknown-session", revoked, expired, idle):
        sql_log.clear()
        client.cookies.clear()
        if cookie is not None:
            client.cookies.set(SESSION, cookie)
        response = client.get(f"{CATALOG_PATH}{org_id}")
        assert response.status_code == 401
        assert not _has_table_query(sql_log, "memberships")
        assert not _has_table_query(sql_log, "github_installations")


def test_invalid_organization_uuid_returns_422_without_installation_query(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    engine, client, sql_log = env
    _, token = _seed_user_session(engine, "member@example.test")
    client.cookies.set(SESSION, token)
    sql_log.clear()
    response = client.get(f"{CATALOG_PATH}not-a-uuid")
    assert response.status_code == 422
    assert not _has_table_query(sql_log, "github_installations")


def test_non_member_gets_404_and_cannot_infer_installation_state(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    engine, client, sql_log = env
    _, outsider_token = _seed_user_session(engine, "outsider@example.test")
    active_org = _seed_org(engine, "active", external_id=101)
    revoked_org = _seed_org(engine, "revoked", external_id=102, revoked_at=datetime.now(UTC))
    missing_org = _seed_org(engine, "missing")
    unknown_org = uuid4()

    client.cookies.set(SESSION, outsider_token)
    details: set[str] = set()
    for org_id in (active_org, revoked_org, missing_org, unknown_org):
        sql_log.clear()
        response = client.get(f"{CATALOG_PATH}{org_id}")
        assert response.status_code == 404
        details.add(response.json()["detail"])
        assert _has_table_query(sql_log, "memberships")
        assert not _has_table_query(sql_log, "github_installations")
    assert details == {"Workspace not found."}


def test_permission_failure_returns_403_before_installation_query(
    env: tuple[Engine, TestClient, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import cloudpilot.auth.access as access

    engine, client, sql_log = env
    user_id, token = _seed_user_session(engine, "viewer@example.test")
    org_id = _seed_org(engine, "restricted", member=(user_id, "viewer"), external_id=202)
    monkeypatch.setitem(access.PERMISSIONS, "viewer", frozenset())

    client.cookies.set(SESSION, token)
    sql_log.clear()
    response = client.get(f"{CATALOG_PATH}{org_id}")
    assert response.status_code == 403
    assert not _has_table_query(sql_log, "github_installations")


@pytest.mark.parametrize("role", ["viewer", "developer", "admin", "owner"])
def test_all_roles_allow_read_and_reflect_installation_state(
    env: tuple[Engine, TestClient, list[str]],
    role: str,
) -> None:
    engine, client, sql_log = env
    user_id, token = _seed_user_session(engine, f"{role}@example.test")
    active_org = _seed_org(engine, f"active-{role}", member=(user_id, role), external_id=301)
    revoked_org = _seed_org(
        engine,
        f"revoked-{role}",
        member=(user_id, role),
        external_id=302,
        revoked_at=datetime.now(UTC),
    )
    missing_org = _seed_org(engine, f"missing-{role}", member=(user_id, role))

    client.cookies.set(SESSION, token)

    sql_log.clear()
    active_resp = client.get(f"{CATALOG_PATH}{active_org}")
    assert active_resp.status_code == 503
    assert "repositories" not in active_resp.text
    assert "301" not in active_resp.text
    assert _has_table_query(sql_log, "github_installations")

    sql_log.clear()
    revoked_resp = client.get(f"{CATALOG_PATH}{revoked_org}")
    assert revoked_resp.status_code == 409
    assert "repositories" not in revoked_resp.text
    assert "302" not in revoked_resp.text
    assert _has_table_query(sql_log, "github_installations")

    sql_log.clear()
    missing_resp = client.get(f"{CATALOG_PATH}{missing_org}")
    assert missing_resp.status_code == 409
    assert "repositories" not in missing_resp.text
    assert _has_table_query(sql_log, "github_installations")


def test_two_org_isolation_across_memberships_and_installations(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    engine, client, sql_log = env
    alice_id, alice_token = _seed_user_session(engine, "alice@example.test")
    bob_id, bob_token = _seed_user_session(engine, "bob@example.test")

    org_a_revoked = _seed_org(
        engine, "org-a", member=(alice_id, "owner"), external_id=401, revoked_at=datetime.now(UTC)
    )
    org_b_active = _seed_org(engine, "org-b", member=(alice_id, "viewer"), external_id=402)
    org_c_active = _seed_org(engine, "org-c", member=(bob_id, "owner"), external_id=403)
    org_d_revoked = _seed_org(
        engine, "org-d", member=(bob_id, "owner"), external_id=404, revoked_at=datetime.now(UTC)
    )

    client.cookies.set(SESSION, alice_token)
    assert client.get(f"{CATALOG_PATH}{org_a_revoked}").status_code == 409
    assert client.get(f"{CATALOG_PATH}{org_b_active}").status_code == 503
    for foreign_org in (org_c_active, org_d_revoked):
        sql_log.clear()
        resp = client.get(f"{CATALOG_PATH}{foreign_org}")
        assert resp.status_code == 404
        assert not _has_table_query(sql_log, "github_installations")

    client.cookies.set(SESSION, bob_token)
    assert client.get(f"{CATALOG_PATH}{org_c_active}").status_code == 503
    assert client.get(f"{CATALOG_PATH}{org_d_revoked}").status_code == 409
    for foreign_org in (org_a_revoked, org_b_active):
        sql_log.clear()
        resp = client.get(f"{CATALOG_PATH}{foreign_org}")
        assert resp.status_code == 404
        assert not _has_table_query(sql_log, "github_installations")


def test_http_exceptions_do_not_commit_session_last_seen(
    env: tuple[Engine, TestClient, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, client, _ = env
    old_seen = datetime.now(UTC) - timedelta(minutes=15)
    user_id, token = _seed_user_session(engine, "seen@example.test", last_seen=old_seen)
    active_org = _seed_org(engine, "active-seen", member=(user_id, "owner"), external_id=501)
    revoked_org = _seed_org(
        engine, "revoked-seen", member=(user_id, "owner"), external_id=502, revoked_at=old_seen
    )
    foreign_org = _seed_org(engine, "foreign-seen", external_id=503)

    commits = 0
    real_commit = Session.commit

    def spy_commit(self: Session) -> None:
        nonlocal commits
        commits += 1
        real_commit(self)

    monkeypatch.setattr(Session, "commit", spy_commit)
    client.cookies.set(SESSION, token)
    assert client.get(f"{CATALOG_PATH}{foreign_org}").status_code == 404
    assert client.get(f"{CATALOG_PATH}{revoked_org}").status_code == 409
    assert client.get(f"{CATALOG_PATH}{active_org}").status_code == 503
    assert commits == 0

    with Session(engine) as db:
        row = db.query(AuthSession).one()
        assert row.last_seen.replace(tzinfo=UTC) == old_seen


def test_openapi_generates_without_response_model_errors(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    _, client, _ = env
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    assert "/api/auth/catalog/{organization_id}" in schema.json()["paths"]


def test_main_catalog_is_mounted_and_signed_out(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from cloudpilot.auth.routes import accounts
    from cloudpilot.main import app

    signed_out = SimpleNamespace(resolve=lambda _: None)
    monkeypatch.setitem(app.dependency_overrides, accounts, lambda: signed_out)
    client = TestClient(app)
    response = client.get(f"/api/auth/catalog/{uuid4()}")
    client.close()
    assert response.status_code == 401


def test_repository_branches_ordering_and_duplicate_rejection(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    from typing import cast

    from cloudpilot.github_catalog import branches_provider
    from cloudpilot.github_catalog_contract import CatalogBranch, CatalogBranchesPage

    engine, client, _ = env
    user_id, token = _seed_user_session(engine, "br@example.test")
    active_org = _seed_org(engine, "br-act", member=(user_id, "viewer"), external_id=611)
    revoked_org = _seed_org(
        engine, "br-rev", member=(user_id, "owner"), external_id=612, revoked_at=datetime.now(UTC)
    )
    foreign_org = _seed_org(engine, "br-for", external_id=613)
    calls: list[tuple[int, int, str | None]] = []

    def fixture(ext_id: int, repo_id: int, cursor: str | None) -> CatalogBranchesPage:
        calls.append((ext_id, repo_id, cursor))
        return CatalogBranchesPage(
            branches=[
                CatalogBranch(name="main", protected=True),
                CatalogBranch(name="preview", protected=False),
            ],
            next_cursor=None,
        )

    app = cast(FastAPI, client.app)
    app.dependency_overrides[branches_provider] = lambda: fixture
    assert client.get(f"{CATALOG_PATH}{active_org}/repositories/55/branches").status_code == 401
    client.cookies.set(SESSION, token)
    assert client.get(f"{CATALOG_PATH}{foreign_org}/repositories/55/branches").status_code == 404
    assert client.get(f"{CATALOG_PATH}{revoked_org}/repositories/55/branches").status_code == 409
    assert client.get(f"{CATALOG_PATH}{active_org}/repositories/0/branches").status_code == 422
    assert calls == []

    ok = client.get(f"{CATALOG_PATH}{active_org}/repositories/55/branches", params={"cursor": "c1"})
    assert ok.status_code == 200
    assert calls == [(611, 55, "c1")]
    assert len(ok.json()["branches"]) == 2

    def dup(_ext: int, _repo: int, _cursor: str | None) -> CatalogBranchesPage:
        return CatalogBranchesPage(
            branches=[
                CatalogBranch(name="main", protected=True),
                CatalogBranch(name="main", protected=False),
            ],
            next_cursor=None,
        )

    app.dependency_overrides[branches_provider] = lambda: dup
    assert client.get(f"{CATALOG_PATH}{active_org}/repositories/55/branches").status_code == 503


def test_fixture_provider_returns_scoped_repos_and_commits_last_seen(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    from cloudpilot.github_catalog import catalog_provider
    from cloudpilot.github_catalog_contract import CatalogPage, CatalogRepository

    engine, client, _ = env
    old_seen = datetime.now(UTC) - timedelta(minutes=15)
    user_id, token = _seed_user_session(engine, "cat@example.test", last_seen=old_seen)
    org_id = _seed_org(engine, "acme", member=(user_id, "developer"), external_id=777)
    calls: list[tuple[int, str | None]] = []

    def fixture_provider(external_installation_id: int, cursor: str | None) -> CatalogPage:
        calls.append((external_installation_id, cursor))
        return CatalogPage(
            repositories=[
                CatalogRepository(
                    id=1001,
                    name="web",
                    full_name="acme/web",
                    private=True,
                    archived=False,
                    default_branch="main",
                ),
                CatalogRepository(
                    id=1002,
                    name="docs",
                    full_name="acme/docs",
                    private=False,
                    archived=False,
                    default_branch=None,
                ),
            ],
            next_cursor="page_2",
        )

    client.app.dependency_overrides[catalog_provider] = lambda: fixture_provider  # type: ignore[attr-defined]
    client.cookies.set(SESSION, token)
    response = client.get(f"{CATALOG_PATH}{org_id}", params={"cursor": "page_1"})
    assert response.status_code == 200
    assert calls == [(777, "page_1")]
    assert response.json() == {
        "repositories": [
            {
                "id": 1001,
                "name": "web",
                "full_name": "acme/web",
                "private": True,
                "archived": False,
                "default_branch": "main",
            },
            {
                "id": 1002,
                "name": "docs",
                "full_name": "acme/docs",
                "private": False,
                "archived": False,
                "default_branch": None,
            },
        ],
        "next_cursor": "page_2",
    }
    assert "777" not in response.text
    with Session(engine) as db:
        assert db.query(AuthSession).one().last_seen.replace(tzinfo=UTC) > old_seen


def test_provider_not_called_on_auth_or_revocation_errors(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    from cloudpilot.github_catalog import catalog_provider
    from cloudpilot.github_catalog_contract import CatalogPage

    engine, client, _ = env
    alice_id, alice_token = _seed_user_session(engine, "alice2@example.test")
    revoked_org = _seed_org(
        engine, "rev-ord", member=(alice_id, "owner"), external_id=801, revoked_at=datetime.now(UTC)
    )
    missing_org = _seed_org(engine, "mis-ord", member=(alice_id, "owner"))
    foreign_org = _seed_org(engine, "for-ord", external_id=802)
    calls: list[tuple[int, str | None]] = []

    def spy_provider(external_installation_id: int, cursor: str | None) -> CatalogPage:
        calls.append((external_installation_id, cursor))
        return CatalogPage(repositories=[], next_cursor=None)

    client.app.dependency_overrides[catalog_provider] = lambda: spy_provider  # type: ignore[attr-defined]
    assert client.get(f"{CATALOG_PATH}{foreign_org}").status_code == 401
    client.cookies.set(SESSION, alice_token)
    assert client.get(f"{CATALOG_PATH}not-a-uuid").status_code == 422
    assert client.get(f"{CATALOG_PATH}{foreign_org}", params={"cursor": ""}).status_code == 422
    assert (
        client.get(f"{CATALOG_PATH}{foreign_org}", params={"cursor": "a" * 513}).status_code == 422
    )
    assert client.get(f"{CATALOG_PATH}{foreign_org}").status_code == 404
    assert client.get(f"{CATALOG_PATH}{revoked_org}").status_code == 409
    assert client.get(f"{CATALOG_PATH}{missing_org}").status_code == 409
    assert calls == []


def test_provider_errors_and_contract_violations_fail_closed_without_commit(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    from cloudpilot.github_catalog import CatalogProviderError, catalog_provider
    from cloudpilot.github_catalog_contract import CatalogPage, CatalogRepository

    engine, client, _ = env
    old_seen = datetime.now(UTC) - timedelta(minutes=15)
    user_id, token = _seed_user_session(engine, "err@example.test", last_seen=old_seen)
    org_id = _seed_org(engine, "errors", member=(user_id, "owner"), external_id=804)
    client.cookies.set(SESSION, token)

    def make_repo(repo_id: int) -> CatalogRepository:
        return CatalogRepository(
            id=repo_id,
            name=f"r{repo_id}",
            full_name=f"acme/r{repo_id}",
            private=False,
            archived=False,
            default_branch="main",
        )

    def failing_provider(outcome: object) -> object:
        def _call(_installation_id: int, _cursor: str | None) -> object:
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return _call

    bad_outcomes: list[object] = [
        CatalogProviderError("ghs_secret_token"),
        RuntimeError("unexpected-secret"),
        CatalogPage(repositories=[make_repo(1), make_repo(1)], next_cursor=None),
        {
            "repositories": [
                {
                    "id": True,
                    "name": "a",
                    "full_name": "o/a",
                    "private": False,
                    "archived": False,
                    "default_branch": "main",
                }
            ],
            "next_cursor": None,
        },
        {"repositories": [], "next_cursor": None, "extra_secret": "leak"},
        None,
    ]
    for outcome in bad_outcomes:
        client.app.dependency_overrides[catalog_provider] = (  # type: ignore[attr-defined]
            lambda o=outcome: failing_provider(o)
        )
        resp = client.get(f"{CATALOG_PATH}{org_id}")
        assert resp.status_code == 503
        assert "secret" not in resp.text
        assert "leak" not in resp.text
        assert "Traceback" not in resp.text
    with Session(engine) as db:
        assert db.query(AuthSession).one().last_seen.replace(tzinfo=UTC) == old_seen


def test_two_org_isolation_with_fixture_provider(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    from cloudpilot.github_catalog import catalog_provider
    from cloudpilot.github_catalog_contract import CatalogPage, CatalogRepository

    engine, client, _ = env
    alice_id, alice_token = _seed_user_session(engine, "iso-a@example.test")
    bob_id, bob_token = _seed_user_session(engine, "iso-b@example.test")
    org_a = _seed_org(engine, "iso-org-a", member=(alice_id, "owner"), external_id=901)
    org_b = _seed_org(engine, "iso-org-b", member=(bob_id, "owner"), external_id=902)
    by_install = {
        901: CatalogRepository(
            id=1, name="a", full_name="alice/a", private=True, archived=False, default_branch="main"
        ),
        902: CatalogRepository(
            id=2, name="b", full_name="bob/b", private=False, archived=False, default_branch="main"
        ),
    }

    def fixture_provider(external_installation_id: int, _cursor: str | None) -> CatalogPage:
        return CatalogPage(repositories=[by_install[external_installation_id]], next_cursor=None)

    client.app.dependency_overrides[catalog_provider] = lambda: fixture_provider  # type: ignore[attr-defined]
    client.cookies.set(SESSION, alice_token)
    assert client.get(f"{CATALOG_PATH}{org_a}").json()["repositories"][0]["full_name"] == "alice/a"
    assert client.get(f"{CATALOG_PATH}{org_b}").status_code == 404
    client.cookies.set(SESSION, bob_token)
    assert client.get(f"{CATALOG_PATH}{org_b}").json()["repositories"][0]["full_name"] == "bob/b"
    assert client.get(f"{CATALOG_PATH}{org_a}").status_code == 404


def test_webhook_revocation_blocks_catalog_provider(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    import hashlib
    import hmac
    import json
    from types import SimpleNamespace

    from pydantic import SecretStr

    from cloudpilot.github_catalog import catalog_provider
    from cloudpilot.github_catalog_contract import CatalogPage
    from cloudpilot.github_webhook import router as webhook_router
    from cloudpilot.models import Delivery

    engine, client, _ = env
    Delivery.__table__.create(engine)
    client.app.state.settings = SimpleNamespace(github_webhook_secret=SecretStr("wh-secret"))  # type: ignore[attr-defined]
    client.app.include_router(webhook_router)  # type: ignore[attr-defined]
    user_id, token = _seed_user_session(engine, "revflow@example.test")
    org_id = _seed_org(engine, "revflow", member=(user_id, "owner"), external_id=805)
    calls = 0

    def counting_provider(_installation_id: int, _cursor: str | None) -> CatalogPage:
        nonlocal calls
        calls += 1
        return CatalogPage(repositories=[], next_cursor=None)

    client.app.dependency_overrides[catalog_provider] = lambda: counting_provider  # type: ignore[attr-defined]
    client.cookies.set(SESSION, token)
    assert client.get(f"{CATALOG_PATH}{org_id}").status_code == 200
    assert calls == 1

    body = json.dumps({"action": "deleted", "installation": {"id": 805}}).encode()
    sig = "sha256=" + hmac.new(b"wh-secret", body, hashlib.sha256).hexdigest()
    wh_resp = client.post(
        "/api/github/webhook",
        content=body,
        headers={
            "x-github-event": "installation",
            "x-github-delivery": str(uuid4()),
            "x-hub-signature-256": sig,
        },
    )
    assert wh_resp.status_code == 200 and wh_resp.json() == {"accepted": True}
    assert client.get(f"{CATALOG_PATH}{org_id}").status_code == 409
    assert calls == 1


def test_fixture_provider_sees_only_authorized_scope(
    env: tuple[Engine, TestClient, list[str]],
) -> None:
    from typing import cast

    from cloudpilot.github_catalog import catalog_provider
    from cloudpilot.github_catalog_contract import CatalogPage

    engine, client, _ = env
    user_id, token = _seed_user_session(engine, "fixture@example.test")
    active_org = _seed_org(engine, "fixture", member=(user_id, "owner"), external_id=987)
    other_org = _seed_org(engine, "other", external_id=988)
    revoked_org = _seed_org(
        engine,
        "revoked-fixture",
        member=(user_id, "owner"),
        external_id=989,
        revoked_at=datetime.now(UTC),
    )
    seen: list[tuple[int, str | None]] = []

    def fixture(external_id: int, cursor: str | None) -> CatalogPage:
        seen.append((external_id, cursor))
        return CatalogPage(repositories=[], next_cursor="next")

    app = cast(FastAPI, client.app)
    app.dependency_overrides[catalog_provider] = lambda: fixture
    assert client.get(f"{CATALOG_PATH}{active_org}").status_code == 401
    client.cookies.set(SESSION, token)
    assert client.get(f"{CATALOG_PATH}{other_org}").status_code == 404
    assert client.get(f"{CATALOG_PATH}{revoked_org}").status_code == 409
    assert seen == []
    response = client.get(f"{CATALOG_PATH}{active_org}", params={"cursor": "page-2"})
    assert response.status_code == 200
    assert response.json() == {"repositories": [], "next_cursor": "next"}
    assert seen == [(987, "page-2")]
    for bad in ("", "x" * 513):
        assert client.get(f"{CATALOG_PATH}{active_org}", params={"cursor": bad}).status_code == 422
    assert seen == [(987, "page-2")]

    def failing(_external_id: int, _cursor: str | None) -> CatalogPage:
        raise RuntimeError("private-token")

    app.dependency_overrides[catalog_provider] = lambda: failing
    response = client.get(f"{CATALOG_PATH}{active_org}")
    assert response.status_code == 503
    assert "private-token" not in response.text
