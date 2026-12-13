# Architecture

```
Browser ──► frontend (React; nginx in Docker / Vite in dev)
              │  /api/*, /actuator/*  (the only paths the browser can reach)
              ▼
           backend (Spring Boot) ── internal HTTP + X-Internal-Token ──► ai-service (FastAPI)
              │  JWT auth, tenancy,                                   │  simulator, (later) LLM/agent/RAG
              │  incidents, lifecycle, audit                          │
              └──────────────► PostgreSQL + pgvector ◄────────────────┘
                     public schema (Flyway, Spring)     sim schema (Python)
```

## Responsibilities

| Spring Boot (`backend/`) | Python (`ai-service/`) |
|---|---|
| Auth, users, organizations, tenants | Simulated production environment |
| Incident lifecycle and audit trail | LLM calls, prompts, structured outputs *(M3)* |
| Transactions, approvals | Tool registry and execution *(M3)* |
| Frontend-facing REST API | RAG, memory, LangGraph agent, token budgets, evaluation *(M4+)* |

Rules:
- The browser never calls the AI service. Spring Boot authenticates the user, then calls Python with an internal
  token and the caller's `organization_id` ([AiServiceClient](backend/src/main/java/com/opspilot/aiservice/AiServiceClient.java)).
- Python never changes business state. It owns only its own schemas (`sim`, and later `ai`).
- Every business query is scoped to the caller's organization, which comes from the verified JWT and never from request input.
  Other tenants' ids return 404.

## Backend modules (`com.opspilot.*`)
- `auth`: security config (stateless JWT resource server), token issuing, register, login, `me`, and `CurrentUser`
- `organization`, `user`: tenants and members (ADMIN can add users)
- `incident`: entity, lifecycle state machine (`IncidentStatus.allowedNext`), service (transactions, tenant checks), controller, DTOs
- `simulation`: scenario listing (proxied to Python)
- `aiservice`: the client for the AI service and the `aiService` health indicator
- `common`: correlation-id filter, problem+json error handling

## Simulated production environment (`ai-service/app/simulator`)
- [environment.py](ai-service/app/simulator/environment.py): five services (payment-api, user-service, order-service,
  notification-service, database-service), their healthy baselines and dependency graph
- [scenarios.py](ai-service/app/simulator/scenarios.py): six scenarios. Each has the reported incident, effects on metrics,
  log lines, deployments and config changes, red herrings and **ground truth**:
  normal operation (false alarm), DB connection-pool exhaustion, deployment regression, downstream degradation,
  memory exhaustion, slow queries
- [generator.py](ai-service/app/simulator/generator.py): pure, deterministic generation of per-minute metrics
  (aggregated with the statistic from [metrics_catalog.py](ai-service/app/metrics_catalog.py)), logs, and change events
- [store.py](ai-service/app/simulator/store.py): `sim.scenario_runs`, which records which scenario started for which org, and when

A **simulation run** places a scenario at an absolute onset time for one organization. Telemetry for an org is the
healthy baseline everywhere, plus the effects of that org's runs. Noise is seeded by service and minute, so every query is reproducible.
Ground truth never leaves Python's evaluation code.

## Observability
- `X-Correlation-ID`: generated or accepted at Spring Boot, put in the log MDC (`[id]` in log lines),
  forwarded to Python, and logged there as JSON (`{"event": "http_request", "correlation_id": ...}`).
- Python logs validation errors with field locations only, never the submitted values.
- Health: `/actuator/health` combines `db` and `aiService`. The AI service reports `DEGRADED` when its database is down.
