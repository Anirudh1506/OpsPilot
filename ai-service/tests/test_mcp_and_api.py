import asyncio
import socket
import threading
import time
import uuid

import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app import mcp_server
from app.main import app
from tests.conftest import scenario_incident

AUTH = {"X-Internal-Token": "test-internal-token"}


@pytest.fixture(scope="module")
def server(prepared_db):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(5)


def _client(url, headers):
    return Client(streamable_http_client(f"{url}/mcp/", http_client=httpx2.AsyncClient(headers=headers)))


def test_mcp_discovery_and_resources(server):
    async def go():
        async with _client(server, AUTH) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            services = await c.read_resource("opspilot://services")
            runbook = await c.read_resource("opspilot://runbooks/slow-queries")
            return names, services, runbook
    names, services, runbook = asyncio.run(go())
    assert names == {"search_logs", "get_metrics", "get_deployment_history", "get_service_health", "get_service_dependencies",
                     "search_runbooks", "search_historical_incidents"}
    assert "notification-service" in services.contents[0].text
    assert "migrations" in runbook.contents[0].text


def test_mcp_requires_internal_token(server):
    r = httpx2.post(f"{server}/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401


def test_mcp_tool_call_is_scoped_by_headers(server):
    org, incident = scenario_incident("db-connection-pool-exhaustion")
    headers = {**AUTH, "X-Organization-Id": org, "X-Detected-At": incident["detected_at"]}

    async def go(h):
        async with _client(server, h) as c:
            return await c.call_tool("get_metrics", {"service": "database-service", "metrics": ["db_connections"]})
    result = asyncio.run(go(headers))
    assert result.structured_content["status"] == "ok"
    assert result.structured_content["result"]["findings"][0]["state"] == "saturated"
    other = asyncio.run(go({**headers, "X-Organization-Id": str(uuid.uuid4())}))
    assert other.structured_content["result"]["findings"][0]["state"] == "normal"  # another tenant's estate is healthy
    missing = asyncio.run(go(AUTH))
    assert missing.is_error


def test_investigation_over_mcp_transport(server, monkeypatch):
    from app.investigation import runner
    monkeypatch.setenv("OPSPILOT_TOOL_TRANSPORT", "mcp")
    monkeypatch.setenv("OPSPILOT_MCP_URL", f"{server}/mcp/")
    org, incident = scenario_incident("deployment-regression")
    iid = runner.start(org, incident, {"token_budget": 60_000, "memory_strategy": "none", "provider": "heuristic"}, background=False)
    inv = runner.get(iid, org)
    assert inv["progress"]["report"]["category"] == "deployment_regression"
    from app import db
    with db.connect() as conn:
        transports = {r["transport"] for r in conn.execute("SELECT transport FROM ai.tool_executions WHERE investigation_id = %s", (iid,))}
    assert transports == {"mcp"}


def test_api_start_poll_and_validation(prepared_db):
    with TestClient(app) as client:
        org, incident = scenario_incident("resource-exhaustion")
        body = {"organization_id": org, "incident": incident, "token_budget": 40_000}
        assert client.post("/internal/investigations", json=body).status_code == 401
        assert client.post("/internal/investigations", headers=AUTH, json={**body, "token_budget": 100}).status_code == 422
        assert client.post("/internal/investigations", headers=AUTH,
                           json={**body, "incident": {**incident, "affected_services": ["mainframe"]}}).status_code == 422
        r = client.post("/internal/investigations", headers=AUTH, json=body)
        assert r.status_code == 202 and r.json()["provider"] == "heuristic"
        iid = r.json()["id"]
        for _ in range(100):
            inv = client.get(f"/internal/investigations/{iid}", headers=AUTH, params={"organization_id": org}).json()
            if inv["status"] not in ("QUEUED", "RUNNING"):
                break
            time.sleep(0.1)
        assert inv["status"] == "AWAITING_APPROVAL"
        assert client.get(f"/internal/investigations/{iid}", headers=AUTH, params={"organization_id": str(uuid.uuid4())}).status_code == 404
        bad = client.post(f"/internal/investigations/{iid}/decisions", headers=AUTH,
                          json={"organization_id": org, "decisions": [{"action_id": str(uuid.uuid4()), "approved": True, "decided_by": "x"}]})
        assert bad.status_code == 409
        cfg = client.get("/internal/config", headers=AUTH).json()
        assert cfg["default_provider"] == "heuristic" and "key" not in str(cfg.get("budget_tiers"))
