import React, { useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { useAuth } from '../context/AuthContext'

const DEMO_ACCOUNTS = [
  { label: 'Super Admin (All 3 Banks)', email: 'super@veridesk.ai', role: 'super_admin' },
  { label: 'Organization Admin (Aurelia Bank)', email: 'admin@aurelia.ai', role: 'org_admin' },
  { label: 'Quality Manager (Aurelia Bank)', email: 'qm@aurelia.ai', role: 'quality_manager' },
  { label: 'Reviewer (Aurelia Bank)', email: 'reviewer1@aurelia.ai', role: 'reviewer' },
  { label: 'Support Agent (Maya — Aurelia)', email: 'maya.patel@aurelia.ai', role: 'support_agent' },
  { label: 'Quality Manager (VaultLine Bank)', email: 'qm@vaultline.ai', role: 'quality_manager' },
]

export function LoginPage() {
  const { login } = useAuth()
  const [email, setEmail] = useState('qm@aurelia.ai')
  const [password, setPassword] = useState('DemoPass123!')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await login(email, password)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-6">
      <div className="w-full max-w-3xl grid md:grid-cols-2 gap-6 bg-slate-900 border border-slate-800 rounded-2xl p-8 shadow-2xl">
        <div className="space-y-5">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-indigo-500/20 border border-indigo-400/40 flex items-center justify-center text-indigo-300">
              <ShieldCheck className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-white">VeriDesk AI</h1>
              <p className="text-xs text-slate-400">
                Multi-Tenant Support Quality & Compliance
              </p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">Email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-indigo-500"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-indigo-500"
              />
            </div>
            {error && (
              <div className="rounded-lg bg-rose-500/10 border border-rose-500/30 px-3 py-2 text-xs text-rose-300">
                {error}
              </div>
            )}
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 py-2.5 text-sm font-semibold text-white transition"
            >
              {submitting ? 'Signing in...' : 'Sign In'}
            </button>
          </form>
        </div>

        <div className="border-t md:border-t-0 md:border-l border-slate-800 pt-5 md:pt-0 md:pl-6 space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Quick Demo Role Fill (Password: DemoPass123!)
          </div>
          <div className="space-y-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.email}
                type="button"
                onClick={() => {
                  setEmail(acc.email)
                  setPassword('DemoPass123!')
                }}
                className="w-full text-left rounded-lg border border-slate-800 bg-slate-950/70 hover:border-indigo-500/50 px-3 py-2 transition"
              >
                <div className="text-xs font-semibold text-slate-100">{acc.label}</div>
                <div className="text-[11px] text-slate-400">{acc.email}</div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
