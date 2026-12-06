import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch, Organization, User, UserRole } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { formatRoleLabel } from '../utils/roles'

export function AdminPage() {
  const { user, activeOrgId, organizations } = useAuth()
  const queryClient = useQueryClient()

  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('DemoPass123!')
  const [role, setRole] = useState<UserRole>('reviewer')
  const [orgName, setOrgName] = useState('')
  const [orgSlug, setOrgSlug] = useState('')
  const [orgIndustry, setOrgIndustry] = useState('Banking & Financial Services')
  const [msg, setMsg] = useState<string | null>(null)

  const { data: users = [] } = useQuery({
    queryKey: ['admin-users', activeOrgId],
    queryFn: () => apiFetch<User[]>('/users'),
  })

  const createUserMutation = useMutation({
    mutationFn: () =>
      apiFetch('/users', {
        method: 'POST',
        body: JSON.stringify({
          full_name: fullName,
          email,
          password,
          role,
          organization_id: activeOrgId,
        }),
      }),
    onSuccess: () => {
      setFullName('')
      setEmail('')
      setMsg('User created within active organization.')
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] })
    },
    onError: (err: Error) => setMsg(err.message),
  })

  const toggleUserMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      apiFetch(`/users/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active }),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['admin-users'] }),
  })

  const createOrgMutation = useMutation({
    mutationFn: () =>
      apiFetch('/orgs', {
        method: 'POST',
        body: JSON.stringify({ name: orgName, slug: orgSlug, industry: orgIndustry }),
      }),
    onSuccess: () => {
      setOrgName('')
      setOrgSlug('')
      setMsg('Organization created. Reload or re-login to see it in tenant switcher.')
    },
    onError: (err: Error) => setMsg(err.message),
  })

  const handleCreateUser = (e: React.FormEvent) => {
    e.preventDefault()
    createUserMutation.mutate()
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-white">Tenant Users & Organization Isolation</h2>
        <p className="text-sm text-slate-400">
          API-enforced 5-role RBAC directory scoped strictly to the active tenant.
        </p>
      </div>

      {msg && (
        <div className="rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-4 py-2 text-xs text-indigo-200">
          {msg}
        </div>
      )}

      {user?.role === 'super_admin' && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-4">
          <h3 className="text-sm font-semibold text-white">
            Registered Organizations ({organizations.length})
          </h3>
          <div className="grid md:grid-cols-3 gap-3">
            {organizations.map((org: Organization) => (
              <div key={org.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs">
                <div className="font-semibold text-white">{org.name}</div>
                <div className="text-slate-400">{org.industry}</div>
                <div className="font-mono text-[11px] text-indigo-300 mt-1">{org.slug}</div>
              </div>
            ))}
          </div>

          <div className="border-t border-slate-800 pt-3 flex flex-wrap gap-2 items-center">
            <input
              placeholder="New Organization Name"
              value={orgName}
              onChange={(e) => setOrgName(e.target.value)}
              className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
            />
            <input
              placeholder="slug-name"
              value={orgSlug}
              onChange={(e) => setOrgSlug(e.target.value)}
              className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white font-mono"
            />
            <input
              placeholder="Industry"
              value={orgIndustry}
              onChange={(e) => setOrgIndustry(e.target.value)}
              className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
            />
            <button
              type="button"
              onClick={() => createOrgMutation.mutate()}
              disabled={!orgName || !orgSlug}
              className="rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 px-3 py-1.5 text-xs font-semibold text-white"
            >
              + Create Organization
            </button>
          </div>
        </div>
      )}

      <form
        onSubmit={handleCreateUser}
        className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 flex flex-wrap gap-3 items-end"
      >
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Full Name</label>
          <input
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Alex Rivera"
            className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
          />
        </div>
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Email</label>
          <input
            required
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="alex@aurelia.ai"
            className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
          />
        </div>
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Role</label>
          <select
            value={role}
            onChange={(e) => setRole(e.target.value as UserRole)}
            className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
          >
            <option value="org_admin">Organization Admin</option>
            <option value="quality_manager">Quality Manager</option>
            <option value="reviewer">Reviewer</option>
            <option value="support_agent">Support Agent</option>
          </select>
        </div>
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Password</label>
          <input
            required
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-white"
          />
        </div>
        <button
          type="submit"
          className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-1.5 text-xs font-semibold text-white"
        >
          + Add Tenant User
        </button>
      </form>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-900 border-b border-slate-800 text-slate-400">
            <tr>
              <th className="p-3">Full Name</th>
              <th className="p-3">Email</th>
              <th className="p-3">Role</th>
              <th className="p-3">Active</th>
              <th className="p-3">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {users.map((u) => (
              <tr key={u.id}>
                <td className="p-3 font-medium text-white">{u.full_name}</td>
                <td className="p-3 text-slate-300">{u.email}</td>
                <td className="p-3 font-semibold text-indigo-300">{formatRoleLabel(u.role)}</td>
                <td className="p-3">{u.is_active ? 'Yes' : 'Disabled'}</td>
                <td className="p-3">
                  <button
                    onClick={() => toggleUserMutation.mutate({ id: u.id, is_active: !u.is_active })}
                    className="rounded border border-slate-700 px-2.5 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                  >
                    {u.is_active ? 'Disable' : 'Activate'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
