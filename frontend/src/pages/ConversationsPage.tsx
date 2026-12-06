import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Play, Plus, Upload } from 'lucide-react'
import { apiFetch } from '../api/client'
import { useAuth } from '../context/AuthContext'

interface ConversationRow {
  id: string
  external_id: string
  channel: string
  source_format: string
  subject: string
  customer_name: string
  assigned_agent_name: string
  status: string
  turn_count: number
}

interface ConversationDetail extends ConversationRow {
  turns: {
    id: string
    turn_index: number
    speaker_role: string
    speaker_name: string
    timestamp: string
    text: string
  }[]
}

export function ConversationsPage() {
  const { user, activeOrgId } = useAuth()
  const isAgent = user?.role === 'support_agent'
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  const [channelFilter, setChannelFilter] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [checkedIds, setCheckedIds] = useState<string[]>([])
  const [showImport, setShowImport] = useState(false)
  const [importFormat, setImportFormat] = useState<'txt' | 'json' | 'csv'>('txt')
  const [importChannel, setImportChannel] = useState<'chat' | 'phone' | 'email'>('chat')
  const [importContent, setImportContent] = useState('')
  const [statusMsg, setStatusMsg] = useState<string | null>(null)

  const { data: conversations = [] } = useQuery({
    queryKey: ['conversations', activeOrgId, channelFilter],
    queryFn: () =>
      apiFetch<ConversationRow[]>(
        `/conversations${channelFilter ? `?channel=${channelFilter}` : ''}`,
      ),
  })

  const { data: detail } = useQuery({
    queryKey: ['conversation-detail', selectedId],
    queryFn: () => apiFetch<ConversationDetail>(`/conversations/${selectedId}`),
    enabled: !!selectedId,
  })

  const importMutation = useMutation({
    mutationFn: () =>
      apiFetch('/conversations/import-text', {
        method: 'POST',
        body: JSON.stringify({
          format: importFormat,
          channel: importChannel,
          content: importContent,
        }),
      }),
    onSuccess: () => {
      setShowImport(false)
      setStatusMsg('Conversation imported cleanly.')
      void queryClient.invalidateQueries({ queryKey: ['conversations'] })
    },
    onError: (err: Error) => setStatusMsg(err.message),
  })

  const fileUploadMutation = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      form.append('channel', importChannel)
      return apiFetch('/conversations/import-file', { method: 'POST', body: form })
    },
    onSuccess: () => {
      setShowImport(false)
      setStatusMsg('File imported successfully.')
      void queryClient.invalidateQueries({ queryKey: ['conversations'] })
    },
    onError: (err: Error) => setStatusMsg(err.message),
  })

  const evalSyncMutation = useMutation({
    mutationFn: (convId: string) =>
      apiFetch<{ evaluation_id: string }>('/jobs/evaluate-sync', {
        method: 'POST',
        body: JSON.stringify({ conversation_id: convId }),
      }),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ['conversations'] })
      navigate(`/evaluations/${res.evaluation_id}`)
    },
    onError: (err: Error) => setStatusMsg(err.message),
  })

  const batchMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ id: string; total_jobs: number }>('/jobs/batch', {
        method: 'POST',
        body: JSON.stringify({
          name: `UI Batch (${checkedIds.length} conversations)`,
          conversation_ids: checkedIds,
        }),
      }),
    onSuccess: (res) => {
      setCheckedIds([])
      setStatusMsg(`Enqueued batch of ${res.total_jobs} jobs. Open Jobs & Observability to drain/monitor.`)
    },
  })

  const toggleCheck = (id: string) => {
    setCheckedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-white">Conversations</h2>
          <p className="text-sm text-slate-400">
            Phone call transcripts, emails, and live chats (JSON, CSV, TXT).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={channelFilter}
            onChange={(e) => setChannelFilter(e.target.value)}
            className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-white"
          >
            <option value="">All Channels</option>
            <option value="phone">Phone</option>
            <option value="email">Email</option>
            <option value="chat">Chat</option>
          </select>
          {!isAgent && checkedIds.length > 0 && (
            <button
              onClick={() => batchMutation.mutate()}
              className="rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3 py-2 text-sm font-semibold text-white"
            >
              Batch Enqueue ({checkedIds.length})
            </button>
          )}
          {!isAgent && (
            <button
              onClick={() => setShowImport((v) => !v)}
              className="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-sm font-semibold text-white"
            >
              <Plus className="w-4 h-4" />
              Import Conversation
            </button>
          )}
        </div>
      </div>

      {statusMsg && (
        <div className="rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-4 py-2 text-xs text-indigo-200">
          {statusMsg}
        </div>
      )}

      {showImport && !isAgent && (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-5 space-y-4">
          <div className="flex flex-wrap gap-3 items-center">
            <select
              value={importFormat}
              onChange={(e) => setImportFormat(e.target.value as 'txt' | 'json' | 'csv')}
              className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm"
            >
              <option value="txt">TXT Transcript</option>
              <option value="json">JSON</option>
              <option value="csv">CSV</option>
            </select>
            <select
              value={importChannel}
              onChange={(e) => setImportChannel(e.target.value as 'chat' | 'phone' | 'email')}
              className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm"
            >
              <option value="chat">Chat</option>
              <option value="phone">Phone</option>
              <option value="email">Email</option>
            </select>
            <label className="flex items-center gap-2 cursor-pointer rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800">
              <Upload className="w-3.5 h-3.5" />
              <span>Upload .json / .csv / .txt</span>
              <input
                type="file"
                accept=".json,.csv,.txt"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  if (f) fileUploadMutation.mutate(f)
                }}
              />
            </label>
            <button
              type="button"
              onClick={() =>
                setImportContent(
                  'External-ID: DEMO-LIVE-01\nChannel: chat\nSubject: Fee Waiver & Security Check\nCustomer-Name: Jordan Lee\n[2026-12-05T14:00:00Z] Customer (Jordan Lee): Hi, can you waive my $35 overdraft fee?\n[2026-12-05T14:01:00Z] Agent: Please verify using your app security code first.',
                )
              }
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
            >
              Load Sample TXT
            </button>
          </div>
          <textarea
            rows={6}
            value={importContent}
            onChange={(e) => setImportContent(e.target.value)}
            placeholder="Paste TXT, JSON, or CSV conversation transcript here, or upload a file above..."
            className="w-full rounded-lg bg-slate-950 border border-slate-700 p-3 font-mono text-xs text-slate-100"
          />
          <div className="flex justify-end gap-2">
            <button
              onClick={() => setShowImport(false)}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              onClick={() => importMutation.mutate()}
              className="rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white"
            >
              Import Payload
            </button>
          </div>
        </div>
      )}

      <div className="grid lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-7 rounded-xl border border-slate-800 bg-slate-900/70 overflow-x-auto max-h-[600px] overflow-y-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 border-b border-slate-800 text-slate-400 sticky top-0">
              <tr>
                {!isAgent && <th className="px-2.5 py-2.5 w-7"></th>}
                <th className="px-2.5 py-2.5">Conversation</th>
                <th className="px-2.5 py-2.5 whitespace-nowrap">Agent</th>
                <th className="px-2.5 py-2.5 whitespace-nowrap">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {conversations.map((c) => (
                <tr
                  key={c.id}
                  onClick={() => setSelectedId(c.id)}
                  className={`cursor-pointer hover:bg-slate-800/40 ${
                    selectedId === c.id ? 'bg-indigo-500/10' : ''
                  }`}
                >
                  {!isAgent && (
                    <td className="px-2.5 py-2.5" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={checkedIds.includes(c.id)}
                        onChange={() => toggleCheck(c.id)}
                      />
                    </td>
                  )}
                  <td className="px-2.5 py-2.5">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-slate-100 whitespace-nowrap">{c.external_id}</span>
                      <span className="rounded bg-slate-800/90 px-1.5 py-0.5 text-[10px] uppercase text-slate-300">
                        {c.channel}
                      </span>
                    </div>
                    <div className="text-slate-400 truncate max-w-[155px]">{c.subject}</div>
                  </td>
                  <td className="px-2.5 py-2.5 text-slate-300 truncate max-w-[105px]">
                    {c.assigned_agent_name}
                  </td>
                  <td className="px-2.5 py-2.5 whitespace-nowrap">
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-200">
                      {c.status.replace('_', ' ')}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="lg:col-span-5 rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
          {detail ? (
            <>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs text-indigo-300 font-semibold">
                    {detail.external_id} • {detail.channel.toUpperCase()}
                  </div>
                  <h3 className="text-base font-bold text-white">{detail.subject}</h3>
                  <div className="text-xs text-slate-400">
                    Customer: {detail.customer_name} | Agent: {detail.assigned_agent_name}
                  </div>
                </div>
                {!isAgent && (
                  <button
                    onClick={() => evalSyncMutation.mutate(detail.id)}
                    disabled={evalSyncMutation.isPending}
                    className="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-xs font-semibold text-white shrink-0"
                  >
                    <Play className="w-3.5 h-3.5" />
                    {evalSyncMutation.isPending ? 'Auditing...' : 'Run AI Audit'}
                  </button>
                )}
              </div>

              <div className="space-y-2.5 max-h-[460px] overflow-y-auto pr-1">
                {detail.turns.map((t) => (
                  <div
                    key={t.id}
                    className={`rounded-lg border p-3 text-xs ${
                      t.speaker_role === 'agent'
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
                ))}
              </div>
            </>
          ) : (
            <div className="text-sm text-slate-400 py-12 text-center">
              Select a conversation to inspect its transcript or run an AI quality audit.
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
