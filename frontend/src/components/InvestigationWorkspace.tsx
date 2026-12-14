import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type Action, type AuditEntry, type Evidence, type Incident, type Investigation } from '../api.ts'
import { label } from './Badges.tsx'
import { Card, ErrorText, formatTime, inputClass, buttonClass, secondaryButtonClass } from './ui.tsx'

const TABS = ['Progress', 'Hypotheses', 'Evidence', 'Report', 'Approvals', 'Usage', 'Audit'] as const
type Tab = (typeof TABS)[number]
const RUNNING = ['QUEUED', 'RUNNING']

const pct = (x: number) => `${Math.round(x * 100)}%`

function EvidenceChips({ ids, evidence }: { ids: string[]; evidence: Evidence[] }) {
  if (!ids.length) return <span className="text-xs text-slate-400">none</span>
  return (
    <span className="inline-flex flex-wrap gap-1">
      {ids.map((id) => (
        <span key={id} title={evidence.find((e) => e.id === id)?.summary ?? 'unknown evidence'}
          className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-700">{id}</span>
      ))}
    </span>
  )
}

function StartForm({ onStart, busy, retry }: { onStart: (budget: number, strategy: string) => void; busy: boolean; retry: boolean }) {
  const [budget, setBudget] = useState(60000)
  const [strategy, setStrategy] = useState('banyan')
  return (
    <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); onStart(budget, strategy) }}>
      <label className="text-sm">
        <span className="mb-1 block text-slate-500">Token budget</span>
        <input aria-label="Token budget" type="number" min={5000} max={500000} step={1000} className={`${inputClass} w-36`}
          value={budget} onChange={(e) => setBudget(Number(e.target.value))} />
      </label>
      <label className="text-sm">
        <span className="mb-1 block text-slate-500">Memory</span>
        <select aria-label="Memory strategy" className={`${inputClass} w-40`} value={strategy} onChange={(e) => setStrategy(e.target.value)}>
          <option value="banyan">Banyan (cross-linked)</option>
          <option value="hierarchical">Hierarchical</option>
          <option value="flat">Flat vector</option>
          <option value="none">None</option>
        </select>
      </label>
      <button className={buttonClass} disabled={busy}>{retry ? 'Investigate again' : 'Start AI investigation'}</button>
      <p className="w-full text-xs text-slate-500">Larger budgets test more hypotheses with more tool calls and a stronger model. 20% is reserved for the final report.</p>
    </form>
  )
}

