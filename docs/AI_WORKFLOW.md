# AI investigation workflow

Code: [ai-service/app/investigation/](../ai-service/app/investigation/). The investigation is a LangGraph `StateGraph`
([graph.py](../ai-service/app/investigation/graph.py)) that runs in a background worker
([runner.py](../ai-service/app/investigation/runner.py)) and is checkpointed to PostgreSQL after every node.

## Graph

```
START → load_context → retrieve_knowledge → generate_hypotheses ─┬─► plan ─┬─► execute_tools → evaluate → check_completion ─┐
                                              ▲                  │         │                                               │
                                              │                  └─► report◄┘ (stop reason set)                            │
                                              └──── all hypotheses refuted (once) ◄─────────────────────────────────────────┤
                                                                     plan ◄──── more evidence needed ◄──────────────────────┘
report → remember → approval_gate ── interrupt() ── human decision ─┬─► remediate → finish → END
                                                                    └─► finish (rejected / nothing proposed)
```

| Node | What it does |
|---|---|
| `load_context` | Loads the incident and the org's simulation runs, derives budget limits ([budget.py](../ai-service/app/budget.py)), retrieves memories with the chosen strategy |
| `retrieve_knowledge` | RAG: top-k runbook chunks plus the top 2 historical incident reports. These become **retrieved** evidence (`K*` ids), kept apart from telemetry facts |
| `generate_hypotheses` | Competing hypotheses (category, service, description, prior confidence, the evidence that would settle each). Regenerates once if every hypothesis is refuted |
| `plan` | Chooses the next tool calls (name + JSON arguments) to test the leading hypotheses. Calls per iteration and in total are capped by the tier |
| `execute_tools` | Runs each call through the tool layer (MCP or in-process; see [MCP.md](MCP.md)). Results become **fact** evidence (`E*` ids), recorded in `ai.tool_executions` |
| `evaluate` | Updates each hypothesis with supporting, contradicting and missing evidence and a new confidence. Citations to evidence ids that don't exist are dropped |
| `check_completion` | Decides whether to stop (see below) |
| `report` | Structured report. Each claim is typed `fact`, `retrieved`, `inference` or `recommendation`, and facts must cite evidence ids. Invalid citations are removed; an LLM failure falls back to the heuristic report |
| `remember` | Files the investigation as an unverified episode in [Banyan Memory](BANYAN_MEMORY.md) |
| `approval_gate` | If a remediation is proposed, `interrupt()` pauses the graph (status `AWAITING_APPROVAL`) until decisions arrive |
| `remediate` | Executes approved **simulated** actions (idempotent per action id), then checks service health 15 simulated minutes later. On recovery, the memory episode is marked verified |
| `finish` | Sets the outcome: `resolved`, `not_resolved`, `remediation_rejected`, `no_action_proposed` |

## Stop reasons (`completion_reason`)

| Reason | When |
|---|---|
| `sufficient_evidence` | Leading hypothesis is supported with confidence ≥ 0.75, at least 0.25 ahead of the runner-up, and a runbook for its category has been retrieved (or one more round is spent looking it up) |
| `hypotheses_exhausted` | Nothing left to test |
| `all_hypotheses_refuted` | Every hypothesis refuted after one regeneration |
| `iteration_limit` / `tool_limit` | The tier's caps were reached |
| `budget_exhausted` | The next call would eat into the report reserve |
| `llm_error` | The provider failed. A heuristic report is still produced |

Every stop produces a report. A stop other than `sufficient_evidence` is shown as such, and the report says the root cause is unconfirmed.

## Separation of knowledge types

| Type | Source | Id prefix | In the report as |
|---|---|---|---|
| Fact | Tool results over the simulated telemetry | `E` | `fact` claims (must cite `E` ids) |
| Retrieved knowledge | Runbooks, service docs, past incident reports | `K` | `retrieved` claims |
| Memory | Banyan Memory episodes and patterns | — | Hypothesis priors only; never cited as evidence |
| Hypothesis | Model output | `H` | "Competing hypotheses" section with status and confidence |
| Inference / recommendation | Model output | — | `inference` / `recommendation` claims |

## Providers ([llm.py](../ai-service/app/llm.py), [prompts.py](../ai-service/app/investigation/prompts.py))

- **AnthropicProvider**: `client.beta.messages.parse` with a Pydantic output schema per step, cached system prompt, `effort` from the tier,
  server-side refusal fallbacks on Sonnet/Opus. Raises `LLMError` on refusal, `max_tokens` or missing parsed output. Usage is provider-reported.
  **Implemented and tested against a fake client only; no live call has been made (no API key in this environment).**
- **HeuristicProvider** ([heuristics.py](../ai-service/app/investigation/heuristics.py)): deterministic rules over the same inputs and output schemas.
  It is the offline default and the baseline the benchmark measures. Usage is an estimate (characters / 4 of the rendered prompt).

The provider is chosen by `OPSPILOT_LLM_PROVIDER`, else Anthropic if `ANTHROPIC_API_KEY` is set, else heuristic. Prompts are versioned (`*.v1`);
the version is stored with each LLM call.

## Durability

- Checkpoints: `langgraph-checkpoint-postgres` (`PostgresSaver`) in the `ai` schema, keyed by investigation id.
- Progress (hypotheses, evidence, timeline, usage, report) is written to `ai.investigations.progress` after every node, which is what the UI polls.
- On startup, `runner.recover()` resumes investigations left `RUNNING` or `QUEUED` from their last checkpoint (tested).
- Cancellation is checked between nodes. Resume is compare-and-set on `AWAITING_APPROVAL`, so a decision is applied once.

## Safety boundaries

- The model can only choose among seven read-only tools with strict argument schemas (`extra="forbid"`, enumerated services and metrics,
  bounded windows). There is no shell, SQL or HTTP tool.
- Remediation actions are a fixed enum (`rollback_deployment`, `revert_config`, `set_config`, `restart_service`),
  executed only against the simulator, only after an ADMIN approves in Spring Boot. The database is never restarted.
- Organization and detection time come from the trusted caller, never from model output.
