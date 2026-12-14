"""The investigation workflow as one LangGraph state graph.

load_context -> retrieve_knowledge -> generate_hypotheses -> plan -> execute_tools -> evaluate -> check_completion
   check_completion --continue--> plan            (iteration)
   check_completion --stop-----> report -> remember -> approval_gate -(interrupt)-> remediate -> END

State is plain JSON-able data so the Postgres checkpointer can persist it after every node; a crashed run resumes
from its last checkpoint, and the approval gate is a LangGraph interrupt resumed with the human decisions.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from psycopg.types.json import Jsonb

from app import budget, db, memory, rag, tools
from app.investigation import heuristics, prompts
from app.llm import AnthropicProvider, HeuristicProvider, LLMError, LLMResult, log_call
from app.observability import log_event
from app.simulator import store
from app.simulator.environment import SERVICES


class State(TypedDict, total=False):
    investigation_id: str
    organization_id: str
    incident: dict  # id, title, description, severity, affected_services, detected_at
    request: dict  # token_budget, provider, memory_strategy, model
    limits: dict
    memories: list[dict]
    hypotheses: list[dict]
    evidence: list[dict]
    pending_calls: list[dict]
    executed: list[dict]
    iteration: int
    events: list[dict]
    usage: dict
    completion_reason: str | None
    report: dict | None
    actions: list[dict]
    decisions: list[dict]
    remediation_results: list[dict]
    memory_episode_id: str | None
    regenerations: int
    outcome: str | None


_providers: dict[str, Any] = {}


def provider(name: str):
    if name not in _providers:
        _providers[name] = AnthropicProvider() if name == "anthropic" else HeuristicProvider(heuristics.HANDLERS)
    return _providers[name]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _event(state: State, node: str, message: str, **data) -> list[dict]:
    return state.get("events", []) + [{"at": _now(), "node": node, "message": message, **data}]


def _llm(state: State, step: str, ctx: dict) -> tuple[Any | None, dict, str | None]:
    """One budgeted LLM call. Returns (parsed or None, new usage, error or None)."""
    system, user = prompts.render(step, ctx)
    usage, limits = state["usage"], state["limits"]
    estimate = budget.estimate_tokens(system + user)
    if not budget.can_afford(usage, limits, step, estimate):
        return None, usage, "budget_exhausted"
    p = provider(state["request"]["provider"])
    try:
        result: LLMResult = p.complete(step, system, user, prompts.SCHEMAS[step], limits["model"],
                                       budget.MAX_OUTPUT_TOKENS[step], limits["effort"], ctx)
    except LLMError as e:
        log_event("llm_call_failed", step=step, error=str(e), investigation_id=state["investigation_id"])
        _store_call(state, step, None, prompts.VERSIONS[step], str(e))
        return None, usage, f"llm_error: {e}"
    log_call(step, result, prompts.VERSIONS[step])
    _store_call(state, step, result, prompts.VERSIONS[step], None)
    call = {"step": step, "model": result.model, "prompt_version": prompts.VERSIONS[step], "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens, "usage_source": result.usage_source, "latency_ms": result.latency_ms,
            "prompt_estimate": estimate}
    return result.parsed, budget.record(usage, call), None


def _store_call(state: State, step: str, r: LLMResult | None, version: str, error: str | None) -> None:
    with db.connect() as conn:
        conn.execute("""INSERT INTO ai.llm_calls (id, investigation_id, step, provider, model, prompt_version, input_tokens,
                        output_tokens, usage_source, latency_ms, status, error) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (uuid.uuid4(), state["investigation_id"], step, state["request"]["provider"], r.model if r else state["limits"]["model"],
                      version, r.input_tokens if r else 0, r.output_tokens if r else 0, r.usage_source if r else "estimate",
                      r.latency_ms if r else 0, "ok" if r else "error", error))


def _ctx(state: State, **extra) -> dict:
    return {"incident": state["incident"], "limits": state["limits"], "memories": state.get("memories", []),
            "evidence": state.get("evidence", []), "hypotheses": state.get("hypotheses", []),
            "executed": state.get("executed", []), **extra}


# ---------- nodes ----------

