from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from cloudpilot.health import DependencyChecks
from cloudpilot.main import app, get_checks


def test_liveness_needs_no_connections() -> None:
    response = TestClient(app).get("/health")
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"
    assert len(response.headers["x-request-id"]) == 32


@pytest.mark.parametrize(
    ("pg", "cache"), [(True, True), (True, False), (False, True), (False, False)]
)
def test_dependency_failure(pg: bool, cache: bool) -> None:
    from unittest.mock import MagicMock

    engine, redis = MagicMock(), Mock()
    if not pg:
        engine.connect.side_effect = SQLAlchemyError("private")
    if not cache:
        redis.ping.side_effect = RedisError("private")
    app.dependency_overrides[get_checks] = lambda: DependencyChecks(engine, redis)
    try:
        response = TestClient(app).get("/ready")
        assert response.status_code == (200 if pg and cache else 503)
        assert response.json() == {
            "postgres": pg,
            "redis": cache,
            "status": "ready" if pg and cache else "unavailable",
        }
    finally:
        app.dependency_overrides.clear()


def test_unexpected_failure_is_redacted() -> None:
    def fail() -> None:
        raise RuntimeError("private")

    app.dependency_overrides[get_checks] = fail
    try:
        response = TestClient(app).get("/ready")
        assert response.status_code == 500
        assert "private" not in response.text
    finally:
        app.dependency_overrides.clear()
