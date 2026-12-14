"""Deterministic baseline reasoner: the HeuristicProvider's implementation of each LLM step.

It reads the same structured context the prompts are rendered from and returns the same schemas. Its rules
encode the diagnostic checks of the runbooks (saturated connections, onset ordering, change timing, log
signatures). It never sees scenario ground truth: only tool findings, retrieved documents and memory.
"""

import json
from datetime import datetime, timedelta

from app.investigation.prompts import (Claim, EvaluationOut, HypothesesOut, HypothesisDraft, HypothesisUpdate, PlanOut,
                                       PlannedCall, ProposedAction, ReportOut, TimelineEntry)
from app.llm import dumps
from app.simulator.environment import DEPENDENCIES, SERVICES

DB = "database-service"
SIMULATED = set(SERVICES)


def _deps(service: str) -> list[str]:
    return [d for d in DEPENDENCIES[service] if d in SIMULATED and d != DB]


def _candidates(incident: dict) -> list[tuple[str, str]]:
    affected = incident["affected_services"]
    out = [("connection_pool_exhaustion", DB), ("slow_queries", DB)]
    for s in affected:
        out += [("deployment_regression", s), ("resource_exhaustion", s)]
        out += [("downstream_degradation", d) for d in _deps(s)]
    out.append(("no_incident", affected[0]))
    return list(dict.fromkeys(out))


DESCRIPTIONS = {
    "connection_pool_exhaustion": "{s} has run out of connections; callers time out acquiring one",
    "slow_queries": "Queries on {s} became slow (e.g. a missing index), slowing its callers",
    "deployment_regression": "A recent deployment of {s} introduced a defect",
    "downstream_degradation": "{s}, a dependency of the affected service, degraded and slowed its callers",
    "resource_exhaustion": "{s} is exhausting memory or CPU",
    "no_incident": "No production fault on {s}; the report is not supported by telemetry",
}


def generate_hypotheses(ctx: dict) -> HypothesesOut:
    incident = ctx["incident"]
    text = f'{incident["title"]} {incident["description"]}'.lower()
    doc_rank = {}
    for e in ctx["evidence"]:
        for i, f in enumerate(e["findings"]):
            if f.get("category") and f["category"] not in doc_rank:
                doc_rank[f["category"]] = len(doc_rank)
    scored = []
    for category, service in _candidates(incident):
        prior, why = 0.2, []
        if category in doc_rank:
            prior += 0.25 / (1 + doc_rank[category])
            why.append("matches retrieved runbook/incident history")
        for m in ctx.get("memories", []):
            if m.get("category") == category and service in m.get("services", []):
                prior += 0.15 if m["verified"] else 0.05
                why.append(f'organizational memory "{m["title"]}"' + (" (verified)" if m["verified"] else ""))
                break
        if category in ("connection_pool_exhaustion", "slow_queries") and len(incident["affected_services"]) > 1:
            prior += 0.1
            why.append("several services affected, consistent with a shared dependency")
        if category == "no_incident" and incident["severity"] == "SEV4" and "no alert" in text:
            prior += 0.2
            why.append("low severity report without alerts")
        scored.append((round(min(prior, 0.6), 3), category, service, why))
    taken = {(h["category"], h["service"]) for h in ctx["hypotheses"]}
    scored = sorted((c for c in scored if (c[1], c[2]) not in taken), key=lambda x: -x[0])
    # Diversity first: the best candidate of each category, then the rest by score.
    firsts, seen = [], set()
    for c in scored:
        if c[1] not in seen:
            seen.add(c[1])
            firsts.append(c)
    ordered = firsts + [c for c in scored if c not in firsts]
    chosen = ordered[: ctx["limits"]["max_hypotheses"]]
    if chosen and not any(c[1] == "no_incident" for c in chosen) and incident["severity"] == "SEV4" \
            and any(c[1] == "no_incident" for c in scored):
        chosen[-1] = next(c for c in scored if c[1] == "no_incident")
    return HypothesesOut(hypotheses=[
        HypothesisDraft(category=c, service=s, description=DESCRIPTIONS[c].format(s=s), confidence=p,
                        reasoning="; ".join(why) or "plausible for the affected services")
        for p, c, s, why in chosen])


