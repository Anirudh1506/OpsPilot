"""Benchmark: investigations against every scenario with known ground truth, retrieval quality, and memory strategies.

Run (writes JSON + markdown under ai-service/eval-results/):
    DATABASE_URL=postgresql://opspilot:opspilot@localhost:5432/opspilot_test uv run python -m app.eval.benchmark

Uses the provider OPSPILOT_LLM_PROVIDER selects (default: heuristic without an API key). Each scenario runs in a
fresh organization, so runs never contaminate each other's telemetry or memory.
"""

import argparse
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import fmean

from app import db, memory, migrate, rag
from app.eval import retrieval
from app.investigation import runner
from app.llm import default_provider_name
from app.simulator import store
from app.simulator.scenarios import SCENARIOS

# USD per million tokens (input, output), Anthropic first-party list prices.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}
OUT_DIR = Path(__file__).resolve().parents[2] / "eval-results"


def _incident(org: str, scenario: str, onset: datetime) -> dict:
    with db.connect() as conn:
        store.create_run(conn, org, scenario, onset)
    inc = SCENARIOS[scenario]["incident"]
    return {"id": str(uuid.uuid4()), "title": inc["title"], "description": inc["description"], "severity": inc["severity"],
            "affected_services": inc["affected_services"], "detected_at": (onset + timedelta(minutes=inc["detection_delay_min"])).isoformat()}


def _now_onset(minutes_ago: int = 30) -> datetime:
    return datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=minutes_ago)


def _correct(report: dict, gt: dict) -> bool:
    if report["category"] != gt["category"]:
        return False
    return gt["root_cause_service"] is None or report["root_cause_service"] == gt["root_cause_service"]


def score(scenario: str, inv: dict, seconds: float) -> dict:
    gt, p = SCENARIOS[scenario]["ground_truth"], inv["progress"]
    report, evidence, usage = p["report"], p["evidence"], p["usage"]
    relevant_services = {gt["root_cause_service"], *SCENARIOS[scenario]["incident"]["affected_services"]} - {None}
    ev = {e["id"]: e for e in evidence}
    facts = [e for e in evidence if e["kind"] == "fact"]
    cited = {i for c in report["claims"] for i in c["evidence_ids"]}

    def concerns_relevant(e: dict) -> bool:
        services = {f.get("service") for f in e["findings"]} | {e["arguments"].get("service")}
        return bool(services & relevant_services) or not e["arguments"].get("service")  # estate-wide calls count

    fact_citations = [i for c in report["claims"] if c["type"] == "fact" for i in c["evidence_ids"]]
    hyps = sorted(p["hypotheses"], key=lambda h: -h["confidence"])
    gt_rank = next((n for n, h in enumerate(hyps, 1) if h["category"] == gt["category"]
                    and (gt["root_cause_service"] is None or h["service"] == gt["root_cause_service"])), None)
    actions = p.get("actions") or []
    remediation_ok = (not actions and not gt["remediation"]) or bool(
        actions and any(all(actions[0].get(k) == v for k, v in m.items()) for m in gt["remediation"]))
    model = p["limits"]["model"]
    price = PRICES.get(model, (0, 0))
    return {
        "scenario": scenario, "status": inv["status"], "completion_reason": p["completion_reason"],
        "root_cause_correct": _correct(report, gt), "remediation_correct": remediation_ok,
        "reported": f'{report["category"]}@{report["root_cause_service"]}', "confidence": report["confidence"],
        "expected": f'{gt["category"]}@{gt["root_cause_service"]}',
        "evidence_relevance": round(sum(map(concerns_relevant, facts)) / len(facts), 3) if facts else 0.0,
        "evidence_utilization": round(len(cited & {e["id"] for e in facts}) / len(facts), 3) if facts else 0.0,
        "citation_validity": round(sum(1 for i in cited if i in ev) / len(cited), 3) if cited else 1.0,
        "fact_citation_accuracy": round(sum(1 for i in fact_citations if i in ev and ev[i]["kind"] == "fact" and concerns_relevant(ev[i]))
                                        / len(fact_citations), 3) if fact_citations else 1.0,
        "hypotheses": len(hyps), "true_hypothesis_generated": gt_rank is not None, "true_hypothesis_rank": gt_rank,
        "tokens": usage["total_tokens"], "usage_source": "provider" if usage["provider_reported_tokens"] else "estimate",
        "llm_calls": usage["llm_calls"], "tool_calls": usage["tool_calls"], "latency_s": round(seconds, 2), "model": model,
        "cost_usd_if_model": round((usage["input_tokens"] * price[0] + usage["output_tokens"] * price[1]) / 1e6, 5),
    }