def load_context(state: State) -> State:
    req = state["request"]
    limits = budget.limits_for(req["token_budget"], req.get("model"))
    mems = memory.retrieve(state["organization_id"], state["incident"], req.get("memory_strategy", "banyan"), k=3)
    return {"limits": limits, "usage": budget.new_usage(req["token_budget"]), "memories": mems, "evidence": [],
            "hypotheses": [], "executed": [], "iteration": 0, "actions": [], "remediation_results": [],
            "completion_reason": None, "report": None,
            "events": _event(state, "load_context", f'Budget {req["token_budget"]} tokens ({limits["tier"]} tier, model '
                                                    f'{limits["model"]}); {len(mems)} memories via {req.get("memory_strategy", "banyan")}')}


def retrieve_knowledge(state: State) -> State:
    inc = state["incident"]
    query = f'{inc["title"]}. {inc["description"]} Affected: {", ".join(inc["affected_services"])}'
    hits = rag.search(query, doc_types=["runbook"], top_k=state["limits"]["retrieval_top_k"]) + \
        rag.search(query, doc_types=["incident_report"], top_k=2)
    evidence = []
    for i, h in enumerate(hits, 1):
        evidence.append({"id": f"K{i}", "tool": "knowledge_retrieval", "kind": "retrieved", "arguments": {"query": inc["title"]},
                         "summary": f'[{h["document_id"]} § {h["section"]}] {h["title"]}: {h["content"][:500]}',
                         "findings": [{"kind": "document", "document_id": h["document_id"], "category": h["metadata"].get("category"),
                                       "services": h["services"], "remediation": h["metadata"].get("remediation", [])}],
                         "sources": [{"document_id": h["document_id"], "chunk_id": h["chunk_id"], "title": h["title"],
                                      "section": h["section"], "version": h["version"], "score": h["score"]}],
                         "collected_at": _now()})
    return {"evidence": evidence, "events": _event(state, "retrieve_knowledge", f"Retrieved {len(hits)} knowledge chunks",
                                                   documents=[h["document_id"] for h in hits])}


def generate_hypotheses(state: State) -> State:
    """First pass, or a regeneration after every hypothesis was refuted (refuted ones are kept for the record)."""
    parsed, usage, error = _llm(state, "hypotheses", _ctx(state))
    if parsed is None:
        return {"usage": usage, "completion_reason": error, "events": _event(state, "generate_hypotheses", f"Stopped: {error}")}
    existing = state.get("hypotheses", [])
    taken = {(h["category"], h["service"]) for h in existing}
    hyps = list(existing)
    fresh = [d for d in parsed.hypotheses if (d.category, d.service) not in taken][: state["limits"]["max_hypotheses"]]
    for i, d in enumerate(fresh, len(existing) + 1):
        c = min(max(d.confidence, 0.0), 1.0)
        hyps.append({"id": f"H{i}", "category": d.category, "service": d.service, "description": d.description,
                     "prior": c, "confidence": c, "status": "active", "supporting_evidence_ids": [],
                     "contradicting_evidence_ids": [], "missing_evidence": [], "reasoning": d.reasoning, "history": [c]})
    if not fresh and existing:
        return {"usage": usage, "completion_reason": "all_hypotheses_refuted",
                "events": _event(state, "generate_hypotheses", "No new hypotheses left to test")}
    return {"hypotheses": hyps, "usage": usage, "regenerations": state.get("regenerations", -1) + 1, "completion_reason": None,
            "events": _event(state, "generate_hypotheses", f"{len(fresh)} new hypotheses: " + ", ".join(f'{h["id"]} {h["category"]}@{h["service"]}' for h in hyps[len(existing):]))}


