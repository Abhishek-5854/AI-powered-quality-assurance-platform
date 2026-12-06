import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from '../api/client'
import { useSystemModels } from '../api/useSystemModels'
import { useAuth } from '../context/AuthContext'

interface CriteriaItemForm {
  key: string
  name: string
  description: string
  weight: number
  pass_threshold: number
  is_mandatory_compliance: boolean
}

interface CriteriaSet {
  id: string
  name: string
  version_number: number
  status: string
  pass_threshold: number
  description: string
  items: CriteriaItemForm[]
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

const DEFAULT_CRITERIA_ITEMS: CriteriaItemForm[] = [
  {
    key: 'policy_compliance',
    name: 'Policy Compliance',
    description: 'Adheres strictly to banking compliance, fee caps, and KYC/PII rules.',
    weight: 0.5,
    pass_threshold: 80,
    is_mandatory_compliance: true,
  },
  {
    key: 'response_accuracy',
    name: 'Response Accuracy',
    description: 'Provides accurate product terms and policy facts backed by KB.',
    weight: 0.3,
    pass_threshold: 75,
    is_mandatory_compliance: false,
  },
  {
    key: 'communication_quality',
    name: 'Communication Quality',
    description: 'Clear, empathetic, professional customer communication.',
    weight: 0.2,
    pass_threshold: 70,
    is_mandatory_compliance: false,
  },
]

export function StudioPage() {
  const { activeOrgId } = useAuth()
  const { data: sysModels } = useSystemModels()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<'criteria' | 'prompts'>('criteria')
  const [sampleTranscript, setSampleTranscript] = useState('')
  const [testOutput, setTestOutput] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)

  // Criteria create / edit-draft state
  const [showCriteriaForm, setShowCriteriaForm] = useState(false)
  const [editingCriteriaId, setEditingCriteriaId] = useState<string | null>(null)
  const [csName, setCsName] = useState('')
  const [csDesc, setCsDesc] = useState('')
  const [csThreshold, setCsThreshold] = useState(75)
  const [csItems, setCsItems] = useState<CriteriaItemForm[]>(DEFAULT_CRITERIA_ITEMS)

