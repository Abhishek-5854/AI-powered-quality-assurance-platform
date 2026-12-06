import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { apiFetch } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { PassBadge, TriageBadge } from '../components/Badges'

interface DashboardData {
  total_conversations: number
  evaluated_conversations: number
  pending_reviews: number
  average_quality_score: number
  potential_policy_violations: number
  human_reviewed_evaluations: number
  ai_accuracy_metrics: {
    approval_rate: number
    mean_agreement_score: number
    pass_fail_agreement_rate: number
  }
  token_consumption: {
    input_tokens: number
    output_tokens: number
    total_tokens: number
  }
  estimated_ai_costs_usd: number
  average_evaluation_latency_ms: number
}

export function DashboardPage() {
  const { user, activeOrgId } = useAuth()
  const isAgent = user?.role === 'support_agent'

  const { data: kpis, isLoading } = useQuery({
    queryKey: ['dashboard', activeOrgId],
    queryFn: () => apiFetch<DashboardData>('/analytics/dashboard'),
  })

  const { data: reports } = useQuery({
    queryKey: ['reports-dash', activeOrgId],
    queryFn: () =>
      apiFetch<{ quality_trends: { date: string; avg_score: number; evaluations: number }[] }>(
        '/analytics/reports',
      ),
    enabled: !isAgent,
  })

  const { data: triageEvals } = useQuery({
    queryKey: ['triage-evals', activeOrgId],
    queryFn: () =>
      apiFetch<
        {
          id: string
          conversation_external_id: string
          conversation_subject: string
          overall_score: number
          passed: boolean
          triage_priority: string
          has_human_review: boolean
        }[]
      >('/evaluations?pending_review=true'),
  })

  if (isLoading || !kpis) {
    return <div className="text-sm text-slate-400">Loading dashboard metrics...</div>
  }

  const cards = [
    { label: 'Total Conversations', value: kpis.total_conversations },
    { label: 'Evaluated Conversations', value: kpis.evaluated_conversations },
    { label: 'Pending Human Reviews', value: kpis.pending_reviews },
    { label: 'Avg Quality Score', value: `${kpis.average_quality_score.toFixed(1)} / 100` },
    { label: 'Potential Policy Violations', value: kpis.potential_policy_violations, accent: 'text-rose-300' },
    { label: 'Human-Reviewed Evals', value: kpis.human_reviewed_evaluations },
    {
      label: 'AI Accuracy (Agreement)',
      value: `${(kpis.ai_accuracy_metrics.mean_agreement_score * 100).toFixed(1)}%`,
      sub: `Pass/Fail match ${(kpis.ai_accuracy_metrics.pass_fail_agreement_rate * 100).toFixed(0)}%`,
    },
    {
      label: 'Token Consumption',
      value: kpis.token_consumption.total_tokens.toLocaleString(),
      sub: `In ${kpis.token_consumption.input_tokens.toLocaleString()} / Out ${kpis.token_consumption.output_tokens.toLocaleString()}`,
    },
    {
      label: 'Estimated AI Costs',
      value: `$${kpis.estimated_ai_costs_usd.toFixed(4)}`,
    },
    {
      label: 'Avg Evaluation Latency',
      value: `${kpis.average_evaluation_latency_ms.toFixed(0)} ms`,
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-white">Executive Quality & AI Reliability</h2>
          <p className="text-sm text-slate-400">
            Real-time operational QA, compliance risk, human calibration, and AI FinOps metrics.
          </p>
        </div>
        {!isAgent && (
          <Link
            to="/regression"
            className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-sm font-semibold text-white transition"
          >
            Inspect Regression Gate
          </Link>
        )}
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        {cards.map((card) => (
          <div
            key={card.label}
            className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-1"
          >
            <div className="text-xs text-slate-400">{card.label}</div>
            <div className={`text-xl font-bold ${card.accent || 'text-white'}`}>{card.value}</div>
            {card.sub && <div className="text-[11px] text-slate-500">{card.sub}</div>}
          </div>
        ))}
      </div>

      <div className="grid lg:grid-cols-2 gap-6">
        {!isAgent && (
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h3 className="text-sm font-semibold text-white mb-4">Quality Score Trend</h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={reports?.quality_trends || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                  <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      color: '#f8fafc',
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="avg_score"
                    stroke="#818cf8"
                    strokeWidth={2.5}
                    dot={{ r: 3 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-semibold text-white">Smart Review Triage Queue</h3>
            <Link to="/evaluations" className="text-xs text-indigo-400 hover:underline">
              View All
            </Link>
          </div>
          <div className="space-y-2.5 max-h-64 overflow-y-auto">
            {(triageEvals || []).slice(0, 6).map((ev) => (
              <Link
                key={ev.id}
                to={`/evaluations/${ev.id}`}
                className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2.5 hover:border-indigo-500/40 transition"
              >
                <div className="min-w-0 pr-3">
                  <div className="text-xs font-semibold text-slate-100 truncate">
                    {ev.conversation_external_id} — {ev.conversation_subject}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    Score: {ev.overall_score}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <TriageBadge priority={ev.triage_priority} />
                  <PassBadge passed={ev.passed} />
                </div>
              </Link>
            ))}
            {(!triageEvals || triageEvals.length === 0) && (
              <div className="text-xs text-slate-500">No pending reviews in queue.</div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
