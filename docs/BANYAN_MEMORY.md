# Banyan Memory

Code: [ai-service/app/memory.py](../ai-service/app/memory.py). Tables: `ai.memory_nodes`, `ai.memory_links`.

Banyan Memory is OpsPilot's organizational memory of past investigations. The name describes its shape: a tree whose branches also
connect sideways, like a banyan's aerial roots. It combines well-known ideas (hierarchical memory, a typed knowledge graph,
verification before trust, consolidation). **It is not claimed to be novel**; the point is to measure whether the cross-links pay off
against simpler baselines.

## Structure

| Level | Node | Created when |
|---|---|---|
| trunk | One per organization | First use |
| branch | One per service (`structural`) | First use, from the service catalogue |
| twig | One per (service, failure category) | First episode in that category |
| leaf | `episodic`: one per investigation, filed under the **root-cause** service | `remember` node, after the report |
| leaf | `procedural`: a remediation that worked, linked `resolved_by` | Approved action verified as recovering the service |
| leaf | `semantic`: a consolidated pattern, versioned | A twig has ≥ 2 verified episodes |

Links: `depends_on` between service branches (from the dependency graph), `caused_by` from a symptomatic service's branch to the
root-cause branch, `similar_to` between episodes, `resolved_by` from an episode to its remediation.

Lifecycle: episodes start as `new_growth` and unverified. They become **verified** only when a human-approved remediation is executed
and the service recovers. `prune()` archives unverified growth older than 30 days. Every node keeps provenance (investigation id, actor).

## Retrieval strategies

| Strategy | What it searches |
|---|---|
| `none` | Nothing |
| `flat` | Vector top-k over all leaves |
| `hierarchical` | Only leaves under the affected services' branches |
| `banyan` | Hierarchical, plus one hop of branch cross-links (weighted), verified memories boosted ×1.15 |

Memories feed only the hypothesis step, as priors (truncated to 250 characters each). They are never cited as evidence:
the investigation must still confirm the cause with tools.

## Results

From [eval-results/benchmark.md](../ai-service/eval-results/benchmark.md). Setup: for each test scenario, a fresh organization holds verified
memories of 5 past incidents (the other fault scenarios, placed 2–6 days ago, approved and verified by an oracle). Memory hit@3 = a retrieved
memory has the true category and root-cause service. Heuristic provider; token counts are estimates.

| Budget | Strategy | Memory hit@3 | Root cause | Tokens | Tool calls |
|---|---|---|---|---|---|
| 12k | none | — | 83% | 6168 | 5.8 |
| 12k | flat | 100% | 67% | 6862 | 5.5 |
| 12k | hierarchical | 40% | 50% | 6461 | 6.0 |
| 12k | banyan | 100% | 67% | 6863 | 5.5 |
| 20k | none | — | 83% | 7232 | 5.8 |
| 20k | flat | 100% | 100% | 7524 | 5.5 |
| 20k | hierarchical | 40% | 67% | 7447 | 6.0 |
| 20k | banyan | 100% | 100% | 7526 | 5.5 |
| 60k | none | — | 100% | 9726 | 7.2 |
| 60k | flat | 100% | 100% | 8173 | 6.5 |
| 60k | hierarchical | 40% | 100% | 9988 | 7.7 |
| 60k | banyan | 100% | 100% | 8175 | 6.5 |

What this shows, honestly:

- **Cross-links matter versus a pure hierarchy.** Hierarchical retrieval misses memories filed under a different service than the one reported
  (e.g. a notification-service cause reported on order-service): hit@3 40% vs 100%.
- **Banyan ties flat** on this tiny memory (5 episodes per org). Flat search can't fail to find the right one when there are only five.
  The structure's expected advantage (scoping and ranking in a large, noisy memory) is **not demonstrated** by this benchmark.
- **Memory hurts at very small budgets.** At 12k, the extra prompt text pushes two investigations into `budget_exhausted`.
  At 20k memory fixes the one scenario the memoryless run gets wrong; at 60k it saves ~16% of tokens and ~10% of tool calls.
- With a single benchmark run per cell and six scenarios, a 17-point difference is one scenario.

Tests (`tests/test_memory.py`): verification flow, cross-links reaching the root-cause branch (hierarchical returns nothing, banyan finds it),
consolidation versioning, pruning, tenant isolation.
