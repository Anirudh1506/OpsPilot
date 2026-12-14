# Decisions

**D1. PostgreSQL replaces MongoDB.** The MVP spec makes PostgreSQL + pgvector mandatory. Relational
data (tenants, incidents, lifecycle, audit) and vectors live in one database. `pymongo` was removed.

**D2. Simulated telemetry instead of real AWS CloudWatch.** The MVP spec says not to connect to real
infrastructure. Simulated metrics will be stored and served by OpsPilot itself. `metrics_catalog.py` keeps
its CloudWatch-shaped fields (namespace, metric name, statistic, unit), so publishing to real
CloudWatch can be added later as one more data source. `boto3` was removed until then.

**D3. Monorepo:** `frontend/`, `backend/`, `ai-service/` and one `docker-compose.yml`. The existing
Python project (pyproject, uv.lock, metrics_catalog.py, tools.py) moved into `ai-service/`.

**D4. One database, separate schema ownership.** Spring Boot owns the `public` schema through Flyway
(`backend/src/main/resources/db/migration`). Python owns `sim` and `ai` (see D22). Neither service writes the other's tables.

**D5. Only Spring Boot is reachable from the browser.** Nginx (Docker) and the Vite proxy (dev) forward only
`/api` and `/actuator` to Spring Boot. The AI service has no published port in Compose.

**D6. Running locally without Docker:** `scripts/dev-db.sh` runs a project-local PostgreSQL cluster
(`.local/pgdata`, trust auth, localhost only) using Homebrew `postgresql@17` + `pgvector`. This is for development only.

**D7. Toolchain:** Java 21 + Spring Boot 4.2 + Maven wrapper; Python 3.14 + uv; Node 24/25 + Vite 8 + Tailwind 4.
HTTP client timeouts come from `spring.http.clients.*` (2s connect, 5s read).

**D8. Health semantics.** The AI service always answers `/health` and reports `DEGRADED` if its DB is down.
Spring Boot treats anything except `UP` as `DOWN`, so `/actuator/health` returns 503 and readiness fails.

**D9. LLM provider:** Anthropic Claude through its Python SDK, behind a two-method provider interface (see D21). The API key comes from the
`ANTHROPIC_API_KEY` env var; the SDK's other credential sources (e.g. `ant auth login`) also work when running outside Docker.

**D10. Docker resilience.** Nginx resolves `backend` on each request through Docker's DNS (`resolver 127.0.0.11`), with a
3-second connect timeout. With a static upstream, nginx refused to start when the backend wasn't up yet (seen on
`docker compose restart`) and hung on a stale address. All services have `restart: unless-stopped`.
Hikari's `connection-timeout` is 3s (default 30s), so a dead database makes health checks report DOWN
instead of timing out.

**D11. Docker on macOS uses Colima** (Homebrew: `colima`, `docker`, `docker-compose`). It's free, has no desktop app, and gets 4 CPUs, 6 GB memory and a 30 GB disk.

