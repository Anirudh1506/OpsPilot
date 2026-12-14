# OpsPilot

**An AI-powered production incident investigator.** OpsPilot collects operational evidence (metrics, logs, deployments, config changes,
runbooks, past incidents), generates competing root-cause hypotheses, tests them with tools, and writes an evidence-backed report that keeps
facts, retrieved knowledge, inferences and recommendations apart. When it proposes a remediation, a human approves or rejects it; approved
actions run against a simulated environment, and their effect is verified before the incident is resolved.

It runs against a **deterministic simulated production environment** whose incidents have known causes, so investigation quality is
measured, not judged by eye.

> **Status:** a working, tested local MVP. It is **not production-ready**: see [Known limitations](#known-limitations).
> Without an `ANTHROPIC_API_KEY`, reasoning is done by a deterministic heuristic provider (the default here, and what all
> results below measure). The Claude integration is implemented and tested against a fake client, not against the live API.

## What it does

1. Create an incident, manually or from one of six simulated scenarios.
2. Start an investigation with a token budget (5k–500k) and a memory strategy.
3. The LangGraph agent retrieves runbooks and past incidents (RAG), recalls similar past investigations (Banyan Memory), generates hypotheses,
   calls tools over MCP (logs, metrics, deployments, health, dependencies, runbooks, history), updates each hypothesis with supporting,
   contradicting and missing evidence, and stops when the evidence is sufficient or a limit is reached.
4. It writes a structured report: summary, root cause and confidence, typed and cited claims, timeline, competing hypotheses, proposed
   remediation, sources, token usage.
5. An ADMIN approves or rejects the proposed action. Approved actions execute against the simulator; if the service recovers, the incident is
   resolved and the memory is marked verified. Every step is in the audit trail.

## Architecture

```
Browser ──► frontend (React; nginx in Docker, Vite in dev)
              │  /api/*, /actuator/*
              ▼
           backend (Spring Boot) ── internal HTTP + shared token ──► ai-service (FastAPI)
              │  auth, tenancy, incidents, lifecycle,                 │  simulator, LangGraph agent, LLM providers,
              │  investigations, approvals, audit, stats              │  tools + MCP server/client, RAG, Banyan Memory,
              │                                                       │  token budgets, evaluation
              └──────────────► PostgreSQL 17 + pgvector ◄─────────────┘
                 public (Flyway, Spring)          sim, ai (Python migrations, LangGraph checkpoints)
```

| Component | Stack | Owns |
|---|---|---|
| [frontend/](frontend/) | React 19, TypeScript, Vite, Tailwind CSS 4 | Dashboard, incidents, investigation workspace, approvals, stats |
| [backend/](backend/) | Java 21, Spring Boot 4.2, Spring Security (JWT), JPA, Flyway | Users, orgs, incidents, lifecycle, investigations (summary), approvals, audit |
| [ai-service/](ai-service/) | Python 3.14, FastAPI, LangGraph 1.3, mcp 2.3, anthropic SDK, psycopg 3 | Everything AI, plus the simulator |
| PostgreSQL | 17 + pgvector | Business data, simulator runs, AI state, vectors, checkpoints |

The browser only talks to Spring Boot; only Spring Boot calls the AI service. Details: [ARCHITECTURE.md](ARCHITECTURE.md), [DECISIONS.md](DECISIONS.md).

## Quick start (Docker)

Requires Docker with Compose. On macOS, [Colima](DEVELOPMENT.md#docker-on-macos-colima) works.

```bash
cp .env.example .env     # set DB_PASSWORD, JWT_SECRET, INTERNAL_API_TOKEN (e.g. `openssl rand -hex 32`)
docker compose up --build -d
scripts/smoke-test.sh    # 21 HTTP checks
scripts/e2e.sh           # 3 full investigations: create → investigate → approve → resolved
```

Open **http://localhost:3000**, create an organization (you become ADMIN), then **New incident → Start a simulated scenario** and
**Start investigation** on the incident page.

Optional: set `ANTHROPIC_API_KEY` (Claude) and `VOYAGE_API_KEY` (embeddings) in `.env`. See [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

Stop with `docker compose down`. Data stays in the `opspilot_pgdata` volume (`down -v` deletes it). Local development without Docker:
[DEVELOPMENT.md](DEVELOPMENT.md).

## Results (heuristic provider; token counts are estimates)

Full tables and methodology: [docs/EVALUATION.md](docs/EVALUATION.md), raw output in [ai-service/eval-results/](ai-service/eval-results/).

| Budget | Root cause correct | Remediation correct | Citation validity | Avg tokens | Avg tool calls |
|---|---|---|---|---|---|
| 12k | 83% (5/6) | 83% | 1.00 | 6,168 | 5.8 |
| 60k | 100% (6/6) | 100% | 1.00 | 9,715 | 7.2 |
| 150k | 100% (6/6) | 100% | 1.00 | 10,948 | 8.2 |

- RAG (12 labelled queries): recall@3 0.917 for vector, keyword and hybrid; MRR 0.706 / 0.747 / 0.720. Hybrid doesn't beat keyword on this corpus.
- Memory: Banyan and flat retrieval both find the relevant past incident (hit@3 100%) where hierarchical-only finds 40%; Banyan ties flat
  on this small memory. Memory hurts at a 12k budget and helps at 20k. See [docs/BANYAN_MEMORY.md](docs/BANYAN_MEMORY.md).
- These measure a rule-based baseline on six scenarios it was developed against. They show the pipeline works; they don't predict Claude's accuracy.

## Tests

| Suite | Count | Command |
|---|---|---|
| ai-service (pytest) | 81 | `cd ai-service && uv run pytest` |
| backend (JUnit) | 24 | `cd backend && ./mvnw test` |
| frontend (Vitest) | 13 | `cd frontend && npm test` |
| Smoke | 21 checks | `scripts/smoke-test.sh` (running stack) |
| End to end | 3 scenarios | `scripts/e2e.sh` (running stack) |
| Benchmark | 6 scenarios × budgets × memory strategies | see [docs/EVALUATION.md](docs/EVALUATION.md) |

Python and Spring tests need PostgreSQL + pgvector with an `opspilot_test` database (`scripts/dev-db.sh start`). CI starts its own.

## Project structure

```
.
├── ai-service/
│   ├── app/investigation/   LangGraph graph, runner (background + recovery), prompts/schemas, heuristic reasoner, internal API
│   ├── app/simulator/       environment, scenarios + ground truth, deterministic generator, runs + remediation store
│   ├── app/tools.py         7 typed, validated, time-limited tools
│   ├── app/mcp_server.py    MCP server (tools + resources) and client dispatch
│   ├── app/rag.py           ingestion, embeddings, hybrid search
│   ├── app/memory.py        Banyan Memory
│   ├── app/budget.py        token budget tiers and accounting
│   ├── app/llm.py           Anthropic + heuristic providers
│   ├── app/eval/            benchmark and retrieval evaluation
│   ├── knowledge/           runbooks, service docs, architecture, past incidents
│   ├── migrations/          SQL for the sim and ai schemas
│   └── eval-results/        latest benchmark output
├── backend/src/main/java/com/opspilot/
│   └── {auth,user,organization,incident,investigation,audit,stats,simulation,aiservice,common}
├── frontend/src/            pages (dashboard, incidents, approvals, stats), InvestigationWorkspace, api.ts
├── docs/                    AI workflow, RAG, MCP, memory, token budget, evaluation, configuration
├── scripts/                 dev-db.sh, smoke-test.sh, e2e.sh
└── docker-compose.yml, .github/workflows/ci.yml
```

## Documentation

| Doc | Contents |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, data ownership, request flows |
| [API_CONTRACTS.md](API_CONTRACTS.md) | Every HTTP endpoint, public and internal |
| [DECISIONS.md](DECISIONS.md) | Decisions and trade-offs |
| [DEVELOPMENT.md](DEVELOPMENT.md) | Setup, Docker/Colima, local dev, tests, troubleshooting |
| [TASKS.md](TASKS.md) | Completion status, verification, known gaps |
| [docs/AI_WORKFLOW.md](docs/AI_WORKFLOW.md) | The investigation graph, stop rules, knowledge separation, safety |
| [docs/RAG.md](docs/RAG.md) | Corpus, chunking, embeddings, hybrid search, retrieval evaluation |
| [docs/MCP.md](docs/MCP.md) | MCP server, tools, authorization, client |
| [docs/BANYAN_MEMORY.md](docs/BANYAN_MEMORY.md) | Memory structure, strategies, comparison |
| [docs/TOKEN_BUDGET.md](docs/TOKEN_BUDGET.md) | Tiers, reserve, accounting |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Benchmark methodology and results |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | Environment variable reference |

## Security notes

- Secrets live only in `.env` (gitignored) and environment variables. API keys never reach the frontend and aren't logged.
- The AI can call only seven read-only tools with strict schemas. It has no shell, SQL or arbitrary HTTP access. Tenant and time scope
  come from the trusted caller, not from model output.
- Remediation is a fixed set of simulated actions, executed only after an ADMIN approves; each decision and execution is audited.
- Model output is validated against schemas; citations to unknown evidence are dropped.

## Known limitations

- **Not production-ready.** No login rate limiting, no refresh tokens or revocation, open registration, JWT in `localStorage`, no TLS,
  no horizontal scaling story for the investigation worker, no real infrastructure integrations.
- The default reasoner is a heuristic baseline. Live Claude and Voyage calls are implemented but untested here (no credentials).
- The simulator is deliberately simple: a mitigation ends all of a scenario's effects at once.
- Small corpus (18 docs) and lexical embedder; six scenarios; single benchmark runs.

More in [TASKS.md](TASKS.md).