def _checks(h: dict, incident: dict) -> list[tuple[str, dict]]:
    s, primary = h["service"], incident["affected_services"][0]
    detected = datetime.fromisoformat(incident["detected_at"])
    return {
        "connection_pool_exhaustion": [("get_metrics", {"service": DB, "metrics": ["db_connections", "latency"]}),
                                       ("search_logs", {"service": primary, "level": "ERROR"}),
                                       ("get_deployment_history", {})],
        "slow_queries": [("get_metrics", {"service": DB, "metrics": ["db_connections", "latency"]}),
                         ("search_logs", {"service": DB, "level": "WARN"}),
                         ("get_deployment_history", {})],
        "deployment_regression": [("get_deployment_history", {}),
                                  ("get_metrics", {"service": s, "metrics": ["error_rate", "latency"]}),
                                  ("search_logs", {"service": s, "level": "ERROR"})],
        "resource_exhaustion": [("get_metrics", {"service": s, "metrics": ["memory_utilization", "cpu_utilization"],
                                                 "start": (detected - timedelta(hours=4)).isoformat()}),
                                ("search_logs", {"service": s}),
                                ("get_deployment_history", {})],
        "downstream_degradation": [("get_service_dependencies", {"service": primary}),
                                   ("get_metrics", {"service": s, "metrics": ["error_rate", "latency"]}),
                                   ("search_logs", {"service": primary, "level": "WARN"}),
                                   ("get_metrics", {"service": primary, "metrics": ["error_rate", "latency"]})],
        "no_incident": [("get_metrics", {"service": s, "metrics": ["error_rate", "latency", "request_count"]}),
                        ("get_deployment_history", {})],
    }.get(h["category"], [])


def call_key(tool: str, args: dict) -> str:
    return tool + dumps(dict(sorted(args.items())))


def plan(ctx: dict) -> PlanOut:
    done_keys = {call_key(c["tool"], c["arguments"]) for c in ctx["executed"]}
    calls: list[PlannedCall] = []
    if not ctx["executed"]:
        calls.append(PlannedCall(tool="get_service_health", arguments_json="{}", hypothesis_ids=[], purpose="Establish current impact"))
    active = sorted((h for h in ctx["hypotheses"] if h["status"] != "refuted"), key=lambda h: -h["confidence"])
    for h in active:
        for tool, args in _checks(h, ctx["incident"]):
            key = call_key(tool, args)
            if key in done_keys or len(calls) >= ctx["max_calls"]:
                continue
            existing = next((c for c in calls if call_key(c.tool, json.loads(c.arguments_json)) == key), None)
            if existing:
                existing.hypothesis_ids.append(h["id"])
                continue
            calls.append(PlannedCall(tool=tool, arguments_json=dumps(args), hypothesis_ids=[h["id"]],
                                     purpose=f'Test {h["id"]} ({h["category"]} @ {h["service"]})'))
    have_runbook = {f.get("category") for e in ctx["evidence"] if e["kind"] == "retrieved" for f in e["findings"]
                    if f.get("document_id", "").startswith("runbook/")}
    for h in active[:1]:
        if h["confidence"] >= 0.6 and h["category"] not in have_runbook and h["category"] != "no_incident":
            # Query with the symptoms actually observed (log messages behind the support), not just the label.
            observed = [f["message"] for e in ctx["evidence"] if e["id"] in h["supporting_evidence_ids"]
                        for f in e["findings"] if f.get("kind") == "log"][:2]
            args = {"query": (DESCRIPTIONS[h["category"]].format(s=h["service"]) + ". " + " ".join(observed))[:290], "top_k": 2}
            if call_key("search_runbooks", args) not in done_keys and len(calls) < ctx["max_calls"]:
                calls.append(PlannedCall(tool="search_runbooks", arguments_json=dumps(args), hypothesis_ids=[h["id"]],
                                         purpose=f'Find the runbook for {h["category"]}'))
    if not calls:
        return PlanOut(done=True, reason="Every planned check for the remaining hypotheses has been made.", calls=[])
    return PlanOut(done=False, reason=f"{len(calls)} checks discriminate between the open hypotheses.", calls=calls)


