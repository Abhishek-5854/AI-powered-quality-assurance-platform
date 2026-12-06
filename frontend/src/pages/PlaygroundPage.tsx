import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { FlaskConical } from 'lucide-react'
import { apiFetch } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { PassBadge, VerdictBadge } from '../components/Badges'

interface CompareResult {
  label: string
  model_name: string
  prompt_version_number: number
  overall_score: number
  passed: boolean
  mandatory_compliance_passed: boolean
  summary: string
  latency_ms: number
  input_tokens: number
  output_tokens: number
  estimated_cost_usd: number
  criterion_results: { criterion_key: string; criterion_name: string; score: number }[]
  claims: { claim_text: string; verdict: string }[]
}

export function PlaygroundPage() {
  const { activeOrgId } = useAuth()
  const [convId, setConvId] = useState('')
  const [modelA, setModelA] = useState('gemini-2.5-flash')
  const [modelB, setModelB] = useState('gemini-2.5-flash-lite')
  const [promptA, setPromptA] = useState('')
  const [promptB, setPromptB] = useState('')

  const { data: conversations = [] } = useQuery({
    queryKey: ['pg-convs', activeOrgId],
    queryFn: () =>
      apiFetch<{ id: string; external_id: string; subject: string }[]>('/conversations'),
  })

  const { data: prompts = [] } = useQuery({
    queryKey: ['pg-prompts', activeOrgId],
    queryFn: () =>
      apiFetch<{ id: string; name: string; version_number: number; status: string }[]>('/prompts'),
  })

  const selectedConv = convId || conversations[0]?.id || ''

  const compareMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ conversation_id: string; results: CompareResult[] }>('/playground/compare', {
        method: 'POST',
        body: JSON.stringify({
          conversation_id: selectedConv,
          configs: [
            {
              label: 'Configuration A (Baseline)',
              model_name: modelA,
              prompt_version_id: promptA || null,
            },
            {
              label: 'Configuration B (Candidate)',
              model_name: modelB,
              prompt_version_id: promptB || null,
            },
          ],
        }),
      }),
  })

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-white">Model Comparison Playground</h2>
        <p className="text-sm text-slate-400">
          Run the same banking conversation across 2+ models or prompt versions side-by-side.
        </p>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <div>
          <label className="block text-xs font-semibold text-slate-300 mb-1">
            Target Conversation
          </label>
          <select
            value={selectedConv}
            onChange={(e) => setConvId(e.target.value)}
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white"
          >
            {conversations.map((c) => (
              <option key={c.id} value={c.id}>
                {c.external_id} — {c.subject}
              </option>
            ))}
          </select>
        </div>

        <div className="grid md:grid-cols-2 gap-4">
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 space-y-2">
            <div className="text-xs font-semibold text-indigo-300">Configuration A (Baseline)</div>
            <select
              value={modelA}
              onChange={(e) => setModelA(e.target.value)}
              className="w-full rounded bg-slate-900 border border-slate-700 px-3 py-1.5 text-sm"
            >
              <option value="gemini-2.5-flash">gemini-2.5-flash</option>
              <option value="gemini-2.5-flash-lite">gemini-2.5-flash-lite</option>
              <option value="amazon.nova-lite-v1:0">amazon.nova-lite-v1:0 (Bedrock)</option>
              <option value="amazon.nova-pro-v1:0">amazon.nova-pro-v1:0 (Bedrock)</option>
            </select>
            <select
              value={promptA}
              onChange={(e) => setPromptA(e.target.value)}
              className="w-full rounded bg-slate-900 border border-slate-700 px-3 py-1.5 text-xs"
            >
              <option value="">Default Published Prompt</option>
              {prompts.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} v{p.version_number} ({p.status})
                </option>
              ))}
            </select>
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 space-y-2">
            <div className="text-xs font-semibold text-amber-300">Configuration B (Candidate)</div>
            <select
              value={modelB}
              onChange={(e) => setModelB(e.target.value)}
              className="w-full rounded bg-slate-900 border border-slate-700 px-3 py-1.5 text-sm"
            >
              <option value="gemini-2.5-flash-lite">gemini-2.5-flash-lite</option>
              <option value="gemini-2.5-flash">gemini-2.5-flash</option>
              <option value="amazon.nova-micro-v1:0">amazon.nova-micro-v1:0 (Bedrock)</option>
              <option value="amazon.nova-lite-v1:0">amazon.nova-lite-v1:0 (Bedrock)</option>
            </select>
            <select
              value={promptB}
              onChange={(e) => setPromptB(e.target.value)}
              className="w-full rounded bg-slate-900 border border-slate-700 px-3 py-1.5 text-xs"
            >
              <option value="">Default Published Prompt</option>
              {prompts.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} v{p.version_number} ({p.status})
                </option>
              ))}
            </select>
          </div>
        </div>

        <button
          onClick={() => compareMutation.mutate()}
          disabled={!selectedConv || compareMutation.isPending}
          className="flex items-center gap-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-sm font-semibold text-white"
        >
          <FlaskConical className="w-4 h-4" />
          {compareMutation.isPending ? 'Comparing...' : 'Run Side-by-Side Comparison'}
        </button>
      </div>

      {compareMutation.data && (
        <div className="grid md:grid-cols-2 gap-5">
          {compareMutation.data.results.map((r) => (
            <div
              key={r.label}
              className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4"
            >
              <div className="flex items-start justify-between">
                <div>
                  <div className="text-xs font-semibold text-indigo-300">{r.label}</div>
                  <div className="font-mono text-sm text-white">
                    {r.model_name} (Prompt v{r.prompt_version_number})
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-2xl font-bold text-white">{r.overall_score}</span>
                  <PassBadge passed={r.passed} />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 text-xs">
                <div className="rounded bg-slate-950 p-2.5">
                  <div className="text-slate-400">Latency</div>
                  <div className="font-bold text-white">{r.latency_ms} ms</div>
                </div>
                <div className="rounded bg-slate-950 p-2.5">
                  <div className="text-slate-400">Tokens</div>
                  <div className="font-bold text-white">
                    {(r.input_tokens + r.output_tokens).toLocaleString()}
                  </div>
                </div>
                <div className="rounded bg-slate-950 p-2.5">
                  <div className="text-slate-400">Est. Cost</div>
                  <div className="font-bold text-emerald-300">
                    ${r.estimated_cost_usd.toFixed(6)}
                  </div>
                </div>
              </div>

              <div className="text-xs text-slate-300">{r.summary}</div>

              <div className="space-y-1.5">
                {r.criterion_results.map((cr) => (
                  <div key={cr.criterion_key} className="flex justify-between text-xs border-b border-slate-800 pb-1">
                    <span className="text-slate-300">{cr.criterion_name}</span>
                    <span className="font-semibold text-white">{cr.score}</span>
                  </div>
                ))}
              </div>

              <div className="space-y-1.5">
                <div className="text-xs font-semibold text-slate-400">Claim Verdicts</div>
                {r.claims.map((cl, idx) => (
                  <div key={idx} className="flex items-center justify-between gap-2 text-xs bg-slate-950/70 p-2 rounded">
                    <span className="truncate text-slate-200">{cl.claim_text}</span>
                    <VerdictBadge verdict={cl.verdict} />
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
