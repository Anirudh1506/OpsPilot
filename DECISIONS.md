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
(`backend/src/main/resources/db/migration`). Python owns `sim` (simulator runs; created by idempotent DDL at startup)
and later `ai` (embeddings, checkpoints, memory). Neither service writes the other's tables.

**D5. Only Spring Boot is reachable from the browser.** Nginx (Docker) and the Vite proxy (dev) forward only
`/api` and `/actuator` to Spring Boot. The AI service has no published port in Compose.

**D6. Running locally without Docker:** `scripts/dev-db.sh` runs a project-local PostgreSQL cluster
(`.local/pgdata`, trust auth, localhost only) using Homebrew `postgresql@17` + `pgvector`. This is for development only.

**D7. Toolchain:** Java 21 + Spring Boot 4.2 + Maven wrapper; Python 3.14 + uv; Node 24/25 + Vite 8 + Tailwind 4.
HTTP client timeouts come from `spring.http.clients.*` (2s connect, 5s read).

**D8. Health semantics.** The AI service always answers `/health` and reports `DEGRADED` if its DB is down.
Spring Boot treats anything except `UP` as `DOWN`, so `/actuator/health` returns 503 and readiness fails.

**D9 (proposed for Milestone 3). LLM provider:** Anthropic Claude through its Python SDK, behind a thin
provider interface so other providers can be added. The API key comes from the `ANTHROPIC_API_KEY` env var.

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
never duplicates them. Every change is appended to `incident_status_changes`, which acts as the audit trail. COMPLETED and CANCELLED are terminal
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
