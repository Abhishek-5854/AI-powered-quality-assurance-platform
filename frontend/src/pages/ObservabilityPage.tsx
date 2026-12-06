import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Play, RefreshCw, RotateCcw, XCircle } from 'lucide-react'
import { apiFetch } from '../api/client'
import { useAuth } from '../context/AuthContext'

interface ExecutionLog {
  id: string
  trace_id: string
  evaluation_id: string | null
  provider: string
  model_name: string
  status: string
  latency_ms: number
  input_tokens: number
  output_tokens: number
  estimated_cost_usd: number
  fallback_used: boolean
  error_detail: string | null
  stage_logs: {
    agent?: string
    stage: string
    status: string
    duration_ms: number
    details: Record<string, unknown>
  }[]
  created_at: string
}

interface JobRow {
  id: string
  conversation_id: string
  model_name: string
  idempotency_key: string
  status: string
  attempts: number
  max_attempts: number
  error_message: string | null
  evaluation_id: string | null
}

export function ObservabilityPage() {
  const { activeOrgId } = useAuth()
  const queryClient = useQueryClient()
  const [selectedExec, setSelectedExec] = useState<ExecutionLog | null>(null)
  const [showRawJson, setShowRawJson] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)

  const { data: executions = [] } = useQuery({
    queryKey: ['executions', activeOrgId],
    queryFn: () => apiFetch<ExecutionLog[]>('/observability/executions'),
  })

  const { data: jobs = [] } = useQuery({
    queryKey: ['jobs', activeOrgId],
    queryFn: () => apiFetch<JobRow[]>('/jobs'),
  })

  const drainMutation = useMutation({
    mutationFn: () => apiFetch<{ processed_count: number }>('/jobs/drain', { method: 'POST' }),
    onSuccess: (res) => {
      setMsg(`Worker processed ${res.processed_count} queued job(s).`)
      void queryClient.invalidateQueries({ queryKey: ['jobs'] })
      void queryClient.invalidateQueries({ queryKey: ['executions'] })
      void queryClient.invalidateQueries({ queryKey: ['evaluations'] })
    },
  })

  const recoverMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ recovered_jobs: number }>('/jobs/recover-stalled', { method: 'POST' }),
    onSuccess: (res) => {
      setMsg(`Recovered ${res.recovered_jobs} stalled job(s).`)
      void queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
  })

  const cancelJob = useMutation({
    mutationFn: (id: string) => apiFetch(`/jobs/${id}/cancel`, { method: 'POST' }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['jobs'] }),
  })

  const retryJob = useMutation({
    mutationFn: (id: string) => apiFetch(`/jobs/${id}/retry`, { method: 'POST' }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['jobs'] }),
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-white">Async Jobs & AI Observability</h2>
          <p className="text-sm text-slate-400">
            Inspect DB-backed evaluation jobs, retries, and 5-stage subagent execution traces.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => recoverMutation.mutate()}
            className="flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Recover Stalled
          </button>
          <button
            onClick={() => drainMutation.mutate()}
            className="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-xs font-semibold text-white"
          >
            <Play className="w-3.5 h-3.5" />
            Drain Worker Queue
          </button>
        </div>
      </div>

      {msg && (
        <div className="rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-4 py-2 text-xs text-indigo-200">
          {msg}
        </div>
      )}

      {/* Async Jobs Table */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-x-auto">
        <div className="px-4 py-3 border-b border-slate-800 text-xs font-semibold uppercase tracking-wider text-slate-400">
          Background Worker Queue ({jobs.length} jobs)
        </div>
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-900 border-b border-slate-800 text-slate-400">
            <tr>
              <th className="p-3">Job ID</th>
              <th className="p-3">Model</th>
              <th className="p-3">Status</th>
              <th className="p-3">Attempts</th>
              <th className="p-3">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {jobs.slice(0, 10).map((j) => (
              <tr key={j.id}>
                <td className="p-3 font-mono text-slate-200">{j.id.slice(0, 8)}...</td>
                <td className="p-3 font-mono text-slate-300">{j.model_name}</td>
                <td className="p-3 uppercase font-semibold text-indigo-300">{j.status}</td>
                <td className="p-3">
                  {j.attempts} / {j.max_attempts}
                </td>
                <td className="p-3 flex gap-2">
                  {j.status === 'queued' && (
                    <button
                      onClick={() => cancelJob.mutate(j.id)}
                      className="flex items-center gap-1 rounded border border-slate-700 px-2 py-1 text-[11px] text-rose-300"
                    >
                      <XCircle className="w-3 h-3" /> Cancel
                    </button>
                  )}
                  {(j.status === 'failed' || j.status === 'dead_letter' || j.status === 'cancelled') && (
                    <button
                      onClick={() => retryJob.mutate(j.id)}
                      className="flex items-center gap-1 rounded border border-slate-700 px-2 py-1 text-[11px] text-emerald-300"
                    >
                      <RotateCcw className="w-3 h-3" /> Retry
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {jobs.length === 0 && (
              <tr>
                <td colSpan={5} className="p-4 text-center text-slate-500">
                  No async jobs queued yet. Select conversations and click Batch Enqueue.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Observability Execution Traces + Stage Waterfall */}
      <div className="grid lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 rounded-xl border border-slate-800 bg-slate-900/70 overflow-x-auto">
          <div className="px-4 py-3 border-b border-slate-800 text-xs font-semibold uppercase tracking-wider text-slate-400">
            AI Evaluation Executions ({executions.length})
          </div>
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 border-b border-slate-800 text-slate-400">
              <tr>
                <th className="p-3">Trace / Provider</th>
                <th className="p-3">Model</th>
                <th className="p-3">Latency</th>
                <th className="p-3">Tokens</th>
                <th className="p-3">Cost</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {executions.slice(0, 25).map((ex) => (
                <tr
                  key={ex.id}
                  onClick={() => setSelectedExec(ex)}
                  className={`cursor-pointer hover:bg-slate-800/40 ${
                    selectedExec?.id === ex.id ? 'bg-indigo-500/10' : ''
                  }`}
                >
                  <td className="p-3">
                    <div className="font-mono text-indigo-300">{ex.trace_id.slice(0, 12)}...</div>
                    <div className="text-[11px] text-slate-400">
                      {ex.provider} • {ex.status}
                    </div>
                  </td>
                  <td className="p-3 font-mono text-slate-200">{ex.model_name}</td>
                  <td className="p-3 text-slate-300">{ex.latency_ms} ms</td>
                  <td className="p-3 text-slate-300">
                    {(ex.input_tokens + ex.output_tokens).toLocaleString()}
                  </td>
                  <td className="p-3 text-emerald-300">${ex.estimated_cost_usd.toFixed(6)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="lg:col-span-5 rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white">Subagent Stage Waterfall</h3>
            {selectedExec && (
              <button
                onClick={() => setShowRawJson((v) => !v)}
                className="rounded border border-slate-700 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-800"
              >
                {showRawJson ? 'Summary View' : 'Show Raw JSON'}
              </button>
            )}
          </div>
          {selectedExec ? (
            <div className="space-y-2.5 text-xs">
              <div className="rounded bg-slate-950 p-3 font-mono text-[11px] text-slate-300 space-y-1">
                <div>Execution ID: {selectedExec.id}</div>
                <div>Trace ID: {selectedExec.trace_id}</div>
                <div>
                  Provider: {selectedExec.provider} | Model: {selectedExec.model_name}
                </div>
                {selectedExec.error_detail && (
                  <div className="text-rose-300">Error: {selectedExec.error_detail}</div>
                )}
              </div>
              {selectedExec.stage_logs.map((st, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1.5"
                >
                  <div className="flex justify-between font-semibold">
                    <span className="text-indigo-300">{st.agent || st.stage}</span>
                    <span className="text-slate-400">{st.duration_ms} ms</span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {st.stage} • <span className="text-emerald-300">{st.status}</span>
                  </div>
                  {showRawJson ? (
                    <pre className="text-[11px] text-slate-300 whitespace-pre-wrap break-words">
                      {JSON.stringify(st.details, null, 2)}
                    </pre>
                  ) : (
                    <div className="flex flex-wrap gap-1.5 pt-0.5">
                      {Object.entries(st.details || {}).map(([k, v]) => (
                        <span
                          key={k}
                          className="rounded bg-slate-900 border border-slate-800 px-2 py-0.5 text-[11px] text-slate-300"
                        >
                          <span className="text-slate-400">{k.replace(/_/g, ' ')}:</span>{' '}
                          <span className="text-slate-100 font-medium">
                            {Array.isArray(v)
                              ? `${v.length} items`
                              : typeof v === 'object' && v !== null
                                ? `${Object.keys(v).length} fields`
                                : String(v)}
                          </span>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="text-xs text-slate-500 py-10 text-center">
              Click any execution row to inspect its 5-stage subagent waterfall and token telemetry.
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
