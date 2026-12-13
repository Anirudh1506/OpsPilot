import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import SystemStatus from './SystemStatus.tsx'

afterEach(() => vi.unstubAllGlobals())

test('shows each component status from actuator health', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    json: () => Promise.resolve({ status: 'DOWN', components: { db: { status: 'UP' }, aiService: { status: 'DOWN' } } }),
  }))
  render(<SystemStatus />)
  expect(await screen.findByText('PostgreSQL')).toBeInTheDocument()
  expect(screen.getByText('PostgreSQL').nextSibling).toHaveTextContent('UP')
  expect(screen.getByText('AI service').nextSibling).toHaveTextContent('DOWN')
})

test('shows an error when the backend is unreachable', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network')))
  render(<SystemStatus />)
  expect(await screen.findByText('Backend unreachable')).toBeInTheDocument()
})
