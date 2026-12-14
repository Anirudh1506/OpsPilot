import { useCallback, useContext, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, SEVERITIES, type Incident, type IncidentStatus, type Severity, type StatusChange } from '../api.ts'
import { label, SeverityBadge, StatusBadge } from '../components/Badges.tsx'
import { Card, ErrorText, formatTime, inputClass, secondaryButtonClass } from '../components/ui.tsx'
import InvestigationWorkspace from '../components/InvestigationWorkspace.tsx'
import { AuthContext } from '../auth.tsx'

export default function IncidentDetail() {
  const { id = '' } = useParams()
  const [incident, setIncident] = useState<Incident | null>(null)
  const [history, setHistory] = useState<StatusChange[]>([])
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const canApprove = useContext(AuthContext)?.user?.role === 'ADMIN'

  const load = useCallback(() => {
    api.getIncident(id).then(setIncident).catch((e) => setError(e.message))
    api.history(id).then(setHistory).catch(() => {})
  }, [id])
  useEffect(load, [load])
  const refresh = useCallback(() => {
    api.getIncident(id).then(setIncident).catch(() => {})
    api.history(id).then(setHistory).catch(() => {})
  }, [id])

  async function act(action: () => Promise<Incident>) {
    setBusy(true)
    setError(null)
    try {
      setIncident(await action())
      setReason('')
      api.history(id).then(setHistory)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed')
    } finally {
      setBusy(false)
    }
  }

  if (!incident) {
    return error ? <div className="space-y-2"><ErrorText error={error} /><Link to="/incidents" className="text-sm text-sky-700 hover:underline">Back to incidents</Link></div>
      : <p className="text-sm text-slate-400">Loading…</p>
  }
  const terminal = incident.allowedTransitions.length === 0

  return (
    <div className="max-w-6xl space-y-6">
      <div>
        <Link to="/incidents" className="text-sm text-sky-700 hover:underline">← Incidents</Link>
        <div className="mt-2 flex items-center gap-3">
          <SeverityBadge severity={incident.severity} />
          <h1 className="text-2xl font-semibold">{incident.title}</h1>
          <StatusBadge status={incident.status} />
        </div>
      </div>
      <ErrorText error={error} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card title="Details">
            <dl className="grid grid-cols-3 gap-y-3 text-sm">
              <dt className="text-slate-500">Description</dt><dd className="col-span-2 whitespace-pre-wrap">{incident.description || '—'}</dd>
              <dt className="text-slate-500">Affected services</dt><dd className="col-span-2">{incident.affectedServices.join(', ')}</dd>
              <dt className="text-slate-500">Impact started</dt><dd className="col-span-2">{formatTime(incident.startedAt)}</dd>
              <dt className="text-slate-500">Detected</dt><dd className="col-span-2">{formatTime(incident.detectedAt)}</dd>
              <dt className="text-slate-500">Ended</dt><dd className="col-span-2">{formatTime(incident.endedAt)}</dd>
              {incident.rootCause && <><dt className="text-slate-500">Root cause</dt><dd className="col-span-2">{incident.rootCause}</dd></>}
              {incident.resolutionSummary && <><dt className="text-slate-500">Resolution</dt><dd className="col-span-2">{incident.resolutionSummary}</dd></>}
              <dt className="text-slate-500">Source</dt><dd className="col-span-2">{incident.simulationRunId ? 'Simulated scenario' : 'Reported manually'}</dd>
              <dt className="text-slate-500">Severity</dt>
              <dd className="col-span-2">
                <select aria-label="Severity" className={`${inputClass} w-32`} value={incident.severity} disabled={terminal || busy}
                  onChange={(e) => act(() => api.updateIncident(id, { severity: e.target.value as Severity }))}>
                  {SEVERITIES.map((s) => <option key={s}>{s}</option>)}
                </select>
              </dd>
            </dl>
          </Card>
          <InvestigationWorkspace incident={incident} canApprove={canApprove} onIncidentChange={refresh} />
          <Card title="Status history">
            <ol className="space-y-3 border-l border-slate-200 pl-4">
              {history.map((h) => (
                <li key={h.id} className="text-sm">
                  <div className="flex items-center gap-2">
                    {h.fromStatus && <><StatusBadge status={h.fromStatus} /><span className="text-slate-400">→</span></>}
                    <StatusBadge status={h.toStatus} />
                    <span className="text-xs text-slate-500">{formatTime(h.changedAt)}</span>
                  </div>
                  {h.reason && <p className="mt-1 text-slate-600">{h.reason}</p>}
                </li>
              ))}
            </ol>
          </Card>
        </div>
        <Card title="Lifecycle">
          {terminal ? <p className="text-sm text-slate-500">This incident is {label(incident.status).toLowerCase()}; no further transitions.</p> : (
            <div className="space-y-3">
              <textarea aria-label="Reason" placeholder="Reason (optional)" className={inputClass} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
              <div className="flex flex-wrap gap-2">
                {incident.allowedTransitions.map((t: IncidentStatus) => (
                  <button key={t} className={secondaryButtonClass} disabled={busy} onClick={() => act(() => api.transition(id, t, reason))}>
                    Move to {label(t).toLowerCase()}
                  </button>
                ))}
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
