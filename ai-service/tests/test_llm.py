"""LLM layer: Anthropic provider request/response handling (fake client), and the graph's defences against
bad model output (invented evidence ids, failed calls)."""

from types import SimpleNamespace

import pytest

from app.investigation import graph, heuristics, prompts, runner
from app.llm import AnthropicProvider, HeuristicProvider, LLMError
from tests.conftest import scenario_incident


class FakeMessages:
    def __init__(self, response):
        self.response, self.calls = response, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def fake_client(stop_reason="end_turn", parsed=None):
    usage = SimpleNamespace(input_tokens=1200, output_tokens=300, cache_read_input_tokens=800, cache_creation_input_tokens=0)
    response = SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed, usage=usage, model="claude-sonnet-5-5")
    messages = FakeMessages(response)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def test_anthropic_request_shape_and_provider_usage():
    out = prompts.PlanOut(done=True, reason="settled", calls=[])
    client, messages = fake_client(parsed=out)
    r = AnthropicProvider(client).complete("plan", "sys", "user", prompts.PlanOut, "claude-sonnet-5-5", 1500, "medium", {})
    kw = messages.calls[0]
    assert kw["output_format"] is prompts.PlanOut and kw["output_config"] == {"effort": "medium"}
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert r.parsed is out and r.usage_source == "provider" and r.input_tokens == 2000 and r.output_tokens == 300


def test_haiku_gets_no_server_side_fallback():
    client, messages = fake_client(parsed=prompts.PlanOut(done=True, reason="", calls=[]))
    AnthropicProvider(client).complete("plan", "s", "u", prompts.PlanOut, "claude-haiku-5-5", 100, "low", {})
    assert "fallbacks" not in messages.calls[0]


@pytest.mark.parametrize("stop_reason,parsed", [("refusal", None), ("max_tokens", None), ("end_turn", None)])
def test_unusable_responses_raise(stop_reason, parsed):
    client, _ = fake_client(stop_reason, parsed)
    with pytest.raises(LLMError):
        AnthropicProvider(client).complete("plan", "s", "u", prompts.PlanOut, "claude-opus-5-5", 100, "medium", {})


def test_prompts_are_versioned_and_render_every_step():
    ctx = {"incident": {"title": "t", "description": "d", "affected_services": ["order-service"], "detected_at": "2026-01-01T00:00:00+00:00",
                        "severity": "SEV2"},
           "limits": {"max_hypotheses": 3, "evidence_chars": 100}, "evidence": [{"id": "E1", "kind": "fact", "tool": "x", "summary": "y" * 500}],
           "hypotheses": [], "executed": [], "max_calls": 2, "completion_reason": "sufficient_evidence"}
    for step in prompts.SCHEMAS:
        system, user = prompts.render(step, ctx)
        assert system and "Incident" in user and prompts.VERSIONS[step].startswith(step)
    assert "summary omitted" in prompts.render("plan", ctx)[1]  # evidence beyond the context budget is elided


class UnreliableModel(HeuristicProvider):
    """Behaves like a model that cites evidence that doesn't exist and fails on the report call."""
    name = "anthropic"

    def complete(self, step, system, user, schema, model, max_tokens, effort, context):
        if step == "report":
            raise LLMError("APIConnectionError: simulated outage")
        result = super().complete(step, system, user, schema, model, max_tokens, effort, context)
        if step == "evaluate":
            for u in result.parsed.updates:
                u.supporting_evidence_ids.append("E999")
        return result


def test_invented_citations_dropped_and_report_falls_back(prepared_db, monkeypatch):
    monkeypatch.setitem(graph._providers, "anthropic", UnreliableModel(heuristics.HANDLERS))
    org, incident = scenario_incident("deployment-regression")
    iid = runner.start(org, incident, {"token_budget": 60_000, "memory_strategy": "none", "provider": "anthropic"}, background=False)
    p = runner.get(iid, org)["progress"]
    assert all("E999" not in h["supporting_evidence_ids"] for h in p["hypotheses"])
    assert any(e.get("invalid_citations_dropped") for e in p["events"])
    assert p["report"]["generated_by"].startswith("heuristic fallback")
    assert p["report"]["category"] == "deployment_regression"
