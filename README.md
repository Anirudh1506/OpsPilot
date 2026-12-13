# OpsPilot

**An AI-powered production incident investigator.** OpsPilot collects operational evidence (metrics, logs,
deployments, config changes), generates competing root-cause hypotheses, tests them against the evidence, and writes
evidence-backed reports. It's meant to work like a disciplined investigator, not a chatbot: it keeps facts, hypotheses, inferences
and unknowns separate, and it never presents an unverified hypothesis as the root cause.

It runs against a **deterministic simulated production environment** with incidents whose real cause is known, so investigation
quality can be measured instead of judged by eye.

> **Status:** Milestones 1–2 of 10 are complete. The platform foundation works: auth, multi-tenant incident management with
> an audited lifecycle, and the simulated environment with six ground-truth scenarios. The AI investigator starts in
> Milestone 3. See [TASKS.md](TASKS.md).

## Architecture

```
Browser ──► frontend (React; nginx in Docker, Vite in dev)
              │  /api/*, /actuator/*
              ▼
           backend (Spring Boot) ── internal HTTP + shared token ──► ai-service (FastAPI)
              │  auth, tenancy, incidents,                             │  simulator; later: LLM, tools,
              │  lifecycle, audit                                      │  RAG, agent, memory, evaluation
              └──────────────► PostgreSQL 17 + pgvector ◄──────────────┘
```

| Component | Stack | Owns |
|---|---|---|
| [frontend/](frontend/) | React 19, TypeScript, Vite, Tailwind CSS 4 | Engineering dashboard |
| [backend/](backend/) | Java 21, Spring Boot 4.2, Spring Security (JWT), JPA, Flyway | Users, organizations, incidents, lifecycle, audit, frontend API |
| [ai-service/](ai-service/) | Python 3.13+, FastAPI, psycopg, uv | Simulated environment; later everything LLM-related |
| PostgreSQL | 17 + pgvector | Business data (`public`), simulator runs (`sim`), later vectors |

The browser only talks to Spring Boot, and Spring Boot is the only caller of the AI service. The design rationale is in [ARCHITECTURE.md](ARCHITECTURE.md)
and [DECISIONS.md](DECISIONS.md).

## What works today

- **Accounts and tenancy:** register an organization, sign in (stateless JWT), add members (ADMIN or MEMBER). Every query is
  scoped to the caller's organization, and other tenants' resources return 404.
- **Incidents:** create, list (filter, paginate), edit, and move through a validated lifecycle:
  `OPEN → INVESTIGATING → AWAITING_APPROVAL → COMPLETED`, plus `FAILED` and `CANCELLED`. Every change is recorded in an append-only history.
- **Simulated production:** five services (payment-api, user-service, order-service, notification-service,
  database-service) with a dependency graph, per-minute metrics, realistic log noise, deployments and config changes.
- **Ground-truth scenarios:** start one from the UI, and it injects a fault 30 minutes in the past and opens the incident it causes.

| Scenario | Reported symptom | Actual cause |
|---|---|---|
| Normal operation | "Customer reports slow payments" | Nothing; a false alarm |
| DB connection-pool exhaustion | Errors on payment-api and order-service | Config change raised a job's concurrency |
| Deployment regression | order-service error spike | Bug shipped in order-service 2.14.0 |
| Downstream degradation | Slow checkouts on order-service | External SMTP relay slow; notification-service stalls |
| Memory exhaustion | user-service latency spikes | Unbounded cache config set ~3 hours earlier |
| Slow queries | order-service very slow | Migration dropped an index |

Several scenarios include red herrings, and some contain evidence that contradicts plausible wrong answers. The ground truth never leaves
the AI service's evaluation code.

- **Operations:** health checks across all services (`/actuator/health`), correlation IDs carried from the browser through Spring Boot to Python,
  structured JSON logs in Python, RFC 9457 error responses, and automatic recovery when a dependency restarts.

## Quick start (Docker)

