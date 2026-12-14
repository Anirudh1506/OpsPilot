"""Operational tools the investigation agent may call.

Each tool is read-only and has a strict Pydantic argument model, a typed result and structured findings.
The organization is never a tool argument: it comes from the ToolContext the trusted caller builds, so a
model can't reach another tenant's telemetry. There is no tool for shell, SQL or external actions;
remediation is a separate, approval-gated path (see app/investigation/remediation.py).
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import fmean
from typing import Annotated, Any, Callable, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from app.observability import log_event
from app.simulator import generator
from app.simulator.environment import DB_MAX_CONNECTIONS, DEPENDENCIES, SERVICES
from app.simulator.generator import Run

ServiceName = Literal["payment-api", "user-service", "order-service", "notification-service", "database-service"]
MetricName = Literal["request_count", "error_count", "error_rate", "latency", "cpu_utilization", "memory_utilization",
                     "db_connections"]
assert set(ServiceName.__args__) == set(SERVICES)

TOOL_TIMEOUT_SECONDS = 10
MAX_WINDOW = timedelta(hours=48)
MAX_LOOKBACK = timedelta(days=7)


@dataclass
class ToolContext:
    organization_id: str
    runs: list[Run]  # the org's simulated estate, loaded by the caller
    now: datetime
    detected_at: datetime  # anchors default time windows on the incident


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Window(_Args):
    start: AwareDatetime | None = Field(None, description="Window start (ISO 8601). Default: 90 minutes before detection.")
    end: AwareDatetime | None = Field(None, description="Window end (ISO 8601). Default: 30 minutes after detection, capped at now.")


class SearchLogsArgs(_Window):
    service: ServiceName
    query: Annotated[str, Field(max_length=200)] | None = Field(None, description="Case-insensitive substring filter.")
    level: Literal["ERROR", "WARN", "INFO"] | None = None
    limit: Annotated[int, Field(ge=1, le=50)] = 15


class GetMetricsArgs(_Window):
    service: ServiceName
    metrics: Annotated[list[MetricName], Field(min_length=1, max_length=7)]
    period_seconds: Annotated[int, Field(ge=60, le=3600, multiple_of=60)] = 300


class GetDeploymentHistoryArgs(_Window):
    service: ServiceName | None = Field(None, description="Only this service. Default: all services.")
    start: AwareDatetime | None = Field(None, description="Default: 24 hours before detection.")


class GetServiceHealthArgs(_Args):
    services: Annotated[list[ServiceName], Field(max_length=5)] | None = Field(None, description="Default: all services.")


class GetServiceDependenciesArgs(_Args):
    service: ServiceName


class SearchDocsArgs(_Args):
    query: Annotated[str, Field(min_length=3, max_length=300)]
    services: Annotated[list[ServiceName], Field(max_length=5)] | None = None
    top_k: Annotated[int, Field(ge=1, le=8)] = 3


class ToolResult(BaseModel):
    summary: str  # one factual paragraph; what the model reads
    data: Any  # compact structured payload
    findings: list[dict] = []  # machine-readable observations (anomalies, log signatures, changes)
    kind: Literal["fact", "retrieved"] = "fact"
    sources: list[dict] = []  # for retrieved knowledge: document attribution


class ToolError(Exception):
    """Raised by a handler for an expected, reportable failure (bad window, unknown resource)."""


def _window(ctx: ToolContext, args: _Window, default_start: timedelta = timedelta(minutes=90)) -> tuple[datetime, datetime]:
    start = args.start or ctx.detected_at - default_start
    end = min(args.end or ctx.detected_at + timedelta(minutes=30), ctx.now)
    if start >= end:
        raise ToolError("start must be before end (and before now)")
    if end - start > MAX_WINDOW:
        raise ToolError("window longer than 48 hours")
    if start < ctx.now - MAX_LOOKBACK:
        raise ToolError("start more than 7 days ago")
    return start, end


# ---------- metrics ----------

def _series(ctx: ToolContext, service: str, metric: str, start: datetime, end: datetime, period: int) -> list[dict]:
    if metric != "error_rate":
        return generator.get_metric_series(ctx.runs, service, metric, start, end, period)
    requests = generator.get_metric_series(ctx.runs, service, "request_count", start, end, period)
    errors = generator.get_metric_series(ctx.runs, service, "error_count", start, end, period)
    return [{"timestamp": r["timestamp"], "value": round(e["value"] / r["value"], 4) if r["value"] else 0.0}
            for r, e in zip(requests, errors)]


def classify_metric(metric: str, baseline: float, values: list[float]) -> str:
    peak, low = max(values), min(values)
    if metric == "db_connections" and peak >= 0.95 * DB_MAX_CONNECTIONS:
        return "saturated"
    if metric == "error_rate" and peak >= max(5 * baseline, 0.02):
        return "spike"
    if metric in ("latency", "error_count") and peak >= 2 * max(baseline, 1e-9):
        return "spike"
    if metric in ("cpu_utilization", "memory_utilization"):
        if peak >= 85:
            return "high"
        if peak >= baseline + 15:
            return "elevated"
    if metric == "db_connections" and peak >= 1.8 * baseline:
        return "elevated"
    if metric == "request_count" and low <= 0.5 * baseline:
        return "drop"
    return "normal"


def get_metrics(ctx: ToolContext, args: GetMetricsArgs) -> ToolResult:
    start, end = _window(ctx, args)
    out, findings, lines = {}, [], []
    for metric in dict.fromkeys(args.metrics):
        minute = _series(ctx, args.service, metric, start, end, 60)
        if not minute:
            out[metric] = {"available": False}
            lines.append(f"{metric}: not emitted by {args.service}")
            continue
        # Baseline: the same window one day earlier (day-over-day comparison).
        day = timedelta(days=1)
        base_vals = [p["value"] for p in _series(ctx, args.service, metric, start - day, end - day, 60)]
        vals = [p["value"] for p in minute]
        baseline = fmean(base_vals)
        state = classify_metric(metric, baseline, vals)
        onset = None
        if state != "normal":
            peak = max(vals)
            threshold = baseline + 0.5 * (peak - baseline)
            onset = next((p["timestamp"] for p in minute if p["value"] >= threshold), None)
        stats = {"baseline": round(baseline, 4), "mean": round(fmean(vals), 4), "peak": max(vals), "min": min(vals),
                 "last": vals[-1], "state": state, "onset": onset}
        out[metric] = {**stats, "series": _series(ctx, args.service, metric, start, end, args.period_seconds)}
        findings.append({"kind": "metric", "service": args.service, "metric": metric, **stats})
        lines.append(f"{metric}: baseline {stats['baseline']}, peak {stats['peak']}, last {stats['last']} -> {state}"
                     + (f" (from {onset})" if onset else ""))
    summary = f"Metrics for {args.service} {start.isoformat()}..{end.isoformat()}: " + "; ".join(lines)
    return ToolResult(summary=summary, data=out, findings=findings)


# ---------- logs ----------

LOG_SIGNATURES: list[tuple[str, re.Pattern]] = [
    ("connection_pool_timeout", re.compile(r"connection is not available|obtain jdbc connection|acquiring connection|connection slots", re.I)),
    ("out_of_memory", re.compile(r"OutOfMemoryError|OOMKilled", re.I)),
    ("gc_pressure", re.compile(r"GC pause", re.I)),
    ("slow_query", re.compile(r"duration: [\d.]+ ms\s+statement", re.I)),
    ("query_timeout", re.compile(r"QueryTimeoutException|statement timeout", re.I)),
    ("downstream_slow_call", re.compile(r"Slow call to ([\w-]+)", re.I)),
    ("external_timeout", re.compile(r"timed out", re.I)),
    ("application_exception", re.compile(r"\w+(Exception|Error)\b")),
    ("config_change_effect", re.compile(r"\w+\.\w+[\w.]*=\d+")),
]


def log_signature(message: str) -> tuple[str, str | None]:
    for name, pattern in LOG_SIGNATURES:
        m = pattern.search(message)
        if m:
            return name, (m.group(1) if name == "downstream_slow_call" else None)
    return "other", None


def search_logs(ctx: ToolContext, args: SearchLogsArgs) -> ToolResult:
    start, end = _window(ctx, args)
    entries = generator.get_logs(ctx.runs, args.service, start, end, args.level)
    if args.query:
        entries = [e for e in entries if args.query.lower() in e["message"].lower()]
    groups: dict[str, dict] = {}
    for e in entries:
        g = groups.setdefault(e["message"], {"message": e["message"], "level": e["level"], "count": 0,
                                             "first_seen": e["timestamp"], "last_seen": e["timestamp"]})
        g["count"] += 1
        g["last_seen"] = e["timestamp"]
    rank = {"ERROR": 0, "WARN": 1, "INFO": 2}
    top = sorted(groups.values(), key=lambda g: (rank[g["level"]], -g["count"]))[: args.limit]
    findings = []
    for g in top:
        sig, target = log_signature(g["message"])
        g["signature"] = sig
        if g["level"] != "INFO" or sig != "other":
            findings.append({"kind": "log", "service": args.service, "signature": sig, "target": target, "level": g["level"],
                             "count": g["count"], "first_seen": g["first_seen"], "message": g["message"][:160]})
    lines = [f'{g["count"]}x {g["level"]} "{g["message"][:120]}" ({g["first_seen"]}..{g["last_seen"]})' for g in top]
    summary = (f"{len(entries)} log entries for {args.service} {start.isoformat()}..{end.isoformat()}"
               + (f" matching '{args.query}'" if args.query else "") + ". " + "; ".join(lines[:8]))
    return ToolResult(summary=summary, data={"total": len(entries), "groups": top}, findings=findings)


# ---------- changes, health, dependencies ----------

def get_deployment_history(ctx: ToolContext, args: GetDeploymentHistoryArgs) -> ToolResult:
    start, end = _window(ctx, args, default_start=timedelta(hours=24))
    events = generator.get_events(ctx.runs, start, end, service=args.service)
    findings = [{"kind": "change", "service": e["service"], "change_type": e["type"], "timestamp": e["timestamp"],
                 "minutes_before_detection": round((ctx.detected_at - datetime.fromisoformat(e["timestamp"])).total_seconds() / 60),
                 "detail": e.get("version") or f'{e.get("key")}: {e.get("old")} -> {e.get("new")}'} for e in events]
    lines = [f'{f["timestamp"]} {f["change_type"]} {f["service"]} {f["detail"]} ({f["minutes_before_detection"]} min before detection)'
             for f in findings]
    summary = f"{len(events)} deployments/config changes {start.isoformat()}..{end.isoformat()}" + \
              (f" for {args.service}" if args.service else "") + (": " + "; ".join(lines) if lines else ".")
    return ToolResult(summary=summary, data=events, findings=findings)


def service_health(runs: list[Run], service: str, at: datetime) -> dict:
    """Status from the 10 minutes before `at`, compared with the same window one day earlier."""
    start, day = at - timedelta(minutes=10), timedelta(days=1)

    def stats(s: datetime, e: datetime) -> dict:
        rows = [generator.minute_metrics(service, t, runs) for t in generator._minutes(s, e)]
        req = sum(r["request_count"] for r in rows) or 1
        out = {"error_rate": round(sum(r["error_count"] for r in rows) / req, 4),
               "latency": round(fmean(r["latency"] for r in rows), 1),
               "cpu": round(fmean(r["cpu_utilization"] for r in rows), 1),
               "memory": round(fmean(r["memory_utilization"] for r in rows), 1)}
        if "db_connections" in rows[0]:
            out["connections"] = max(r["db_connections"] for r in rows)
        return out

    now, base = stats(start, at), stats(start - day, at - day)
    reasons = []
    if now["error_rate"] >= max(5 * base["error_rate"], 0.02):
        reasons.append(f'error rate {now["error_rate"]:.1%} (baseline {base["error_rate"]:.2%})')
    if now["latency"] >= 2 * base["latency"]:
        reasons.append(f'latency {now["latency"]}ms (baseline {base["latency"]}ms)')
    degraded = bool(reasons)
    if now.get("connections", 0) >= 0.95 * DB_MAX_CONNECTIONS:
        reasons.append(f'connections {now["connections"]}/{DB_MAX_CONNECTIONS}')
    for key in ("cpu", "memory"):
        if now[key] >= 85:
            reasons.append(f"{key} {now[key]}%")
    status = "degraded" if degraded else "at_risk" if reasons else "healthy"
    return {"service": service, "status": status, "reasons": reasons, "current": now, "baseline": base}


def get_service_health(ctx: ToolContext, args: GetServiceHealthArgs) -> ToolResult:
    report = [service_health(ctx.runs, s, ctx.now) for s in (args.services or list(SERVICES))]
    findings = [{"kind": "health", "service": r["service"], "status": r["status"], "reasons": r["reasons"]} for r in report]
    summary = "Service health (last 10 min vs same time yesterday): " + "; ".join(
        f'{r["service"]} {r["status"]}' + (f' ({", ".join(r["reasons"])})' if r["reasons"] else "") for r in report)
    return ToolResult(summary=summary, data=report, findings=findings)


def get_service_dependencies(ctx: ToolContext, args: GetServiceDependenciesArgs) -> ToolResult:
    calls = DEPENDENCIES[args.service]
    called_by = sorted(s for s, deps in DEPENDENCIES.items() if args.service in deps)
    summary = f"{args.service} calls [{', '.join(calls) or 'nothing'}]; called by [{', '.join(called_by) or 'nothing'}]."
    return ToolResult(summary=summary, data={"service": args.service, "calls": calls, "called_by": called_by},
                      findings=[{"kind": "dependency", "service": args.service, "calls": calls, "called_by": called_by}])


# ---------- knowledge ----------

def _search_docs(doc_type: str):
    def handler(ctx: ToolContext, args: SearchDocsArgs) -> ToolResult:
        from app import rag  # deferred: rag pulls in the embedder
        hits = rag.search(args.query, doc_types=[doc_type], services=args.services, top_k=args.top_k)
        sources = [{"document_id": h["document_id"], "chunk_id": h["chunk_id"], "title": h["title"], "section": h["section"],
                    "score": h["score"]} for h in hits]
        findings = [{"kind": "document", "document_id": h["document_id"], "category": h["metadata"].get("category"),
                     "services": h["services"], "remediation": h["metadata"].get("remediation", [])} for h in hits]
        summary = f"{len(hits)} {doc_type} result(s) for '{args.query}': " + " | ".join(
            f'[{h["document_id"]} § {h["section"]}] {h["content"][:300]}' for h in hits)
        return ToolResult(summary=summary, data=[{**s, "content": h["content"]} for s, h in zip(sources, hits)],
                          findings=findings, kind="retrieved", sources=sources)
    return handler


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[_Args]
    handler: Callable[[ToolContext, Any], ToolResult]


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("search_logs", "Search one service's logs in a time window; returns message groups with counts and first/last seen.",
         SearchLogsArgs, search_logs),
    Tool("get_metrics", "Metric statistics and series for one service, compared with the same window a day earlier.",
         GetMetricsArgs, get_metrics),
    Tool("get_deployment_history", "Deployments and configuration changes in a time window, optionally for one service.",
         GetDeploymentHistoryArgs, get_deployment_history),
    Tool("get_service_health", "Current health status of services from the last 10 minutes of telemetry.",
         GetServiceHealthArgs, get_service_health),
    Tool("get_service_dependencies", "Which services a service calls and which call it.",
         GetServiceDependenciesArgs, get_service_dependencies),
    Tool("search_runbooks", "Semantic + keyword search over operational runbooks.", SearchDocsArgs, _search_docs("runbook")),
    Tool("search_historical_incidents", "Semantic + keyword search over past incident reports.", SearchDocsArgs,
         _search_docs("incident_report")),
]}

_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tool")


class ToolExecution(BaseModel):
    tool: str
    arguments: dict
    status: Literal["ok", "error", "rejected", "timeout"]
    latency_ms: int
    result: ToolResult | None = None
    error: str | None = None


def execute(name: str, arguments: dict, ctx: ToolContext, timeout: float = TOOL_TIMEOUT_SECONDS) -> ToolExecution:
    """Validate and run one tool call. Never raises: failures come back as a status the agent can reason about."""
    started = time.perf_counter()

    def done(status: str, result: ToolResult | None = None, error: str | None = None) -> ToolExecution:
        ex = ToolExecution(tool=name, arguments=arguments, status=status, result=result, error=error,
                           latency_ms=round((time.perf_counter() - started) * 1000))
        log_event("tool_executed", tool=name, status=status, latency_ms=ex.latency_ms, organization_id=ctx.organization_id,
                  error=error)
        return ex

    tool = TOOLS.get(name)
    if tool is None:
        return done("rejected", error=f"unknown tool: {name}")
    try:
        args = tool.args_model.model_validate(arguments)
    except ValidationError as e:
        return done("rejected", error="invalid arguments: " + "; ".join(
            f'{".".join(map(str, err["loc"]))}: {err["msg"]}' for err in e.errors()))
    future = _pool.submit(tool.handler, ctx, args)
    try:
        return done("ok", result=future.result(timeout=timeout))
    except FutureTimeout:
        return done("timeout", error=f"timed out after {timeout}s")
    except (ToolError, ValueError) as e:
        return done("error", error=str(e))
    except Exception as e:  # unexpected: report the type only, details go to the log
        log_event("tool_failed", tool=name, error=repr(e))
        return done("error", error=f"internal error ({type(e).__name__})")


def schemas() -> list[dict]:
    """Tool definitions for discovery (MCP, prompts): name, description, JSON schema."""
    return [{"name": t.name, "description": t.description, "input_schema": t.args_model.model_json_schema()} for t in TOOLS.values()]


def signatures() -> str:
    """Compact tool listing for prompts, derived from the JSON schemas: name(arg: type = default) - description."""
    def kind(p: dict) -> str:
        p = next((x for x in p.get("anyOf", []) if x.get("type") != "null"), p)
        if "enum" in p:
            return "Service" if set(p["enum"]) == set(SERVICES) else "|".join(p["enum"])
        if p.get("type") == "array":
            return f'list[{kind(p["items"])}]'
        return "datetime" if p.get("format") == "date-time" else p.get("type", "any")
    lines = [f"Service = {'|'.join(SERVICES)}"]
    for t in TOOLS.values():
        schema = t.args_model.model_json_schema()
        required = set(schema.get("required", []))
        args = [f"{n}: {kind(p)}" + ("" if n in required else f" = {p.get('default')!r}") for n, p in schema["properties"].items()]
        lines.append(f"- {t.name}({', '.join(args)}) - {t.description}")
    return "\n".join(lines)
