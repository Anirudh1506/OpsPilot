import { vi } from 'vitest'

export type Route = { method?: string; path: string | RegExp; status?: number; body: unknown }

/** Stubs fetch with JSON responses matched by method + path. Returns the mock for call assertions. */
export function mockApi(routes: Route[]) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const route = routes.find((r) => (r.method ?? 'GET') === method && (typeof r.path === 'string' ? url === r.path : r.path.test(url)))
    if (!route) throw new Error(`unmocked ${method} ${url}`)
    const status = route.status ?? 200
    return {
      ok: status < 400,
      status,
      headers: { get: () => 'application/json' },
      json: async () => route.body,
    }
  })
  vi.stubGlobal('fetch', fn)
  return fn
}