Requires Docker with Compose. On macOS, [Colima](DEVELOPMENT.md#docker-on-macos-colima) works.

```bash
cp .env.example .env     # then set DB_PASSWORD, JWT_SECRET, INTERNAL_API_TOKEN (e.g. `openssl rand -hex 32`)
docker compose up --build -d
scripts/smoke-test.sh    # optional: 21 end-to-end checks
```

Open **http://localhost:3000**, create an organization, then go to **New incident → Start a simulated scenario**.

Stop with `docker compose down`. Data is kept in the `opspilot_pgdata` volume, and `docker compose down -v` deletes it.

To run without Docker (local PostgreSQL + hot reload), see [DEVELOPMENT.md](DEVELOPMENT.md).

## Project structure

```
.
├── ai-service/            FastAPI service
│   ├── app/simulator/     environment, scenarios (+ ground truth), deterministic generator, runs store, internal API
│   ├── app/metrics_catalog.py
│   └── tests/
├── backend/               Spring Boot service
│   └── src/main/java/com/opspilot/{auth,user,organization,incident,simulation,aiservice,common}
│       src/main/resources/db/migration/   Flyway migrations
├── frontend/              React app (src/pages, src/api.ts, src/auth.tsx)
├── scripts/
│   ├── dev-db.sh          local PostgreSQL + pgvector without Docker
│   └── smoke-test.sh      end-to-end checks against a running stack
├── docker-compose.yml
└── .github/workflows/ci.yml
```

## Testing

The Python and Spring Boot tests need PostgreSQL with an `opspilot_test` database: run `scripts/dev-db.sh start` locally.
CI starts its own PostgreSQL.

```bash
cd ai-service && uv run pytest   # 27 tests: simulator fingerprints per scenario, internal API, health
cd backend && ./mvnw test        # 20 tests: auth, tenant isolation, lifecycle, validation, AI-client contract
cd frontend && npm test          # 9 tests: API client, login, incident detail, system status
scripts/smoke-test.sh            # 21 end-to-end checks against a running stack
```

## Configuration

All configuration comes from environment variables, and Compose reads them from `.env`. Only `.env.example` is committed.

| Variable | Used by | Notes |
|---|---|---|
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | postgres, backend, ai-service | |
| `JWT_SECRET` | backend | Signs login tokens; at least 32 bytes |
| `INTERNAL_API_TOKEN` | backend, ai-service | Shared secret for backend → AI service calls |

The full list, including local-development defaults, is in [DEVELOPMENT.md](DEVELOPMENT.md).

## Security notes

- Secrets live only in `.env`, which is gitignored. Compose refuses to start without them.
- Passwords are hashed with bcrypt. A failed login looks the same whether or not the email exists.
- The AI service isn't exposed outside the Compose network, and its internal endpoints require a shared token.
- Known MVP limits: no login rate limiting, no refresh tokens or token revocation, open self-registration, and the token is kept in
  `localStorage`. These are tracked in [TASKS.md](TASKS.md) and [DECISIONS.md](DECISIONS.md).

## Roadmap

| # | Milestone | Status |
|---|---|---|
| 1 | Foundation: services, Docker Compose, health | ✅ |
| 2 | Core application: auth, tenancy, incidents, simulator | ✅ |
| 3 | Basic AI: LLM provider, structured outputs, tool registry and executor | next |
| 4 | RAG over runbooks (pgvector, citations) | |
| 5 | LangGraph investigation agent: hypotheses, evidence, checkpoints | |
| 6 | Banyan Memory vs. a flat-vector baseline | |
| 7 | Token budgets and adaptive investigation depth | |
| 8 | MCP server and client for operational tools | |
| 9 | Benchmark evaluation and UI polish | |
| 10 | Deployment readiness (AWS) | |

Details are in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md): components, responsibilities, simulator design
- [API_CONTRACTS.md](API_CONTRACTS.md): every HTTP endpoint, public and internal
- [DECISIONS.md](DECISIONS.md): architectural decisions and their trade-offs
- [DEVELOPMENT.md](DEVELOPMENT.md): setup, Docker and Colima, local development, troubleshooting
- [TASKS.md](TASKS.md): checklist, verification results, known gaps