class _Facts:
    """Index of tool findings by kind, each paired with the evidence id it came from."""

    def __init__(self, evidence: list[dict], detected_at: str):
        self.detected = datetime.fromisoformat(detected_at)
        self.metrics: dict[tuple[str, str], tuple[str, dict]] = {}
        self.logs: list[tuple[str, dict]] = []
        self.changes: list[tuple[str, dict]] = []
        self.health: dict[str, tuple[str, dict]] = {}
        self.change_history_checked: list[tuple[str, str | None]] = []
        for e in evidence:
            if e["tool"] == "get_deployment_history":
                self.change_history_checked.append((e["id"], e["arguments"].get("service")))
            for f in e["findings"]:
                kind = f.get("kind")
                if kind == "metric":
                    self.metrics[(f["service"], f["metric"])] = (e["id"], f)
                elif kind == "log":
                    self.logs.append((e["id"], f))
                elif kind == "change":
                    self.changes.append((e["id"], f))
                elif kind == "health":
                    self.health[f["service"]] = (e["id"], f)

    def metric(self, service, metric):
        return self.metrics.get((service, metric), (None, None))

    def log_sigs(self, service=None, signatures=()):
        return [(eid, f) for eid, f in self.logs if (service is None or f["service"] == service) and f["signature"] in signatures]

    def recent_changes(self, service=None, change_type=None, within_min=60):
        return [(eid, f) for eid, f in self.changes
                if (service is None or f["service"] == service) and (change_type is None or f["change_type"] == change_type)
                and -15 <= f["minutes_before_detection"] <= within_min]

    def history_covers(self, service):
        return next((eid for eid, s in self.change_history_checked if s in (None, service)), None)


