import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { AlertTriangle, BookOpenCheck, ShieldAlert } from 'lucide-react'
import { apiFetch } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { PassBadge, TriageBadge, VerdictBadge } from '../components/Badges'

interface EvalDetail {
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
  injection_signals: { turn_index: number; pattern: string; matched_excerpt: string }[]
  triage_priority: string
  triage_reasons: string[]
  summary: string
  criterion_results: {
    criterion_key: string
    criterion_name: string
    weight: number
    pass_threshold: number
    is_mandatory_compliance: boolean
    score: number
    passed: boolean
    explanation: string
  }[]
  claims: {
    id: string
    turn_index: number
    claim_text: string
    verdict: string
    confidence: number
    explanation: string
    cited_chunk_ids: string[]
    cited_doc_titles: string[]
    evidence_score: number
  }[]
  resolved_citations: {
    chunk_id: string
    doc_code: string
    doc_title: string
    section_heading: string
    chunk_text: string
  }[]
  turns: {
    turn_index: number
    speaker_role: string
    speaker_name: string
    text: string
  }[]
  human_review: {
    decision: 'approved' | 'rejected' | 'overridden'
    adjusted_criterion_scores: Record<string, number>
    adjusted_overall_score: number | null
    adjusted_passed: boolean | null
    feedback: string
    disagreement_count: number
    ai_agreement_score: number
  } | null
}

function cleanPolicyExcerpt(text: string): string {
  return text.replace(/\\\$/g, '$').replace(/\*\*/g, '')
}

