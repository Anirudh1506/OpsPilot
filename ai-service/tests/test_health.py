from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)


def test_health_up(monkeypatch):
    monkeypatch.setattr(main, "database_status", lambda: "UP")
    assert client.get("/health").json() == {"service": "ai-service", "status": "UP", "database": "UP"}


def test_health_degraded_when_database_down(monkeypatch):
    monkeypatch.setattr(main, "database_status", lambda: "DOWN")
    body = client.get("/health").json()
    assert body["status"] == "DEGRADED" and body["database"] == "DOWN"


def test_database_status_unreachable(monkeypatch):
    monkeypatch.setattr(main.db, "DATABASE_URL", "postgresql://x:x@127.0.0.1:1/x")
    assert main.database_status() == "DOWN"