def run_scenarios(budget: int, provider: str, strategy: str = "none") -> list[dict]:
    rows = []
    for scenario in SCENARIOS:
        org = str(uuid.uuid4())
        incident = _incident(org, scenario, _now_onset())
        started = time.perf_counter()
        iid = runner.start(org, incident, {"token_budget": budget, "memory_strategy": strategy, "provider": provider}, background=False)
        rows.append(score(scenario, runner.get(iid, org), time.perf_counter() - started))
    return rows


def summarize(rows: list[dict]) -> dict:
    keys = ("root_cause_correct", "remediation_correct", "evidence_relevance", "evidence_utilization", "citation_validity",
            "fact_citation_accuracy", "true_hypothesis_generated", "tokens", "tool_calls", "llm_calls", "latency_s", "cost_usd_if_model")
    out = {k: round(fmean(float(r[k]) for r in rows), 3) for k in keys}
    out["completion_reasons"] = {c: sum(1 for r in rows if r["completion_reason"] == c) for c in {r["completion_reason"] for r in rows}}
    return out


def memory_evaluation(budget: int, provider: str) -> dict:
    """Train one org per test scenario on verified memories of past incidents, then investigate the new incident
    with each retrieval strategy. Training incidents sit days in the past so their telemetry never overlaps."""
    faults = [s for s in SCENARIOS if SCENARIOS[s]["ground_truth"]["remediation"]]
    results = {s: [] for s in memory.STRATEGIES}
    for test in SCENARIOS:
        org = str(uuid.uuid4())
        for day, past in enumerate(faults, start=2):
            inc = _incident(org, past, _now_onset(60 * 24 * day))
            iid = runner.start(org, inc, {"token_budget": 60_000, "memory_strategy": "none", "provider": provider}, background=False)
            inv = runner.get(iid, org)
            report = inv["progress"]["report"]
            if _correct(report, SCENARIOS[past]["ground_truth"]) and inv["progress"]["actions"]:
                # Oracle stands in for the on-call engineer confirming the fix worked.
                memory.verify_episode(org, iid, "benchmark-oracle", inv["progress"]["actions"][0])
        incident = _incident(org, test, _now_onset())
        gt = SCENARIOS[test]["ground_truth"]
        for strategy in memory.STRATEGIES:
            mems = memory.retrieve(org, incident, strategy, k=3)
            hit = any(m["category"] == gt["category"] and m["services"][0] == gt["root_cause_service"] for m in mems)
            started = time.perf_counter()
            iid = runner.start(org, {**incident, "id": str(uuid.uuid4())},
                               {"token_budget": budget, "memory_strategy": strategy, "provider": provider}, background=False)
            row = score(test, runner.get(iid, org), time.perf_counter() - started)
            with db.connect() as conn:  # keep the org's memory identical for the next strategy
                conn.execute("UPDATE ai.memory_nodes SET status = 'archived' WHERE organization_id = %s AND key = %s", (org, f"episode:{iid}"))
            results[strategy].append({**row, "memory_hit": hit if gt["root_cause_service"] else None,
                                      "memories": [f'{m["memory_type"]}:{m["category"]}@{m["services"][0]}' for m in mems]})
    summary = {}
    for strategy, rows in results.items():
        hits = [r["memory_hit"] for r in rows if r["memory_hit"] is not None]
        summary[strategy] = {**summarize(rows), "memory_hit_at_3": round(sum(hits) / len(hits), 3) if hits else None}
    return {"budget": budget, "summary": summary, "runs": results}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--budgets", default="12000,60000,150000")
    parser.add_argument("--memory-budgets", default="12000,20000,60000", help="budgets for the memory-strategy comparison")
    parser.add_argument("--skip-memory", action="store_true")
    args = parser.parse_args()
    with db.connect() as conn:
        migrate.migrate(conn)
    rag.ingest()
    runner.init()
    provider = default_provider_name()
    result = {"generated_at": datetime.now(UTC).isoformat(), "provider": provider, "embedder": rag.embedder().name,
              "scenarios": {}, "retrieval": retrieval.evaluate(k=3)}
    for budget in map(int, args.budgets.split(",")):
        rows = run_scenarios(budget, provider)
        result["scenarios"][str(budget)] = {"summary": summarize(rows), "runs": rows}
    if not args.skip_memory:
        result["memory"] = [memory_evaluation(b, provider) for b in map(int, args.memory_budgets.split(","))]
    runner.close()
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "benchmark.json").write_text(json.dumps(result, indent=2, default=str))
    (OUT_DIR / "benchmark.md").write_text(markdown(result))
    print(markdown(result))


