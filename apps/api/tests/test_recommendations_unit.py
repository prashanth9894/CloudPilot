from fastapi.testclient import TestClient

from cloudpilot.main import app


def test_recommendations_boundaries_and_budget_warnings() -> None:
    client = TestClient(app)

    # Missing telemetry falls back to baseline with warning
    base = client.post(
        "/api/v1/recommend",
        json={"workload": "api", "monthly_hours": 100, "budget_inr": 1000},
    )
    assert base.status_code == 200
    data = base.json()
    assert data["cpu"] == 0.25
    assert data["memory_mib"] == 512
    assert data["estimated_cost_inr"] == 125.0
    assert data["over_budget"] is False
    assert any("telemetry" in w.lower() for w in data["warnings"])

    # High utilization scales up and triggers budget warning
    hot = client.post(
        "/api/v1/recommend",
        json={
            "workload": "ssr",
            "monthly_hours": 720,
            "budget_inr": 1000,
            "observed_cpu_pct": 85,
            "observed_memory_pct": 60,
        },
    )
    assert hot.status_code == 200
    hot_data = hot.json()
    assert hot_data["cpu"] == 1.0
    assert hot_data["memory_mib"] == 2048
    assert hot_data["over_budget"] is True
    assert any("exceeds budget" in w.lower() for w in hot_data["warnings"])

    # Low utilization scales down from ssr tier
    cool = client.post(
        "/api/v1/recommend",
        json={
            "workload": "ssr",
            "monthly_hours": 100,
            "budget_inr": 1000,
            "observed_cpu_pct": 10,
            "observed_memory_pct": 20,
        },
    )
    assert cool.status_code == 200
    assert cool.json()["cpu"] == 0.25
    assert cool.json()["memory_mib"] == 512

    # Invalid inputs rejected
    assert (
        client.post(
            "/api/v1/recommend", json={"workload": "api", "observed_cpu_pct": 150}
        ).status_code
        == 422
    )
