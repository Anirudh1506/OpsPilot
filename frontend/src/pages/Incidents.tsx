import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, STATUSES, type IncidentStatus, type Page, type Incident } from '../api.ts'
import { label, SeverityBadge, StatusBadge } from '../components/Badges.tsx'
import { buttonClass, ErrorText, formatTime, inputClass, secondaryButtonClass } from '../components/ui.tsx'

const PAGE_SIZE = 20

export default function Incidents() {
  const [params, setParams] = useSearchParams()
  const status = (params.get('status') as IncidentStatus | null) ?? undefined
  const page = Number(params.get('page') ?? 0)
  const [data, setData] = useState<Page<Incident> | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.listIncidents({ status, page, size: PAGE_SIZE }).then(setData).catch((e) => setError(e.message))
  }, [status, page])

  const go = (next: { status?: string; page?: number }) => {
    const p = new URLSearchParams()
    const s = 'status' in next ? next.status : status
    if (s) p.set('status', s)
    if (next.page) p.set('page', String(next.page))
    setParams(p)
  }
  const lastPage = data ? Math.max(0, Math.ceil(data.totalItems / PAGE_SIZE) - 1) : 0

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Incidents</h1>
        <Link to="/incidents/new" className={buttonClass}>New incident</Link>
      </div>
      <select aria-label="Filter by status" className={`${inputClass} w-56`} value={status ?? ''} onChange={(e) => go({ status: e.target.value || undefined, page: 0 })}>
        <option value="">All statuses</option>
        {STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
      </select>
      <ErrorText error={error} />
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
            <tr><th className="p-3">Severity</th><th className="p-3">Title</th><th className="p-3">Status</th><th className="p-3">Services</th><th className="p-3">Started</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data === null && !error && <tr><td colSpan={5} className="p-3 text-slate-400">Loading…</td></tr>}
            {data?.items.length === 0 && <tr><td colSpan={5} className="p-3 text-slate-500">No incidents match.</td></tr>}
            {data?.items.map((i) => (
              <tr key={i.id} className="hover:bg-slate-50">
                <td className="p-3"><SeverityBadge severity={i.severity} /></td>
                <td className="p-3"><Link to={`/incidents/${i.id}`} className="font-medium hover:underline">{i.title}</Link></td>
                <td className="p-3"><StatusBadge status={i.status} /></td>
                <td className="p-3 text-slate-600">{i.affectedServices.join(', ')}</td>
                <td className="p-3 text-slate-600">{formatTime(i.startedAt)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && data.totalItems > PAGE_SIZE && (
        <div className="flex items-center gap-3 text-sm">
          <button className={secondaryButtonClass} disabled={page === 0} onClick={() => go({ page: page - 1 })}>Previous</button>
          <span>Page {page + 1} of {lastPage + 1}</span>
          <button className={secondaryButtonClass} disabled={page >= lastPage} onClick={() => go({ page: page + 1 })}>Next</button>
        </div>
      )}
    </div>
  )
}