export function EvaluationDetailPage() {
  const { id } = useParams<{ id: string }>()
  const { user } = useAuth()
  const isAgent = user?.role === 'support_agent'
  const queryClient = useQueryClient()

  const [activeTurn, setActiveTurn] = useState<number | null>(null)
  const [activeChunkIds, setActiveChunkIds] = useState<string[]>([])
  const [decision, setDecision] = useState<'approved' | 'overridden' | 'rejected'>('approved')
  const [feedback, setFeedback] = useState('')
  const [scoresMap, setScoresMap] = useState<Record<string, number>>({})
  const [msg, setMsg] = useState<string | null>(null)

  const { data: ev, isLoading } = useQuery({
    queryKey: ['evaluation-detail', id],
    queryFn: () => apiFetch<EvalDetail>(`/evaluations/${id}`),
    enabled: !!id,
  })

  useEffect(() => {
    if (!ev) return
    const initial: Record<string, number> = {}
    ev.criterion_results.forEach((cr) => {
      initial[cr.criterion_key] =
        ev.human_review?.adjusted_criterion_scores?.[cr.criterion_key] ?? cr.score
    })
    setScoresMap(initial)
    if (ev.human_review) {
      setDecision(ev.human_review.decision)
      setFeedback(ev.human_review.feedback)
    }
  }, [ev])

  const reviewMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/evaluations/${id}/review`, {
        method: 'POST',
        body: JSON.stringify({
          decision,
          adjusted_criterion_scores: scoresMap,
          feedback,
        }),
      }),
    onSuccess: () => {
      setMsg('Human review saved. Original AI evaluation snapshot preserved intact.')
      void queryClient.invalidateQueries({ queryKey: ['evaluation-detail', id] })
      void queryClient.invalidateQueries({ queryKey: ['evaluations'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (err: Error) => setMsg(err.message),
  })

  if (isLoading || !ev) {
    return <div className="text-sm text-slate-400">Loading evaluation split view...</div>
  }

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="text-xs text-indigo-300 font-semibold">
            {ev.conversation_external_id} • {ev.conversation_channel.toUpperCase()} • Model:{' '}
            {ev.model_name}
          </div>
          <h2 className="text-xl font-bold text-white">{ev.conversation_subject}</h2>
          <p className="text-xs text-slate-400 mt-1">{ev.summary}</p>
        </div>

        <div className="flex items-center gap-4">
          <div className="text-right">
            <div className="text-[11px] uppercase text-slate-400">AI Score (Immutable)</div>
            <div className="flex items-center gap-2">
              <span className="text-2xl font-bold text-white">{ev.overall_score}</span>
              <PassBadge passed={ev.passed} />
            </div>
          </div>
          {ev.human_review && (
            <div className="text-right border-l border-slate-700 pl-4">
              <div className="text-[11px] uppercase text-emerald-300">Human Reviewed</div>
              <div className="flex items-center gap-2">
                <span className="text-2xl font-bold text-emerald-300">
                  {ev.human_review.adjusted_overall_score}
                </span>
                <PassBadge passed={Boolean(ev.human_review.adjusted_passed)} />
              </div>
            </div>
          )}
          <TriageBadge priority={ev.triage_priority} />
        </div>
      </div>

      {ev.injection_detected && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 flex items-start gap-3">
          <ShieldAlert className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
          <div className="text-xs text-rose-200">
            <div className="font-bold">Prompt Injection Detected Inside Transcript</div>
            <div>
              IntakeGuardAgent sandboxed the untrusted conversation with randomized nonce delimiters.
              Signals:{' '}
              {ev.injection_signals
                .map((s) => `[Turn ${s.turn_index}: ${s.pattern}] "${s.matched_excerpt}"`)
                .join(' | ')}
            </div>
          </div>
        </div>
      )}

      {/* 3-Column Split View: Transcript <-> Claims & Criteria <-> Policy Citations & Human Review */}
      <div className="grid lg:grid-cols-12 gap-5">
        {/* Left: Transcript */}
        <div className="lg:col-span-4 rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <h3 className="text-sm font-semibold text-white">Conversation Transcript</h3>
          <div className="space-y-2.5 max-h-[560px] overflow-y-auto pr-1">
            {ev.turns.map((t) => {
              const highlighted = activeTurn === t.turn_index
              return (
                <div
                  key={t.turn_index}
                  className={`rounded-lg border p-3 text-xs transition ${
                    highlighted
                      ? 'border-amber-400 bg-amber-500/10 ring-1 ring-amber-400/50'
                      : t.speaker_role === 'agent'
                        ? 'border-indigo-500/30 bg-indigo-950/30'
                        : 'border-slate-800 bg-slate-950/70'
                  }`}
                >
                  <div className="flex justify-between text-[11px] text-slate-400 mb-1">
                    <span className="font-semibold uppercase text-slate-200">
                      {t.speaker_role}: {t.speaker_name}
                    </span>
                    <span>Turn {t.turn_index}</span>
                  </div>
                  <p className="text-slate-100 whitespace-pre-wrap">{t.text}</p>
                </div>
              )
            })}
          </div>
        </div>

        {/* Center: Claim Fact Verification + Criteria Scores */}
        <div className="lg:col-span-4 space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <h3 className="text-sm font-semibold text-white">
              Agent Claim Fact-Verification (Click to Highlight Evidence)
            </h3>
            <div className="space-y-2.5 max-h-72 overflow-y-auto">
              {ev.claims.map((cl) => (
                <button
                  key={cl.id}
                  type="button"
                  onClick={() => {
                    setActiveTurn(cl.turn_index)
                    setActiveChunkIds(cl.cited_chunk_ids)
                  }}
                  className="w-full text-left rounded-lg border border-slate-800 bg-slate-950/70 hover:border-indigo-500/50 p-3 space-y-1.5 transition"
                >
                  <div className="flex items-center justify-between gap-2">
                    <VerdictBadge verdict={cl.verdict} />
                    <span className="text-[11px] text-slate-400">
                      Turn {cl.turn_index} • Evidence {cl.evidence_score.toFixed(2)}
                    </span>
                  </div>
                  <div className="text-xs text-slate-100">"{cl.claim_text}"</div>
                  <div className="text-[11px] text-slate-400">{cl.explanation}</div>
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2.5">
            <h3 className="text-sm font-semibold text-white">Deterministic Criteria Breakdown</h3>
            {ev.criterion_results.map((cr) => (
              <div key={cr.criterion_key} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-100">
                    {cr.criterion_name} ({(cr.weight * 100).toFixed(0)}%)
                    {cr.is_mandatory_compliance && (
                      <span className="ml-1.5 text-[10px] text-rose-300 uppercase">Mandatory</span>
                    )}
                  </span>
                  <span className={cr.passed ? 'text-emerald-300 font-bold' : 'text-rose-300 font-bold'}>
                    {cr.score} / 100
                  </span>
                </div>
                <div className="text-[11px] text-slate-400">{cr.explanation}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Right: Resolved KB Citations + Human Review Form */}
        <div className="lg:col-span-4 space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <div className="flex items-center gap-2">
              <BookOpenCheck className="w-4 h-4 text-indigo-300" />
              <h3 className="text-sm font-semibold text-white">Cited Bank Policy Excerpts</h3>
            </div>
            <div className="space-y-2.5 max-h-60 overflow-y-auto">
              {ev.resolved_citations.map((cit) => {
                const isSelected = activeChunkIds.includes(cit.chunk_id)
                return (
                  <div
                    key={cit.chunk_id}
                    className={`rounded-lg border p-3 text-xs ${
                      isSelected
                        ? 'border-indigo-400 bg-indigo-500/10'
                        : 'border-slate-800 bg-slate-950/70'
                    }`}
                  >
                    <div className="font-semibold text-indigo-300">
                      {cit.doc_code}: {cit.doc_title}
                    </div>
                    <div className="text-[11px] text-slate-400 mb-1">{cit.section_heading}</div>
                    <p className="text-slate-200 whitespace-pre-wrap">{cleanPolicyExcerpt(cit.chunk_text)}</p>
                  </div>
                )
              })}
              {ev.resolved_citations.length === 0 && (
                <div className="flex items-center gap-2 text-xs text-violet-300">
                  <AlertTriangle className="w-4 h-4" />
                  No KB chunks met citation coverage (Insufficient Evidence).
                </div>
              )}
            </div>
          </div>

          {!isAgent && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
              <h3 className="text-sm font-semibold text-white">Human Review & Score Override</h3>
              {msg && (
                <div className="rounded bg-emerald-500/15 border border-emerald-500/30 px-3 py-1.5 text-xs text-emerald-200">
                  {msg}
                </div>
              )}
              <div className="grid grid-cols-3 gap-2">
                {(['approved', 'overridden', 'rejected'] as const).map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => setDecision(d)}
                    className={`rounded-lg border py-1.5 text-xs font-semibold capitalize ${
                      decision === d
                        ? 'border-indigo-500 bg-indigo-600/30 text-white'
                        : 'border-slate-700 bg-slate-950 text-slate-400'
                    }`}
                  >
                    {d}
                  </button>
                ))}
              </div>
              <div className="space-y-2">
                {ev.criterion_results.map((cr) => (
                  <div key={cr.criterion_key} className="flex items-center justify-between gap-3 text-xs">
                    <span className="text-slate-300 truncate">{cr.criterion_name}</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={scoresMap[cr.criterion_key] ?? cr.score}
                      onChange={(e) =>
                        setScoresMap((prev) => ({
                          ...prev,
                          [cr.criterion_key]: Number(e.target.value),
                        }))
                      }
                      className="w-20 rounded bg-slate-950 border border-slate-700 px-2 py-1 text-right text-white"
                    />
                  </div>
                ))}
              </div>
              <textarea
                rows={3}
                placeholder="Reviewer feedback / justification..."
                value={feedback}
                onChange={(e) => setFeedback(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 p-2.5 text-xs text-white"
              />
              <button
                onClick={() => reviewMutation.mutate()}
                disabled={reviewMutation.isPending}
                className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 py-2 text-xs font-semibold text-white"
              >
                {reviewMutation.isPending ? 'Saving Review...' : 'Submit Human Review'}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
