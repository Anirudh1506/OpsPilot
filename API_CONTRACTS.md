# API Contracts

Errors from Spring Boot are RFC 9457 `application/problem+json`: `{"type","title","status","detail","instance"}`.
Every response carries `X-Correlation-ID`. Send your own (`[A-Za-z0-9-]{1,64}`) to trace a request across services.

## Frontend → Backend (Spring Boot)

### Auth
All `/api/**` endpoints except register and login need `Authorization: Bearer <token>`. Tokens are HS256 JWTs that last 8 hours.
Their claims are `sub` (user id), `org` (organization id) and `role`.

| Method | Path | Body | Success | Errors |
|---|---|---|---|---|
| POST | `/api/auth/register` | `{organizationName, email, displayName, password (12–72 chars)}` | 201 `AuthResponse` (creates the org; caller becomes ADMIN) | 400 validation, 409 email taken |
| POST | `/api/auth/login` | `{email, password}` | 200 `AuthResponse` | 401 `Invalid email or password` (same for unknown email and wrong password) |
| GET | `/api/auth/me` | | 200 `User` | 401 |

`AuthResponse = {token, expiresAt, user: User}`
`User = {id, organizationId, email, displayName, role: ADMIN|MEMBER, createdAt}`

### Users (caller's organization only)
| Method | Path | Body | Success | Errors |
|---|---|---|---|---|
| GET | `/api/users` | | 200 `User[]` | |
| POST | `/api/users` | `{email, displayName, password, role}` | 201 `User` | 403 unless ADMIN, 409 email taken |

### Incidents (caller's organization only; other orgs' ids return 404)
| Method | Path | Body / query | Success | Errors |
|---|---|---|---|---|
| POST | `/api/incidents` | `{title, description?, severity, affectedServices[1..20], startedAt, endedAt?}` | 201 `Incident` | 400 validation (startedAt in future, endedAt < startedAt, service names must match `[a-z0-9][a-z0-9-]*`) |
| POST | `/api/incidents/from-scenario` | `{scenarioId}` | 201 `Incident` (simulation run started; `simulationRunId` set) | 400 unknown scenario, 502 contract error with AI service, 503 AI service down |
| GET | `/api/incidents` | `?status=&page=0&size=20` (size 1–100) | 200 `{items: Incident[], page, size, totalItems}` (newest first) | 400 |
| GET | `/api/incidents/{id}` | | 200 `Incident` | 404 |
| PATCH | `/api/incidents/{id}` | any of `{title, description, severity, affectedServices, startedAt, endedAt}` | 200 `Incident` | 404, 409 if COMPLETED or CANCELLED, 409 concurrent edit |
| POST | `/api/incidents/{id}/transitions` | `{targetStatus, reason?}` | 200 `Incident` | 404, 409 transition not allowed |
| GET | `/api/incidents/{id}/history` | | 200 `StatusChange[]` (oldest first; first entry is `null → OPEN`) | 404 |

`Incident = {id, title, description, severity: SEV1..SEV4, status, allowedTransitions[], affectedServices[], startedAt, endedAt, simulationRunId, createdBy, createdAt, updatedAt}`
`StatusChange = {id, fromStatus, toStatus, reason, changedBy, changedAt}`

Lifecycle (`allowedTransitions` always reflects this):

| From | To |
|---|---|
| OPEN | INVESTIGATING, CANCELLED |
| INVESTIGATING | AWAITING_APPROVAL, COMPLETED, FAILED, CANCELLED |
| AWAITING_APPROVAL | INVESTIGATING, COMPLETED, CANCELLED |
| FAILED | INVESTIGATING, CANCELLED |
| COMPLETED, CANCELLED | (terminal) |

### Simulation
| Method | Path | Success |
|---|---|---|
| GET | `/api/simulation/scenarios` | 200 `[{id, title, summary, incident: {title, description, severity, affected_services, detection_delay_min}}]` (no ground truth) |

### Health
`GET /actuator/health`: 200 when UP, 503 otherwise. Anonymous callers get `{"status": ...}` only.
Signed-in callers also get `components`, including `db` and `aiService` (the AI service's own health, with timeouts).

## Backend → AI service (internal; not reachable from outside the Compose network)

`/internal/**` requires `X-Internal-Token: <INTERNAL_API_TOKEN>` (401 otherwise). The token is compared in constant time.
The backend forwards `X-Correlation-ID`. The AI service trusts the `organization_id` it receives, because Spring Boot has already authenticated the user.

| Method | Path | Body | Success | Errors |
|---|---|---|---|---|
| GET | `/health` (no token) | | 200 `{service, status: UP\|DEGRADED, database: UP\|DOWN}` | |
| GET | `/internal/simulator/scenarios` | | 200 public scenario views | 401 |
| GET | `/internal/simulator/services` | | 200 `[{name, dependencies[]}]` | 401 |
| POST | `/internal/simulator/runs` | `{organization_id, scenario_id, onset_at? (timezone required)}` | 201 `{id, scenario_id, onset_at, incident: {title, description, severity, affected_services, started_at}}` | 401, 404 unknown scenario, 422 validation |

`onset_at` defaults to 30 minutes ago and is floored to the minute. `incident.started_at` = onset + the scenario's detection delay.
