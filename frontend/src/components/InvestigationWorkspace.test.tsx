import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Action, Incident, Investigation } from '../api.ts'
import { mockApi, type Route } from '../test-utils.ts'
import InvestigationWorkspace from './InvestigationWorkspace.tsx'

afterEach(() => vi.unstubAllGlobals())

const incident: Incident = {
  id: 'i1', title: 'order-service error rate spike', description: '', severity: 'SEV2', status: 'AWAITING_APPROVAL',
  allowedTransitions: ['INVESTIGATING', 'RESOLVED', 'CANCELLED'], affectedServices: ['order-service'],
  startedAt: '2026-01-15T10:00:00Z', detectedAt: '2026-01-15T10:03:00Z', endedAt: null, resolvedAt: null,
  rootCause: null, resolutionSummary: null, simulationRunId: 'r1', createdBy: 'u1', createdAt: '2026-01-15T10:05:00Z', updatedAt: '2026-01-15T10:05:00Z',
}

const investigation: Investigation = {
  id: 'v1', incidentId: 'i1', status: 'AWAITING_APPROVAL', tokenBudget: 20000, memoryStrategy: 'banyan', provider: 'heuristic',
  completionReason: 'sufficient_evidence', outcome: null, tokensUsed: 6000, llmCalls: 5, toolCalls: 4, error: null,
  createdAt: '2026-01-15T10:06:00Z', updatedAt: '2026-01-15T10:06:10Z',
  progress: {
    limits: { tier: 'small', model: 'claude-haiku-5-5', budget: 20000, report_reserve: 4000, max_tool_calls: 8, max_iterations: 2, max_hypotheses: 3 },
    hypotheses: [
      { id: 'H1', category: 'deployment_regression', service: 'order-service', description: 'A recent deployment introduced a defect', confidence: 0.97,
        prior: 0.4, history: [0.4, 0.97], status: 'supported', supporting_evidence_ids: ['E2'], contradicting_evidence_ids: [], missing_evidence: [], reasoning: '+ deployed 2.14.0' },
      { id: 'H2', category: 'connection_pool_exhaustion', service: 'database-service', description: 'Pool exhausted', confidence: 0.02,
        prior: 0.3, history: [0.3, 0.02], status: 'refuted', supporting_evidence_ids: [], contradicting_evidence_ids: ['E3'], missing_evidence: [], reasoning: '- connections normal' },
    ],
    evidence: [
      { id: 'E2', tool: 'get_deployment_history', kind: 'fact', summary: 'order-service deployed 2.14.0', arguments: {}, collected_at: '', sources: [] },
      { id: 'K1', tool: 'knowledge_retrieval', kind: 'retrieved', summary: 'Runbook: roll back', arguments: {}, collected_at: '',
        sources: [{ document_id: 'runbook/deployment-regression', chunk_id: 'c', title: 't', section: 'Mitigation', score: 0.03 }] },
    ],
    usage: { budget: 20000, total_tokens: 6000, input_tokens: 5000, output_tokens: 1000, provider_reported_tokens: 0, estimated_tokens: 6000,
      llm_calls: 5, tool_calls: 4, calls: [{ step: 'plan', model: 'heuristic-v1', prompt_version: 'plan.v1', input_tokens: 900, output_tokens: 100, usage_source: 'estimate', latency_ms: 2 }] },
    completion_reason: 'sufficient_evidence',
    report: {
      summary: 'Deployment regression in order-service.', root_cause: 'order-service 2.14.0 introduced an NPE', root_cause_service: 'order-service',
      category: 'deployment_regression', confidence: 0.97, timeline: [{ time: '2026-01-15T10:00:00Z', event: 'deployment order-service 2.14.0', evidence_ids: ['E2'] }],
      claims: [{ type: 'fact', text: 'order-service deployed 2.14.0', evidence_ids: ['E2'] }, { type: 'recommendation', text: 'Roll back', evidence_ids: ['K1'] }],
      risks: [], generated_by: 'heuristic', competing_hypotheses: [{ id: 'H2', category: 'connection_pool_exhaustion', service: 'database-service', confidence: 0.02, status: 'refuted' }],
      sources: [{ document_id: 'runbook/deployment-regression', chunk_id: 'c', title: 't', section: 'Mitigation', score: 0.03 }], invalid_citations_removed: [],
    },
    events: [{ at: '2026-01-15T10:06:01Z', node: 'generate_hypotheses', message: '2 new hypotheses' }],
  },
}

