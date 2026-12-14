# Tasks

Legend: [x] done and tested · [~] implemented, not verified end to end · [ ] not started

## Audit at the start of the completion phase (after Milestone 2)

| Area | State found | Gap |
|---|---|---|
| Lifecycle | OPEN → INVESTIGATING → AWAITING_APPROVAL → COMPLETED (+ FAILED, CANCELLED) | Required `RESOLVED`; no detection/resolution times, root cause or resolution summary |
| Simulator | 6 scenarios with ground truth | No runbooks or past incidents; no way to remediate a fault |
| AI | `tools.get_metrics` stub only | No LLM, tools, RAG, agent, memory, budgets, MCP |
| Approvals / audit | Status history only | No remediation actions, approvals or general audit trail |
| Frontend | Incidents and status | No investigation, evidence, report, approvals, usage or stats views |
| Evaluation | Simulator fingerprint tests | No benchmark, no E2E investigation tests |

All of these were closed as listed below.

## Milestones 1–2 ✅ (unchanged; verified earlier)
- [x] Monorepo, Docker Compose (Colima), health across services, failure and recovery behaviour, persistence
- [x] Auth (stateless JWT), tenancy (org from JWT; cross-tenant 404), users (ADMIN/MEMBER)
- [x] Incidents, lifecycle state machine with history, optimistic locking, problem+json errors, correlation ids
- [x] Simulated environment: 5 services, 7 metrics, logs, deployments and config changes; 6 scenarios with ground truth and red herrings

## Completion phase ✅

### Lifecycle, approvals, audit (Spring)
- [x] `RESOLVED` replaces `COMPLETED` (Flyway V3 migrates data and the check constraint; existing Docker volume migrated without loss)
- [x] Incident `detectedAt`, `resolvedAt`, `rootCause`, `resolutionSummary`
- [x] Investigations: one active per incident (partial unique index), idempotent start, sync on read plus a scheduled reconciler, cancel with the incident
- [x] Remediation actions with ADMIN-only decisions (403 otherwise, 409 if already decided); decisions resubmitted if the AI service was down
- [x] Audit events for creation, transitions, investigation start/finish, decisions, executions; `GET /api/incidents/{id}/audit` with actor names
- [x] Stats endpoint and AI configuration view
- [x] JUnit: 24 tests, including approval → resolution, failed investigation → retry, validation and terminal-incident rules

### AI service
- [x] Python-owned migrations for `sim` and `ai` (advisory lock, idempotent)
- [x] 7 tools with Pydantic schemas, enumerated arguments, window limits, 10s timeout, never-raise execution records
- [x] LLM providers: Anthropic (structured outputs, prompt caching, effort, refusal fallbacks) and deterministic heuristic; versioned prompts
- [~] Live Anthropic calls: request shape, usage parsing and error paths tested with a fake client only; no API key available
- [x] RAG: 18-document corpus, section chunking, hashing embedder, pgvector HNSW + full text, hybrid RRF, metadata filters, citations, retrieval eval
- [~] Voyage embeddings: implemented, not run against the live API
- [x] LangGraph investigation: hypotheses with supporting/contradicting/missing evidence, revision, regeneration, stop rules, structured report
- [x] Postgres checkpointing, recovery after restart (tested), approval `interrupt` / resume (compare-and-set), cancellation
- [x] Simulated remediation: idempotent per action id, mitigates matching runs, recovery verified before resolving
- [x] Banyan Memory with episodic/procedural/semantic nodes, verification, consolidation, pruning, cross-links; 3 baselines; comparison
- [x] Token budget tiers, report reserve, per-call accounting, provider-reported vs estimated usage
- [x] MCP server (7 tools, 2 resources, token + header-scoped tenancy) and MCP client used by the agent in Compose
- [x] pytest: 81 tests

### Frontend
- [x] Investigation workspace: start (budget, memory strategy), progress timeline, hypotheses, evidence, report, approvals, usage, audit
- [x] Approvals page, Stats page (incidents, investigations, actions, tokens, MTTR, AI configuration, system status)
- [x] Vitest: 13 tests; build OK; lint 0 errors (4 fast-refresh warnings, dev-only)

### Verification (run on 2026-12-14)
- [x] `scripts/smoke-test.sh` on the Docker stack: 21/21
- [x] `scripts/e2e.sh` on the Docker stack: 3/3 (DB connection exhaustion, failed deployment, downstream latency), each approved → executed →
      RESOLVED with the full audit trail; all tool calls went over MCP
- [x] Benchmark regenerated: [ai-service/eval-results/benchmark.md](ai-service/eval-results/benchmark.md)
- [~] GitHub Actions: the workflow ran green for the Milestone 2 commit. The new tests need no workflow changes (pgvector service already present),
      but this exact tree has not run in CI yet.

### Docs
- [x] README, ARCHITECTURE, API_CONTRACTS, DECISIONS, DEVELOPMENT, TASKS, IMPLEMENTATION_PLAN
- [x] docs/: AI_WORKFLOW, RAG, MCP, BANYAN_MEMORY, TOKEN_BUDGET, EVALUATION, CONFIGURATION

## Known gaps and limitations
- **Not production-ready.** No login rate limiting or lockout, no refresh tokens or revocation (D12), open registration (D13),
  JWT in localStorage (D19), no TLS, single-process investigation worker (4 threads) with no queue.
- The default reasoner is the heuristic baseline. Its benchmark scores come from six scenarios it was developed against.
- Claude and Voyage are not exercised live. Claude-based benchmark numbers don't exist yet.
- Simulator: a mitigation ends all of a scenario's effects at once; only one fault per run; telemetry is synthetic.
- Hashing embedder is lexical; the corpus is 18 documents; hybrid retrieval doesn't beat keyword here.
- Banyan Memory ties flat retrieval in the benchmark (memory too small to show a structural advantage).
- No browser E2E (Playwright). UI is covered by component tests plus HTTP-level E2E through the UI proxy.
- Scale shortcuts, each marked `ponytail:` in code: Python opens a DB connection per request (only LangGraph's checkpointer is pooled),
  tools load all of an org's simulation runs, the reconciler scans every active investigation per tick, the dashboard makes one count request per status.
- Spring Boot doesn't log one line per request (the correlation id is in the MDC of any line that does occur).
- The original `ai-service/app/tools.py` stub was replaced by the full tool layer.

## Next steps
1. Set `ANTHROPIC_API_KEY`, run `OPSPILOT_LLM_PROVIDER=anthropic` benchmark, compare to the heuristic baseline (repeat runs for variance).
2. Run retrieval eval with Voyage embeddings; grow the corpus and the labelled query set.
3. Harder scenarios: concurrent faults, partial mitigations, noisy telemetry; scale memory to hundreds of episodes to test Banyan vs flat.
4. Browser E2E (Playwright) for the investigation and approval flow.
5. Production hardening (Milestone 10): rate limiting, refresh tokens, httpOnly cookies, a queue for investigations, TLS, secrets manager, AWS deployment.