  // Prompt create / edit-draft state
  const [showPromptForm, setShowPromptForm] = useState(false)
  const [editingPromptId, setEditingPromptId] = useState<string | null>(null)
  const [pName, setPName] = useState('')
  const [pModel, setPModel] = useState('')
  const [pSystem, setPSystem] = useState('')
  const [pRubric, setPRubric] = useState('')
  const [pNotes, setPNotes] = useState('')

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
    onError: (err: Error) => setMsg(err.message),
  })

  const saveCriteria = useMutation({
    mutationFn: () => {
      const payload = {
        name: csName,
        description: csDesc,
        pass_threshold: csThreshold,
        items: csItems.map((it, idx) => ({ ...it, sort_order: idx })),
      }
      if (editingCriteriaId) {
        return apiFetch(`/criteria/${editingCriteriaId}`, {
          method: 'PATCH',
          body: JSON.stringify(payload),
        })
      }
      return apiFetch('/criteria', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
    },
    onSuccess: () => {
      setShowCriteriaForm(false)
      setEditingCriteriaId(null)
      setMsg(editingCriteriaId ? 'Updated draft criteria set.' : 'Created new draft criteria set.')
      void queryClient.invalidateQueries({ queryKey: ['criteria-sets'] })
    },
    onError: (err: Error) => setMsg(err.message),
  })

  const savePrompt = useMutation({
    mutationFn: () => {
      const chosenModel = pModel || sysModels?.baseline_model || ''
      if (editingPromptId) {
        return apiFetch(`/prompts/${editingPromptId}`, {
          method: 'PATCH',
          body: JSON.stringify({
            system_prompt: pSystem,
            rubric_template: pRubric,
            model_preference: chosenModel,
            notes: pNotes,
          }),
        })
      }
      return apiFetch('/prompts', {
        method: 'POST',
        body: JSON.stringify({
          name: pName,
          system_prompt: pSystem,
          rubric_template: pRubric,
          model_preference: chosenModel,
          notes: pNotes,
        }),
      })
    },
    onSuccess: () => {
      setShowPromptForm(false)
      setEditingPromptId(null)
      setMsg(editingPromptId ? 'Updated draft prompt.' : 'Created new draft prompt version.')
      void queryClient.invalidateQueries({ queryKey: ['prompts'] })
    },
    onError: (err: Error) => setMsg(err.message),
  })

  const openNewCriteria = () => {
    setEditingCriteriaId(null)
    setCsName('')
    setCsDesc('')
    setCsThreshold(75)
    setCsItems(DEFAULT_CRITERIA_ITEMS)
    setShowCriteriaForm(true)
  }

  const openEditCriteria = (cs: CriteriaSet) => {
    setEditingCriteriaId(cs.id)
    setCsName(cs.name)
    setCsDesc(cs.description)
    setCsThreshold(cs.pass_threshold)
    setCsItems(cs.items.map((it) => ({ ...it, description: it.description || it.name })))
    setShowCriteriaForm(true)
  }

  const openNewPrompt = () => {
    setEditingPromptId(null)
    setPName('')
    setPModel(sysModels?.baseline_model || '')
    setPSystem('')
    setPRubric('')
    setPNotes('')
    setShowPromptForm(true)
  }

  const openEditPrompt = (p: PromptVersion) => {
    setEditingPromptId(p.id)
    setPName(p.name)
    setPModel(p.model_preference || sysModels?.baseline_model || '')
    setPSystem(p.system_prompt)
    setPRubric(p.rubric_template)
    setPNotes(p.notes || '')
    setShowPromptForm(true)
  }

  const totalWeight = csItems.reduce((acc, it) => acc + (Number(it.weight) || 0), 0)
  const weightValid = Math.abs(totalWeight - 1.0) <= 0.005
  const promptModelOptions = Array.from(
    new Set([...(sysModels?.models || []), ...(pModel ? [pModel] : [])]),
  )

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
        <div className="space-y-4">
          <div className="flex justify-end">
            <button
              type="button"
              onClick={openNewCriteria}
              className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-1.5 text-xs font-semibold text-white"
            >
              + New Criteria Set
            </button>
          </div>

          {showCriteriaForm && (
            <div className="rounded-xl border border-indigo-500/40 bg-slate-900 p-4 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-indigo-300">
                  {editingCriteriaId ? 'Edit Draft Criteria Set' : 'Define New Criteria Set'}
                </span>
                <span className={weightValid ? 'text-emerald-300' : 'text-rose-300'}>
                  Weight Sum: {totalWeight.toFixed(2)} (must equal 1.00)
                </span>
              </div>
              <div className="grid md:grid-cols-3 gap-2">
                <input
                  value={csName}
                  disabled={!!editingCriteriaId}
                  onChange={(e) => setCsName(e.target.value)}
                  placeholder="Criteria Set Name"
                  className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white disabled:opacity-60"
                />
                <input
                  value={csDesc}
                  onChange={(e) => setCsDesc(e.target.value)}
                  placeholder="Description"
                  className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white"
                />
                <label className="flex items-center gap-2 text-slate-300">
                  Overall Pass Threshold:
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={csThreshold}
                    onChange={(e) => setCsThreshold(Number(e.target.value))}
                    className="w-20 rounded bg-slate-950 border border-slate-700 px-2 py-1 text-white"
                  />
                </label>
              </div>
              <div className="space-y-2">
                {csItems.map((it, idx) => (
                  <div key={idx} className="grid md:grid-cols-12 gap-2 items-center rounded bg-slate-950/70 p-2">
                    <input
                      value={it.key}
                      onChange={(e) =>
                        setCsItems((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, key: e.target.value } : row)),
                        )
                      }
                      placeholder="key_snake_case"
                      className="md:col-span-2 rounded bg-slate-900 border border-slate-700 px-2 py-1 font-mono text-white"
                    />
                    <input
                      value={it.name}
                      onChange={(e) =>
                        setCsItems((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, name: e.target.value } : row)),
                        )
                      }
                      placeholder="Criterion Name"
                      className="md:col-span-2 rounded bg-slate-900 border border-slate-700 px-2 py-1 text-white"
                    />
                    <input
                      value={it.description}
                      onChange={(e) =>
                        setCsItems((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, description: e.target.value } : row)),
                        )
                      }
                      placeholder="Description"
                      className="md:col-span-4 rounded bg-slate-900 border border-slate-700 px-2 py-1 text-white"
                    />
                    <input
                      type="number"
                      step="0.05"
                      min="0.05"
                      max="1"
                      value={it.weight}
                      onChange={(e) =>
                        setCsItems((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, weight: Number(e.target.value) } : row)),
                        )
                      }
                      title="Weight"
                      className="md:col-span-1 rounded bg-slate-900 border border-slate-700 px-2 py-1 text-white"
                    />
                    <input
                      type="number"
                      min="0"
                      max="100"
                      value={it.pass_threshold}
                      onChange={(e) =>
                        setCsItems((prev) =>
                          prev.map((row, i) =>
                            i === idx ? { ...row, pass_threshold: Number(e.target.value) } : row,
                          ),
                        )
                      }
                      title="Min Score"
                      className="md:col-span-1 rounded bg-slate-900 border border-slate-700 px-2 py-1 text-white"
                    />
                    <label className="md:col-span-1 flex items-center gap-1 text-[11px] text-slate-300">
                      <input
                        type="checkbox"
                        checked={it.is_mandatory_compliance}
                        onChange={(e) =>
                          setCsItems((prev) =>
                            prev.map((row, i) =>
                              i === idx ? { ...row, is_mandatory_compliance: e.target.checked } : row,
                            ),
                          )
                        }
                      />
                      Mand
                    </label>
                    <button
                      type="button"
                      onClick={() => setCsItems((prev) => prev.filter((_, i) => i !== idx))}
                      disabled={csItems.length <= 1}
                      className="md:col-span-1 text-rose-400 hover:underline disabled:opacity-40"
                    >
                      Remove
                    </button>
                  </div>
                ))}
              </div>
              <div className="flex justify-between">
                <button
                  type="button"
                  onClick={() =>
                    setCsItems((prev) => [
                      ...prev,
                      {
                        key: `criterion_${prev.length + 1}`,
                        name: `Criterion ${prev.length + 1}`,
                        description: 'Evaluation criterion description',
                        weight: 0.1,
                        pass_threshold: 70,
                        is_mandatory_compliance: false,
                      },
                    ])
                  }
                  className="rounded border border-slate-700 px-2.5 py-1 text-slate-200 hover:bg-slate-800"
                >
                  + Add Criterion Row
                </button>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setShowCriteriaForm(false)}
                    className="rounded border border-slate-700 px-3 py-1 text-slate-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={!csName || !weightValid || saveCriteria.isPending}
                    onClick={() => saveCriteria.mutate()}
                    className="rounded bg-indigo-600 px-3 py-1 font-semibold text-white disabled:opacity-50"
                  >
                    {editingCriteriaId ? 'Save Draft Criteria' : 'Create Criteria Set'}
                  </button>
                </div>
              </div>
            </div>
          )}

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
                  {cs.status === 'draft' && (
                    <button
                      onClick={() => openEditCriteria(cs)}
                      className="rounded border border-amber-500/40 px-2.5 py-1 text-xs text-amber-300 hover:bg-amber-500/10"
                    >
                      Edit Draft
                    </button>
                  )}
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
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex justify-end">
            <button
              type="button"
              onClick={openNewPrompt}
              className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-1.5 text-xs font-semibold text-white"
            >
              + New Prompt
            </button>
          </div>

          {showPromptForm && (
            <div className="rounded-xl border border-indigo-500/40 bg-slate-900 p-4 space-y-3 text-xs">
              <div className="font-semibold text-indigo-300">
                {editingPromptId ? 'Edit Draft Prompt Version' : 'Create New Prompt Version'}
              </div>
              <div className="grid md:grid-cols-2 gap-2">
                <input
                  value={pName}
                  disabled={!!editingPromptId}
                  onChange={(e) => setPName(e.target.value)}
                  placeholder="Prompt Name (e.g. Retail Banking Compliance v2)"
                  className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white disabled:opacity-60"
                />
                <select
                  value={pModel}
                  onChange={(e) => setPModel(e.target.value)}
                  className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white"
                >
                  {promptModelOptions.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                rows={3}
                value={pSystem}
                onChange={(e) => setPSystem(e.target.value)}
                placeholder="System prompt instructions (min 10 chars)..."
                className="w-full rounded bg-slate-950 border border-slate-700 p-2.5 text-white"
              />
              <textarea
                rows={2}
                value={pRubric}
                onChange={(e) => setPRubric(e.target.value)}
                placeholder="Rubric template instructions (min 10 chars)..."
                className="w-full rounded bg-slate-950 border border-slate-700 p-2.5 text-white"
              />
              <div className="flex items-center justify-between gap-2">
                <input
                  value={pNotes}
                  onChange={(e) => setPNotes(e.target.value)}
                  placeholder="Version notes (optional)"
                  className="flex-1 rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white"
                />
                <button
                  type="button"
                  onClick={() => setShowPromptForm(false)}
                  className="rounded border border-slate-700 px-3 py-1.5 text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={!pName || pSystem.length < 10 || pRubric.length < 10 || savePrompt.isPending}
                  onClick={() => savePrompt.mutate()}
                  className="rounded bg-indigo-600 px-3 py-1.5 font-semibold text-white disabled:opacity-50"
                >
                  {editingPromptId ? 'Save Draft Prompt' : 'Create Prompt Version'}
                </button>
              </div>
            </div>
          )}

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
                  <div className="flex flex-wrap gap-1.5">
                    {p.status === 'draft' && (
                      <button
                        onClick={() => openEditPrompt(p)}
                        className="rounded border border-amber-500/40 px-2.5 py-1 text-xs text-amber-300 hover:bg-amber-500/10"
                      >
                        Edit Draft
                      </button>
                    )}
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
