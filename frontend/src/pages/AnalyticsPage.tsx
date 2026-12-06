import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { apiFetch } from '../api/client'
import { useSystemModels } from '../api/useSystemModels'
import { useAuth } from '../context/AuthContext'

interface CriteriaSetItem {
  key: string
  name: string
}

interface CriteriaSetSummary {
  id: string
  items: CriteriaSetItem[]
}

interface ReportsPayload {
  quality_trends: { date: string; avg_score: number; pass_rate: number; evaluations: number }[]
  recurring_complaints: { topic: string; count: number; avg_score: number }[]
  common_compliance_issues: { issue_type: string; count: number }[]
  human_review_disagreement: {
    criterion_key: string
    reviewed_count: number
    avg_score_delta: number
    major_disagreements: number
  }[]
  ai_evaluation_costs: { date: string; cost_usd: number; tokens: number; runs: number }[]
  model_performance: {
    model_name: string
    evaluations: number
    avg_score: number
    pass_rate: number
    avg_latency_ms: number
    total_cost_usd: number
  }[]
}

export function AnalyticsPage() {
  const { activeOrgId } = useAuth()
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [channel, setChannel] = useState('')
  const [modelName, setModelName] = useState('')
  const [criterionKey, setCriterionKey] = useState('')

  const params = new URLSearchParams()
  if (dateFrom) params.set('date_from', `${dateFrom}T00:00:00Z`)
  if (dateTo) params.set('date_to', `${dateTo}T23:59:59Z`)
  if (channel) params.set('channel', channel)
  if (modelName) params.set('model_name', modelName)
  if (criterionKey) params.set('criterion_key', criterionKey)

  const { data: systemModels } = useSystemModels()
  const { data: criteriaSets = [] } = useQuery({
    queryKey: ['criteria', activeOrgId],
    queryFn: () => apiFetch<CriteriaSetSummary[]>('/criteria'),
  })

  const { data } = useQuery({
    queryKey: ['analytics-reports', activeOrgId, dateFrom, dateTo, channel, modelName, criterionKey],
    queryFn: () => apiFetch<ReportsPayload>(`/analytics/reports?${params.toString()}`),
  })

  const modelOptions = Array.from(
    new Set([
      ...(systemModels?.models || []),
      ...(data?.model_performance || []).map((m) => m.model_name),
    ]),
  )

  const criterionOptions = Array.from(
    new Map(
      criteriaSets.flatMap((cs) => cs.items.map((it) => [it.key, it.name] as const)),
    ).entries(),
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-white">Analytics & Compliance Reporting</h2>
          <p className="text-sm text-slate-400">
            Filterable trends across date, channel, criteria, model performance, human disagreement, and AI costs.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-white"
            title="Date From"
          />
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-white"
            title="Date To"
          />
          <select
            value={channel}
            onChange={(e) => setChannel(e.target.value)}
            className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-xs"
          >
            <option value="">All Channels</option>
            <option value="phone">Phone</option>
            <option value="email">Email</option>
            <option value="chat">Chat</option>
          </select>
          <select
            value={modelName}
            onChange={(e) => setModelName(e.target.value)}
            className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-xs"
          >
            <option value="">All Models</option>
            {modelOptions.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
          <select
            value={criterionKey}
            onChange={(e) => setCriterionKey(e.target.value)}
            className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-xs"
          >
            <option value="">All Criteria</option>
            {criterionOptions.map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="grid lg:grid-cols-2 gap-6">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <h3 className="text-sm font-semibold text-white mb-4">Quality Score Trends</h3>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data?.quality_trends || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155' }} />
                <Line type="monotone" dataKey="avg_score" stroke="#818cf8" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <h3 className="text-sm font-semibold text-white mb-4">Common Compliance Issues</h3>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.common_compliance_issues || []} margin={{ bottom: 20, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis
                  dataKey="issue_type"
                  stroke="#94a3b8"
                  fontSize={10}
                  interval={0}
                  angle={-15}
                  textAnchor="end"
                  height={52}
                  tickFormatter={(v: string) => {
                    const label = v.replace(/_/g, ' ')
                    return label.length > 22 ? `${label.slice(0, 20)}...` : label
                  }}
                />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155' }} />
                <Bar dataKey="count" fill="#f43f5e" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-5">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2.5">
          <h3 className="text-sm font-semibold text-white">Recurring Complaints</h3>
          {(data?.recurring_complaints || []).map((rc) => (
            <div key={rc.topic} className="flex justify-between text-xs border-b border-slate-800 pb-1.5">
              <span className="text-slate-200 truncate pr-2">{rc.topic}</span>
              <span className="text-slate-400 shrink-0">
                {rc.count}x (Avg {rc.avg_score})
              </span>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2.5">
          <h3 className="text-sm font-semibold text-white">Human Review Disagreement</h3>
          {(data?.human_review_disagreement || []).map((hd) => (
            <div key={hd.criterion_key} className="flex justify-between text-xs border-b border-slate-800 pb-1.5">
              <span className="text-slate-200">{hd.criterion_key}</span>
              <span className="text-amber-300">
                Avg Δ {hd.avg_score_delta} ({hd.major_disagreements} major)
              </span>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2.5">
          <h3 className="text-sm font-semibold text-white">Model Performance & Cost</h3>
          {(data?.model_performance || []).map((mp) => (
            <div key={mp.model_name} className="rounded bg-slate-950/70 p-2.5 text-xs space-y-0.5">
              <div className="font-mono font-semibold text-indigo-300">{mp.model_name}</div>
              <div className="text-slate-300">
                {mp.evaluations} evals • Avg {mp.avg_score} • {mp.avg_latency_ms} ms
              </div>
              <div className="text-emerald-300">Cost: ${mp.total_cost_usd.toFixed(6)}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