def _score(h: dict, facts: _Facts, incident: dict) -> HypothesisUpdate:
    c, s = h["category"], h["service"]
    sup, con, missing, why = [], [], [], []
    delta = 0.0

    def support(eid, weight, reason):
        nonlocal delta
        delta += weight
        sup.append(eid)
        why.append("+ " + reason)

    def contradict(eid, weight, reason):
        nonlocal delta
        delta -= weight
        con.append(eid)
        why.append("- " + reason)

    if c == "connection_pool_exhaustion":
        eid, m = facts.metric(DB, "db_connections")
        if m is None:
            missing.append("database-service db_connections")
        elif m["state"] == "saturated":
            support(eid, 0.35, f'db_connections at {m["peak"]} (saturated)')
        else:
            contradict(eid, 0.45, f'db_connections peak {m["peak"]} below the limit')
        for eid, f in facts.log_sigs(signatures=("connection_pool_timeout",))[:2]:
            support(eid, 0.15, f'{f["service"]} logs connection-pool timeouts')
        for eid, f in facts.recent_changes(change_type="config_change")[:1]:
            support(eid, 0.1, f'config change {f["detail"]} on {f["service"]} shortly before detection')
        eid, m = facts.metric(DB, "latency")
        if m and m["state"] == "spike":
            contradict(eid, 0.15, "database query latency is high (points to slow queries instead)")
    elif c == "slow_queries":
        eid, m = facts.metric(DB, "latency")
        if m is None:
            missing.append("database-service query latency")
        elif m["state"] == "spike":
            support(eid, 0.35, f'database latency {m["baseline"]:.0f} -> {m["peak"]:.0f} ms')
        else:
            contradict(eid, 0.45, "database query latency at baseline")
        for eid, f in facts.log_sigs(DB, ("slow_query",))[:1]:
            support(eid, 0.2, "slow query log entries on database-service")
        for eid, f in facts.recent_changes(DB, "deployment")[:1]:
            support(eid, 0.15, f'database-service deployment {f["detail"]} shortly before detection')
        eid, m = facts.metric(DB, "db_connections")
        if m and m["state"] == "saturated":
            contradict(eid, 0.1, "connections saturated (pool exhaustion pattern)")
    elif c == "deployment_regression":
        deploys = facts.recent_changes(s, "deployment", within_min=45)
        covered = facts.history_covers(s)
        if deploys:
            support(deploys[0][0], 0.3, f'{s} deployed {deploys[0][1]["detail"]} {deploys[0][1]["minutes_before_detection"]} min before detection')
        elif covered:
            contradict(covered, 0.4, f"no deployment of {s} shortly before the incident")
        else:
            missing.append(f"{s} deployment history")
        eid, m = facts.metric(s, "error_rate")
        if m is None:
            missing.append(f"{s} error rate")
        elif m["state"] == "spike":
            support(eid, 0.15, f'{s} error rate {m["baseline"]:.2%} -> {m["peak"]:.2%}')
        else:
            contradict(eid, 0.2, f"{s} error rate at baseline")
        exc = facts.log_sigs(s, ("application_exception",))
        if exc:
            support(exc[0][0], 0.2, f'new exception in {s} logs: {exc[0][1]["message"][:80]}')
        db_conn = facts.metric(DB, "db_connections")
        if db_conn[1] and db_conn[1]["state"] == "saturated":
            contradict(db_conn[0], 0.2, "shared database exhausted, a cause outside this service")
    elif c == "resource_exhaustion":
        eid, m = facts.metric(s, "memory_utilization")
        if m is None:
            missing.append(f"{s} memory utilization")
        elif m["state"] in ("high",):
            support(eid, 0.35, f'{s} memory peak {m["peak"]}% (baseline {m["baseline"]:.0f}%)')
        else:
            contradict(eid, 0.45, f"{s} memory within normal range")
        oom = facts.log_sigs(s, ("out_of_memory", "gc_pressure"))
        if oom:
            support(oom[0][0], 0.25, f"{s} logs GC pressure / OutOfMemoryError")
        cfg = facts.recent_changes(s, "config_change", within_min=360)
        if cfg and m and m["state"] == "high":
            support(cfg[0][0], 0.1, f'config change {cfg[0][1]["detail"]} hours before detection')
    elif c == "downstream_degradation":
        primary = incident["affected_services"][0]
        eid_l, lat = facts.metric(s, "latency")
        eid_e, err = facts.metric(s, "error_rate")
        if lat is None and err is None:
            missing.append(f"{s} latency and error rate")
        elif (lat and lat["state"] == "spike") or (err and err["state"] == "spike"):
            support(eid_l or eid_e, 0.25, f"{s} latency/error rate anomalous")
        else:
            contradict(eid_l or eid_e, 0.45, f"{s} latency and errors at baseline")
        slow = [x for x in facts.log_sigs(primary, ("downstream_slow_call",)) if x[1]["target"] == s]
        if slow:
            support(slow[0][0], 0.3, f"{primary} logs slow calls to {s}")
        _, caller = facts.metric(primary, "latency")
        if lat and caller and lat.get("onset") and caller.get("onset") and lat["onset"] < caller["onset"]:
            support(eid_l, 0.1, f"{s} degraded ({lat['onset']}) before {primary} ({caller['onset']})")
    elif c == "no_incident":
        anomalies = [(eid, f) for (svc, _), (eid, f) in facts.metrics.items() if svc == s and f["state"] != "normal"]
        normal = [(eid, f) for (svc, _), (eid, f) in facts.metrics.items() if svc == s and f["state"] == "normal"]
        health = facts.health.get(s)
        if anomalies:
            contradict(anomalies[0][0], 0.5, f'{s} {anomalies[0][1]["metric"]} is anomalous')
        elif normal:
            support(normal[0][0], 0.3, f"{s} metrics at baseline")
        else:
            missing.append(f"{s} metrics")
        if health and health[1]["status"] == "healthy":
            support(health[0], 0.2, f"{s} healthy now")
        elif health:
            contradict(health[0], 0.3, f'{s} is {health[1]["status"]}')

    confidence = round(min(0.97, max(0.02, h["prior"] + delta)), 3)
    status = "supported" if confidence >= 0.7 and len(sup) >= 2 else "refuted" if confidence <= 0.15 else "active"
    return HypothesisUpdate(hypothesis_id=h["id"], confidence=confidence, status=status,
                            supporting_evidence_ids=list(dict.fromkeys(sup)), contradicting_evidence_ids=list(dict.fromkeys(con)),
                            missing_evidence=missing, reasoning="; ".join(why) or "no relevant evidence yet")


