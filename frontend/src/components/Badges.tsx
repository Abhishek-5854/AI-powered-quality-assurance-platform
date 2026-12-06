export function VerdictBadge({ verdict }: { verdict: string }) {
  const styles: Record<string, string> = {
    VERIFIED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    UNSUPPORTED: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    CONTRADICTORY: 'bg-orange-500/15 text-orange-300 border-orange-500/30',
    POLICY_VIOLATION: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    INSUFFICIENT_EVIDENCE: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
  }
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
        styles[verdict] || 'bg-slate-700 text-slate-200 border-slate-600'
      }`}
    >
      {verdict.replace(/_/g, ' ')}
    </span>
  )
}

export function TriageBadge({ priority }: { priority: string }) {
  const styles: Record<string, string> = {
    critical: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
    high: 'bg-orange-500/20 text-orange-300 border-orange-500/40',
    medium: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
    low: 'bg-slate-700/60 text-slate-300 border-slate-600',
  }
  return (
    <span
      className={`inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
        styles[priority] || styles.low
      }`}
    >
      {priority}
    </span>
  )
}

export function PassBadge({ passed }: { passed: boolean }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
        passed
          ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
          : 'bg-rose-500/15 text-rose-300 border-rose-500/30'
      }`}
    >
      {passed ? 'PASS' : 'FAIL'}
    </span>
  )
}
