// Typed client for the Spring Boot API. The only module that talks HTTP.

export type Role = 'ADMIN' | 'MEMBER'
export type Severity = 'SEV1' | 'SEV2' | 'SEV3' | 'SEV4'
export type IncidentStatus = 'OPEN' | 'INVESTIGATING' | 'AWAITING_APPROVAL' | 'COMPLETED' | 'FAILED' | 'CANCELLED'
export const STATUSES: IncidentStatus[] = ['OPEN', 'INVESTIGATING', 'AWAITING_APPROVAL', 'COMPLETED', 'FAILED', 'CANCELLED']
export const SEVERITIES: Severity[] = ['SEV1', 'SEV2', 'SEV3', 'SEV4']

export type User = { id: string; organizationId: string; email: string; displayName: string; role: Role }
export type AuthResponse = { token: string; expiresAt: string; user: User }
export type Incident = {
  id: string; title: string; description: string; severity: Severity; status: IncidentStatus
  allowedTransitions: IncidentStatus[]; affectedServices: string[]; startedAt: string; endedAt: string | null
  simulationRunId: string | null; createdBy: string; createdAt: string; updatedAt: string
}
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
}
