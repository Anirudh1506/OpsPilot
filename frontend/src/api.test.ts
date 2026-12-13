import { afterEach, expect, test, vi } from 'vitest'
import { api, ApiError, setUnauthorizedHandler, tokenStore } from './api.ts'
import { mockApi } from './test-utils.ts'

afterEach(() => { vi.unstubAllGlobals(); tokenStore.clear() })

test('surfaces problem+json detail and status', async () => {
  mockApi([{ method: 'POST', path: '/api/incidents/x/transitions', status: 409, body: { title: 'Conflict', detail: 'Cannot move incident from OPEN to COMPLETED' } }])
  const err = await api.transition('x', 'COMPLETED', '').catch((e) => e)
  expect(err).toBeInstanceOf(ApiError)
  expect(err.status).toBe(409)
  expect(err.message).toBe('Cannot move incident from OPEN to COMPLETED')
})

test('sends bearer token and signs out on 401', async () => {
  tokenStore.set('tok')
  const handler = vi.fn()
  setUnauthorizedHandler(handler)
  const fetchMock = mockApi([{ path: '/api/auth/me', status: 401, body: {} }])
  await expect(api.me()).rejects.toThrow()
  expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({ Authorization: 'Bearer tok' })
  expect(handler).toHaveBeenCalledOnce()
})

test('a failed login (no token yet) does not trigger sign-out', async () => {
  const handler = vi.fn()
  setUnauthorizedHandler(handler)
  mockApi([{ method: 'POST', path: '/api/auth/login', status: 401, body: { detail: 'Invalid email or password' } }])
  await expect(api.login('a@b.c', 'x')).rejects.toThrow('Invalid email or password')
  expect(handler).not.toHaveBeenCalled()
})