export default function InvestigationWorkspace({ incident, canApprove, onIncidentChange }:
  { incident: Incident; canApprove: boolean; onIncidentChange: () => void }) {
  const [inv, setInv] = useState<Investigation | null | undefined>(undefined)
  const [actions, setActions] = useState<Action[]>([])
  const [audit, setAudit] = useState<AuditEntry[]>([])
  const [tab, setTab] = useState<Tab>('Progress')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [reasons, setReasons] = useState<Record<string, string>>({})
  const id = incident.id

  const load = useCallback(() => {
    api.investigation(id).then(setInv).catch((e) => {
      if (e instanceof ApiError && e.status === 404) setInv(null)
      else setError(e.message)
    })
    api.actions(id).then(setActions).catch(() => {})
    api.audit(id).then(setAudit).catch(() => {})
  }, [id])
  useEffect(load, [load])

  const awaitingResume = inv?.status === 'AWAITING_APPROVAL' && actions.length > 0 && actions.every((a) => a.status !== 'PENDING')
  const polling = !!inv && (RUNNING.includes(inv.status) || awaitingResume)
  useEffect(() => {
    if (!polling) return
    const t = setTimeout(() => { load(); onIncidentChange() }, 1500)
    return () => clearTimeout(t)
  }, [polling, inv, load, onIncidentChange])

  async function run(action: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await action()
      load()
      onIncidentChange()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Request failed')
    } finally {
      setBusy(false)
    }
  }

  const canStart = (!inv || !['QUEUED', 'RUNNING', 'AWAITING_APPROVAL'].includes(inv.status)) && incident.allowedTransitions.includes('INVESTIGATING')
  const p = inv?.progress ?? {}
  const evidence = p.evidence ?? []
  const usage = p.usage
  const pending = actions.filter((a) => a.status === 'PENDING').length

  return (
    <Card title="AI investigation" action={inv && <span className="text-xs text-slate-500">{label(inv.status)}{polling && ' · updating…'}</span>}>
      <ErrorText error={error} />
      {inv === undefined && !error && <p className="text-sm text-slate-400">Loading…</p>}
      {inv === null && !canStart && <p className="text-sm text-slate-500">No investigation. This incident can't be investigated in its current status.</p>}
      {canStart && <div className="mb-4"><StartForm busy={busy} retry={!!inv} onStart={(b, s) => run(() => api.startInvestigation(id, b, s))} /></div>}
      {inv && (
        <>
          <div className="mb-4 flex flex-wrap gap-1 border-b border-slate-200" role="tablist">
            {TABS.map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${tab === t ? 'border-slate-900 font-medium' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
                {t}{t === 'Approvals' && pending > 0 ? ` (${pending})` : ''}
              </button>
            ))}
          </div>

          {tab === 'Progress' && (
            <div className="space-y-3 text-sm">
              <div className="flex flex-wrap gap-x-6 gap-y-1 text-slate-600">
                <span>Provider: <b>{inv.provider}</b>{p.limits && <> · {p.limits.model} ({p.limits.tier} tier)</>}</span>
                <span>Memory: <b>{inv.memoryStrategy}</b> ({p.memories?.length ?? 0} recalled)</span>
                {inv.completionReason && <span>Stopped: <b>{label(inv.completionReason)}</b></span>}
                {inv.outcome && <span>Outcome: <b>{label(inv.outcome)}</b></span>}
              </div>
              {inv.error && <p className="text-red-600">Error: {inv.error}</p>}
              {RUNNING.includes(inv.status) && !(p.events?.length) && <p className="text-slate-400">Queued…</p>}
              <ol className="space-y-2 border-l border-slate-200 pl-4">
                {(p.events ?? []).map((e, i) => (
                  <li key={i}>
                    <span className="mr-2 font-mono text-xs text-slate-400">{new Date(e.at).toLocaleTimeString()}</span>
                    <span className="mr-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs">{e.node.replaceAll('_', ' ')}</span>
                    {e.message}
                  </li>
                ))}
              </ol>
            </div>
          )}

          {tab === 'Hypotheses' && (
            <div className="space-y-3">
              {!(p.hypotheses?.length) && <p className="text-sm text-slate-500">No hypotheses yet.</p>}
              {[...(p.hypotheses ?? [])].sort((a, b) => b.confidence - a.confidence).map((h) => (
                <div key={h.id} className={`rounded border p-3 text-sm ${h.status === 'refuted' ? 'border-slate-200 opacity-60' : h.status === 'supported' ? 'border-emerald-300' : 'border-slate-200'}`}>
                  <div className="flex items-center gap-2">
                    <b>{h.id}</b><span>{label(h.category)} @ {h.service}</span>
                    <span className="ml-auto text-xs uppercase text-slate-500">{h.status}</span>
                  </div>
                  <div className="my-2 h-2 rounded bg-slate-100" aria-label={`confidence ${pct(h.confidence)}`}>
                    <div className="h-2 rounded bg-sky-500" style={{ width: pct(h.confidence) }} />
                  </div>
                  <p className="text-slate-600">{h.description}</p>
                  <p className="mt-1 text-xs text-slate-500">Confidence {h.history.map(pct).join(' → ')}</p>
                  <p className="mt-1 text-xs">Supporting: <EvidenceChips ids={h.supporting_evidence_ids} evidence={evidence} /></p>
                  <p className="mt-1 text-xs">Contradicting: <EvidenceChips ids={h.contradicting_evidence_ids} evidence={evidence} /></p>
                  {h.missing_evidence.length > 0 && <p className="mt-1 text-xs text-amber-700">Missing: {h.missing_evidence.join('; ')}</p>}
                  <p className="mt-1 text-xs text-slate-500">Reasoning: {h.reasoning}</p>
                </div>
              ))}
            </div>
          )}

          {tab === 'Evidence' && (
            <ul className="space-y-2 text-sm">
              {!evidence.length && <li className="text-slate-500">No evidence collected yet.</li>}
              {evidence.map((e) => (
                <li key={e.id} className="rounded border border-slate-200 p-3">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-semibold">{e.id}</span>
                    <span className={`rounded px-1.5 py-0.5 text-xs ${e.kind === 'fact' ? 'bg-sky-100 text-sky-800' : 'bg-violet-100 text-violet-800'}`}>
                      {e.kind === 'fact' ? 'fact (tool)' : 'retrieved'}</span>
                    <span className="font-mono text-xs text-slate-500">{e.tool}({Object.entries(e.arguments).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(', ')})</span>
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-slate-700">{e.summary}</p>
                  {e.sources.length > 0 && <p className="mt-1 text-xs text-slate-500">Sources: {e.sources.map((s) => `${s.document_id} § ${s.section}`).join('; ')}</p>}
                </li>
              ))}
            </ul>
          )}

          {tab === 'Report' && (p.report ? (
            <div className="space-y-4 text-sm">
              <div><h3 className="font-medium">Summary</h3><p>{p.report.summary}</p></div>
              <div className="grid grid-cols-3 gap-2">
                <div><div className="text-xs text-slate-500">Root cause</div>{p.report.root_cause}</div>
                <div><div className="text-xs text-slate-500">Service · category</div>{p.report.root_cause_service ?? '—'} · {label(p.report.category)}</div>
                <div><div className="text-xs text-slate-500">Confidence</div>{pct(p.report.confidence)}</div>
              </div>
              <div><h3 className="font-medium">Affected services</h3><p>{incident.affectedServices.join(', ')}</p></div>
              <div>
                <h3 className="font-medium">Timeline</h3>
                <ol className="mt-1 space-y-1">{p.report.timeline.map((t, i) => (
                  <li key={i}><span className="mr-2 font-mono text-xs text-slate-500">{formatTime(t.time)}</span>{t.event} <EvidenceChips ids={t.evidence_ids} evidence={evidence} /></li>
                ))}</ol>
              </div>
              {(['fact', 'retrieved', 'inference', 'recommendation'] as const).map((type) => {
                const claims = p.report!.claims.filter((c) => c.type === type)
                return claims.length > 0 && (
                  <div key={type}>
                    <h3 className="font-medium">{{ fact: 'Facts (observed)', retrieved: 'Retrieved knowledge', inference: 'Inferences', recommendation: 'Recommendations' }[type]}</h3>
                    <ul className="mt-1 list-disc space-y-1 pl-5">{claims.map((c, i) => <li key={i}>{c.text} <EvidenceChips ids={c.evidence_ids} evidence={evidence} /></li>)}</ul>
                  </div>
                )
              })}
              <div>
                <h3 className="font-medium">Competing hypotheses</h3>
                <ul className="mt-1">{p.report.competing_hypotheses.map((h) => <li key={h.id}>{h.id} {label(h.category)} @ {h.service}: {pct(h.confidence)} ({h.status})</li>)}</ul>
              </div>
              {p.report.risks.length > 0 && <div><h3 className="font-medium">Risks and caveats</h3><ul className="mt-1 list-disc pl-5">{p.report.risks.map((r, i) => <li key={i}>{r}</li>)}</ul></div>}
              <div className="text-xs text-slate-500">
                Sources: {[...new Set(p.report.sources.map((s) => s.document_id))].join(', ') || 'none'} · Generated by {p.report.generated_by}
                {' '}· Completion: {label(p.completion_reason ?? 'unknown')} · {usage?.total_tokens ?? 0} tokens, {usage?.tool_calls ?? 0} tool calls
                {p.report.invalid_citations_removed.length > 0 && ` · removed invalid citations: ${p.report.invalid_citations_removed.join(', ')}`}
              </div>
            </div>
          ) : <p className="text-sm text-slate-500">The report is written when the investigation stops.</p>)}

          {tab === 'Approvals' && (
            <div className="space-y-3 text-sm">
              {!actions.length && <p className="text-slate-500">No remediation proposed.</p>}
              {actions.map((a) => (
                <div key={a.id} className="rounded border border-slate-200 p-3">
                  <div className="flex items-center gap-2">
                    <b>{label(a.actionType)}</b><span>on {a.targetService}</span>
                    {(a.configKey || a.targetVersion) && <span className="font-mono text-xs">{a.configKey ?? a.targetVersion}{a.configValue ? `=${a.configValue}` : ''}</span>}
                    <span className="ml-auto text-xs uppercase text-slate-500">{a.status}</span>
                  </div>
                  <p className="mt-1 text-slate-600">{a.rationale}</p>
                  <p className="mt-1 text-xs text-slate-500">Risk: {a.risk} · Evidence: <EvidenceChips ids={a.evidenceIds} evidence={evidence} /></p>
                  {a.decidedAt && <p className="mt-1 text-xs text-slate-500">Decided {formatTime(a.decidedAt)}{a.decisionReason ? `: ${a.decisionReason}` : ''}</p>}
                  {a.result && <p className="mt-1 text-xs text-slate-500">Result: {a.result}</p>}
                  {a.status === 'PENDING' && (canApprove ? (
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <input aria-label="Decision reason" placeholder="Reason" className={`${inputClass} max-w-xs`} value={reasons[a.id] ?? ''}
                        onChange={(e) => setReasons({ ...reasons, [a.id]: e.target.value })} />
                      <button className={buttonClass} disabled={busy} onClick={() => run(() => api.decide(id, a.id, true, reasons[a.id] ?? ''))}>Approve</button>
                      <button className={secondaryButtonClass} disabled={busy} onClick={() => run(() => api.decide(id, a.id, false, reasons[a.id] ?? ''))}>Reject</button>
                    </div>
                  ) : <p className="mt-2 text-xs text-amber-700">An admin must approve or reject this action.</p>)}
                </div>
              ))}
              <p className="text-xs text-slate-500">Actions run in the simulated environment only after approval; the outcome is verified against telemetry.</p>
            </div>
          )}

          {tab === 'Usage' && (usage ? (
            <div className="space-y-3 text-sm">
              <div className="h-3 rounded bg-slate-100" aria-label="token budget used">
                <div className="h-3 rounded bg-sky-500" style={{ width: pct(Math.min(1, usage.total_tokens / usage.budget)) }} />
              </div>
              <dl className="grid grid-cols-3 gap-2">
                <div><dt className="text-xs text-slate-500">Budget</dt><dd>{usage.budget.toLocaleString()}</dd></div>
                <div><dt className="text-xs text-slate-500">Consumed</dt><dd>{usage.total_tokens.toLocaleString()}</dd></div>
                <div><dt className="text-xs text-slate-500">Remaining</dt><dd>{(usage.budget - usage.total_tokens).toLocaleString()}</dd></div>
                <div><dt className="text-xs text-slate-500">LLM calls</dt><dd>{usage.llm_calls}</dd></div>
                <div><dt className="text-xs text-slate-500">Tool calls</dt><dd>{usage.tool_calls}{p.limits && ` / ${p.limits.max_tool_calls}`}</dd></div>
                <div><dt className="text-xs text-slate-500">Completion</dt><dd>{label(p.completion_reason ?? 'running')}</dd></div>
              </dl>
              <p className="text-xs text-slate-500">
                Provider-reported: {usage.provider_reported_tokens.toLocaleString()} · Estimated: {usage.estimated_tokens.toLocaleString()}
                {usage.estimated_tokens > 0 && ' (estimates are characters ÷ 4 of each prompt; the heuristic provider reports no real usage)'}
                {p.limits && ` · Report reserve ${p.limits.report_reserve.toLocaleString()}`}
              </p>
              <table className="w-full text-left text-xs">
                <thead className="text-slate-500"><tr><th>Step</th><th>Model</th><th>Prompt</th><th>In</th><th>Out</th><th>Source</th><th>ms</th></tr></thead>
                <tbody>{usage.calls.map((c, i) => (
                  <tr key={i} className="border-t border-slate-100"><td>{c.step}</td><td>{c.model}</td><td>{c.prompt_version}</td><td>{c.input_tokens}</td>
                    <td>{c.output_tokens}</td><td>{c.usage_source}</td><td>{c.latency_ms}</td></tr>
                ))}</tbody>
              </table>
            </div>
          ) : <p className="text-sm text-slate-500">No usage yet.</p>)}

          {tab === 'Audit' && (
            <ol className="space-y-2 text-sm">
              {!audit.length && <li className="text-slate-500">No audit events.</li>}
              {audit.map((a) => (
                <li key={a.id}>
                  <span className="mr-2 font-mono text-xs text-slate-400">{formatTime(a.createdAt)}</span>
                  <b>{label(a.action)}</b> by {a.actorName ?? a.actorId}
                  <span className="ml-2 font-mono text-xs text-slate-500">{JSON.stringify(a.details)}</span>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </Card>
  )
}
