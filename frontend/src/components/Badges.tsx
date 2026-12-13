import type { IncidentStatus, Severity } from '../api.ts'

const STATUS_STYLE: Record<IncidentStatus, string> = {
  OPEN: 'bg-amber-100 text-amber-800',
  INVESTIGATING: 'bg-sky-100 text-sky-800',
  AWAITING_APPROVAL: 'bg-violet-100 text-violet-800',
  COMPLETED: 'bg-emerald-100 text-emerald-800',
  FAILED: 'bg-red-100 text-red-800',
  CANCELLED: 'bg-slate-200 text-slate-700',
}

const SEVERITY_STYLE: Record<Severity, string> = {
  SEV1: 'bg-red-600 text-white',
  SEV2: 'bg-orange-500 text-white',
  SEV3: 'bg-yellow-400 text-slate-900',
  SEV4: 'bg-slate-300 text-slate-800',
}

export const label = (s: string) => s.replaceAll('_', ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase())

export function StatusBadge({ status }: { status: IncidentStatus }) {
  return <span className={`rounded px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[status]}`}>{label(status)}</span>
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return <span className={`rounded px-2 py-0.5 text-xs font-semibold ${SEVERITY_STYLE[severity]}`}>{severity}</span>
}
