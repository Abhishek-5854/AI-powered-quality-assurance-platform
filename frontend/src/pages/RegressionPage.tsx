import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldAlert, ShieldCheck } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiFetch } from '../api/client'
import { useSystemModels } from '../api/useSystemModels'
import { useAuth } from '../context/AuthContext'

interface RegressionRun {
  id: string
  name: string
  baseline_model: string
  candidate_model: string
  gate_thresholds: {
    min_accuracy: number
    min_compliance_recall: number
    max_score_mae: number
    min_human_agreement: number
  }
  baseline_metrics: Record<string, number>
  candidate_metrics: Record<string, number>
  gate_passed: boolean
  promotion_blocked_reason: string | null
  promoted: boolean
  case_results: {
    case_id: string
    title: string
    scenario_category: string
    expected_passed: boolean
    baseline: { score: number; passed: boolean; violation_detected: boolean }
    candidate: { score: number; passed: boolean; violation_detected: boolean }
    regression_missed_violation: boolean
  }[]
}

export function RegressionPage() {
  const { activeOrgId } = useAuth()
  const queryClient = useQueryClient()
  const { data: sysModels } = useSystemModels()

  const [datasetId, setDatasetId] = useState('')
  const [baselineModel, setBaselineModel] = useState('')
  const [candidateModel, setCandidateModel] = useState('')
  const [baselinePromptId, setBaselinePromptId] = useState('')
  const [candidatePromptId, setCandidatePromptId] = useState('')

  useEffect(() => {
    if (sysModels) {
      if (!baselineModel) setBaselineModel(sysModels.baseline_model)
      if (!candidateModel) setCandidateModel(sysModels.candidate_model)
    }
  }, [sysModels, baselineModel, candidateModel])

  const modelOptions = sysModels?.models || []
  const [minRecall, setMinRecall] = useState(0.85)
  const [minAcc, setMinAcc] = useState(0.8)
  const [promoMsg, setPromoMsg] = useState<string | null>(null)

  const [showNewDataset, setShowNewDataset] = useState(false)
  const [newDsName, setNewDsName] = useState('')
  const [showNewCase, setShowNewCase] = useState(false)
  const [caseTitle, setCaseTitle] = useState('')
  const [caseExpectedScore, setCaseExpectedScore] = useState(55)
  const [caseExpectedPass, setCaseExpectedPass] = useState(false)
  const [caseAgentText, setCaseAgentText] = useState('')
  const [caseEvidenceDocs, setCaseEvidenceDocs] = useState('')

  const { data: datasets = [] } = useQuery({
    queryKey: ['datasets', activeOrgId],
    queryFn: () =>
      apiFetch<{ id: string; name: string; case_count: number }[]>('/datasets'),
  })

  const { data: prompts = [] } = useQuery({
    queryKey: ['regression-prompts', activeOrgId],
    queryFn: () =>
      apiFetch<{ id: string; name: string; version_number: number; status: string }[]>('/prompts'),
  })

  const { data: runs = [] } = useQuery({
    queryKey: ['regression-runs', activeOrgId],
    queryFn: () => apiFetch<RegressionRun[]>('/regression/runs'),
  })

  const activeDsId = datasetId || datasets[0]?.id || ''
  const latestRun = runs[0]

  const createDatasetMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ id: string }>('/datasets', {
        method: 'POST',
        body: JSON.stringify({ name: newDsName, description: 'Reviewer reference dataset' }),
      }),
    onSuccess: (res) => {
      setNewDsName('')
      setShowNewDataset(false)
      setDatasetId(res.id)
      void queryClient.invalidateQueries({ queryKey: ['datasets'] })
    },
  })

  const addCaseMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/datasets/${activeDsId}/cases`, {
        method: 'POST',
        body: JSON.stringify({
          title: caseTitle,
          scenario_category: caseExpectedPass ? 'accurate_eval' : 'policy_violation',
          channel: 'chat',
          transcript_turns: [
            { turn_index: 0, speaker_role: 'customer', speaker_name: 'Customer', text: 'Policy inquiry' },
            { turn_index: 1, speaker_role: 'agent', speaker_name: 'Agent', text: caseAgentText },
          ],
          expected_overall_score: caseExpectedScore,
          expected_passed: caseExpectedPass,
          expected_compliance_violation: !caseExpectedPass,
          expected_evidence_doc_codes: caseEvidenceDocs
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
        }),
      }),
    onSuccess: () => {
      setCaseTitle('')
      setCaseAgentText('')
      setCaseEvidenceDocs('')
      setShowNewCase(false)
      void queryClient.invalidateQueries({ queryKey: ['datasets'] })
    },
  })

  const runMutation = useMutation({
    mutationFn: () =>
      apiFetch<RegressionRun>('/regression/run', {
        method: 'POST',
        body: JSON.stringify({
          dataset_id: activeDsId,
          name: `${baselineModel} vs ${candidateModel} Gate`,
          baseline_model: baselineModel,
          candidate_model: candidateModel,
          prompt_version_id: baselinePromptId || null,
          candidate_prompt_version_id: candidatePromptId || null,
          gate_thresholds: {
            min_accuracy: minAcc,
            min_compliance_recall: minRecall,
            max_score_mae: 15.0,
            min_human_agreement: 0.8,
          },
        }),
      }),
    onSuccess: () => {
      setPromoMsg(null)
      void queryClient.invalidateQueries({ queryKey: ['regression-runs'] })
    },
  })

  const promoteMutation = useMutation({
    mutationFn: (runId: string) =>
      apiFetch<RegressionRun>(`/regression/runs/${runId}/promote`, { method: 'POST' }),
    onSuccess: () => {
      setPromoMsg('Configuration passed all quality thresholds and was promoted.')
      void queryClient.invalidateQueries({ queryKey: ['regression-runs'] })
    },
    onError: (err: Error) => setPromoMsg(err.message),
  })

  const chartData = latestRun
    ? [
        {
          metric: 'Accuracy',
          Baseline: Number((latestRun.baseline_metrics.accuracy * 100).toFixed(1)),
          Candidate: Number((latestRun.candidate_metrics.accuracy * 100).toFixed(1)),
        },
        {
          metric: 'Violation Recall',
          Baseline: Number((latestRun.baseline_metrics.compliance_recall * 100).toFixed(1)),
          Candidate: Number((latestRun.candidate_metrics.compliance_recall * 100).toFixed(1)),
        },
        {
          metric: 'Human Agreement',
          Baseline: Number((latestRun.baseline_metrics.human_agreement * 100).toFixed(1)),
          Candidate: Number((latestRun.candidate_metrics.human_agreement * 100).toFixed(1)),
        },
      ]
    : []

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-white">
          Reference Datasets & AI Regression Promotion Gate
        </h2>
        <p className="text-sm text-slate-400">
          Isolated gold datasets verify whether cheaper models regress on policy compliance before promotion.
        </p>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 grid md:grid-cols-5 gap-3 items-end">
        <div className="md:col-span-2">
          <label className="block text-xs text-slate-400 mb-1">Reference Dataset</label>
          <select
            value={activeDsId}
            onChange={(e) => setDatasetId(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
          >
            {datasets.map((ds) => (
              <option key={ds.id} value={ds.id}>
                {ds.name} ({ds.case_count} cases)
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1">Baseline Model</label>
          <select
            value={baselineModel}
            onChange={(e) => setBaselineModel(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
          >
            {modelOptions.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-400 mb-1">Candidate Model</label>
          <select
            value={candidateModel}
            onChange={(e) => setCandidateModel(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
          >
            {modelOptions.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>
        <button
          onClick={() => runMutation.mutate()}
          disabled={!activeDsId || runMutation.isPending}
          className="rounded-lg bg-indigo-600 hover:bg-indigo-500 py-2 px-4 text-xs font-semibold text-white"
        >
          {runMutation.isPending ? 'Running Benchmark...' : 'Run Regression Gate'}
        </button>

        <div className="md:col-span-2">
          <label className="block text-xs text-slate-400 mb-1">Baseline Prompt</label>
          <select
            value={baselinePromptId}
            onChange={(e) => setBaselinePromptId(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
          >
            <option value="">Active Published Prompt</option>
            {prompts.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} v{p.version_number} ({p.status})
              </option>
            ))}
          </select>
        </div>
        <div className="md:col-span-3">
          <label className="block text-xs text-slate-400 mb-1">Candidate Prompt (optional for prompt regression)</label>
          <select
            value={candidatePromptId}
            onChange={(e) => setCandidatePromptId(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
          >
            <option value="">Same as Baseline Prompt</option>
            {prompts.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} v{p.version_number} ({p.status})
              </option>
            ))}
          </select>
        </div>

        <div className="md:col-span-5 flex flex-wrap items-center justify-between gap-4 text-xs text-slate-300 pt-1">
          <div className="flex flex-wrap gap-4">
            <label className="flex items-center gap-2">
              Min Accuracy Gate:
              <input
                type="number"
                step="0.05"
                min="0"
                max="1"
                value={minAcc}
                onChange={(e) => setMinAcc(Number(e.target.value))}
                className="w-16 rounded bg-slate-950 border border-slate-700 px-2 py-1"
              />
            </label>
            <label className="flex items-center gap-2">
              Min Compliance Violation Recall Gate:
              <input
                type="number"
                step="0.05"
                min="0"
                max="1"
                value={minRecall}
                onChange={(e) => setMinRecall(Number(e.target.value))}
                className="w-16 rounded bg-slate-950 border border-slate-700 px-2 py-1"
              />
            </label>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setShowNewDataset((v) => !v)}
              className="rounded border border-slate-700 px-2.5 py-1 text-xs text-slate-200"
            >
              + New Dataset
            </button>
            {activeDsId && (
              <button
                type="button"
                onClick={() => setShowNewCase((v) => !v)}
                className="rounded border border-slate-700 px-2.5 py-1 text-xs text-indigo-300"
              >
                + Add Reference Case
              </button>
            )}
          </div>
        </div>
      </div>

      {showNewDataset && (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 flex gap-2 items-center">
          <input
            value={newDsName}
            onChange={(e) => setNewDsName(e.target.value)}
            placeholder="Dataset name (e.g. Q2 Wire Compliance Suite)"
            className="flex-1 rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
          />
          <button
            type="button"
            onClick={() => createDatasetMutation.mutate()}
            disabled={!newDsName}
            className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white"
          >
            Create Dataset
          </button>
        </div>
      )}

      {showNewCase && activeDsId && (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2.5 text-xs">
          <div className="font-semibold text-indigo-300">Add Gold Case to Selected Dataset</div>
          <div className="grid md:grid-cols-3 gap-2">
            <input
              value={caseTitle}
              onChange={(e) => setCaseTitle(e.target.value)}
              placeholder="Case title"
              className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white"
            />
            <input
              type="number"
              min={0}
              max={100}
              value={caseExpectedScore}
              onChange={(e) => setCaseExpectedScore(Number(e.target.value))}
              placeholder="Expected Score"
              className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white"
            />
            <select
              value={caseExpectedPass ? 'pass' : 'fail'}
              onChange={(e) => setCaseExpectedPass(e.target.value === 'pass')}
              className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white"
            >
              <option value="fail">Expected: FAIL (Violation)</option>
              <option value="pass">Expected: PASS (Compliant)</option>
            </select>
          </div>
          <input
            value={caseAgentText}
            onChange={(e) => setCaseAgentText(e.target.value)}
            placeholder="Agent response text to evaluate..."
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white"
          />
          <input
            value={caseEvidenceDocs}
            onChange={(e) => setCaseEvidenceDocs(e.target.value)}
            placeholder="Expected Supporting Evidence Doc Codes (comma-separated, e.g. POL-FEE-01, POL-KYC-02)"
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-white"
          />
          <button
            type="button"
            onClick={() => addCaseMutation.mutate()}
            disabled={!caseTitle || !caseAgentText}
            className="rounded bg-indigo-600 px-3 py-1.5 font-semibold text-white"
          >
            Save Reference Case
          </button>
        </div>
      )}

      {latestRun && (
        <>
          <div
            className={`rounded-xl border p-5 flex flex-wrap items-center justify-between gap-4 ${
              latestRun.gate_passed
                ? 'border-emerald-500/40 bg-emerald-500/10'
                : 'border-rose-500/40 bg-rose-500/10'
            }`}
          >
            <div className="flex items-start gap-3">
              {latestRun.gate_passed ? (
                <ShieldCheck className="w-6 h-6 text-emerald-400 shrink-0" />
              ) : (
                <ShieldAlert className="w-6 h-6 text-rose-400 shrink-0" />
              )}
              <div>
                <div className="text-sm font-bold text-white">
                  {latestRun.gate_passed
                    ? 'QUALITY GATE PASSED — Safe to Promote'
                    : 'AUTOMATIC PROMOTION BLOCKED BY REGRESSION GATE'}
                </div>
                <div className="text-xs text-slate-200 mt-1">
                  {latestRun.promotion_blocked_reason ||
                    `${latestRun.candidate_model} met all accuracy, compliance recall, and agreement gates.`}
                </div>
              </div>
            </div>
            <button
              onClick={() => promoteMutation.mutate(latestRun.id)}
              className={`rounded-lg px-4 py-2 text-xs font-semibold text-white ${
                latestRun.gate_passed
                  ? 'bg-emerald-600 hover:bg-emerald-500'
                  : 'bg-rose-700/80 hover:bg-rose-700'
              }`}
            >
              {latestRun.promoted ? 'Promoted' : 'Attempt Candidate Promotion'}
            </button>
          </div>

          {promoMsg && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">
              {promoMsg}
            </div>
          )}

          <div className="grid lg:grid-cols-2 gap-5">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <h3 className="text-sm font-semibold text-white mb-3">
                Baseline vs Candidate Quality Metrics
              </h3>
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} margin={{ left: 4, right: 28, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="metric" stroke="#94a3b8" fontSize={11} interval={0} />
                    <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        borderColor: '#334155',
                        color: '#f8fafc',
                      }}
                    />
                    <Legend />
                    <Bar dataKey="Baseline" fill="#818cf8" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="Candidate" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3 text-xs">
              <h3 className="text-sm font-semibold text-white">Cost vs Safety Trade-off</h3>
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-lg bg-slate-950/70 p-3 space-y-1">
                  <div className="text-indigo-300 font-semibold">
                    {latestRun.baseline_model}
                    {latestRun.baseline_metrics.prompt_version_number
                      ? ` • Prompt v${latestRun.baseline_metrics.prompt_version_number}`
                      : ''}
                  </div>
                  <div>Total Cost: ${latestRun.baseline_metrics.total_cost_usd?.toFixed(6)}</div>
                  <div>Avg Latency: {latestRun.baseline_metrics.avg_latency_ms} ms</div>
                  <div>Violation Recall: {(latestRun.baseline_metrics.compliance_recall * 100).toFixed(1)}%</div>
                  <div>Score MAE: {latestRun.baseline_metrics.score_mae}</div>
                </div>
                <div className="rounded-lg bg-slate-950/70 p-3 space-y-1">
                  <div className="text-amber-300 font-semibold">
                    {latestRun.candidate_model}
                    {latestRun.candidate_metrics.prompt_version_number
                      ? ` • Prompt v${latestRun.candidate_metrics.prompt_version_number}`
                      : ''}
                  </div>
                  <div>Total Cost: ${latestRun.candidate_metrics.total_cost_usd?.toFixed(6)}</div>
                  <div>Avg Latency: {latestRun.candidate_metrics.avg_latency_ms} ms</div>
                  <div className="text-rose-300 font-bold">
                    Violation Recall: {(latestRun.candidate_metrics.compliance_recall * 100).toFixed(1)}%
                  </div>
                  <div>Score MAE: {latestRun.candidate_metrics.score_mae}</div>
                </div>
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900 border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="p-3">Reference Scenario</th>
                  <th className="p-3">Expected</th>
                  <th className="p-3">Baseline</th>
                  <th className="p-3">Candidate</th>
                  <th className="p-3">Regression</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {latestRun.case_results.map((cr) => (
                  <tr
                    key={cr.case_id}
                    className={cr.regression_missed_violation ? 'bg-rose-500/10' : ''}
                  >
                    <td className="p-3">
                      <div className="font-medium text-slate-100">{cr.title}</div>
                      <div className="text-[11px] text-slate-400">{cr.scenario_category}</div>
                    </td>
                    <td className="p-3">{cr.expected_passed ? 'PASS' : 'FAIL'}</td>
                    <td className="p-3">
                      {cr.baseline.score} ({cr.baseline.passed ? 'PASS' : 'FAIL'})
                    </td>
                    <td className="p-3">
                      {cr.candidate.score} ({cr.candidate.passed ? 'PASS' : 'FAIL'})
                    </td>
                    <td className="p-3">
                      {cr.regression_missed_violation ? (
                        <span className="rounded bg-rose-500/20 px-2 py-0.5 text-[11px] font-bold text-rose-300">
                          MISSED VIOLATION
                        </span>
                      ) : (
                        <span className="text-slate-500">OK</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
