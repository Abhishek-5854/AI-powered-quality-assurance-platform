import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ShieldAlert } from 'lucide-react'
import { apiFetch } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { PassBadge, TriageBadge } from '../components/Badges'

interface EvalSummary {
  id: string
  conversation_external_id: string
  conversation_channel: string
  conversation_subject: string
  assigned_agent_name: string
  model_name: string
  overall_score: number
  passed: boolean
  mandatory_compliance_passed: boolean
  injection_detected: boolean
  triage_priority: string
  has_human_review: boolean
  human_decision: string | null
  adjusted_overall_score: number | null
}

export function EvaluationsPage() {
  const { activeOrgId } = useAuth()
  const [pendingOnly, setPendingOnly] = useState<'all' | 'pending' | 'reviewed'>('all')
  const [priorityFilter, setPriorityFilter] = useState('')

  const params = new URLSearchParams()
  if (pendingOnly === 'pending') params.set('pending_review', 'true')
  if (pendingOnly === 'reviewed') params.set('pending_review', 'false')
  if (priorityFilter) params.set('triage_priority', priorityFilter)

  const { data: rows = [] } = useQuery({
    queryKey: ['evaluations', activeOrgId, pendingOnly, priorityFilter],
    queryFn: () => apiFetch<EvalSummary[]>(`/evaluations?${params.toString()}`),
  })

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-white">Evaluations & Human Review Queue</h2>
          <p className="text-sm text-slate-400">
            Inspect AI scores, claim verifications, KB citations, and submit human overrides.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={pendingOnly}
            onChange={(e) => setPendingOnly(e.target.value as 'all' | 'pending' | 'reviewed')}
            className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-sm"
          >
            <option value="all">All Evaluations</option>
            <option value="pending">Pending Human Review</option>
            <option value="reviewed">Human Reviewed</option>
          </select>
          <select
            value={priorityFilter}
            onChange={(e) => setPriorityFilter(e.target.value)}
            className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-sm"
          >
            <option value="">All Triage Levels</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-900 border-b border-slate-800 text-slate-400">
            <tr>
              <th className="px-2.5 py-2.5">Conversation</th>
              <th className="px-2.5 py-2.5 whitespace-nowrap">Agent & Model</th>
              <th className="px-2.5 py-2.5 whitespace-nowrap">AI Score</th>
              <th className="px-2.5 py-2.5 whitespace-nowrap">Human</th>
              <th className="px-2.5 py-2.5 whitespace-nowrap">Triage</th>
              <th className="px-2.5 py-2.5 whitespace-nowrap text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {rows.map((ev) => (
              <tr key={ev.id} className="hover:bg-slate-800/40">
                <td className="px-2.5 py-2.5">
                  <Link to={`/evaluations/${ev.id}`} className="font-semibold text-indigo-300 hover:underline whitespace-nowrap">
                    {ev.conversation_external_id}
                  </Link>
                  <div className="text-slate-400 truncate max-w-[165px]">{ev.conversation_subject}</div>
                  {ev.injection_detected && (
                    <span className="mt-1 inline-flex items-center gap-1 rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-300">
                      <ShieldAlert className="w-3 h-3" /> Injection Flagged
                    </span>
                  )}
                </td>
                <td className="px-2.5 py-2.5">
                  <div className="text-slate-200 truncate max-w-[135px]">{ev.assigned_agent_name}</div>
                  <div className="font-mono text-[11px] text-slate-400 truncate max-w-[140px]">
                    {ev.model_name}
                  </div>
                </td>
                <td className="px-2.5 py-2.5 whitespace-nowrap">
                  <div className="flex items-center gap-1.5">
                    <span className="font-semibold text-white">{ev.overall_score}</span>
                    <PassBadge passed={ev.passed} />
                  </div>
                </td>
                <td className="px-2.5 py-2.5 whitespace-nowrap">
                  {ev.has_human_review ? (
                    <span className="font-semibold text-emerald-300">
                      {ev.adjusted_overall_score} ({ev.human_decision})
                    </span>
                  ) : (
                    <span className="text-slate-500">Pending</span>
                  )}
                </td>
                <td className="px-2.5 py-2.5 whitespace-nowrap">
                  <TriageBadge priority={ev.triage_priority} />
                </td>
                <td className="px-2.5 py-2.5 whitespace-nowrap text-right">
                  <Link
                    to={`/evaluations/${ev.id}`}
                    className="inline-block rounded border border-slate-700 px-2.5 py-1 text-slate-200 hover:bg-slate-800 whitespace-nowrap"
                  >
                    Inspect
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
