# Architecture

```
Browser ──► frontend (React; nginx in Docker / Vite in dev)
              │  /api/*, /actuator/*  (the only paths the browser can reach)
              ▼
           backend (Spring Boot) ── internal HTTP + X-Internal-Token ──► ai-service (FastAPI)
              │  JWT auth, tenancy, incidents,                         │  /internal/*  simulator, investigations, memory, config
              │  investigations, approvals, audit, stats               │  /mcp/        MCP server (7 tools, 2 resources)
              │                                                        │   ▲ the agent's MCP client calls this endpoint
              └──────────────► PostgreSQL + pgvector ◄─────────────────┘
               public (Flyway, Spring)   sim, ai (Python migrations)   checkpoints (LangGraph, ai schema)
```

## Responsibilities

| Spring Boot (`backend/`) | Python (`ai-service/`) |
|---|---|
| Auth, users, organizations, tenancy | Simulated production environment and remediation execution |
| Incident lifecycle, status history | Investigation graph (LangGraph), checkpoints, recovery |
| Investigation summaries, remediation actions, approvals (ADMIN only) | LLM providers, prompts, structured outputs |
| Audit trail | Tools, MCP server and client |
| Frontend API, stats | RAG, Banyan Memory, token budgets, evaluation |

Rules:
- The browser never calls the AI service. Spring Boot authenticates the user, then calls Python with an internal token and the caller's
  `organization_id` ([AiServiceClient](backend/src/main/java/com/opspilot/aiservice/AiServiceClient.java)).
- Python never writes business tables. It owns the `sim` and `ai` schemas. Spring owns `public`.
- Every query is scoped to the caller's organization, which comes from the verified JWT. Other tenants' ids return 404.
- Approval is a Spring decision (role check, audit, state). Python only executes what Spring tells it was approved.

## Incident lifecycle

```
OPEN → INVESTIGATING → AWAITING_APPROVAL → RESOLVED
          │    ▲              │
          ▼    └──────────────┘ (rejected: re-investigate)
        FAILED → INVESTIGATING (retry)        any non-terminal → CANCELLED
```

Rules live in `IncidentStatus.allowedNext()`. Starting an investigation moves the incident to INVESTIGATING. Sync maps the AI service's
state: awaiting approval → AWAITING_APPROVAL (actions created as PENDING); completed and resolved → RESOLVED (actions EXECUTED, root cause
and resolution recorded); completed but not resolved → stays AWAITING_APPROVAL for a human; failed → FAILED. Cancelling the incident
cancels its active investigation.

## Investigation flow

1. `POST /api/incidents/{id}/investigations` → Spring creates an `investigations` row (one active per incident, enforced by a partial unique index),
   audits it, and calls `POST /internal/investigations`.
2. Python's runner executes the graph in a worker thread ([docs/AI_WORKFLOW.md](docs/AI_WORKFLOW.md)), writing progress after every node.
   Tool calls go through the MCP client to the service's own `/mcp/` endpoint.
3. The UI polls `GET /api/incidents/{id}/investigation`. Spring fetches Python's state, syncs its summary and the incident, and returns the
   progress. A scheduled reconciler (every 5s) syncs active investigations even when nobody is watching.
4. At the approval gate the graph interrupts. Spring creates `remediation_actions`; an ADMIN decides each one (audited). Once none are pending,
   Spring sends the decisions to Python, which resumes the graph, executes approved actions against the simulator, and verifies recovery.
5. If Python is unreachable when decisions are submitted, they stay stored and the reconciler resubmits them.

## Data

| Schema | Owner | Tables |
|---|---|---|
| `public` | Spring (Flyway `V1`–`V3`) | organizations, users, incidents, incident_status_changes, investigations, remediation_actions, audit_events |
| `sim` | Python ([migrations/](ai-service/migrations/)) | scenario_runs (with `mitigated_at`), remediations (idempotent per action id) |
| `ai` | Python | investigations, llm_calls, tool_executions, documents, chunks (vector + tsvector), memory_nodes, memory_links, LangGraph checkpoint tables |

Python migrations run at startup under an advisory lock and are recorded in `public.ai_schema_migrations`.

## Backend modules (`com.opspilot.*`)
- `auth`, `organization`, `user`: JWT resource server, register/login, members
- `incident`: entity, lifecycle, service, controller, DTOs
- `investigation`: investigation and remediation-action entities, service (start, sync, decide, cancel), controller, reconciler
- `audit`: append-only audit events with actor names
- `stats`: per-org statistics and the AI configuration view
- `simulation`, `aiservice`, `common`: scenario listing, AI client + health indicator, correlation ids and problem+json

## Simulated production environment (`ai-service/app/simulator`)
Five services (payment-api, user-service, order-service, notification-service, database-service) with a dependency graph. Six scenarios, each
with effects on metrics, logs, deployments and config changes, red herrings, ground truth and a remediation matcher. Telemetry is computed
deterministically from the org's runs (seeded noise), never stored. A run's effects stop at the end of the scenario or when a matching
remediation mitigates it. Ground truth is read only by tests and the benchmark scorer.

## Observability
- `X-Correlation-ID` from the browser through Spring (MDC) to Python (JSON logs).
- Per investigation: progress timeline, every LLM call (`ai.llm_calls`: step, model, tokens, usage source, latency, prompt version) and every
  tool execution (`ai.tool_executions`: arguments, status, duration, transport).
- Health: `/actuator/health` combines `db` and `aiService`; the AI service reports `DEGRADED` when its database is down.
- The Stats page shows incidents, investigations by completion reason, actions by status, token totals, mean time to resolve, and the AI configuration.
