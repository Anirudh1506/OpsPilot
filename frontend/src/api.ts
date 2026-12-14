// Typed client for the Spring Boot API. The only module that talks HTTP.

export type Role = 'ADMIN' | 'MEMBER'
export type Severity = 'SEV1' | 'SEV2' | 'SEV3' | 'SEV4'
export type IncidentStatus = 'OPEN' | 'INVESTIGATING' | 'AWAITING_APPROVAL' | 'RESOLVED' | 'FAILED' | 'CANCELLED'
export const STATUSES: IncidentStatus[] = ['OPEN', 'INVESTIGATING', 'AWAITING_APPROVAL', 'RESOLVED', 'FAILED', 'CANCELLED']
export const SEVERITIES: Severity[] = ['SEV1', 'SEV2', 'SEV3', 'SEV4']

export type User = { id: string; organizationId: string; email: string; displayName: string; role: Role }
export type AuthResponse = { token: string; expiresAt: string; user: User }
export type Incident = {
  id: string; title: string; description: string; severity: Severity; status: IncidentStatus
  allowedTransitions: IncidentStatus[]; affectedServices: string[]; startedAt: string; detectedAt: string; endedAt: string | null
  resolvedAt: string | null; rootCause: string | null; resolutionSummary: string | null
  simulationRunId: string | null; createdBy: string; createdAt: string; updatedAt: string
}

// Investigation progress comes from the AI service as-is (snake_case).
export type Hypothesis = {
  id: string; category: string; service: string; description: string; confidence: number; prior: number; history: number[]
  status: 'active' | 'supported' | 'refuted'; supporting_evidence_ids: string[]; contradicting_evidence_ids: string[]
  missing_evidence: string[]; reasoning: string
}
export type Evidence = {
  id: string; tool: string; kind: 'fact' | 'retrieved'; summary: string; arguments: Record<string, unknown>; collected_at: string
  sources: { document_id: string; chunk_id: string; title: string; section: string; score: number }[]
}
export type LlmCall = { step: string; model: string; prompt_version: string; input_tokens: number; output_tokens: number; usage_source: 'provider' | 'estimate'; latency_ms: number }
export type Usage = {
  budget: number; total_tokens: number; input_tokens: number; output_tokens: number; provider_reported_tokens: number
  estimated_tokens: number; llm_calls: number; tool_calls: number; calls: LlmCall[]
}
export type Claim = { type: 'fact' | 'retrieved' | 'inference' | 'recommendation'; text: string; evidence_ids: string[] }
export type Report = {
  summary: string; root_cause: string; root_cause_service: string | null; category: string; confidence: number
  timeline: { time: string; event: string; evidence_ids: string[] }[]; claims: Claim[]; risks: string[]; generated_by: string
  competing_hypotheses: { id: string; category: string; service: string; confidence: number; status: string }[]
  sources: Evidence['sources']; invalid_citations_removed: string[]
}
export type Progress = {
  limits?: { tier: string; model: string; budget: number; report_reserve: number; max_tool_calls: number; max_iterations: number; max_hypotheses: number }
  memories?: { id: string; title: string; memory_type: string; verified: boolean; score: number }[]
  hypotheses?: Hypothesis[]; evidence?: Evidence[]; usage?: Usage; completion_reason?: string | null; report?: Report | null
  events?: { at: string; node: string; message: string }[]; outcome?: string | null
  remediation_results?: { action_id: string; type: string; service: string; outcome: string; recovered: boolean }[]
}
export type Investigation = {
  id: string; incidentId: string; status: 'QUEUED' | 'RUNNING' | 'AWAITING_APPROVAL' | 'COMPLETED' | 'FAILED' | 'CANCELLED'
  tokenBudget: number; memoryStrategy: string; provider: string; completionReason: string | null; outcome: string | null
  tokensUsed: number; llmCalls: number; toolCalls: number; error: string | null; createdAt: string; updatedAt: string; progress: Progress
}
export type Action = {
  id: string; incidentId: string; investigationId: string; actionType: string; targetService: string; configKey: string | null
  configValue: string | null; targetVersion: string | null; rationale: string; risk: string; evidenceIds: string[]
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'EXECUTED' | 'FAILED'; decidedBy: string | null; decidedAt: string | null
  decisionReason: string | null; result: string | null; executedAt: string | null; createdAt: string
}
export type AuditEntry = { id: string; action: string; actorId: string | null; actorName: string; details: Record<string, unknown>; createdAt: string }
export type Stats = {
  incidentsByStatus: Record<string, number>; incidentsBySeverity: Record<string, number>; investigationsByCompletion: Record<string, number>
  actionsByStatus: Record<string, number>; meanMinutesToResolve: number | null
  investigations: { total: number; tokens: number; avg_tokens: number; avg_tool_calls: number; avg_llm_calls: number }
}
export type AiConfig = { default_provider: string; embedder: string; tool_transport: string; anthropic_key_configured: boolean; budget_range: [number, number] }
export type StatusChange = { id: string; fromStatus: IncidentStatus | null; toStatus: IncidentStatus; reason: string | null; changedBy: string; changedAt: string }
export type Page<T> = { items: T[]; page: number; size: number; totalItems: number }
export type Scenario = { id: string; title: string; summary: string; incident: { title: string; severity: Severity; affected_services: string[] } }