**D12. Authentication: stateless HS256 JWTs issued by Spring Boot** (Spring Security OAuth2 resource server, no external IdP).
Bearer tokens in the `Authorization` header, so there are no cookies and no CSRF handling. 8h TTL, no refresh tokens, and tokens can't be revoked
before they expire. These are accepted limits for the MVP. The secret comes from `JWT_SECRET` (startup fails if it's under 32 bytes). Login failures return the same
response and cost the same bcrypt work whether or not the email exists.

**D13. Tenancy: the organization comes only from the JWT.** Repositories only offer organization-scoped finders. Other tenants'
resources return 404, not 403, so ids can't be probed. Registration is open and creates a new org with the caller as ADMIN.
ADMINs add members.

**D14. Lifecycle rules live in one place**, `IncidentStatus.allowedNext()`. The API returns `allowedTransitions`, so the UI
never duplicates them. Every change is appended to `incident_status_changes`, which acts as the audit trail. RESOLVED (formerly COMPLETED, renamed in V3) and CANCELLED are terminal
and read-only. Optimistic locking (`version`) turns concurrent edits into 409.

**D15. Simulator: deterministic generation, no stored telemetry.** Metrics, logs and events are computed from scenario
definitions plus a seeded RNG. Only the runs (scenario, org, onset) are stored. This makes benchmark runs reproducible by design and needs
no data pipeline. Real CloudWatch can still be added as another source (D2).

**D16. Ground truth is isolated.** The AI service's public scenario view excludes `ground_truth` and the effect scripts.
Incidents created from a scenario carry only the *reported* symptoms (title, description, severity, affected services, start time).

**D17. Spring Boot's HTTP client uses `spring.http.clients.imperative.factory=simple` (HTTP/1.1).** The default JDK client
sends an `Upgrade: h2c` header on `http://`, and uvicorn then drops the request body. This was found in end-to-end testing: every POST
reached FastAPI empty and got a 422. It's reproducible with `curl --http2` against uvicorn.

**D18. AI-service errors map to distinct statuses.** Unreachable or 5xx → 503. Another 4xx → 502 (a contract bug between our
services, not an outage). 404 on scenario creation → 400 "Unknown scenario".

**D19. Frontend stores the JWT in localStorage.** It's simple, and the API is same-origin through the proxy. The trade-off is that XSS can read it.
Move to an httpOnly cookie plus CSRF protection if the threat model requires it.

**D20. Remote calls happen outside DB transactions.** `createFromScenario` calls Python first, then opens the transaction.
A DB failure afterwards leaves a harmless orphaned simulation run, rather than holding a transaction open during an HTTP call.

## Completion phase

**D21. A deterministic heuristic provider is the offline default and the baseline.** No API key is available in this environment, and the
benchmark must be reproducible. `HeuristicProvider` produces the same Pydantic outputs as Claude from rules over the same inputs, so the
graph, tools, citations, approvals and memory are exercised identically. Its token usage is labelled "estimate". Trade-off: its 100% scores
reflect scenarios it was tuned on, and are reported as such.

**D22. Python owns its schema migrations.** Plain `V<NNN>__*.sql` files in `ai-service/migrations`, applied at startup in a transaction under
an advisory lock and recorded in `public.ai_schema_migrations`. This replaced idempotent DDL in code. Flyway stays Spring-only, so the two
services never migrate each other's schemas. LangGraph creates its own checkpoint tables in `ai`.

**D23. The AI service owns investigation state; Spring keeps a summary.** The graph state, evidence and report live in Python
(`ai.investigations.progress` + checkpoints). Spring stores what the business needs (status, tokens, outcome, root cause, actions) and syncs it
on read and from a 5-second reconciler. This avoids a callback channel from Python into Spring (D5's direction of trust stays one-way).
Trade-off: up to one reconciler interval of staleness when no one is watching.

**D24. Approval lives in Spring, execution in Python.** Spring checks the role (ADMIN), stores and audits each decision, and only sends
decisions to Python once none are pending. Python resumes the graph with compare-and-set on `AWAITING_APPROVAL` and executes each action
idempotently by action id. Actions are a fixed enum over the simulator; the model cannot invent new action types or targets outside the service enum.

**D25. Tenancy over MCP comes from headers, not tool arguments.** The MCP server reads `X-Organization-Id` and `X-Detected-At`, set by the
trusted client. Tools have no organization argument, so model output cannot change tenant scope.

**D26. The agent calls tools through its own MCP endpoint in Compose.** It costs a loopback HTTP hop per call, but it means the MCP path is the
one that runs and is tested end to end, not a side feature. Tests and the benchmark use in-process dispatch (`OPSPILOT_TOOL_TRANSPORT=local`) for speed.

**D27. Offline hashing embedder by default; Voyage when configured.** Keeps tests deterministic and credential-free. Retrieval relies on
hybrid search (vector + PostgreSQL full text, RRF) so lexical matches still work. Changing the embedder re-embeds the corpus (rows are keyed
by embedder name).

**D28. Memory is a prior, never evidence.** Memories are shown only to the hypothesis step and cannot be cited. A memory becomes verified only
after a human-approved remediation is executed and recovery is observed. This keeps an unverified past guess from being reported as fact.

**D29. Budget tiers instead of free-form limits.** The budget picks a tier (model, effort, breadth limits), and 20% (≥ 2,500 tokens) is reserved
for the report, so every investigation ends with a report. Simple to explain in the UI and to benchmark.

**D30. Every stop produces a report.** Iteration, tool and budget limits, refuted hypotheses and LLM errors all route to the report node
(heuristic fallback on LLM errors). The completion reason is shown, and a non-sufficient stop says the cause is unconfirmed.

