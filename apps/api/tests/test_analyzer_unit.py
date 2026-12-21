import json

import pytest
from fastapi.testclient import TestClient

from cloudpilot.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_nextjs_package_json_plan(client: TestClient) -> None:
    pkg = {
        "dependencies": {"next": "16.0.0", "react": "19.0.0"},
        "scripts": {"build": "next build", "start": "next start"},
        "engines": {"node": "22.x"},
    }
    resp = client.post(
        "/api/analyze",
        json={
            "filename": "package.json",
            "content": json.dumps(pkg),
            "hours": 100,
            "hourly_inr": 12.5,
            "budget_inr": 1000,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["framework"] == "Next.js"
    assert data["runtime"] == "Node 22.x"
    assert data["manager"] == "npm"
    assert data["port"] == 3000
    assert data["build"] == "npm run build"
    assert data["start"] == "npm run start"
    assert data["dependencies"] == 2
    assert data["cpu"] == 0.5
    assert data["memory_mib"] == 1024
    assert data["cost_inr"] == 1250.0
    assert data["over_budget"] is True
    assert "USER node" in data["dockerfile"]


def test_vite_react_static_plan_and_non_npm_manager(client: TestClient) -> None:
    vite_pkg = {
        "dependencies": {"react": "19.0.0"},
        "devDependencies": {"vite": "6.0.0"},
        "scripts": {"build": "vite build"},
    }
    resp = client.post(
        "/api/analyze", json={"filename": "package.json", "content": json.dumps(vite_pkg)}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["framework"] == "React"
    assert data["port"] == 8080
    assert data["start"] == "serve dist"
    assert data["cpu"] == 0.25
    assert data["memory_mib"] == 512
    assert data["cost_inr"] is None
    assert data["over_budget"] is False
    assert "nginxinc/nginx-unprivileged" in data["dockerfile"]

    pnpm_pkg = {
        "dependencies": {"express": "5.0.0"},
        "scripts": {"start": "node index.js"},
        "packageManager": "pnpm@10.0.0",
    }
    pnpm_resp = client.post(
        "/api/analyze", json={"filename": "package.json", "content": json.dumps(pnpm_pkg)}
    )
    assert pnpm_resp.status_code == 200
    assert pnpm_resp.json()["framework"] == "Node.js"
    assert pnpm_resp.json()["manager"] == "pnpm"
    assert pnpm_resp.json()["dockerfile"] == ""


@pytest.mark.parametrize(
    "content",
    [
        "[]",
        "{not-json",
        "[" * 2000 + "]" * 2000,
        json.dumps({"dependencies": "bad", "scripts": {"start": "node a.js"}}),
        json.dumps({"engines": "bad", "scripts": {"start": "node a.js"}}),
        json.dumps({"packageManager": 123, "scripts": {"start": "node a.js"}}),
        json.dumps({"packageManager": "pip@1", "scripts": {"start": "node a.js"}}),
        json.dumps({"dependencies": {"express": "5.0.0"}, "scripts": {}}),
    ],
)
def test_invalid_package_json_rejected(client: TestClient, content: str) -> None:
    resp = client.post("/api/analyze", json={"filename": "package.json", "content": content})
    assert resp.status_code == 422


def test_python_and_fastapi_requirements(client: TestClient) -> None:
    fastapi_reqs = "# web api\nfastapi>=0.119\npydantic==2.14.0\n\n"
    resp = client.post(
        "/api/analyze", json={"filename": "requirements.txt", "content": fastapi_reqs}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["framework"] == "FastAPI"
    assert data["port"] == 8000
    assert data["dependencies"] == 2
    assert any("uvicorn" in note for note in data["notes"])
    assert "USER 10001" in data["dockerfile"]

    py_reqs = "requests==2.32.0\n"
    py_resp = client.post("/api/analyze", json={"filename": "requirements.txt", "content": py_reqs})
    assert py_resp.status_code == 200
    assert py_resp.json()["framework"] == "Python"
    assert py_resp.json()["start"] == "python main.py"


def test_dockerfile_analysis_and_validation(client: TestClient) -> None:
    no_from = client.post("/api/analyze", json={"filename": "Dockerfile", "content": "RUN echo hi"})
    assert no_from.status_code == 422

    bad_port = client.post(
        "/api/analyze",
        json={"filename": "Dockerfile", "content": "FROM alpine\nEXPOSE 70000\n"},
    )
    assert bad_port.status_code == 422

    root_df = client.post(
        "/api/analyze", json={"filename": "Dockerfile", "content": "FROM alpine\nUSER root\n"}
    )
    assert root_df.status_code == 200
    data = root_df.json()
    assert data["framework"] == "Dockerfile"
    assert data["port"] == 8080
    assert data["cpu"] == 0.5
    assert any("non-root" in note for note in data["notes"])
    assert any("8080" in note for note in data["notes"])


def test_rejects_extra_fields_and_non_finite_numbers(client: TestClient) -> None:
    assert (
        client.post(
            "/api/analyze",
            json={"filename": "Dockerfile", "content": "FROM alpine", "extra": True},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/analyze",
            content='{"filename":"Dockerfile","content":"FROM alpine","hourly_inr":NaN}',
            headers={"content-type": "application/json"},
        ).status_code
        == 422
    )
