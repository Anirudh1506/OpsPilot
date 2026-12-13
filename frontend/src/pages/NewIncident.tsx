import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { api, SEVERITIES, type Scenario, type Severity } from '../api.ts'
import { buttonClass, Card, ErrorText, inputClass } from '../components/ui.tsx'

// <input type="datetime-local"> works in local time without a zone.
const toLocalInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)

export default function NewIncident() {
  const navigate = useNavigate()
  const [form, setForm] = useState(() => ({ title: '', description: '', severity: 'SEV3' as Severity, services: '', startedAt: toLocalInput(new Date()) }))
  const [scenarios, setScenarios] = useState<Scenario[] | null>(null)
  const [scenarioError, setScenarioError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.scenarios().then(setScenarios).catch((e) => setScenarioError(e.message))
  }, [])

  async function run(action: () => Promise<{ id: string }>) {
    setBusy(true)
    setError(null)
    try {
      navigate(`/incidents/${(await action()).id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed')
      setBusy(false)
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    run(() => api.createIncident({
      title: form.title,
      description: form.description,
      severity: form.severity,
      affectedServices: form.services.split(',').map((s) => s.trim()).filter(Boolean),
      startedAt: new Date(form.startedAt).toISOString(),
    }))
  }

  return (
    <div className="max-w-5xl space-y-6">
      <h1 className="text-2xl font-semibold">New incident</h1>
      <ErrorText error={error} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Report manually">
          <form onSubmit={submit} className="space-y-3">
            <input aria-label="Title" placeholder="Title" className={inputClass} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required maxLength={200} />
            <textarea aria-label="Description" placeholder="What is happening?" className={inputClass} rows={4} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            <select aria-label="Severity" className={inputClass} value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value as Severity })}>
              {SEVERITIES.map((s) => <option key={s}>{s}</option>)}
            </select>
            <input aria-label="Affected services" placeholder="Affected services, comma-separated (e.g. payment-api)" className={inputClass} value={form.services} onChange={(e) => setForm({ ...form, services: e.target.value })} required />
            <label className="block text-xs text-slate-500">Started at
              <input aria-label="Started at" type="datetime-local" className={inputClass} value={form.startedAt} onChange={(e) => setForm({ ...form, startedAt: e.target.value })} required />
            </label>
            <button className={buttonClass} disabled={busy}>Create incident</button>
          </form>
        </Card>
        <Card title="Start a simulated scenario">
          <p className="mb-3 text-sm text-slate-500">Injects a known fault into the simulated environment (onset 30 minutes ago) and opens the incident it causes.</p>
          <ErrorText error={scenarioError} />
          {scenarios === null && !scenarioError && <p className="text-sm text-slate-400">Loading scenarios…</p>}
          <ul className="space-y-2">
            {scenarios?.map((s) => (
              <li key={s.id} className="flex items-start justify-between gap-3 rounded border border-slate-200 p-3">
                <div>
                  <div className="text-sm font-medium">{s.title}</div>
                  <div className="text-xs text-slate-500">Reported as: “{s.incident.title}” · {s.incident.severity}</div>
                </div>
                <button className="shrink-0 rounded border border-slate-300 px-3 py-1 text-xs hover:bg-slate-100 disabled:opacity-50" disabled={busy}
                  onClick={() => run(() => api.createFromScenario(s.id))}>Start</button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  )
}
