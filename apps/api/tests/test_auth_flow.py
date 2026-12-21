import os
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from cloudpilot.auth import google
from cloudpilot.auth.routes import CHALLENGE, SESSION
from cloudpilot.auth.store import digest
from cloudpilot.main import app
from cloudpilot.models import AuditEvent, AuthSession

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("RUN_INTEGRATION") != "1", reason="use Compose test profile"),
]
BASE = "/api/auth"
WEB = "https://testserver"
HEADERS = {"origin": WEB}


@pytest.fixture
def browser(monkeypatch):
    with TestClient(app, base_url=WEB, headers=HEADERS, follow_redirects=False) as client:
        settings = app.state.settings
        settings.web_origin = WEB
        settings.google_client_id = "test-client"
        settings.google_client_secret = SecretStr(uuid4().hex)

        # Only mock the remote token exchange. Use real state, cookies, PostgreSQL and Redis.
        def fake_exchange(config, code, verifier, nonce):
            assert config is settings and verifier and nonce
            if code == "denied":
                raise google.ProviderError
            return google.GoogleProfile(
                sub=code, email=code.split(":")[0] + "@example.org", name="Tester"
            )

        monkeypatch.setattr(google, "exchange", fake_exchange)
        # Separate rate windows on repeat runs of the disposable test profile.
        window = int(uuid4().hex[:10], 16)
        monkeypatch.setattr("cloudpilot.auth.routes.time", lambda: window)
        yield client


def account(client):
    return client.get(BASE + "/session").json()["account"]


def csrf(client):
    return {"x-csrf-token": account(client)["csrf"]}


def begin(client, link=False):
    response = client.post(
        BASE + ("/link" if link else "/start"), headers=csrf(client) if link else {}
    )
    assert response.status_code == 200, response.text
    params = parse_qs(urlsplit(response.json()["url"]).query)
    assert params["code_challenge_method"] == ["S256"]
    assert params["redirect_uri"] == [WEB + BASE + "/callback"]
    assert CHALLENGE in client.cookies
    return params["state"][0]


def finish(client, state, subject, ok=True):
    response = client.get(BASE + "/callback", params={"state": state, "code": subject})
    assert response.status_code == 303
    assert response.headers["location"] == WEB + "/account" + ("" if ok else "?error=signin")
    return response


def sign_in(client, subject):
    return finish(client, begin(client), subject)


def test_browser_lifecycle(browser):
    assert account(browser) is None
    assert browser.patch(BASE + "/profile", json={"display_name": "Test"}).status_code == 401
    assert (
        browser.post(BASE + "/start", headers={"origin": "https://other.example.org"}).status_code
        == 403
    )
    response = sign_in(browser, uuid4().hex)
    cookies = response.headers["set-cookie"].lower()
    assert all(k in cookies for k in ["secure", "httponly", "samesite=lax", "path=/"])
    assert "domain=" not in cookies
    handle = browser.cookies[SESSION]
    assert handle not in browser.get(BASE + "/session").text
    assert account(browser)["display_name"] == "Tester"
    session_headers = csrf(browser)
    edit = {"display_name": "  Ada  "}
    assert browser.patch(BASE + "/profile", json=edit).status_code == 403
    assert browser.patch(BASE + "/profile", json=edit, headers=session_headers).status_code == 204
    assert account(browser)["display_name"] == "Ada"
    assert (
        browser.patch(
            BASE + "/profile", json={"display_name": " "}, headers=session_headers
        ).status_code
        == 422
    )
    assert browser.post(BASE + "/logout", headers=session_headers).status_code == 204
    assert account(browser) is None
    with Session(app.state.engine) as db:
        row = db.scalars(
            select(AuthSession).where(AuthSession.handle_digest == digest(handle))
        ).one()
        assert row.revoked_at is not None
        assert db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "session.revoked", AuditEvent.target_id == row.id
            )
        )


def second_browser():
    return TestClient(app, base_url=WEB, headers=HEADERS, follow_redirects=False)


def test_one_time_state_and_conflicting_email(browser):
    subject = uuid4().hex
    state = begin(browser)
    verifier = browser.cookies[CHALLENGE]
    finish(second_browser(), state, subject, False)
    finish(browser, state, subject)
    browser.cookies.set(CHALLENGE, verifier)
    finish(browser, state, subject, False)
    other = second_browser()
    finish(other, begin(other), subject + ":different", False)
    finish(other, begin(other), "denied", False)
    assert account(other) is None


