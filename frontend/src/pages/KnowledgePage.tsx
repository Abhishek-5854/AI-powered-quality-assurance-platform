import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Search, Upload } from 'lucide-react'
import { apiFetch } from '../api/client'
import { useAuth } from '../context/AuthContext'

interface KBDoc {
  id: string
  doc_code: string
  title: string
  category: string
  version: string
  chunk_count: number
}

interface SearchHit {
  chunk_id: string
  doc_code: string
  doc_title: string
  section_heading: string
  chunk_text: string
  vector_score: number
  lexical_score: number
  rrf_score: number
  confidence: number
}

export function KnowledgePage() {
  const { activeOrgId } = useAuth()
  const queryClient = useQueryClient()

  const [query, setQuery] = useState('courtesy overdraft fee waiver $35 12 months')
  const [searchResults, setSearchResults] = useState<{ mode: string; hits: SearchHit[] } | null>(null)
  const [docCode, setDocCode] = useState('POL-NEW-010')
  const [title, setTitle] = useState('')
  const [category, setCategory] = useState('policy')
  const [content, setContent] = useState('')
  const [msg, setMsg] = useState<string | null>(null)

  const { data: docs = [] } = useQuery({
    queryKey: ['kb-docs', activeOrgId],
    queryFn: () => apiFetch<KBDoc[]>('/knowledge'),
  })

  const searchMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ mode: string; hits: SearchHit[] }>('/knowledge/search', {
        method: 'POST',
        body: JSON.stringify({ query, top_k: 5 }),
      }),
    onSuccess: (res) => setSearchResults(res),
  })

  const createDocMutation = useMutation({
    mutationFn: () =>
      apiFetch('/knowledge', {
        method: 'POST',
        body: JSON.stringify({ doc_code: docCode, title, category, version: '1.0', content }),
      }),
    onSuccess: () => {
      setTitle('')
      setContent('')
      setMsg('Knowledge document chunked, embedded, and indexed.')
      void queryClient.invalidateQueries({ queryKey: ['kb-docs'] })
    },
    onError: (err: Error) => setMsg(err.message),
  })

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    form.append('doc_code', docCode || 'DOC-UP-01')
    form.append('title', title || file.name)
    form.append('category', category)
    form.append('version', '1.0')
    try {
      await apiFetch('/knowledge/upload', { method: 'POST', body: form })
      setMsg(`Uploaded and indexed ${file.name}`)
      void queryClient.invalidateQueries({ queryKey: ['kb-docs'] })
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Upload failed')
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-white">Knowledge Base & Hybrid RAG Lab</h2>
        <p className="text-sm text-slate-400">
          Tenant-isolated policy documents indexed with Dense Vector + Lexical RRF Hybrid Search.
        </p>
      </div>

      {/* Live Hybrid Search Showcase */}
      <div className="rounded-xl border border-indigo-500/30 bg-slate-900/80 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-indigo-200">Live Hybrid RAG Search Tester</h3>
          {searchResults && (
            <span className="rounded bg-slate-800 px-2.5 py-0.5 font-mono text-[11px] text-emerald-300">
              Mode: {searchResults.mode}
            </span>
          )}
        </div>
        <div className="flex gap-2">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="flex-1 rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white"
            placeholder="Query bank policies, fee caps, wire cutoffs..."
          />
          <button
            onClick={() => searchMutation.mutate()}
            className="flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-sm font-semibold text-white"
          >
            <Search className="w-4 h-4" />
            Search KB
          </button>
        </div>

        {searchResults && (
          <div className="space-y-2.5">
            {searchResults.hits.map((h) => (
              <div
                key={h.chunk_id}
                className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-indigo-300">
                    {h.doc_code} — {h.doc_title} ({h.section_heading})
                  </span>
                  <div className="flex gap-3 font-mono text-[11px] text-slate-300">
                    <span>Vec: {h.vector_score.toFixed(3)}</span>
                    <span>Lex: {h.lexical_score.toFixed(3)}</span>
                    <span>RRF: {h.rrf_score.toFixed(4)}</span>
                    <span className="text-emerald-300 font-semibold">
                      Conf: {h.confidence.toFixed(2)}
                    </span>
                  </div>
                </div>
                <p className="text-slate-200">{h.chunk_text}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="grid lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 rounded-xl border border-slate-800 bg-slate-900/70 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 border-b border-slate-800 text-slate-400">
              <tr>
                <th className="p-3">Code</th>
                <th className="p-3">Title</th>
                <th className="p-3">Category</th>
                <th className="p-3">Chunks</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {docs.map((d) => (
                <tr key={d.id} className="hover:bg-slate-800/40">
                  <td className="p-3 font-mono text-indigo-300">{d.doc_code}</td>
                  <td className="p-3 text-slate-100 font-medium">{d.title}</td>
                  <td className="p-3 uppercase text-slate-400">{d.category}</td>
                  <td className="p-3 text-slate-300">{d.chunk_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="lg:col-span-5 rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
          <h3 className="text-sm font-semibold text-white">Add or Upload KB Policy Document</h3>
          {msg && (
            <div className="rounded bg-emerald-500/15 border border-emerald-500/30 px-3 py-1.5 text-xs text-emerald-200">
              {msg}
            </div>
          )}
          <div className="grid grid-cols-2 gap-2">
            <input
              value={docCode}
              onChange={(e) => setDocCode(e.target.value)}
              placeholder="Doc Code"
              className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
            />
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
            >
              <option value="policy">Policy</option>
              <option value="refund_guideline">Refund Guideline</option>
              <option value="product_doc">Product Doc</option>
              <option value="faq">FAQ</option>
            </select>
          </div>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Document Title"
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
          />
          <textarea
            rows={5}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="Paste Markdown/policy rules..."
            className="w-full rounded-lg bg-slate-950 border border-slate-700 p-3 text-xs text-white"
          />
          <div className="flex items-center justify-between gap-2">
            <label className="flex items-center gap-1.5 cursor-pointer rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800">
              <Upload className="w-3.5 h-3.5" />
              Upload .md / .txt
              <input type="file" accept=".md,.txt" className="hidden" onChange={handleFileUpload} />
            </label>
            <button
              onClick={() => createDocMutation.mutate()}
              disabled={!title || content.length < 20}
              className="rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 px-4 py-1.5 text-xs font-semibold text-white"
            >
              Index Document
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
