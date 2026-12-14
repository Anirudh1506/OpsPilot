import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, type Action } from '../api.ts'
import { label } from '../components/Badges.tsx'
import { Card, ErrorText, formatTime } from '../components/ui.tsx'

/** Every remediation in the organization waiting for an admin decision. Decisions are made on the incident. */
export default function Approvals() {
  const [items, setItems] = useState<Action[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.approvals().then(setItems).catch((e) => setError(e.message))
  }, [])
  return (
    <div className="max-w-4xl space-y-6">
      <h1 className="text-2xl font-semibold">Pending approvals</h1>
      <ErrorText error={error} />
      <Card>
        {items === null && !error && <p className="text-sm text-slate-400">Loading…</p>}
        {items?.length === 0 && <p className="text-sm text-slate-500">Nothing is waiting for approval.</p>}
        <ul className="divide-y divide-slate-100">
          {items?.map((a) => (
            <li key={a.id} className="flex items-center gap-3 py-3 text-sm">
              <div className="flex-1">
                <b>{label(a.actionType)}</b> on {a.targetService}
                {(a.configKey || a.targetVersion) && <span className="ml-1 font-mono text-xs">{a.configKey ?? a.targetVersion}</span>}
                <p className="text-slate-500">{a.rationale}</p>
              </div>
              <span className="text-xs text-slate-500">{formatTime(a.createdAt)}</span>
              <Link to={`/incidents/${a.incidentId}`} className="text-sky-700 hover:underline">Review</Link>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
