import { useEffect, useState } from 'react'
import { api, type AiConfig, type Stats as StatsData } from '../api.ts'
import { label } from '../components/Badges.tsx'
import { Card, ErrorText } from '../components/ui.tsx'
import SystemStatus from '../SystemStatus.tsx'

function Counts({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data)
  return (
    <Card title={title}>
      {!entries.length && <p className="text-sm text-slate-500">No data yet.</p>}
      <ul className="space-y-1 text-sm">
        {entries.map(([k, v]) => <li key={k} className="flex justify-between"><span>{label(k)}</span><b>{v}</b></li>)}
      </ul>
    </Card>
  )
}

export default function Stats() {
  const [stats, setStats] = useState<StatsData | null>(null)
  const [ai, setAi] = useState<AiConfig | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [aiError, setAiError] = useState<string | null>(null)

  const load = () => {
    api.stats().then((s) => { setStats(s); setError(null) }).catch((e) => setError(e.message))
    api.aiConfig().then(setAi).catch((e) => setAiError(e.message))
  }
  useEffect(load, [])

  return (
    <div className="max-w-5xl space-y-6">
      <h1 className="text-2xl font-semibold">Statistics and system</h1>
      {error && <div className="flex items-center gap-3"><ErrorText error={error} /><button className="text-sm text-sky-700 hover:underline" onClick={load}>Retry</button></div>}
      {!stats && !error && <p className="text-sm text-slate-400">Loading…</p>}
      {stats && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {[['Investigations', stats.investigations.total], ['Tokens used', stats.investigations.tokens.toLocaleString()],
              ['Avg tokens', stats.investigations.avg_tokens], ['Avg tool calls', stats.investigations.avg_tool_calls],
              ['Mean minutes to resolve', stats.meanMinutesToResolve ?? '–']].map(([k, v]) => (
              <div key={k} className="rounded-lg border border-slate-200 bg-white p-4">
                <div className="text-xs text-slate-500">{k}</div><div className="text-2xl font-semibold">{v}</div>
              </div>
            ))}
          </div>
          <div className="grid gap-6 md:grid-cols-2">
            <Counts title="Incidents by status" data={stats.incidentsByStatus} />
            <Counts title="Incidents by severity" data={stats.incidentsBySeverity} />
            <Counts title="Investigations by completion reason" data={stats.investigationsByCompletion} />
            <Counts title="Remediation actions" data={stats.actionsByStatus} />
          </div>
        </>
      )}
      <div className="grid gap-6 md:grid-cols-2">
        <SystemStatus />
        <Card title="AI configuration">
          <ErrorText error={aiError} />
          {ai && (
            <dl className="grid grid-cols-2 gap-y-1 text-sm">
              <dt className="text-slate-500">Reasoning provider</dt><dd>{ai.default_provider}</dd>
              <dt className="text-slate-500">Anthropic key configured</dt><dd>{ai.anthropic_key_configured ? 'yes' : 'no'}</dd>
              <dt className="text-slate-500">Embedder</dt><dd>{ai.embedder}</dd>
              <dt className="text-slate-500">Tool transport</dt><dd>{ai.tool_transport}</dd>
              <dt className="text-slate-500">Budget range</dt><dd>{ai.budget_range.map((n) => n.toLocaleString()).join(' – ')} tokens</dd>
            </dl>
          )}
        </Card>
      </div>
    </div>
  )
}
