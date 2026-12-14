# Token budget manager

Code: [ai-service/app/budget.py](../ai-service/app/budget.py); enforced in `_llm()` in [graph.py](../ai-service/app/investigation/graph.py).

Each investigation has a token budget (5,000–500,000; default 60,000), chosen in the UI when it starts. The budget sets a **tier**,
and the tier sets how wide the investigation may go and which model it uses.

| Tier | Budget | Model | Effort | Hypotheses | Iterations | Tool calls (total / per iteration) | Retrieval top-k | Evidence chars in prompts |
|---|---|---|---|---|---|---|---|---|
| small | ≤ 25k | claude-haiku-5-5 | low | 3 | 2 | 8 / 4 | 3 | 5,000 |
| medium | ≤ 80k | claude-sonnet-5-5 | medium | 4 | 3 | 12 / 5 | 4 | 10,000 |
| large | ≤ 500k | claude-opus-5-5 | medium | 5 | 4 | 18 / 6 | 5 | 20,000 |

## Rules

- **Report reserve**: max(20% of budget, 2,500 tokens). Every step except the report must leave it untouched, so an investigation that
  runs out of budget still writes a report.
- **Pre-call check** (`can_afford`): estimated prompt tokens + the step's maximum output (`hypotheses` 2,000, `plan` 1,500, `evaluate` 2,500,
  `report` 4,000) must fit under the ceiling. If not, the investigation stops with `budget_exhausted` and goes to the report.
- **Per-call record**: step, model, input and output tokens, latency, prompt version and **usage source**, stored in `ai.llm_calls` and in the
  investigation's progress.
- **Provider-reported vs estimated** usage are summed separately (`provider_reported_tokens`, `estimated_tokens`). With Anthropic, input
  tokens include cache reads and cache writes. With the heuristic provider every number is an estimate (characters / 4), and the UI labels it so.
- Prompts are kept small: the evidence digest is newest-first within the tier's character limit, the planner sees compact tool signatures
  instead of full JSON schemas, and memories go only into the hypothesis prompt.

## Where it shows up

- Investigation workspace → **Usage** tab: budget, used, remaining, reserve, provider-reported vs estimated, and the per-call table.
- Stats page: total and average tokens, average tool and LLM calls per investigation.
- Benchmark: tokens and estimated cost per budget (cost = tokens × the tier model's price; see [EVALUATION.md](EVALUATION.md)).

## Measured effect (heuristic provider)

| Budget | Root cause | Avg tokens | Avg tool calls |
|---|---|---|---|
| 12k | 83% | 6,168 | 5.8 |
| 60k | 100% | 9,715 | 7.2 |
| 150k | 100% | 10,948 | 8.2 |

The 12k miss is the downstream-degradation scenario, whose cause is two hops away. It needs more iterations than the small tier allows,
and stops at `iteration_limit` with the root cause reported as unconfirmed rather than guessed. Larger budgets spend only what they need:
150k uses ~11k tokens.
