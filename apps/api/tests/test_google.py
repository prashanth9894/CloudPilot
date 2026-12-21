from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from redis.exceptions import RedisError

from cloudpilot.auth import google
from cloudpilot.auth.routes import limit
from cloudpilot.config import Settings


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"email_verified": False},
        {"azp": "other"},
        {"aud": "other"},
        {"nonce": "different"},
        {"iss": "https://other.example.org"},
        {"sub": ""},
        {"email": "invalid"},
    ],
)
def test_verified_profile(monkeypatch, change):
    settings = Settings(postgres_password=uuid4().hex, google_client_id="test")
    post = Mock(return_value=Mock(status_code=200, json=lambda: {"id_token": "test-token"}))
    verifier = Mock(
        return_value={
            "sub": "subject",
            "email": "User@example.org",
            "email_verified": True,
            "nonce": "nonce",
            "iss": google.ISSUER,
            "aud": "test",
            **change,
        }
    )
    monkeypatch.setattr(google.requests, "post", post)
    monkeypatch.setattr(google.id_token, "verify_oauth2_token", verifier)
    if change:
        with pytest.raises(google.ProviderError):
            google.exchange(settings, "code", "verifier", "nonce")
    else:
        result = google.exchange(settings, "code", "verifier", "nonce")
        assert result.email == "user@example.org"
        assert verifier.call_args.args[2] == "test"
        assert post.call_args.kwargs["data"]["code_verifier"] == "verifier"


def test_rate_limiter_fails_closed():
    request = Mock()
    request.app.state.redis.pipeline.side_effect = RedisError()
    with pytest.raises(HTTPException) as exc:
        limit(request, "test", 1)
    assert exc.value.status_code == 503
