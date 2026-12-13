# Tasks

Legend: [x] done and tested · [~] done but not verified · [ ] not started

## Milestone 1: Foundation ✅ complete
- [x] Repository assessment (found: uv Python project, `metrics_catalog.py`, stub `tools.get_metrics`)
- [x] Monorepo layout; Python project moved to `ai-service/`
- [x] FastAPI `/health` with DB check (3 pytest tests)
- [x] Spring Boot 4.2 backend: JPA, Flyway (`V1` enables pgvector), actuator
- [x] `AiServiceClient` + `aiService` health indicator with timeouts (3 unit tests + context test)
- [x] React/Vite/Tailwind dashboard with System Status panel (2 Vitest tests, build OK)
- [x] Local PostgreSQL + pgvector via `scripts/dev-db.sh`
- [x] Verified end to end locally: browser proxy → Spring → FastAPI → PostgreSQL all UP; AI service down → 503 with `aiService: DOWN`
- [x] Docker Compose verified (Colima): all 4 containers start in dependency order; pgvector 1.0.0; Flyway V1 applied;
      browser path nginx:3000 → Spring → FastAPI → PostgreSQL returns 200/UP; SPA deep links served; AI service not exposed on the host
- [x] Failure handling verified: AI service down → 503 in 2s; DB down → 503 with db and aiService DOWN; backend down → 504 in 3s with
      static UI still served; recovery after each, after a full `restart`, and after the backend container is recreated
- [x] Persistence verified across `docker compose down` and `up`
- [x] Fixed during verification: nginx startup crash and stale backend address (DNS resolved per request), 30s DB hang (Hikari 3s), restart policies
- [x] Docs: README, ARCHITECTURE, API_CONTRACTS, DECISIONS, DEVELOPMENT, IMPLEMENTATION_PLAN, TASKS

## Milestone 2: Core application ✅ complete
- [x] Organizations, users (ADMIN/MEMBER), register, login, `me`; stateless JWT (Spring Security resource server)
- [x] Tenant isolation: org from the JWT only; cross-tenant ids return 404 (tested for get, patch, transition, history and list)
- [x] Incidents: create, list (status filter, pagination), get, patch, from-scenario; validation; problem+json errors
- [x] Lifecycle state machine with transition validation, terminal states, an append-only status history (audit), optimistic locking
- [x] Simulated environment: 5 services, dependency graph, per-minute metrics (7 metrics), logs with healthy noise, deployments and config changes
- [x] 6 scenarios with ground truth and red herrings; deterministic generator (fingerprint tests for each scenario)
- [x] Simulation runs persisted per org (`sim.scenario_runs`); internal simulator API protected by a shared token
- [x] Correlation ids across Spring Boot and Python; structured JSON request logs in Python
- [x] Actuator health details hidden from anonymous callers
- [x] Frontend: sign-in and registration, dashboard (status counts, recent incidents, system status), incident list,
      new incident (manual or from a scenario), incident detail (transitions, severity edit, history)
- [x] Tests: pytest 27, JUnit 20, Vitest 9, build OK; `scripts/smoke-test.sh` passes 21/21 on Docker and on the local (non-Docker) stack
- [x] Fixed during verification: the HTTP client's h2c upgrade dropped POST bodies at uvicorn (D17); 4xx from Python was wrongly reported as 503;
      out-of-range query params returned 500 instead of 400; the AI service read the repo-root `.env` and desynced the token locally

## Repository
- [x] Push-ready: hardened `.gitignore` (secrets, build output, local DB), `.gitattributes` (LF; CRLF for `.cmd`), no secrets or personal paths in tracked files
- [~] GitHub Actions CI (`.github/workflows/ci.yml`): pytest and JUnit against a pgvector service container, frontend lint/test/build, compose config check.
      Written but **not yet run**; its first run happens on the first push.

## Known gaps (accepted for now)
- `ai-service/app/tools.py`: `get_metrics` is still a stub. It becomes a real tool over the simulator in Milestone 3.
- No login rate limiting or lockout. No refresh tokens or token revocation (D12). Registration is open (D13).
- The UI is verified by component tests and HTTP smoke tests, not by browser end-to-end tests (no Playwright yet).
- Spring Boot doesn't log one line per request. The correlation id is in the MDC for any log line that does occur.
- Scenario summaries shown in the "Start a simulated scenario" UI hint at the cause. This is fine for demos, and the investigator only sees the incident.
- Python opens one DB connection per request and loads all of an org's runs. Both are marked `ponytail:` with how to upgrade them.
- The dashboard makes one count request per status (marked `ponytail:`).
- 3 oxlint warnings about fast refresh (dev-only).

## Milestone 3: Basic AI (next)
- [ ] LLM provider interface + Anthropic implementation (`ANTHROPIC_API_KEY`), prompt management, structured outputs
- [ ] Tool registry + executor: get_metrics, get_logs, get_deployments, get_database_health, get_service_dependencies
      (over the simulator; typed args, validation, limits, timeouts, execution metadata)
- [ ] Tool execution tracking and audit
- [ ] Incident analyzer (single-pass) as the first baseline
