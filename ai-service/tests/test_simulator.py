from datetime import UTC, datetime, timedelta

import pytest

from app.simulator.environment import SERVICES
from app.simulator.generator import get_events, get_logs, get_metric_series
from app.simulator.scenarios import SCENARIOS, public_view

ONSET = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
M = timedelta(minutes=1)


def run(scenario_id):
    return [{"id": "r1", "scenario_id": scenario_id, "onset_at": ONSET}]


def series(runs, service, metric, start, end):
    return [p["value"] for p in get_metric_series(runs, service, metric, ONSET + start * M, ONSET + end * M)]


def error_rate(runs, service, start, end):
    return sum(series(runs, service, "error_count", start, end)) / sum(series(runs, service, "request_count", start, end))


def avg(values):
    return sum(values) / len(values)


def test_deterministic():
    runs = run("slow-queries")
    a = get_metric_series(runs, "order-service", "latency", ONSET - 30 * M, ONSET + 30 * M)
    b = get_metric_series(runs, "order-service", "latency", ONSET - 30 * M, ONSET + 30 * M)
    assert a == b and len(a) == 60
    assert get_logs(runs, "database-service", ONSET, ONSET + 10 * M) == get_logs(runs, "database-service", ONSET, ONSET + 10 * M)


def test_scenarios_are_well_formed():
    for sid, s in SCENARIOS.items():
        assert set(s["incident"]["affected_services"]) <= set(SERVICES), sid
        assert {e["service"] for e in s["effects"] + s["logs"] + s["events"]} <= set(SERVICES), sid
        assert {"category", "root_cause", "root_cause_service", "expected_evidence"} <= set(s["ground_truth"]), sid
        assert "ground_truth" not in public_view(sid) and "effects" not in public_view(sid)


def test_normal_operation_stays_at_baseline():
    runs = run("normal-operation")
    assert 100 < avg(series(runs, "payment-api", "latency", 0, 30)) < 140
    assert error_rate(runs, "payment-api", 0, 30) < 0.005


def test_db_pool_exhaustion_fingerprint():
    runs = run("db-connection-pool-exhaustion")
    assert max(series(runs, "database-service", "db_connections", -30, -1)) < 80
    assert min(series(runs, "database-service", "db_connections", 10, 40)) == 200
    assert error_rate(runs, "payment-api", 10, 40) > 0.1
    # Contradicting evidence for a slow-query hypothesis: query latency stays near baseline.
    assert avg(series(runs, "database-service", "latency", 10, 40)) < 12
    changes = get_events(runs, ONSET - 30 * M, ONSET, event_type="config_change")
    assert [c["key"] for c in changes] == ["report.export.concurrency"]
    assert any("Connection is not available" in log["message"] for log in get_logs(runs, "payment-api", ONSET + 10 * M, ONSET + 12 * M, "ERROR"))


def test_deployment_regression_fingerprint():
    runs = run("deployment-regression")
    assert error_rate(runs, "order-service", -30, -2) < 0.01
    assert error_rate(runs, "order-service", 2, 30) > 0.15
    assert abs(avg(series(runs, "order-service", "latency", 2, 30)) - 180) < 20
    deploys = get_events(runs, ONSET - 10 * M, ONSET, service="order-service", event_type="deployment")
    assert [d["version"] for d in deploys] == ["2.14.0"]


def test_downstream_degradation_starts_downstream():
    runs = run("downstream-degradation")

    def first_minute_above(service, threshold):
        values = series(runs, service, "latency", -10, 30)
        return next(i for i, v in enumerate(values) if v > threshold) - 10

    assert first_minute_above("notification-service", 500) < first_minute_above("order-service", 360)
    assert get_events(runs, ONSET - 120 * M, ONSET + 45 * M, service="notification-service") == []


def test_resource_exhaustion_builds_before_onset():
    runs = run("resource-exhaustion")
    assert avg(series(runs, "user-service", "memory_utilization", -120, -90)) < 55
    assert avg(series(runs, "user-service", "memory_utilization", 0, 10)) > 94
    change = get_events(runs, ONSET - 240 * M, ONSET, service="user-service", event_type="config_change")
    assert change[0]["key"] == "session.cache.max_entries"
    assert change[0]["timestamp"] == (ONSET - 190 * M).isoformat()


def test_slow_queries_fingerprint():
    runs = run("slow-queries")
    assert avg(series(runs, "database-service", "latency", 5, 30)) > 300
    assert avg(series(runs, "database-service", "cpu_utilization", 5, 30)) > 85
    # Contradicting evidence for pool exhaustion: connections rise but stay below max.
    assert max(series(runs, "database-service", "db_connections", 5, 30)) < 160


def test_recovers_after_scenario_duration():
    runs = run("deployment-regression")
    assert error_rate(runs, "order-service", 50, 80) < 0.01


def test_metric_unavailable_for_service_is_empty_not_zero():
    assert get_metric_series([], "payment-api", "db_connections", ONSET, ONSET + 5 * M) == []


def test_period_aggregation_uses_catalog_statistic():
    minutes = series([], "payment-api", "request_count", 0, 10)
    five = get_metric_series([], "payment-api", "request_count", ONSET, ONSET + 10 * M, period_seconds=300)
    assert [p["value"] for p in five] == [sum(minutes[:5]), sum(minutes[5:])]


def test_tenant_without_runs_sees_only_baseline_and_no_events():
    assert get_events([], ONSET - 10000 * M, ONSET + 10000 * M) == []
    assert error_rate([], "order-service", 0, 30) < 0.01


@pytest.mark.parametrize("service,metric,period", [("nope", "latency", 60), ("payment-api", "nope", 60), ("payment-api", "latency", 90)])
def test_invalid_queries_raise(service, metric, period):
    with pytest.raises(ValueError):
        get_metric_series([], service, metric, ONSET, ONSET + M, period)