def evaluate(ctx: dict) -> EvaluationOut:
    facts = _Facts(ctx["evidence"], ctx["incident"]["detected_at"])
    return EvaluationOut(updates=[_score(h, facts, ctx["incident"]) for h in ctx["hypotheses"]])


def _resolve_action(template: dict, h: dict, facts: _Facts) -> dict | None:
    """Turn a runbook remediation template into a concrete action, or None if its target can't be identified."""
    if template.get("service"):
        return {k: template.get(k) for k in ("type", "service", "key", "value", "version")}
    if template.get("target") == "triggering_service":
        # The service that made the triggering change, else the hypothesis's own service; never the shared database.
        changes = facts.recent_changes(None if h["service"] == DB else h["service"], within_min=360)
        service = changes[0][1]["service"] if changes else h["service"]
        if service == DB:
            return None
        return {"type": template["type"], "service": service, "key": None, "value": None, "version": None}
    if template.get("target") == "triggering_change":
        wanted = "deployment" if template["type"] == "rollback_deployment" else "config_change"
        scope = h["service"] if h["category"] in ("deployment_regression", "resource_exhaustion", "slow_queries") else None
        changes = facts.recent_changes(scope, wanted, within_min=360)
        if not changes:
            return None
        f = changes[0][1]
        if wanted == "deployment":
            return {"type": "rollback_deployment", "service": f["service"], "key": None, "value": None, "version": f["detail"]}
        return {"type": template["type"], "service": f["service"], "key": f["detail"].split(":")[0], "value": None, "version": None}
    return None


