import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, STATUSES, type Incident, type IncidentStatus } from '../api.ts'
import { label, SeverityBadge, StatusBadge } from '../components/Badges.tsx'
import { Card, ErrorText, formatTime } from '../components/ui.tsx'
import SystemStatus from '../SystemStatus.tsx'

export default function Dashboard() {
  const [counts, setCounts] = useState<Partial<Record<IncidentStatus, number>>>({})
  const [recent, setRecent] = useState<Incident[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    // ponytail: one request per status; add a /api/incidents/stats endpoint if this becomes slow.
    Promise.all(STATUSES.map((s) => api.listIncidents({ status: s, size: 1 }).then((p) => [s, p.totalItems] as const)))
      .then((entries) => setCounts(Object.fromEntries(entries)))
      .catch((e) => setError(e.message))
    api.listIncidents({ size: 5 }).then((p) => setRecent(p.items)).catch((e) => setError(e.message))
  }, [])

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Dashboard</h1>
      <ErrorText error={error} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
        {STATUSES.map((s) => (
          <Link key={s} to={`/incidents?status=${s}`} className="rounded-lg border border-slate-200 bg-white p-4 hover:border-slate-400">
            <div className="text-xs text-slate-500">{label(s)}</div>
            <div className="text-2xl font-semibold">{counts[s] ?? '–'}</div>
          </Link>
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Card title="Recent incidents" action={<Link to="/incidents/new" className="text-sm text-sky-700 hover:underline">New incident</Link>}>
            {recent === null && !error && <p className="text-sm text-slate-400">Loading…</p>}
            {recent?.length === 0 && <p className="text-sm text-slate-500">No incidents yet. <Link to="/incidents/new" className="text-sky-700 hover:underline">Create one</Link> or start a simulated scenario.</p>}
            <ul className="divide-y divide-slate-100">
              {recent?.map((i) => (
                <li key={i.id} className="flex items-center gap-3 py-2 text-sm">
                  <SeverityBadge severity={i.severity} />
                  <Link to={`/incidents/${i.id}`} className="flex-1 truncate hover:underline">{i.title}</Link>
                  <StatusBadge status={i.status} />
                  <span className="w-40 text-right text-xs text-slate-500">{formatTime(i.createdAt)}</span>
                </li>
              ))}
            </ul>
          </Card>
        </div>
        <SystemStatus />
      </div>
    </div>
  )
}
