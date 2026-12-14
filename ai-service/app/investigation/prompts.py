"""Versioned prompts and the structured outputs each step must return.

Bump a step's version whenever its prompt or schema changes; every LLM call records the version it used.
System prompts are static (cacheable); everything incident-specific goes in the user message.
"""

from typing import Literal

from pydantic import BaseModel

from app import tools
from app.llm import dumps

VERSIONS = {"hypotheses": "hypotheses.v1", "plan": "plan.v1", "evaluate": "evaluate.v1", "report": "report.v1"}

Category = Literal["connection_pool_exhaustion", "slow_queries", "deployment_regression", "downstream_degradation",
                   "resource_exhaustion", "no_incident", "other"]
ToolName = Literal["search_logs", "get_metrics", "get_deployment_history", "get_service_health", "get_service_dependencies",
                   "search_runbooks", "search_historical_incidents"]
ActionType = Literal["restart_service", "rollback_deployment", "revert_config", "set_config"]
assert set(ToolName.__args__) == set(tools.TOOLS)


class HypothesisDraft(BaseModel):
    category: Category
    service: tools.ServiceName
    description: str
    confidence: float
    reasoning: str


class HypothesesOut(BaseModel):
    hypotheses: list[HypothesisDraft]


class PlannedCall(BaseModel):
    tool: ToolName
    arguments_json: str  # JSON object; validated against the tool's schema before execution
    hypothesis_ids: list[str]
    purpose: str


class PlanOut(BaseModel):
    done: bool
    reason: str
    calls: list[PlannedCall]


class HypothesisUpdate(BaseModel):
    hypothesis_id: str
    confidence: float
    status: Literal["active", "supported", "refuted"]
    supporting_evidence_ids: list[str]
    contradicting_evidence_ids: list[str]
    missing_evidence: list[str]
    reasoning: str


class EvaluationOut(BaseModel):
    updates: list[HypothesisUpdate]


class Claim(BaseModel):
    type: Literal["fact", "retrieved", "inference", "recommendation"]
    text: str
    evidence_ids: list[str]


class TimelineEntry(BaseModel):
    time: str
    event: str
    evidence_ids: list[str]


class ProposedAction(BaseModel):
    type: ActionType
    service: tools.ServiceName
    key: str | None
    value: str | None
    version: str | None
    rationale: str
    risk: str
    evidence_ids: list[str]


class ReportOut(BaseModel):
    summary: str
    root_cause: str
    root_cause_service: tools.ServiceName | None
    category: Category
    confidence: float
    timeline: list[TimelineEntry]
    claims: list[Claim]
    remediation: list[ProposedAction]
    risks: list[str]


SCHEMAS = {"hypotheses": HypothesesOut, "plan": PlanOut, "evaluate": EvaluationOut, "report": ReportOut}

_ROLE = """You are OpsPilot, an incident investigator for a production estate of five services
(payment-api, user-service, order-service, notification-service, database-service).
Work only from the incident, the evidence and the retrieved documents you are given. Never invent evidence ids,
metrics, log lines or changes. Keep facts (observed in tool evidence), retrieved knowledge (documents),
inferences and recommendations distinct."""

SYSTEM = {
    "hypotheses": _ROLE + """
Task: propose competing root-cause hypotheses for the incident. Each names a category and the service where the
cause lies (which may differ from the service showing symptoms). Give an initial confidence in [0, 1] and say why.
Include a 'no_incident' hypothesis when the report might not be backed by telemetry. Respect the maximum count.""",
    "plan": _ROLE + """
Task: choose the next tool calls that best discriminate between the active hypotheses. Prefer calls that could refute
the current favourite. Do not repeat a call already made. arguments_json must be a JSON object valid for the tool's
input schema (organization scope is added by the system; do not pass it). Set done=true with a reason when the
evidence already settles the question or nothing useful is left to check. Respect the maximum number of calls.""",
    "evaluate": _ROLE + """
Task: revise every hypothesis in light of the evidence. For each, list the ids of supporting and contradicting
evidence, what evidence is still missing, an updated confidence in [0, 1], and a status: 'supported' when the evidence
clearly establishes it, 'refuted' when evidence contradicts it, else 'active'. Cite only evidence ids you were given.""",
    "report": _ROLE + """
Task: write the final incident report. Every claim cites evidence ids; claims of type 'fact' cite tool evidence,
'retrieved' cite document evidence. The timeline is ordered by time. Propose remediation only from these action types:
restart_service, rollback_deployment, revert_config, set_config, preferring the action the retrieved runbook gives
for this failure mode. Remediation is executed only after human approval. State confidence honestly; when the
evidence is inconclusive, say so and propose no action.""",
}


def _evidence_digest(evidence: list[dict], max_chars: int) -> str:
    """Newest evidence first until the character budget is spent; older items are listed by id only."""
    lines, used = [], 0
    for e in reversed(evidence):
        line = f'[{e["id"]}] ({e["kind"]}, {e["tool"]}) {e["summary"]}'
        if used + len(line) > max_chars:
            line = f'[{e["id"]}] ({e["kind"]}, {e["tool"]}) summary omitted for context budget'
        lines.append(line)
        used += len(line)
    return "\n".join(reversed(lines))


def render(step: str, ctx: dict) -> tuple[str, str]:
    limits, incident = ctx["limits"], ctx["incident"]
    parts = [f"Incident: {dumps(incident)}"]
    if step == "hypotheses" and ctx.get("memories"):  # memory shapes priors; later steps reason from evidence
        parts.append("Organizational memory (verified=true means confirmed by a human-approved resolution):\n" +
                     "\n".join(f'- [{m["memory_type"]}] {m["title"]}: {m["content"][:250]} (verified={m["verified"]})' for m in ctx["memories"]))
    if step == "hypotheses":
        if ctx["hypotheses"]:
            parts.append("Already tested (do not repeat; propose different ones):\n" + "\n".join(
                f'- {h["id"]} [{h["status"]}] {h["category"]} @ {h["service"]}: {h["reasoning"]}' for h in ctx["hypotheses"]))
            parts.append(f"Evidence so far:\n{_evidence_digest(ctx['evidence'], limits['evidence_chars'])}")
        parts.append(f"Retrieved knowledge:\n{_evidence_digest(ctx['evidence'], limits['evidence_chars'])}")
        parts.append(f"Maximum hypotheses: {limits['max_hypotheses']}")
    else:
        parts.append("Hypotheses:\n" + "\n".join(
            f'- {h["id"]} [{h["status"]}, {h["confidence"]:.2f}] {h["category"]} @ {h["service"]}: {h["description"]}'
            for h in ctx["hypotheses"]))
        parts.append(f"Evidence:\n{_evidence_digest(ctx['evidence'], limits['evidence_chars'])}")
    if step == "plan":
        parts.append("Calls already made: " + dumps(ctx["executed"]))
        parts.append("Tools (start/end are ISO 8601 timestamps):\n" + tools.signatures())
        parts.append(f"Maximum calls this round: {ctx['max_calls']}. Detection time: {incident['detected_at']}.")
    if step == "report":
        parts.append(f"Completion reason: {ctx['completion_reason']}")
    return SYSTEM[step], "\n\n".join(parts)
