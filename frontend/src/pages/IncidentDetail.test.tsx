import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import type { Incident } from '../api.ts'
import { mockApi } from '../test-utils.ts'
import IncidentDetail from './IncidentDetail.tsx'

afterEach(() => vi.unstubAllGlobals())

const incident: Incident = {
  id: 'i1', title: 'Checkout errors', description: '', severity: 'SEV2', status: 'OPEN',
  allowedTransitions: ['INVESTIGATING', 'CANCELLED'], affectedServices: ['payment-api'],
  startedAt: '2026-01-15T10:00:00Z', endedAt: null, simulationRunId: null, createdBy: 'u1',
  createdAt: '2026-01-15T10:05:00Z', updatedAt: '2026-01-15T10:05:00Z',
}

const renderPage = () => render(
  <MemoryRouter initialEntries={['/incidents/i1']}>
    <Routes><Route path="/incidents/:id" element={<IncidentDetail />} /></Routes>
  </MemoryRouter>,
)

test('offers exactly the transitions the server allows and sends the reason', async () => {
  const fetchMock = mockApi([
    { path: '/api/incidents/i1', body: incident },
    { path: '/api/incidents/i1/history', body: [] },
    { method: 'POST', path: '/api/incidents/i1/transitions', body: { ...incident, status: 'INVESTIGATING', allowedTransitions: ['COMPLETED'] } },
  ])
  renderPage()
  expect(await screen.findByRole('button', { name: 'Move to investigating' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Move to cancelled' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Move to completed' })).not.toBeInTheDocument()

  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Starting' } })
  fireEvent.click(screen.getByRole('button', { name: 'Move to investigating' }))
  expect(await screen.findByRole('button', { name: 'Move to completed' })).toBeInTheDocument()
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')!
  expect(JSON.parse(post[1]!.body as string)).toEqual({ targetStatus: 'INVESTIGATING', reason: 'Starting' })
})

test('terminal incidents have no transitions or edits', async () => {
  mockApi([
    { path: '/api/incidents/i1', body: { ...incident, status: 'COMPLETED', allowedTransitions: [] } },
    { path: '/api/incidents/i1/history', body: [] },
  ])
  renderPage()
  expect(await screen.findByText(/no further transitions/)).toBeInTheDocument()
  expect(screen.getByLabelText('Severity')).toBeDisabled()
})

test('shows not-found errors', async () => {
  mockApi([
    { path: '/api/incidents/i1', status: 404, body: { detail: 'Incident not found' } },
    { path: '/api/incidents/i1/history', status: 404, body: { detail: 'Incident not found' } },
  ])
  renderPage()
  expect(await screen.findByRole('alert')).toHaveTextContent('Incident not found')
})
