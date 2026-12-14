import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app import tools
from app.simulator.scenarios import SCENARIOS

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
ONSET = NOW - timedelta(minutes=30)


def ctx(scenario="db-connection-pool-exhaustion", runs=None):
    if runs is None:
        runs = [{"id": "r1", "scenario_id": scenario, "onset_at": ONSET, "mitigated_at": None}]
    detection = SCENARIOS[scenario]["incident"]["detection_delay_min"]
    return tools.ToolContext(organization_id=str(uuid.uuid4()), runs=runs, now=NOW, detected_at=ONSET + timedelta(minutes=detection))


def test_registry_has_the_seven_tools_with_schemas():
    names = {s["name"] for s in tools.schemas()}
    assert names == {"search_logs", "get_metrics", "get_deployment_history", "get_service_health", "get_service_dependencies",
                     "search_runbooks", "search_historical_incidents"}
    assert all(s["input_schema"]["type"] == "object" for s in tools.schemas())
    assert "organization_id" not in str(tools.schemas())  # tenancy is never a model-chosen argument


@pytest.mark.parametrize("name,args,why", [
    ("drop_table", {}, "unknown tool"),
    ("get_metrics", {"service": "payment-api", "metrics": ["latency"], "sql": "DROP TABLE x"}, "extra"),
    ("get_metrics", {"service": "billing", "metrics": ["latency"]}, "service"),
    ("get_metrics", {"service": "payment-api", "metrics": []}, "metrics"),
    ("search_logs", {"service": "payment-api", "limit": 500}, "limit"),
    ("get_metrics", {"service": "payment-api", "metrics": ["latency"], "start": "2026-06-01T10:00:00"}, "timezone"),
])
def test_invalid_calls_are_rejected_not_executed(name, args, why):
    ex = tools.execute(name, args, ctx())
    assert ex.status == "rejected" and ex.result is None


def test_window_validation_is_an_error_result():
    ex = tools.execute("get_metrics", {"service": "payment-api", "metrics": ["latency"],
                                       "start": (NOW - timedelta(days=9)).isoformat(), "end": (NOW - timedelta(days=8)).isoformat()}, ctx())
    assert ex.status == "error" and "7 days" in ex.error


def test_metrics_detect_saturated_pool_with_onset():
    ex = tools.execute("get_metrics", {"service": "database-service", "metrics": ["db_connections", "latency"]}, ctx())
    assert ex.status == "ok"
    f = {x["metric"]: x for x in ex.result.findings}
    assert f["db_connections"]["state"] == "saturated" and f["db_connections"]["onset"]
    assert f["latency"]["state"] == "normal"  # pool exhaustion, not slow queries


def test_metric_not_emitted_is_unavailable_not_zero():
    ex = tools.execute("get_metrics", {"service": "payment-api", "metrics": ["db_connections"]}, ctx())
    assert ex.result.data["db_connections"] == {"available": False}


def test_logs_are_grouped_and_classified():
    ex = tools.execute("search_logs", {"service": "payment-api", "level": "ERROR"}, ctx())
    sigs = {f["signature"] for f in ex.result.findings}
    assert "connection_pool_timeout" in sigs
    assert ex.result.data["groups"][0]["count"] > 10


def test_deployment_history_finds_triggering_change():
    ex = tools.execute("get_deployment_history", {}, ctx())
    keys = [f["detail"] for f in ex.result.findings]
    assert any(k.startswith("report.export.concurrency") for k in keys)


def test_health_and_dependencies():
    health = {f["service"]: f["status"] for f in tools.execute("get_service_health", {}, ctx()).result.findings}
    assert health["payment-api"] == "degraded" and health["database-service"] == "at_risk"
    deps = tools.execute("get_service_dependencies", {"service": "notification-service"}, ctx()).result.data
    assert deps == {"service": "notification-service", "calls": ["smtp-relay"], "called_by": ["order-service"]}


def test_other_tenant_sees_healthy_estate():
    other = ctx(runs=[])  # another organization: no runs of this scenario
    health = {f["service"]: f["status"] for f in tools.execute("get_service_health", {}, other).result.findings}
    assert set(health.values()) == {"healthy"}


def test_timeout_is_reported(monkeypatch):
    import time
    slow = tools.Tool("get_service_dependencies", "slow", tools.GetServiceDependenciesArgs, lambda c, a: time.sleep(1))
    monkeypatch.setitem(tools.TOOLS, "get_service_dependencies", slow)
    ex = tools.execute("get_service_dependencies", {"service": "payment-api"}, ctx(), timeout=0.05)
    assert ex.status == "timeout"


def test_unexpected_failure_does_not_leak_details(monkeypatch):
    def boom(c, a):
        raise RuntimeError("secret connection string")
    monkeypatch.setitem(tools.TOOLS, "get_service_dependencies", tools.Tool("get_service_dependencies", "x", tools.GetServiceDependenciesArgs, boom))
    ex = tools.execute("get_service_dependencies", {"service": "payment-api"}, ctx())
    assert ex.status == "error" and "secret" not in ex.error


def test_runbook_search_returns_attributed_sources(prepared_db):
    ex = tools.execute("search_runbooks", {"query": "database connections exhausted, connection timeouts"}, ctx())
    assert ex.result.kind == "retrieved"
    assert ex.result.sources[0]["document_id"] == "runbook/db-connection-exhaustion"
    assert ex.result.sources[0]["chunk_id"].startswith("runbook/db-connection-exhaustion#")