def test_link_disconnect_and_revocation_scope(browser):
    owner = uuid4().hex
    sign_in(browser, owner)
    other = second_browser()
    sign_in(other, uuid4().hex)
    target = account(other)["sessions"][0]["id"]
    assert browser.delete(BASE + "/sessions/" + target, headers=csrf(browser)).status_code == 404
    current = account(browser)["identities"][0]["id"]
    assert browser.delete(BASE + "/identities/" + current, headers=csrf(browser)).status_code == 409
    linked = uuid4().hex
    finish(browser, begin(browser, True), linked)
    assert len(account(browser)["identities"]) == 2
    device = second_browser()
    sign_in(device, linked)
    assert len(account(device)["sessions"]) == 2
    session_id = account(device)["sessions"][0]["id"]
    assert (
        browser.delete(BASE + "/sessions/" + session_id, headers=csrf(browser)).status_code == 204
    )
    assert account(device) is None
    sign_in(device, linked)
    extra = account(browser)["identities"][1]["id"]
    assert browser.delete(BASE + "/identities/" + extra, headers=csrf(browser)).status_code == 204
    assert account(device) is None
    assert len(account(browser)["identities"]) == 1


def test_link_requires_recent_unchanged_session(browser):
    subject = uuid4().hex
    sign_in(browser, subject)
    state = begin(browser, True)
    with Session(app.state.engine) as db:
        row = db.scalars(
            select(AuthSession).where(AuthSession.handle_digest == digest(browser.cookies[SESSION]))
        ).one()
        row.created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    finish(browser, state, uuid4().hex, False)
    assert browser.post(BASE + "/link", headers=csrf(browser)).status_code == 403
    assert len(account(browser)["identities"]) == 1


def test_disabled_provider_and_limits(browser, monkeypatch):
    app.state.settings.google_client_id = ""
    assert browser.post(BASE + "/start").status_code == 503
    assert browser.get(BASE + "/session").json() == {"google_enabled": False, "account": None}
    app.state.settings.google_client_id = "test"
    window = int(uuid4().hex[:10], 16)
    monkeypatch.setattr("cloudpilot.auth.routes.time", lambda: window * 60)
    app.state.redis.set(f"auth:start:{window}", 60, ex=65)
    response = browser.post(BASE + "/start")
    assert response.status_code == 429 and response.headers["retry-after"] == "60"


def test_membership_is_scoped_and_permissions_are_current(browser):
    from fastapi import HTTPException

    from cloudpilot.auth.access import require_permission
    from cloudpilot.auth.service import Accounts
    from cloudpilot.models import Membership, Organization

    org_id = uuid4()
    url = f"/api/v1/organizations/{org_id}/access"
    assert browser.get(url).status_code == 401
    sign_in(browser, uuid4().hex)
    with Session(app.state.engine, expire_on_commit=False) as db:
        db.add(Organization(id=org_id, name="Example", slug=org_id.hex))
        actor = Accounts(db, uuid4().hex).resolve(browser.cookies[SESSION])
        row = Membership(organization_id=org_id, user_id=actor.user.id, role="viewer")
        db.add(row)
        db.commit()
        outsider = second_browser()
        sign_in(outsider, uuid4().hex)
        assert outsider.get(url).status_code == 404
        for role, expected in [("viewer", 1), ("developer", 2), ("admin", 5), ("owner", 6)]:
            row.role = role
            db.commit()
            result = browser.get(url)
            assert result.status_code == 200
            assert result.json()["role"] == role
            assert len(result.json()["permissions"]) == expected
            if role in ("viewer", "developer"):
                with pytest.raises(HTTPException) as error:
                    require_permission(db, actor, org_id, "production.promote")
                assert error.value.status_code == 403
            else:
                require_permission(db, actor, org_id, "production.promote")
        db.delete(row)
        db.commit()
        assert browser.get(url).status_code == 404


TEAM = BASE + "/workspaces"


def test_personal_workspace(browser):
    assert browser.get(TEAM).status_code == 401
    subject = uuid4().hex
    sign_in(browser, subject)
    first = browser.get(TEAM).json()["spaces"]
    assert len(first) == 1 and first[0]["personal"] and first[0]["role"] == "owner"
    sign_in(browser, subject)
    assert browser.get(TEAM).json()["spaces"] == first