const TOKEN_KEY = 'opspilot.token'
// ponytail: token in localStorage (XSS-readable); move to an httpOnly cookie + CSRF if the threat model requires it.
export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let onUnauthorized = () => {}
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = tokenStore.get()
  const headers: Record<string, string> = { ...(init.body ? { 'Content-Type': 'application/json' } : {}) }
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(path, { ...init, headers })
  if (res.status === 401 && token) onUnauthorized()
  const body = res.headers.get('content-type')?.includes('json') ? await res.json() : null
  if (!res.ok) {
    // Spring returns RFC 9457 problem+json; surface its detail.
    throw new ApiError(res.status, body?.detail ?? body?.title ?? `Request failed (${res.status})`)
  }
  return body as T
}

const post = <T>(path: string, data: unknown) => request<T>(path, { method: 'POST', body: JSON.stringify(data) })

export const api = {
  login: (email: string, password: string) => post<AuthResponse>('/api/auth/login', { email, password }),
  register: (data: { organizationName: string; email: string; displayName: string; password: string }) =>
    post<AuthResponse>('/api/auth/register', data),
  me: () => request<User>('/api/auth/me'),
  listIncidents: (params: { status?: IncidentStatus; page?: number; size?: number }) => {
    const q = new URLSearchParams()
    if (params.status) q.set('status', params.status)
    q.set('page', String(params.page ?? 0))
    q.set('size', String(params.size ?? 20))
    return request<Page<Incident>>(`/api/incidents?${q}`)
  },
  getIncident: (id: string) => request<Incident>(`/api/incidents/${id}`),
  history: (id: string) => request<StatusChange[]>(`/api/incidents/${id}/history`),
  createIncident: (data: { title: string; description: string; severity: Severity; affectedServices: string[]; startedAt: string; endedAt?: string }) =>
    post<Incident>('/api/incidents', data),
  createFromScenario: (scenarioId: string) => post<Incident>('/api/incidents/from-scenario', { scenarioId }),
  updateIncident: (id: string, data: Partial<Pick<Incident, 'title' | 'description' | 'severity' | 'affectedServices'>>) =>
    request<Incident>(`/api/incidents/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  transition: (id: string, targetStatus: IncidentStatus, reason: string) =>
    post<Incident>(`/api/incidents/${id}/transitions`, { targetStatus, reason: reason || null }),
  scenarios: () => request<Scenario[]>('/api/simulation/scenarios'),
  startInvestigation: (incidentId: string, tokenBudget: number, memoryStrategy: string) =>
    post<Investigation>(`/api/incidents/${incidentId}/investigations`, { tokenBudget, memoryStrategy }),
  investigation: (incidentId: string) => request<Investigation>(`/api/incidents/${incidentId}/investigation`),
  actions: (incidentId: string) => request<Action[]>(`/api/incidents/${incidentId}/actions`),
  decide: (incidentId: string, actionId: string, approved: boolean, reason: string) =>
    post<Action>(`/api/incidents/${incidentId}/actions/${actionId}/decision`, { approved, reason: reason || null }),
  audit: (incidentId: string) => request<AuditEntry[]>(`/api/incidents/${incidentId}/audit`),
  approvals: () => request<Action[]>('/api/approvals'),
  stats: () => request<Stats>('/api/stats'),
  aiConfig: () => request<AiConfig>('/api/system/ai'),
}
