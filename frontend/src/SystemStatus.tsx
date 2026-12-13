import { useEffect, useState } from 'react'
import { tokenStore } from './api.ts'
import { Card } from './components/ui.tsx'

type Component = { status: string; details?: Record<string, unknown> }
type Health = { status: string; components?: Record<string, Component> }

// Only the components that tell an operator something about OpsPilot's own wiring.
const LABELS: Record<string, string> = { db: 'PostgreSQL', aiService: 'AI service' }

export default function SystemStatus() {
  const [health, setHealth] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const token = tokenStore.get()
    // Actuator answers 503 with a body when something is DOWN, so read the body either way.
    // Component details are only returned to signed-in users.
    fetch('/actuator/health', { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      .then((r) => r.json() as Promise<Health>)
      .then(setHealth)
      .catch(() => setError('Backend unreachable'))
  }, [])

  const rows: [string, string][] = health
    ? [['Backend', health.status], ...Object.entries(LABELS).map(([k, label]): [string, string] => [label, health.components?.[k]?.status ?? 'UNKNOWN'])]
    : []

  return (
    <Card title="System status">
      {error && <p className="text-sm text-red-600">{error}</p>}
      {!error && !health && <p className="text-sm text-slate-400">Checking…</p>}
      <ul className="space-y-2">
        {rows.map(([name, status]) => (
          <li key={name} className="flex justify-between text-sm">
            <span>{name}</span>
            <span className={status === 'UP' ? 'font-medium text-emerald-600' : 'font-medium text-red-600'}>{status}</span>
          </li>
        ))}
      </ul>
    </Card>
  )
}
