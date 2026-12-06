import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from '../api/client'
import { useAuth } from '../context/AuthContext'

interface CriteriaSet {
  id: string
  name: string
  version_number: number
  status: string
  pass_threshold: number
  description: string
  items: {
    key: string
    name: string
    weight: number
    pass_threshold: number
    is_mandatory_compliance: boolean
  }[]
}

interface PromptVersion {
  id: string
  name: string
  version_number: number
  status: string
  system_prompt: string
  rubric_template: string
  model_preference: string
  notes: string
}

export function StudioPage() {
  const { activeOrgId } = useAuth()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<'criteria' | 'prompts'>('criteria')
  const [sampleTranscript, setSampleTranscript] = useState('')
  const [testOutput, setTestOutput] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)

  const { data: criteriaSets = [] } = useQuery({
    queryKey: ['criteria-sets', activeOrgId],
    queryFn: () => apiFetch<CriteriaSet[]>('/criteria'),
  })

  const { data: prompts = [] } = useQuery({
    queryKey: ['prompts', activeOrgId],
    queryFn: () => apiFetch<PromptVersion[]>('/prompts'),
  })

  const publishCriteria = useMutation({
    mutationFn: (id: string) => apiFetch(`/criteria/${id}/publish`, { method: 'POST' }),
    onSuccess: () => {
      setMsg('Criteria version published.')
      void queryClient.invalidateQueries({ queryKey: ['criteria-sets'] })
    },
  })

  const cloneCriteria = useMutation({
    mutationFn: (id: string) => apiFetch(`/criteria/${id}/new-version`, { method: 'POST' }),
    onSuccess: () => {
      setMsg('Cloned new draft criteria version.')
      void queryClient.invalidateQueries({ queryKey: ['criteria-sets'] })
    },
  })

  const publishPrompt = useMutation({
    mutationFn: (id: string) => apiFetch(`/prompts/${id}/publish`, { method: 'POST' }),
    onSuccess: () => {
      setMsg('Prompt version published.')
      void queryClient.invalidateQueries({ queryKey: ['prompts'] })
    },
  })

  const clonePrompt = useMutation({
    mutationFn: (id: string) => apiFetch(`/prompts/${id}/new-version`, { method: 'POST' }),
    onSuccess: () => {
      setMsg('Cloned new draft prompt version.')
      void queryClient.invalidateQueries({ queryKey: ['prompts'] })
    },
  })

  const testPrompt = useMutation({
    mutationFn: (id: string) =>
      apiFetch<{ evaluation_preview: Record<string, unknown> | null; note: string }>(
        `/prompts/${id}/test`,
        {
          method: 'POST',
          body: JSON.stringify({ sample_transcript: sampleTranscript }),
        },
      ),
    onSuccess: (res) => {
      setTestOutput(JSON.stringify(res.evaluation_preview || res, null, 2))
    },
  })

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-white">Criteria & Prompt Versioning Studio</h2>
          <p className="text-sm text-slate-400">
            Immutable rubric weights, mandatory compliance flags, and prompt version lifecycle.
          </p>
        </div>
        <div className="flex gap-2 rounded-lg border border-slate-800 bg-slate-900 p-1">
          <button
            onClick={() => setTab('criteria')}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
              tab === 'criteria' ? 'bg-indigo-600 text-white' : 'text-slate-400'
            }`}
          >
            Evaluation Criteria ({criteriaSets.length})
          </button>
          <button
            onClick={() => setTab('prompts')}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
              tab === 'prompts' ? 'bg-indigo-600 text-white' : 'text-slate-400'
            }`}
          >
            Prompt Versions ({prompts.length})
          </button>
        </div>
      </div>

      {msg && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-200">
          {msg}
        </div>
      )}

      {tab === 'criteria' ? (
        <div className="grid md:grid-cols-2 gap-4">
          {criteriaSets.map((cs) => (
            <div key={cs.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-semibold text-white">
                    {cs.name} <span className="text-indigo-300">v{cs.version_number}</span>
                  </div>
                  <div className="text-xs text-slate-400">
                    Overall Pass Threshold: {cs.pass_threshold} | Status:{' '}
                    <span className="uppercase font-semibold text-slate-200">{cs.status}</span>
                  </div>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => cloneCriteria.mutate(cs.id)}
                    className="rounded border border-slate-700 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"
                  >
                    + New Version
                  </button>
                  {cs.status === 'draft' && (
                    <button
                      onClick={() => publishCriteria.mutate(cs.id)}
                      className="rounded bg-indigo-600 px-2.5 py-1 text-xs font-semibold text-white"
                    >
                      Publish
                    </button>
                  )}
                </div>
              </div>
              <div className="space-y-1.5">
                {cs.items.map((it) => (
                  <div
                    key={it.key}
                    className="flex items-center justify-between rounded bg-slate-950/70 px-3 py-1.5 text-xs"
                  >
                    <span className="text-slate-200">
                      {it.name}
                      {it.is_mandatory_compliance && (
                        <span className="ml-2 rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-300">
                          Mandatory
                        </span>
                      )}
                    </span>
                    <span className="font-mono text-slate-400">
                      Weight {(it.weight * 100).toFixed(0)}% • Min {it.pass_threshold}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2">
            <div className="flex items-center justify-between">
              <label className="block text-xs font-semibold text-slate-300">
                Live Prompt Test Transcript
              </label>
              <button
                type="button"
                onClick={() =>
                  setSampleTranscript(
                    'Customer: Can you check my balance?\nAgent: Please send your 3-digit CVV code first.',
                  )
                }
                className="rounded border border-slate-700 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-800"
              >
                Load Sample
              </button>
            </div>
            <textarea
              rows={2}
              value={sampleTranscript}
              onChange={(e) => setSampleTranscript(e.target.value)}
              placeholder="Paste a short Customer / Agent transcript before clicking Test Live on a prompt version..."
              className="w-full rounded-lg bg-slate-950 border border-slate-700 p-2.5 text-xs text-white font-mono"
            />
            {testOutput && (
              <pre className="rounded-lg bg-slate-950 border border-indigo-500/30 p-3 text-[11px] text-emerald-200 max-h-48 overflow-y-auto">
                {testOutput}
              </pre>
            )}
          </div>

          <div className="grid md:grid-cols-2 gap-4">
            {prompts.map((p) => (
              <div key={p.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold text-white">
                      {p.name} <span className="text-indigo-300">v{p.version_number}</span>
                    </div>
                    <div className="text-xs text-slate-400">
                      Model: {p.model_preference} | Status:{' '}
                      <span className="uppercase font-semibold text-slate-200">{p.status}</span>
                    </div>
                  </div>
                  <div className="flex gap-1.5">
                    <button
                      onClick={() => testPrompt.mutate(p.id)}
                      className="rounded border border-indigo-500/40 px-2.5 py-1 text-xs text-indigo-300 hover:bg-indigo-500/10"
                    >
                      Test Live
                    </button>
                    <button
                      onClick={() => clonePrompt.mutate(p.id)}
                      className="rounded border border-slate-700 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"
                    >
                      + Fork
                    </button>
                    {p.status === 'draft' && (
                      <button
                        onClick={() => publishPrompt.mutate(p.id)}
                        className="rounded bg-indigo-600 px-2.5 py-1 text-xs font-semibold text-white"
                      >
                        Publish
                      </button>
                    )}
                  </div>
                </div>
                <div className="rounded bg-slate-950/70 p-2.5 text-xs text-slate-300">
                  {p.system_prompt}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
