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
| POST | `/api/incidents` | `{title, description?, severity, affectedServices[1..20], startedAt, detectedAt?, endedAt?}` | 201 `Incident` | 400 validation (startedAt in future, endedAt < startedAt, service names must match `[a-z0-9][a-z0-9-]*`) |
| POST | `/api/incidents/from-scenario` | `{scenarioId}` | 201 `Incident` (simulation run started; `simulationRunId` set) | 400 unknown scenario, 502 contract error with AI service, 503 AI service down |
| GET | `/api/incidents` | `?status=&page=0&size=20` (size 1–100) | 200 `{items: Incident[], page, size, totalItems}` (newest first) | 400 |
| GET | `/api/incidents/{id}` | | 200 `Incident` | 404 |
| PATCH | `/api/incidents/{id}` | any of `{title, description, severity, affectedServices, startedAt, endedAt}` | 200 `Incident` | 404, 409 if RESOLVED or CANCELLED, 409 concurrent edit |
| POST | `/api/incidents/{id}/transitions` | `{targetStatus, reason?}` | 200 `Incident` | 404, 409 transition not allowed |
| GET | `/api/incidents/{id}/history` | | 200 `StatusChange[]` (oldest first; first entry is `null → OPEN`) | 404 |

`Incident = {id, title, description, severity: SEV1..SEV4, status, allowedTransitions[], affectedServices[], startedAt, detectedAt, endedAt, resolvedAt, rootCause, resolutionSummary, simulationRunId, createdBy, createdAt, updatedAt}`

`detectedAt` defaults to `startedAt`. Incidents from a scenario get `startedAt` = fault onset and `detectedAt` = when it was reported.
Transitioning to `CANCELLED` also cancels the incident's active investigation.
`StatusChange = {id, fromStatus, toStatus, reason, changedBy (null for system changes), changedAt}`

Lifecycle (`allowedTransitions` always reflects this):

| From | To |
|---|---|
| OPEN | INVESTIGATING, CANCELLED |
| INVESTIGATING | AWAITING_APPROVAL, RESOLVED, FAILED, CANCELLED |
| AWAITING_APPROVAL | INVESTIGATING, RESOLVED, CANCELLED |
| FAILED | INVESTIGATING, CANCELLED |
| RESOLVED, CANCELLED | (terminal) |

### Investigations, approvals, audit (caller's organization only)
| Method | Path | Body | Success | Errors |
|---|---|---|---|---|
| POST | `/api/incidents/{id}/investigations` | `{tokenBudget? (5000–500000, default 60000), memoryStrategy?: none\|flat\|hierarchical\|banyan (default banyan)}` | 202 `Investigation` (new; incident → INVESTIGATING), or 200 with the already-active one | 400 validation, 404, 409 incident can't be investigated in its current status, 503 AI service down |
| GET | `/api/incidents/{id}/investigation` | | 200 latest `Investigation` with `progress` (synced from the AI service) | 404 none yet |
| GET | `/api/incidents/{id}/investigations` | | 200 `Investigation[]` (history, without progress) | 404 |
| GET | `/api/incidents/{id}/actions` | | 200 `Action[]` | 404 |
| POST | `/api/incidents/{id}/actions/{actionId}/decision` | `{approved, reason?}` | 200 `Action` | 403 unless ADMIN, 404, 409 already decided |
| GET | `/api/approvals` | | 200 pending `Action[]` across the org | |
| GET | `/api/incidents/{id}/audit` | | 200 `[{id, action, actorId, actorName, details, createdAt}]` (oldest first; system actions show "OpsPilot (system)") | 404 |
| GET | `/api/stats` | | 200 `{incidentsByStatus, incidentsBySeverity, investigationsByCompletion, actionsByStatus, investigations: {total, tokens, avg_tokens, avg_tool_calls, avg_llm_calls}, meanMinutesToResolve}` | |
| GET | `/api/system/ai` | | 200 AI configuration (provider, embedder, tool transport, whether a key is set, budget tiers). Never contains secrets | 503 |

`Investigation = {id, incidentId, status: QUEUED|RUNNING|AWAITING_APPROVAL|COMPLETED|FAILED|CANCELLED, tokenBudget, memoryStrategy, provider, completionReason, outcome, tokensUsed, llmCalls, toolCalls, error, startedBy, createdAt, updatedAt, progress}`

`progress = {limits, memories[], hypotheses[], evidence[], events[] (timeline), usage {budget, input_tokens, output_tokens, total_tokens, provider_reported_tokens, estimated_tokens, llm_calls, tool_calls, calls[]}, completion_reason, report, outcome, remediation_results[]}`.
Hypotheses carry `{id, category, service, description, prior, confidence, history[], status: active|supported|refuted, supporting_evidence_ids[], contradicting_evidence_ids[], missing_evidence[], reasoning}`;
evidence `{id (E…|K…), kind: fact|retrieved, tool, arguments, summary, collected_at, sources[]}`;
the report `{summary, root_cause, root_cause_service, category, confidence, claims[{type: fact|retrieved|inference|recommendation, text, evidence_ids[]}], timeline[], competing_hypotheses[], risks[], sources[], invalid_citations_removed[], generated_by}`.
Proposed remediation actions appear as `Action`s once the investigation reaches the approval gate.

`Action = {id, incidentId, investigationId, actionType: rollback_deployment|revert_config|set_config|restart_service, targetService, configKey, configValue, targetVersion, rationale, risk, evidenceIds[], status: PENDING|APPROVED|REJECTED|EXECUTED|FAILED, decidedBy, decidedAt, decisionReason, result, executedAt, createdAt}`

Audit actions: `INCIDENT_CREATED`, `INCIDENT_STATUS_CHANGED`, `INVESTIGATION_STARTED`, `INVESTIGATION_AWAITING_APPROVAL`, `INVESTIGATION_COMPLETED`,
`INVESTIGATION_FAILED`, `INVESTIGATION_CANCELLED`, `REMEDIATION_APPROVED`, `REMEDIATION_REJECTED`, `REMEDIATION_EXECUTED`, `REMEDIATION_FAILED`.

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
| POST | `/internal/investigations` | `{organization_id, incident: {id, title, description, severity, affected_services (service enum, 1–5), detected_at}, token_budget?, memory_strategy?, provider?}` | 202 `{id, status: QUEUED, token_budget, memory_strategy, provider}` | 401, 422 validation |
| GET | `/internal/investigations/{id}?organization_id=` | | 200 `{id, organization_id, incident_id, status, provider, token_budget, request, progress, completion_reason, error, created_at, updated_at}` | 401, 404 |
| POST | `/internal/investigations/{id}/decisions` | `{organization_id, decisions: [{action_id, approved, decided_by, reason?}]}` (one per proposed action) | 202 | 401, 404, 409 not awaiting approval or decisions don't match the proposed actions |
| POST | `/internal/investigations/{id}/cancel?organization_id=` | | 200 | 401, 409 not active |
| GET | `/internal/memory/stats?organization_id=` | | 200 `{nodes[], links{}}` | 401 |
| GET | `/internal/config` | | 200 provider, embedder, tool transport, key configured (boolean), budget tiers | 401 |
| POST | `/mcp/` | MCP streamable HTTP (JSON-RPC). Headers: `X-Internal-Token`, `X-Organization-Id`, optional `X-Detected-At` | see [docs/MCP.md](docs/MCP.md) | 401 |

`onset_at` defaults to 30 minutes ago and is floored to the minute. `incident.started_at` = onset + the scenario's detection delay.
