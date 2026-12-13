import uuid

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.simulator import store

AUTH = {"X-Internal-Token": "test-internal-token"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # runs lifespan: creates the sim schema in the test database
        yield c


def test_rejects_missing_or_wrong_token(client):
    assert client.get("/internal/simulator/scenarios").status_code == 401
    assert client.get("/internal/simulator/scenarios", headers={"X-Internal-Token": "nope"}).status_code == 401


def test_scenarios_hide_ground_truth(client):
    body = client.get("/internal/simulator/scenarios", headers=AUTH).json()
    assert len(body) == 6
    assert all("ground_truth" not in s and "effects" not in s for s in body)


def test_services_include_dependencies(client):
    services = {s["name"]: s["dependencies"] for s in client.get("/internal/simulator/services", headers=AUTH).json()}
    assert "notification-service" in services["order-service"]


def test_create_run_persists_and_is_tenant_scoped(client):
    org, other_org = uuid.uuid4(), uuid.uuid4()
    r = client.post("/internal/simulator/runs", headers=AUTH, json={
        "organization_id": str(org), "scenario_id": "deployment-regression", "onset_at": "2026-01-15T10:00:30+00:00"})
    assert r.status_code == 201
    body = r.json()
    assert body["onset_at"] == "2026-01-15T10:00:00Z"  # floored to the minute
    assert body["incident"]["started_at"] == "2026-01-15T10:03:00Z"  # onset + detection delay
    assert body["incident"]["affected_services"] == ["order-service"]
    with db.connect() as conn:
        assert [r["id"] for r in store.runs_for(conn, org)] == [body["id"]]
        assert store.runs_for(conn, other_org) == []


def test_create_run_defaults_onset_to_recent_past(client):
    r = client.post("/internal/simulator/runs", headers=AUTH, json={"organization_id": str(uuid.uuid4()), "scenario_id": "slow-queries"})
    assert r.status_code == 201


@pytest.mark.parametrize("payload,status", [
    ({"organization_id": str(uuid.uuid4()), "scenario_id": "nope"}, 404),
    ({"organization_id": "not-a-uuid", "scenario_id": "slow-queries"}, 422),
    ({"organization_id": str(uuid.uuid4()), "scenario_id": "slow-queries", "onset_at": "2026-01-15T10:00:00"}, 422),  # naive
])
def test_create_run_validation(client, payload, status):
    assert client.post("/internal/simulator/runs", headers=AUTH, json=payload).status_code == status


def test_correlation_id_round_trip(client):
    r = client.get("/health", headers={"X-Correlation-ID": "abc-123"})
    assert r.headers["X-Correlation-ID"] == "abc-123"
    assert client.get("/health").headers["X-Correlation-ID"]  # generated when absent