def plan(state: State) -> State:
    limits, usage = state["limits"], state["usage"]
    room = min(limits["calls_per_iteration"], limits["max_tool_calls"] - usage["tool_calls"])
    parsed, usage, error = _llm(state, "plan", _ctx(state, max_calls=room))
    if parsed is None:
        return {"usage": usage, "pending_calls": [], "completion_reason": error, "events": _event(state, "plan", f"Stopped: {error}")}
    calls, rejected = [], []
    for c in parsed.calls[:room]:
        try:
            args = json.loads(c.arguments_json)
            if not isinstance(args, dict):
                raise ValueError("arguments must be an object")
        except ValueError as e:
            rejected.append(f"{c.tool}: {e}")
            continue
        calls.append({"tool": c.tool, "arguments": args, "hypothesis_ids": c.hypothesis_ids, "purpose": c.purpose})
    reason = "hypotheses_exhausted" if parsed.done or not calls else None
    return {"usage": usage, "pending_calls": calls, "completion_reason": reason,
            "events": _event(state, "plan", parsed.reason, calls=[f'{c["tool"]} {json.dumps(c["arguments"])}' for c in calls],
                             rejected=rejected)}


def execute_tools(state: State) -> State:
    inc = state["incident"]
    with db.connect() as conn:
        runs = store.runs_for(conn, state["organization_id"])
    ctx = tools.ToolContext(organization_id=state["organization_id"], runs=runs, now=datetime.now(UTC),
                            detected_at=datetime.fromisoformat(inc["detected_at"]))
    from app.mcp_server import execute_tool  # transport: local registry or MCP client, per OPSPILOT_TOOL_TRANSPORT
    evidence, executed, usage = list(state["evidence"]), list(state["executed"]), dict(state["usage"])
    n = sum(1 for e in evidence if e["id"].startswith("E"))
    log = []
    for call in state.get("pending_calls", []):
        ex, transport = execute_tool(call["tool"], call["arguments"], ctx)
        usage["tool_calls"] += 1
        executed.append({"tool": call["tool"], "arguments": call["arguments"], "status": ex.status})
        eid = None
        if ex.status == "ok":
            n += 1
            eid = f"E{n}"
            r = ex.result
            evidence.append({"id": eid, "tool": call["tool"], "kind": r.kind, "arguments": call["arguments"], "summary": r.summary,
                             "findings": r.findings, "sources": r.sources, "data": r.data, "collected_at": _now(),
                             "hypothesis_ids": call["hypothesis_ids"]})
        log.append(f'{call["tool"]}: {ex.status}' + (f" -> {eid}" if eid else f" ({ex.error})"))
        with db.connect() as conn:
            conn.execute("""INSERT INTO ai.tool_executions (id, investigation_id, tool, transport, arguments, status, latency_ms,
                            evidence_ids, error) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                         (uuid.uuid4(), state["investigation_id"], call["tool"], transport, Jsonb(call["arguments"]), ex.status,
                          ex.latency_ms, Jsonb([eid] if eid else []), ex.error))
    return {"evidence": evidence, "executed": executed, "usage": usage, "pending_calls": [],
            "events": _event(state, "execute_tools", f"{len(log)} tool calls", results=log)}


def evaluate(state: State) -> State:
    parsed, usage, error = _llm(state, "evaluate", _ctx(state))
    if parsed is None:
        return {"usage": usage, "completion_reason": error, "events": _event(state, "evaluate", f"Stopped: {error}")}
    known = {e["id"] for e in state["evidence"]}
    by_id = {u.hypothesis_id: u for u in parsed.updates}
    hyps, dropped = [], 0
    for h in state["hypotheses"]:
        u = by_id.get(h["id"])
        if not u:
            hyps.append(h)
            continue
        sup = [i for i in u.supporting_evidence_ids if i in known]
        con = [i for i in u.contradicting_evidence_ids if i in known]
        dropped += len(u.supporting_evidence_ids) + len(u.contradicting_evidence_ids) - len(sup) - len(con)
        c = min(max(u.confidence, 0.0), 1.0)
        hyps.append({**h, "confidence": c, "status": u.status, "supporting_evidence_ids": sup, "contradicting_evidence_ids": con,
                     "missing_evidence": u.missing_evidence, "reasoning": u.reasoning, "history": h["history"] + [c]})
    return {"hypotheses": hyps, "usage": usage, "iteration": state["iteration"] + 1,
            "events": _event(state, "evaluate", "Revised: " + ", ".join(f'{h["id"]} {h["status"]} {h["confidence"]:.2f}' for h in hyps),
                             invalid_citations_dropped=dropped)}


def check_completion(state: State) -> State:
    if state.get("completion_reason"):
        return {}
    limits, usage = state["limits"], state["usage"]
    ranked = sorted(state["hypotheses"], key=lambda h: -h["confidence"])
    reason = None
    if ranked and ranked[0]["status"] == "supported" and ranked[0]["confidence"] >= 0.75 and \
            (len(ranked) == 1 or ranked[1]["confidence"] <= ranked[0]["confidence"] - 0.25):
        reason = "sufficient_evidence"
        known = {f.get("category") for e in state["evidence"] if e["kind"] == "retrieved" for f in e["findings"]
                 if f.get("document_id", "").startswith("runbook/")}
        searched = any(c["tool"] == "search_runbooks" for c in state["executed"])
        if ranked[0]["category"] not in known | {"no_incident"} and not searched and usage["tool_calls"] < limits["max_tool_calls"]:
            # Root cause established but no runbook for it yet: one more round to find the remediation.
            return {"events": _event(state, "check_completion", "Cause established; looking up its runbook before reporting")}
    elif state["iteration"] >= limits["max_iterations"]:
        reason = "iteration_limit"
    elif usage["tool_calls"] >= limits["max_tool_calls"]:
        reason = "tool_limit"
    elif all(h["status"] == "refuted" for h in ranked):
        if state.get("regenerations", 0) < 1:
            return {"events": _event(state, "check_completion", "Every hypothesis refuted: generating new ones")}
        reason = "all_hypotheses_refuted"
    if not reason:
        return {"events": _event(state, "check_completion", "Continuing: evidence not yet sufficient")}
    return {"completion_reason": reason, "events": _event(state, "check_completion", f"Stopping: {reason}")}


def _route_after_check(state: State) -> str:
    if state.get("completion_reason"):
        return "report"
    return "generate_hypotheses" if all(h["status"] == "refuted" for h in state["hypotheses"]) else "plan"


def _route_after_hypotheses(state: State) -> str:
    return "report" if state.get("completion_reason") or not state.get("hypotheses") else "plan"


def report(state: State) -> State:
    reason = state.get("completion_reason") or "unknown"
    if not state.get("hypotheses"):
        rep = {"summary": f"Investigation stopped before forming hypotheses ({reason}).", "root_cause": "Not determined.",
               "root_cause_service": None, "category": "other", "confidence": 0.0, "timeline": [], "claims": [], "remediation": [],
               "risks": [f"Stopped early: {reason}"], "generated_by": "fallback"}
        return {"report": rep, "actions": [], "events": _event(state, "report", "No hypotheses; minimal report")}
    parsed, usage, error = _llm(state, "report", _ctx(state, completion_reason=reason))
    generated_by = state["request"]["provider"]
    if parsed is None:
        # Graceful degradation: compose the report deterministically from the evidence already gathered.
        parsed = heuristics.report(_ctx(state, completion_reason=reason))
        generated_by = f"heuristic fallback ({error})"
    rep = parsed.model_dump()
    known = {e["id"] for e in state["evidence"]}
    invalid = sorted({i for c in rep["claims"] for i in c["evidence_ids"] if i not in known})
    for part in ("claims", "timeline", "remediation"):
        for item in rep[part]:
            item["evidence_ids"] = [i for i in item["evidence_ids"] if i in known]
    rep["invalid_citations_removed"] = invalid
    rep["generated_by"] = generated_by
    rep["competing_hypotheses"] = [{k: h[k] for k in ("id", "category", "service", "confidence", "status")}
                                   for h in sorted(state["hypotheses"], key=lambda h: -h["confidence"])]
    rep["sources"] = [s for e in state["evidence"] for s in e.get("sources", [])]
    actions = [{"id": str(uuid.uuid4()), **a} for a in rep["remediation"] if a["service"] in SERVICES]
    return {"report": rep, "usage": usage, "actions": actions,
            "events": _event(state, "report", f'Report: {rep["category"]} @ {rep["root_cause_service"]} '
                                              f'(confidence {rep["confidence"]:.2f}); {len(actions)} remediation proposal(s)')}


def remember(state: State) -> State:
    rep = state["report"]
    if rep["confidence"] < 0.6:
        return {"memory_episode_id": None, "events": _event(state, "remember", "Low confidence: nothing written to memory")}
    cited = sorted({i for c in rep["claims"] for i in c["evidence_ids"]})
    node = memory.record_episode(state["organization_id"], state["investigation_id"], state["incident"], rep, cited)
    return {"memory_episode_id": node, "events": _event(state, "remember", "Recorded unverified episodic memory (new growth)" if node else "Nothing to remember")}


def approval_gate(state: State) -> State:
    if not state.get("actions"):
        return {"decisions": [], "outcome": "no_action_proposed",
                "events": _event(state, "approval_gate", "No remediation proposed; awaiting human review of the report only")}
    decisions = interrupt({"actions": state["actions"]})  # resumed with Command(resume=[{action_id, approved, decided_by, reason}])
    return {"decisions": decisions, "events": _event(state, "approval_gate", f"{len(decisions)} decision(s) received")}


def _route_after_gate(state: State) -> str:
    return "remediate" if any(d.get("approved") for d in state.get("decisions", [])) else "finish"


def remediate(state: State) -> State:
    """Execute approved actions in the simulator, then verify recovery over minutes 5-15 after the change (simulated)."""
    org, now = state["organization_id"], datetime.now(UTC)
    approved = {d["action_id"]: d for d in state["decisions"] if d.get("approved")}
    results = []
    with db.connect() as conn:
        for action in state["actions"]:
            d = approved.get(action["id"])
            if not d:
                continue
            outcome = store.execute_remediation(conn, org, action, now)
            runs = store.runs_for(conn, org)
            checked = sorted({action["service"], *state["incident"]["affected_services"]})
            health = [tools.service_health(runs, s, now + timedelta(minutes=15)) for s in checked]  # window [+5, +15] min
            recovered = all(h["status"] != "degraded" for h in health)
            results.append({"action_id": action["id"], "type": action["type"], "service": action["service"],
                            "outcome": outcome["outcome"], "recovered": recovered, "executed_at": now.isoformat(),
                            "approved_by": d.get("decided_by"), "verification": [{"service": h["service"], "status": h["status"]} for h in health]})
            if recovered and outcome["outcome"] == "mitigated":
                memory.verify_episode(org, state["investigation_id"], d.get("decided_by") or "unknown", action)
    resolved = any(r["recovered"] and r["outcome"] == "mitigated" for r in results)
    return {"remediation_results": results, "outcome": "resolved" if resolved else "not_resolved",
            "events": _event(state, "remediate", ("Resolved: " if resolved else "Not resolved: ") +
                             "; ".join(f'{r["type"]} {r["service"]} -> {r["outcome"]}, recovered={r["recovered"]}' for r in results))}


def finish(state: State) -> State:
    if state.get("outcome"):
        return {}
    return {"outcome": "remediation_rejected", "events": _event(state, "finish", "All proposed actions rejected")}


def build(checkpointer=None):
    g = StateGraph(State)
    for name, fn in [("load_context", load_context), ("retrieve_knowledge", retrieve_knowledge),
                     ("generate_hypotheses", generate_hypotheses), ("plan", plan), ("execute_tools", execute_tools),
                     ("evaluate", evaluate), ("check_completion", check_completion), ("report", report),
                     ("remember", remember), ("approval_gate", approval_gate), ("remediate", remediate), ("finish", finish)]:
        g.add_node(name, fn)
    g.add_edge(START, "load_context")
    g.add_edge("load_context", "retrieve_knowledge")
    g.add_edge("retrieve_knowledge", "generate_hypotheses")
    g.add_conditional_edges("generate_hypotheses", _route_after_hypotheses, ["plan", "report"])
    g.add_conditional_edges("plan", lambda s: "report" if s.get("completion_reason") else "execute_tools", ["execute_tools", "report"])
    g.add_edge("execute_tools", "evaluate")
    g.add_edge("evaluate", "check_completion")
    g.add_conditional_edges("check_completion", _route_after_check, ["plan", "generate_hypotheses", "report"])
    g.add_edge("report", "remember")
    g.add_edge("remember", "approval_gate")
    g.add_conditional_edges("approval_gate", _route_after_gate, ["remediate", "finish"])
    g.add_edge("remediate", "finish")
    g.add_edge("finish", END)
    return g.compile(checkpointer=checkpointer)
