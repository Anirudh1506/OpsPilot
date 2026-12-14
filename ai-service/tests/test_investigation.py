"""End-to-end investigations with the deterministic provider against every simulated scenario."""

import pytest

from app import db
from app.investigation import runner
from app.simulator import store
from app.simulator.scenarios import SCENARIOS
from tests.conftest import scenario_incident


def investigate(scenario, budget=60_000, strategy="banyan"):
    org, incident = scenario_incident(scenario)
    iid = runner.start(org, incident, {"token_budget": budget, "memory_strategy": strategy, "provider": "heuristic"}, background=False)
    return org, iid, runner.get(iid, org)


@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_finds_ground_truth_root_cause(prepared_db, scenario):
    _, _, inv = investigate(scenario)
    gt, p = SCENARIOS[scenario]["ground_truth"], inv["progress"]
    report = p["report"]
    assert inv["error"] is None
    assert report["category"] == gt["category"]
    if gt["root_cause_service"]:
        assert report["root_cause_service"] == gt["root_cause_service"]
    # Proposed remediation matches a ground-truth fix (and none is proposed when there is no fault).
    actions = p["actions"]
    assert bool(actions) == bool(gt["remediation"])
    if actions:
        assert any(all(actions[0].get(k) == v for k, v in m.items()) for m in gt["remediation"])
        assert inv["status"] == "AWAITING_APPROVAL"
    # Every cited evidence id exists; facts cite tool evidence, retrieved claims cite documents.
    ids = {e["id"]: e for e in p["evidence"]}
    for claim in report["claims"]:
        assert all(i in ids for i in claim["evidence_ids"])
        if claim["type"] == "fact":
            assert all(ids[i]["kind"] == "fact" for i in claim["evidence_ids"])
        if claim["type"] == "retrieved":
            assert all(ids[i]["kind"] == "retrieved" for i in claim["evidence_ids"])
    assert report["sources"] and report["timeline"] and report["competing_hypotheses"]
    assert p["completion_reason"] == "sufficient_evidence"


def test_usage_is_tracked_per_call_and_within_budget(prepared_db):
    _, iid, inv = investigate("deployment-regression", budget=20_000)
    usage = inv["progress"]["usage"]
    assert 0 < usage["total_tokens"] <= 20_000
    assert usage["llm_calls"] == len(usage["calls"]) and usage["tool_calls"] > 0
    assert usage["provider_reported_tokens"] == 0 and usage["estimated_tokens"] == usage["total_tokens"]
    assert all(c["usage_source"] == "estimate" and c["prompt_version"].endswith(".v1") for c in usage["calls"])
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM ai.llm_calls WHERE investigation_id = %s", (iid,)).fetchone()["n"] == usage["llm_calls"]
        assert conn.execute("SELECT count(*) AS n FROM ai.tool_executions WHERE investigation_id = %s", (iid,)).fetchone()["n"] == usage["tool_calls"]


def test_tiny_budget_stops_gracefully_with_a_report(prepared_db):
    _, _, inv = investigate("downstream-degradation", budget=5_000)
    p = inv["progress"]
    assert inv["status"] in ("COMPLETED", "AWAITING_APPROVAL")
    assert p["completion_reason"] == "budget_exhausted"
    assert p["report"] and p["usage"]["total_tokens"] <= 5_000
    assert not p["actions"]  # no remediation on an inconclusive investigation


def test_bigger_budget_buys_more_breadth(prepared_db):
    from app import budget
    small, large = budget.limits_for(10_000), budget.limits_for(200_000)
    assert small["max_hypotheses"] < large["max_hypotheses"] and small["max_tool_calls"] < large["max_tool_calls"]
    assert small["model"] == "claude-haiku-5-5" and large["model"] == "claude-opus-5-5"
    assert budget.limits_for(10_000)["report_reserve"] == 2_500


def test_approval_executes_remediation_resolves_and_verifies_memory(prepared_db):
    org, iid, inv = investigate("db-connection-pool-exhaustion")
    action = inv["progress"]["actions"][0]
    runner.resume(iid, org, [{"action_id": action["id"], "approved": True, "decided_by": "alice@example.com", "reason": "matches runbook"}],
                  background=False)
    inv = runner.get(iid, org)
    p = inv["progress"]
    assert inv["status"] == "COMPLETED" and p["outcome"] == "resolved"
    result = p["remediation_results"][0]
    assert result["outcome"] == "mitigated" and result["recovered"] and result["approved_by"] == "alice@example.com"
    with db.connect() as conn:
        assert store.runs_for(conn, org)[0]["mitigated_at"] is not None
        node = conn.execute("SELECT verified FROM ai.memory_nodes WHERE organization_id = %s AND key = %s",
                            (org, f"episode:{iid}")).fetchone()
        assert node["verified"]
        # Executing the same action again is idempotent.
        from datetime import UTC, datetime
        assert store.execute_remediation(conn, org, action, datetime.now(UTC))["idempotent_replay"]
    with pytest.raises(runner.InvalidState):
        runner.resume(iid, org, [{"action_id": action["id"], "approved": True, "decided_by": "x"}], background=False)


def test_rejection_leaves_estate_unchanged(prepared_db):
    org, iid, inv = investigate("deployment-regression")
    action = inv["progress"]["actions"][0]
    runner.resume(iid, org, [{"action_id": action["id"], "approved": False, "decided_by": "bob", "reason": "want more data"}],
                  background=False)
    inv = runner.get(iid, org)
    assert inv["status"] == "COMPLETED" and inv["progress"]["outcome"] == "remediation_rejected"
    with db.connect() as conn:
        assert store.runs_for(conn, org)[0]["mitigated_at"] is None


def test_decisions_must_match_proposed_actions(prepared_db):
    org, iid, _ = investigate("slow-queries")
    import uuid
    with pytest.raises(runner.InvalidState):
        runner.resume(iid, org, [{"action_id": str(uuid.uuid4()), "approved": True, "decided_by": "x"}], background=False)
    with pytest.raises(KeyError):
        runner.resume(iid, str(uuid.uuid4()), [], background=False)  # another tenant can't see it


def test_wrong_remediation_has_no_effect(prepared_db):
    from datetime import UTC, datetime
    import uuid
    org, _ = scenario_incident("deployment-regression")
    with db.connect() as conn:
        out = store.execute_remediation(conn, org, {"id": str(uuid.uuid4()), "type": "restart_service", "service": "payment-api"},
                                        datetime.now(UTC))
    assert out["outcome"] == "no_effect"


def test_cancel(prepared_db):
    org, iid, inv = investigate("resource-exhaustion")
    assert inv["status"] == "AWAITING_APPROVAL"
    assert runner.cancel(iid, org)
    assert runner.get(iid, org)["status"] == "CANCELLED"
    assert not runner.cancel(iid, org)


def test_checkpoint_recovery_resumes_interrupted_run(prepared_db):
    """A run whose process died mid-graph continues from its last checkpoint on recover()."""
    org, iid, inv = investigate("normal-operation")
    with db.connect() as conn:
        conn.execute("UPDATE ai.investigations SET status = 'RUNNING' WHERE id = %s", (iid,))
    assert runner.recover() >= 1
    runner._executor.shutdown(wait=True)
    from concurrent.futures import ThreadPoolExecutor
    runner._executor = ThreadPoolExecutor(max_workers=4)
    assert runner.get(iid, org)["status"] == "COMPLETED"
