# Evaluation methodology

Code: [ai-service/app/eval/](../ai-service/app/eval/). Latest results: [ai-service/eval-results/benchmark.md](../ai-service/eval-results/benchmark.md)
(and `benchmark.json`).

```bash
cd ai-service
DATABASE_URL=postgresql://opspilot:opspilot@localhost:5432/opspilot_test uv run python -m app.eval.benchmark
# options: --budgets 12000,60000,150000  --memory-budgets 12000,20000,60000  --skip-memory
# provider: OPSPILOT_LLM_PROVIDER=anthropic|heuristic (default: heuristic unless ANTHROPIC_API_KEY is set)
```

## Dataset

The six simulator scenarios ([scenarios.py](../ai-service/app/simulator/scenarios.py)), each with hidden ground truth: root-cause category,
root-cause service, and a remediation matcher. They include a false alarm, a two-hop downstream cause, red herrings (unrelated deploys and
config changes) and contradicting evidence. Each run uses a fresh organization, with the fault placed 30 minutes in the past.
Ground truth is read only by the scorer, never by the investigation.

## Metrics

| Metric | Definition |
|---|---|
| Root cause | Reported category **and** service match ground truth (false alarm: category `no_incident`) |
| Remediation | The first proposed action matches the scenario's remediation matcher (false alarm: no action) |
| Evidence relevance | Share of fact evidence about the root-cause or affected services (estate-wide calls count as relevant) |
| Evidence used | Share of fact evidence cited in the report |
| Citation validity | Share of cited ids that exist in the investigation's evidence |
| Fact-citation accuracy | Share of `fact` claim citations that point to relevant fact evidence (not retrieved docs) |
| True hypothesis generated | The correct (category, service) appears among the hypotheses |
| Tokens / tool calls / latency | Per investigation (tokens are estimates with the heuristic provider) |
| Cost (est.) | Tokens × the tier model's list price (input $/M; Haiku 5.5 0.10, Sonnet 5.5 2.00, Opus 5.5 4.00; output at 5×) |
| Memory hit@3 | A retrieved memory has the true category and root-cause service |
| Retrieval recall@3 / MRR | 12 labelled queries against the knowledge base |

## Latest results (2026-12-14, heuristic provider, hashing embedder)

| Budget | Root cause | Remediation | Evidence relevance | Evidence used | Citation validity | Fact-citation accuracy | Tokens | Tool calls | Cost (est.) |
|---|---|---|---|---|---|---|---|---|---|
| 12k | 83% | 83% | 0.88 | 0.47 | 1.00 | 1.00 | 6,168 | 5.8 | $0.0010 |
| 60k | 100% | 100% | 0.83 | 0.42 | 1.00 | 1.00 | 9,715 | 7.2 | $0.0340 |
| 150k | 100% | 100% | 0.81 | 0.36 | 1.00 | 1.00 | 10,948 | 8.2 | $0.0760 |

Retrieval and memory results: [RAG.md](RAG.md), [BANYAN_MEMORY.md](BANYAN_MEMORY.md).

## How to read these numbers

- **The heuristic provider is a deterministic rule-based baseline**, written by the same people who wrote the scenarios. 100% on six
  scenarios it was tuned against shows the pipeline works end to end (tools, evidence, citations, approval, memory). It says nothing about
  how Claude would do. Running with `OPSPILOT_LLM_PROVIDER=anthropic` needs `ANTHROPIC_API_KEY` and **has not been run**.
- Six scenarios, one run each: one scenario is 17 percentage points.
- Citation validity is 1.00 partly by construction: the graph drops citations to unknown ids before the report is stored. `tests/test_llm.py`
  checks this with a model that invents citations.
- Evidence relevance falls as budgets grow because larger tiers explore more services. That is the expected trade-off.

## Other test layers

| Layer | Count | What |
|---|---|---|
| pytest (ai-service) | 81 | Tools, simulator, RAG, memory, LLM provider (fake client), investigation flows for all scenarios, MCP over real HTTP, internal API |
| JUnit (backend) | 24 | Auth, tenancy, lifecycle, investigation/approval/audit flows with a mocked AI service, AI client contract |
| Vitest (frontend) | 13 | API client, login, incident detail, investigation workspace (tabs, approvals, usage) |
| `scripts/smoke-test.sh` | 21 checks | HTTP checks against a running stack |
| `scripts/e2e.sh` | 3 scenarios | Full stack through the UI proxy: create from scenario → investigate → approve → resolved, audit trail checked |
