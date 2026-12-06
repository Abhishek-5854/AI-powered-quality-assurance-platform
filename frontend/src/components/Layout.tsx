import React from 'react'
import { Link, useLocation } from 'react-router-dom'
import {
  Activity,
  BarChart3,
  BookOpen,
  CheckSquare,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  ShieldAlert,
  Sliders,
  Users,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useQueryClient } from '@tanstack/react-query'
import { formatRoleLabel } from '../utils/roles'

export function Layout({ children }: { children: React.ReactNode }) {
  const { user, organization, organizations, activeOrgId, switchOrganization, logout } = useAuth()
  const location = useLocation()
  const queryClient = useQueryClient()

  const isAgent = user?.role === 'support_agent'
  const isAdmin = user?.role === 'super_admin' || user?.role === 'org_admin'

  const navItems = [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, show: true },
    { to: '/conversations', label: 'Conversations', icon: MessageSquare, show: true },
    { to: '/evaluations', label: 'Evaluations & Review', icon: CheckSquare, show: true },
    { to: '/knowledge', label: 'Knowledge Base & RAG', icon: BookOpen, show: !isAgent },
    { to: '/studio', label: 'Criteria & Prompts', icon: Sliders, show: !isAgent },
    { to: '/playground', label: 'Model Playground', icon: FlaskConical, show: !isAgent },
    { to: '/regression', label: 'Datasets & Regression', icon: ShieldAlert, show: !isAgent },
    { to: '/observability', label: 'Jobs & Observability', icon: Activity, show: !isAgent },
    { to: '/analytics', label: 'Analytics & Reports', icon: BarChart3, show: !isAgent },
    { to: '/admin', label: 'Users & Tenants', icon: Users, show: isAdmin },
  ].filter((item) => item.show)

  const handleOrgChange = (newOrgId: string) => {
    switchOrganization(newOrgId)
    void queryClient.invalidateQueries()
  }

  return (
    <div className="min-h-screen flex bg-slate-950 text-slate-100">
      <aside className="w-64 shrink-0 border-r border-slate-800 bg-slate-900/70 flex flex-col">
        <div className="p-5 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-lg bg-indigo-500/20 border border-indigo-400/40 flex items-center justify-center text-indigo-300 font-bold">
              V
            </div>
            <div>
              <div className="font-semibold tracking-tight text-white">VeriDesk AI</div>
              <div className="text-[11px] text-slate-400">Banking QA & Compliance</div>
            </div>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {navItems.map((item) => {
            const Icon = item.icon
            const active =
              item.to === '/'
                ? location.pathname === '/'
                : location.pathname.startsWith(item.to)
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition ${
                  active
                    ? 'bg-indigo-600/25 text-indigo-200 border border-indigo-500/30'
                    : 'text-slate-300 hover:bg-slate-800/70 hover:text-white'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            )
          })}
        </nav>

        <div className="p-4 border-t border-slate-800 text-xs space-y-2">
          <div className="text-slate-400">Signed in as</div>
          <div className="font-medium text-slate-100 truncate">{user?.full_name}</div>
          <div className="inline-block rounded bg-slate-800 px-2 py-0.5 text-[11px] font-semibold text-indigo-300">
            {formatRoleLabel(user?.role)}
          </div>
          <button
            onClick={logout}
            className="w-full mt-2 flex items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-1.5 text-slate-300 hover:bg-slate-800 transition"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-slate-800 bg-slate-900/40 px-6 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="text-xs uppercase tracking-wider text-slate-400">Tenant:</span>
            {user?.role === 'super_admin' && organizations.length > 0 ? (
              <select
                value={activeOrgId || ''}
                onChange={(e) => handleOrgChange(e.target.value)}
                className="bg-slate-900 border border-slate-700 rounded-md px-3 py-1 text-sm text-white"
              >
                {organizations.map((org) => (
                  <option key={org.id} value={org.id}>
                    {org.name} ({org.industry})
                  </option>
                ))}
              </select>
            ) : (
              <span className="text-sm font-semibold text-white">
                {organization?.name || 'Platform Global'}
              </span>
            )}
          </div>
          <div className="text-xs text-slate-400">
            Dual-Mode RAG + Deterministic Scoring + Regression Gate
          </div>
        </header>

        <main className="flex-1 p-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  )
}
