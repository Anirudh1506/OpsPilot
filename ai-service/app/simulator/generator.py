"""Deterministic telemetry generation.

Every function is pure: the same runs and query always give the same data, which is what makes
benchmark investigations reproducible. Data exists for any time range: healthy baseline everywhere,
with each run's scenario effects applied around its onset.
"""

import hashlib
import random
from datetime import datetime, timedelta
from statistics import fmean
from typing import NotRequired, TypedDict

from app.metrics_catalog import METRICS_CATALOG
from app.simulator.environment import DB_MAX_CONNECTIONS, METRIC_SOURCES, SERVICES
from app.simulator.scenarios import ROUTINE_EVENTS, SCENARIOS

MINUTE = timedelta(minutes=1)


class Run(TypedDict):
    id: str
    scenario_id: str
    onset_at: datetime  # timezone-aware UTC
    mitigated_at: NotRequired[datetime | None]  # set when an approved remediation fixed the cause


def _active(run: Run, t: datetime) -> bool:
    """Scenario effects apply until the scenario ends on its own or a remediation mitigates it."""
    if _minutes_since_onset(run, t) >= SCENARIOS[run["scenario_id"]]["duration_min"]:
        return False
    return not run.get("mitigated_at") or t < run["mitigated_at"]


def _rng(*parts: object) -> random.Random:
    # hash() is randomized per process; sha256 keeps seeds stable across runs and machines.
    digest = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return random.Random(int.from_bytes(digest[:8]))


def _minutes(start: datetime, end: datetime):
    t = start.replace(second=0, microsecond=0)
    if t < start:
        t += MINUTE
    while t < end:
        yield t
        t += MINUTE


def _minutes_since_onset(run: Run, t: datetime) -> float:
    return (t - run["onset_at"]).total_seconds() / 60


def _signals(service: str, t: datetime, runs: list[Run]) -> dict[str, float]:
    signals = dict(SERVICES[service])
    for run in runs:
        scenario = SCENARIOS[run["scenario_id"]]
        m = _minutes_since_onset(run, t)
        if not _active(run, t):
            continue  # over or mitigated: back to baseline
        for effect in scenario["effects"]:
            if effect["service"] != service or m < effect["start"]:
                continue
            key = effect["signal"]
            current = signals[key]
            target = effect["to"] if "to" in effect else current * effect["factor"]
            progress = min(1.0, (m - effect["start"] + 1) / max(effect["ramp"], 1))
            signals[key] = current + (target - current) * progress
    return signals


def minute_metrics(service: str, t: datetime, runs: list[Run]) -> dict[str, float]:
    s = _signals(service, t, runs)
    # Noise depends only on service and minute, so a scenario changes the signal, not the noise.
    rng = _rng("metrics", service, t.isoformat())
    requests = round(s["rpm"] * (1 + rng.uniform(-0.05, 0.05)))
    values = {
        "request_count": requests,
        "error_count": round(requests * s["error_rate"] * (1 + rng.uniform(-0.2, 0.2))),
        "latency": round(s["latency"] * (1 + rng.uniform(-0.08, 0.08)), 1),
        "cpu_utilization": round(min(100.0, max(0.0, s["cpu"] + rng.uniform(-3, 3))), 1),
        "memory_utilization": round(min(100.0, max(0.0, s["memory"] + rng.uniform(-1, 1))), 1),
    }
    if "connections" in s:
        # A saturated pool stays pinned at the ceiling; noise only applies below it.
        noisy = s["connections"] if s["connections"] >= DB_MAX_CONNECTIONS else s["connections"] + rng.uniform(-5, 5)
        values["db_connections"] = min(DB_MAX_CONNECTIONS, max(0, round(noisy)))
    return values


_AGGREGATE = {"Sum": sum, "Average": fmean, "Maximum": max}


def get_metric_series(runs: list[Run], service: str, metric: str, start: datetime, end: datetime,
                      period_seconds: int = 60) -> list[dict]:
    """Datapoints aggregated per period with the catalog's statistic. Empty if the service doesn't emit the metric."""
    if service not in SERVICES:
        raise ValueError(f"unknown service: {service}")
    if metric not in METRICS_CATALOG:
        raise ValueError(f"unknown metric: {metric}")
    if period_seconds <= 0 or period_seconds % 60:
        raise ValueError("period_seconds must be a positive multiple of 60")
    if metric in METRIC_SOURCES and METRIC_SOURCES[metric] not in SERVICES[service]:
        return []  # e.g. db_connections on payment-api: unavailable, not zero

    aggregate = _AGGREGATE[METRICS_CATALOG[metric]["statistic"]]
    buckets: dict[datetime, list[float]] = {}
    for t in _minutes(start, end):
        bucket = datetime.fromtimestamp(t.timestamp() // period_seconds * period_seconds, t.tzinfo)
        buckets.setdefault(bucket, []).append(minute_metrics(service, t, runs)[metric])
    return [{"timestamp": b.isoformat(), "value": round(aggregate(v), 3)} for b, v in sorted(buckets.items())]


# Healthy background noise: (level, message, probability per minute). Realistic logs are never empty.
_BASELINE_LOGS: dict[str, list[tuple[str, str, float]]] = {
    "payment-api": [("INFO", "Payment authorized", 0.6), ("WARN", "Card declined: insufficient funds", 0.25)],
    "user-service": [("INFO", "User login succeeded", 0.6), ("WARN", "Login failed: invalid password", 0.2)],
    "order-service": [("INFO", "Order created", 0.6), ("WARN", "Inventory reservation retry (attempt 1)", 0.05)],
    "notification-service": [("INFO", "Email sent", 0.5)],
    "database-service": [("INFO", "checkpoint complete", 0.1), ("INFO", "automatic vacuum of table \"public.sessions\"", 0.05)],
}


def get_logs(runs: list[Run], service: str, start: datetime, end: datetime, level: str | None = None) -> list[dict]:
    if service not in SERVICES:
        raise ValueError(f"unknown service: {service}")
    entries: list[dict] = []
    for t in _minutes(start, end):
        rng = _rng("logs", service, t.isoformat())
        for lvl, message, probability in _BASELINE_LOGS[service]:
            if rng.random() < probability:
                entries.append({"timestamp": t + timedelta(seconds=rng.randrange(60)), "level": lvl, "message": message})
        for run in runs:
            scenario = SCENARIOS[run["scenario_id"]]
            m = round(_minutes_since_onset(run, t))
            for log in scenario["logs"]:
                if log["service"] == service and log["start"] <= m and _active(run, t) \
                        and (m - log["start"]) % log["every"] == 0:
                    entries.append({"timestamp": t + timedelta(seconds=rng.randrange(60)), "level": log["level"],
                                    "message": log["message"]})
    if level:
        entries = [e for e in entries if e["level"] == level]
    entries.sort(key=lambda e: e["timestamp"])
    return [{**e, "service": service, "timestamp": e["timestamp"].isoformat()} for e in entries]


def get_events(runs: list[Run], start: datetime, end: datetime, service: str | None = None,
               event_type: str | None = None) -> list[dict]:
    """Deployments and config changes in [start, end)."""
    events = []
    for run in runs:
        for event in ROUTINE_EVENTS + SCENARIOS[run["scenario_id"]]["events"]:
            at = run["onset_at"] + timedelta(minutes=event["offset_min"])
            if start <= at < end and service in (None, event["service"]) and event_type in (None, event["type"]):
                fields = {k: v for k, v in event.items() if k != "offset_min"}
                events.append({**fields, "timestamp": at.isoformat()})
    return sorted(events, key=lambda e: e["timestamp"])