def report(ctx: dict) -> ReportOut:
    incident, hypotheses, evidence = ctx["incident"], ctx["hypotheses"], ctx["evidence"]
    facts = _Facts(evidence, incident["detected_at"])
    ranked = sorted(hypotheses, key=lambda h: -h["confidence"])
    best = ranked[0]
    conclusive = best["status"] == "supported" and (len(ranked) == 1 or ranked[1]["confidence"] < best["confidence"] - 0.15)
    claims, timeline, remediation, risks = [], [], [], []

    for eid in best["supporting_evidence_ids"]:
        e = next(x for x in evidence if x["id"] == eid)
        claims.append(Claim(type="fact", text=e["summary"][:400], evidence_ids=[eid]))
    docs = [e for e in evidence if e["kind"] == "retrieved" and any(f.get("category") == best["category"] for f in e["findings"])]
    for e in docs[:1]:
        claims.append(Claim(type="retrieved", text=f'Matching knowledge: {e["summary"][:300]}', evidence_ids=[e["id"]]))

    if best["category"] == "no_incident" and conclusive:
        root_cause = f'No production fault found on {best["service"]}: telemetry is at baseline and nothing changed.'
    elif conclusive:
        root_cause = best["description"]
        trigger = [f for _, f in facts.recent_changes(within_min=360)
                   if f["service"] == best["service"] or best["category"] == "connection_pool_exhaustion"]
        if trigger:
            root_cause += f'; triggered by {trigger[0]["change_type"].replace("_", " ")} {trigger[0]["detail"]} on {trigger[0]["service"]}'
        root_cause += "."
    else:
        root_cause = "Inconclusive: the evidence gathered does not single out one cause."
        risks.append("Root cause not established; more investigation is needed before changing production.")

    claims.append(Claim(type="inference", text=f'{best["id"]} ({best["category"]} @ {best["service"]}) is the most likely '
                                                f'explanation at confidence {best["confidence"]:.2f}: {best["reasoning"]}',
                        evidence_ids=best["supporting_evidence_ids"]))

    if conclusive and best["category"] != "no_incident":
        for e in docs:
            templates = next(f for f in e["findings"] if f.get("category") == best["category"]).get("remediation", [])
            for t in templates:
                action = _resolve_action(t, best, facts)
                if action and not remediation:  # the runbook's first applicable action only: one change at a time
                    remediation.append(ProposedAction(**action, rationale=t.get("description", ""),
                                                      risk="restart only relieves symptoms" if action["type"] == "restart_service" else "low: reverts a recent change",
                                                      evidence_ids=[e["id"]] + best["supporting_evidence_ids"][:2]))
            if remediation:
                break
        if not remediation:
            risks.append("No runbook remediation applies to the identified cause; manual mitigation needed.")
    for a in remediation:
        claims.append(Claim(type="recommendation", text=f'{a.type} on {a.service}' + (f' ({a.key or a.version})' if a.key or a.version else "")
                            + f": {a.rationale}", evidence_ids=a.evidence_ids))

    for eid, f in facts.changes:
        if -15 <= f["minutes_before_detection"] <= 360:
            timeline.append(TimelineEntry(time=f["timestamp"], event=f'{f["change_type"]} {f["service"]} {f["detail"]}', evidence_ids=[eid]))
    for (svc, metric), (eid, f) in facts.metrics.items():
        if f.get("onset"):
            timeline.append(TimelineEntry(time=f["onset"], event=f'{svc} {metric} {f["state"]} (peak {f["peak"]})', evidence_ids=[eid]))
    seen = set()
    for eid, f in facts.logs:
        if f["level"] != "INFO" and (f["service"], f["signature"]) not in seen:
            seen.add((f["service"], f["signature"]))
            timeline.append(TimelineEntry(time=f["first_seen"], event=f'{f["service"]} first {f["level"]}: {f["message"][:90]}', evidence_ids=[eid]))
    timeline.append(TimelineEntry(time=incident["detected_at"], event="Incident detected", evidence_ids=[]))
    timeline.sort(key=lambda t: t.time)

    others = [h for h in ranked[1:] if h["status"] != "refuted"]
    if others:
        risks.append("Competing hypotheses not fully excluded: " + ", ".join(f'{h["id"]} {h["category"]} ({h["confidence"]:.2f})' for h in others))
    if ctx["completion_reason"] in ("budget_exhausted", "tool_limit", "iteration_limit"):
        risks.append(f'Investigation stopped early ({ctx["completion_reason"]}); conclusions rest on partial evidence.')

    summary = (f'{incident["title"]}: ' + (root_cause if conclusive else "no single root cause established.")
               + f' Confidence {best["confidence"]:.2f}. {len(evidence)} evidence items from {sum(1 for e in evidence if e["kind"] == "fact")} tool calls.')
    return ReportOut(summary=summary, root_cause=root_cause, root_cause_service=best["service"] if conclusive else None,
                     category=best["category"] if conclusive else "other", confidence=best["confidence"] if conclusive else min(best["confidence"], 0.5),
                     timeline=timeline, claims=claims, remediation=remediation, risks=risks)


HANDLERS = {"hypotheses": generate_hypotheses, "plan": plan, "evaluate": evaluate, "report": report}