def test_team_lifecycle(browser):
    user = uuid4().hex
    sign_in(browser, uuid4().hex)
    guest = second_browser()
    outsider = second_browser()
    sign_in(guest, user)
    sign_in(outsider, uuid4().hex)

    def post(client, action, **args):
        return client.post(TEAM, headers=csrf(client), json={"action": action, **args}).status_code

    assert post(browser, "create", name="Studio") == 204
    personal, team = browser.get(TEAM).json()["spaces"]
    space = team["id"]
    owner = team["members"][0]["id"]
    invite = {"email": user + "@example.org", "role": "viewer"}
    assert post(browser, "invite", space=personal["id"], **invite) == 404
    assert post(outsider, "invite", space=space, **invite) == 404
    assert post(browser, "invite", space=space, **invite) == 204
    assert post(browser, "invite", space=space, **invite) == 409
    invitation = guest.get(TEAM).json()["invitations"][0]["id"]
    assert post(outsider, "accept", space=space, target=invitation) == 404
    assert post(guest, "accept", space=space, target=invitation) == 204
    assert post(guest, "accept", space=space, target=invitation) == 404
    assert post(guest, "invite", space=space, **invite) == 403
    assert post(guest, "remove", space=space, target=owner) == 403
    assert post(browser, "remove", space=space, target=owner) == 409
    members = browser.get(TEAM).json()["spaces"][1]["members"]
    target = next(m["id"] for m in members if not m["me"])
    assert post(browser, "role", space=space, target=target, role="developer") == 204
    assert guest.get(TEAM).json()["spaces"][1]["role"] == "developer"
    assert post(browser, "transfer", space=space, target=target) == 204
    assert post(guest, "remove", space=space, target=owner) == 204
    assert len(browser.get(TEAM).json()["spaces"]) == 1


def test_invitation_expiry_and_cancellation(browser):
    from uuid import UUID

    from cloudpilot.models import Invitation

    sign_in(browser, uuid4().hex)
    subject = uuid4().hex
    guest = second_browser()
    sign_in(guest, subject)

    def post(client, **body):
        return client.post(TEAM, headers=csrf(client), json=body).status_code

    assert post(browser, action="create", name="Studio") == 204
    space = browser.get(TEAM).json()["spaces"][1]["id"]
    for action in ["cancel", "decline", "expire"]:
        assert (
            post(
                browser,
                action="invite",
                space=space,
                email=subject + "@example.org",
                role="developer",
            )
            == 204
        )
        invitation = guest.get(TEAM).json()["invitations"][0]["id"]
        if action == "expire":
            with Session(app.state.engine) as db:
                db.get_one(Invitation, UUID(invitation)).expires_at = datetime.now(UTC) - timedelta(
                    hours=1
                )
                db.commit()
            assert post(guest, action="accept", space=space, target=invitation) == 404
        else:
            assert (
                post(
                    browser if action == "cancel" else guest,
                    action=action,
                    space=space,
                    target=invitation,
                )
                == 204
            )
        assert not guest.get(TEAM).json()["invitations"]


def test_installation_boundary(browser):
    import hashlib
    import hmac
    import json

    from cloudpilot.models import Delivery, Installation

    sign_in(browser, uuid4().hex)
    org = browser.get(TEAM).json()["spaces"][0]["id"]
    settings = app.state.settings
    settings.github_webhook_secret = SecretStr(uuid4().hex)
    with Session(app.state.engine) as db:
        db.add(Installation(organization_id=UUID(org), external_id=42))
        db.commit()
    other = second_browser()
    sign_in(other, uuid4().hex)
    assert other.get(BASE + "/catalog/" + org).status_code == 404
    body = json.dumps({"action": "deleted", "installation": {"id": 42}}).encode()
    delivery = str(uuid4())
    headers = {"x-github-event": "installation", "x-github-delivery": delivery}
    path = "/api/github/webhook"
    assert browser.post(path, content=body, headers=headers).status_code == 403
    headers["x-hub-signature-256"] = (
        "sha256="
        + hmac.new(
            settings.github_webhook_secret.get_secret_value().encode(), body, hashlib.sha256
        ).hexdigest()
    )
    assert browser.post(path, content=body, headers=headers).json() == {"accepted": True}
    assert browser.post(path, content=body, headers=headers).json() == {"accepted": False}
    with Session(app.state.engine) as db:
        assert db.scalar(select(Installation)).revoked_at
        assert db.scalar(select(Delivery)).delivery_id == UUID(delivery)
    assert browser.get(BASE + "/catalog/" + org).status_code == 409
