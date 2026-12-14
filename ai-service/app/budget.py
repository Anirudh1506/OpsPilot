"""Token budget: limits derived from the user's budget, and the spend check every LLM call goes through.

Usage is tracked per call. Provider-reported usage (Anthropic `usage`) and estimates (characters / 4, used for the
heuristic provider and for pre-call checks) are kept apart so the UI never presents an estimate as a measurement.
"""

MIN_BUDGET, MAX_BUDGET = 5_000, 500_000
REPORT_RESERVE_SHARE, REPORT_RESERVE_MIN = 0.2, 2_500

# Bigger budgets buy more breadth (hypotheses, tools, retrieval) and a stronger model.
TIERS = [
    {"tier": "small", "up_to": 25_000, "model": "claude-haiku-5-5", "effort": "low", "max_hypotheses": 3,
     "max_iterations": 2, "max_tool_calls": 8, "calls_per_iteration": 4, "retrieval_top_k": 3, "evidence_chars": 5_000},
    {"tier": "medium", "up_to": 80_000, "model": "claude-sonnet-5-5", "effort": "medium", "max_hypotheses": 4,
     "max_iterations": 3, "max_tool_calls": 12, "calls_per_iteration": 5, "retrieval_top_k": 4, "evidence_chars": 10_000},
    {"tier": "large", "up_to": MAX_BUDGET, "model": "claude-opus-5-5", "effort": "medium", "max_hypotheses": 5,
     "max_iterations": 4, "max_tool_calls": 18, "calls_per_iteration": 6, "retrieval_top_k": 5, "evidence_chars": 20_000},
]

MAX_OUTPUT_TOKENS = {"hypotheses": 2_000, "plan": 1_500, "evaluate": 2_500, "report": 4_000}


def limits_for(budget: int, model_override: str | None = None) -> dict:
    tier = next(t for t in TIERS if budget <= t["up_to"])
    reserve = max(round(budget * REPORT_RESERVE_SHARE), REPORT_RESERVE_MIN)
    return {**tier, "model": model_override or tier["model"], "budget": budget, "report_reserve": reserve}


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def new_usage(budget: int) -> dict:
    return {"budget": budget, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "provider_reported_tokens": 0,
            "estimated_tokens": 0, "llm_calls": 0, "tool_calls": 0, "calls": []}


def can_afford(usage: dict, limits: dict, step: str, prompt_estimate: int) -> bool:
    """Room for this call's prompt and its maximum output. Every step but the report must leave the reserve intact."""
    needed = prompt_estimate + MAX_OUTPUT_TOKENS[step]
    ceiling = limits["budget"] - (0 if step == "report" else limits["report_reserve"])
    return usage["total_tokens"] + needed <= ceiling


def record(usage: dict, call: dict) -> dict:
    """call: step, model, input_tokens, output_tokens, usage_source ('provider'|'estimate'), latency_ms, prompt_version."""
    total = call["input_tokens"] + call["output_tokens"]
    key = "provider_reported_tokens" if call["usage_source"] == "provider" else "estimated_tokens"
    return {**usage, "input_tokens": usage["input_tokens"] + call["input_tokens"],
            "output_tokens": usage["output_tokens"] + call["output_tokens"], "total_tokens": usage["total_tokens"] + total,
            key: usage[key] + total, "llm_calls": usage["llm_calls"] + 1, "calls": usage["calls"] + [call]}