def markdown(r: dict) -> str:
    lines = [f'# OpsPilot benchmark ({r["generated_at"][:19]}Z)', "",
             f'Provider: **{r["provider"]}**, embedder: **{r["embedder"]}**. Token counts are '
             + ("provider-reported." if r["provider"] == "anthropic" else "estimates (characters/4) of the prompts the heuristic provider was given; cost is what those tokens would cost on the tier's model."),
             "", "## Investigations by budget", "",
             "| Budget | Root cause | Remediation | Evidence relevance | Evidence used | Citation validity | Fact-citation accuracy | True hyp. generated | Tokens | Tool calls | Latency s | Cost $ (est.) | Completion |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for budget, s in r["scenarios"].items():
        x = s["summary"]
        lines.append(f'| {budget} | {x["root_cause_correct"]:.0%} | {x["remediation_correct"]:.0%} | {x["evidence_relevance"]:.2f} | '
                     f'{x["evidence_utilization"]:.2f} | {x["citation_validity"]:.2f} | {x["fact_citation_accuracy"]:.2f} | '
                     f'{x["true_hypothesis_generated"]:.0%} | {x["tokens"]:.0f} | {x["tool_calls"]:.1f} | {x["latency_s"]:.2f} | '
                     f'{x["cost_usd_if_model"]:.4f} | {x["completion_reasons"]} |')
    lines += ["", "### Per scenario", "", "| Budget | Scenario | Expected | Reported | Correct | Completion | Tokens | Tools |", "|---|---|---|---|---|---|---|---|"]
    for budget, s in r["scenarios"].items():
        for x in s["runs"]:
            lines.append(f'| {budget} | {x["scenario"]} | {x["expected"]} | {x["reported"]} | {"yes" if x["root_cause_correct"] else "no"} | '
                         f'{x["completion_reason"]} | {x["tokens"]} | {x["tool_calls"]} |')
    lines += ["", "## Retrieval (12 labelled queries, k=3)", "", "| Mode | Recall@3 | MRR |", "|---|---|---|"]
    for mode in ("vector", "keyword", "hybrid"):
        lines.append(f'| {mode} | {r["retrieval"][mode]["recall_at_k"]:.3f} | {r["retrieval"][mode]["mrr"]:.3f} |')
    if "memory" in r:
        lines += ["", "## Memory strategies (each org holds verified memories of 5 past incidents)", "",
                  "| Budget | Strategy | Memory hit@3 | Root cause | Tokens | Tool calls | Completion |", "|---|---|---|---|---|---|---|"]
        for m in r["memory"]:
            for strategy, x in m["summary"].items():
                hit = "n/a" if x["memory_hit_at_3"] is None else f'{x["memory_hit_at_3"]:.0%}'
                lines.append(f'| {m["budget"]} | {strategy} | {hit} | {x["root_cause_correct"]:.0%} | {x["tokens"]:.0f} | '
                             f'{x["tool_calls"]:.1f} | {x["completion_reasons"]} |')
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