const action: Action = {
  id: 'a1', incidentId: 'i1', investigationId: 'v1', actionType: 'rollback_deployment', targetService: 'order-service', configKey: null,
  configValue: null, targetVersion: '2.14.0', rationale: 'Roll back to the previous version', risk: 'low', evidenceIds: ['E2'],
  status: 'PENDING', decidedBy: null, decidedAt: null, decisionReason: null, result: null, executedAt: null, createdAt: '2026-01-15T10:06:10Z',
}

const routes = (overrides: Route[] = []): Route[] => [
  ...overrides,
  { path: '/api/incidents/i1/investigation', body: investigation },
  { path: '/api/incidents/i1/actions', body: [action] },
  { path: '/api/incidents/i1/audit', body: [] },
]

test('shows hypotheses, evidence kinds, report sections and token usage', async () => {
  mockApi(routes())
  render(<InvestigationWorkspace incident={incident} canApprove={false} onIncidentChange={() => {}} />)
  expect(await screen.findByText(/2 new hypotheses/)).toBeInTheDocument()

  fireEvent.click(screen.getByRole('tab', { name: 'Hypotheses' }))
  expect(screen.getByText('Confidence 40% → 97%')).toBeInTheDocument()
  expect(screen.getByText('refuted')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('tab', { name: 'Evidence' }))
  expect(screen.getByText('fact (tool)')).toBeInTheDocument()
  expect(screen.getByText(/runbook\/deployment-regression § Mitigation/)).toBeInTheDocument()

  fireEvent.click(screen.getByRole('tab', { name: 'Report' }))
  expect(screen.getByText('Facts (observed)')).toBeInTheDocument()
  expect(screen.getByText('Recommendations')).toBeInTheDocument()
  expect(screen.getByText('order-service 2.14.0 introduced an NPE')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('tab', { name: 'Usage' }))
  expect(screen.getByText('14,000')).toBeInTheDocument() // remaining
  expect(screen.getByText(/estimates are characters/)).toBeInTheDocument()
})

test('members cannot approve; admins approve with a reason', async () => {
  mockApi(routes())
  render(<InvestigationWorkspace incident={incident} canApprove={false} onIncidentChange={() => {}} />)
  fireEvent.click(await screen.findByRole('tab', { name: 'Approvals (1)' }))
  expect(screen.getByText(/An admin must approve/)).toBeInTheDocument()
})

test('admin approval posts the decision', async () => {
  const fetchMock = mockApi(routes([{ method: 'POST', path: '/api/incidents/i1/actions/a1/decision', body: { ...action, status: 'APPROVED' } }]))
  render(<InvestigationWorkspace incident={incident} canApprove onIncidentChange={() => {}} />)
  fireEvent.click(await screen.findByRole('tab', { name: 'Approvals (1)' }))
  fireEvent.change(screen.getByLabelText('Decision reason'), { target: { value: 'matches timeline' } })
  fireEvent.click(screen.getByRole('button', { name: 'Approve' }))
  await vi.waitFor(() => expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(true))
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')!
  expect(JSON.parse(post[1]!.body as string)).toEqual({ approved: true, reason: 'matches timeline' })
})

test('offers to start with a budget when there is no investigation', async () => {
  const fetchMock = mockApi([
    { path: '/api/incidents/i1/investigation', status: 404, body: { detail: 'No investigation for this incident' } },
    { path: '/api/incidents/i1/actions', body: [] },
    { path: '/api/incidents/i1/audit', body: [] },
    { method: 'POST', path: '/api/incidents/i1/investigations', body: { ...investigation, status: 'QUEUED', progress: {} } },
  ])
  render(<InvestigationWorkspace incident={{ ...incident, status: 'OPEN', allowedTransitions: ['INVESTIGATING', 'CANCELLED'] }} canApprove onIncidentChange={() => {}} />)
  fireEvent.change(await screen.findByLabelText('Token budget'), { target: { value: '15000' } })
  fireEvent.change(screen.getByLabelText('Memory strategy'), { target: { value: 'flat' } })
  fireEvent.click(screen.getByRole('button', { name: 'Start AI investigation' }))
  await vi.waitFor(() => expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(true))
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')!
  expect(JSON.parse(post[1]!.body as string)).toEqual({ tokenBudget: 15000, memoryStrategy: 'flat' })
})
