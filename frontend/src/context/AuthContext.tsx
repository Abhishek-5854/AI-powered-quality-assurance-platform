import React, { createContext, useContext, useEffect, useState } from 'react'
import { apiFetch, Organization, User } from '../api/client'

interface AuthContextValue {
  user: User | null
  organization: Organization | null
  organizations: Organization[]
  activeOrgId: string | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => void
  switchOrganization: (orgId: string) => void
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [organization, setOrganization] = useState<Organization | null>(null)
  const [organizations, setOrganizations] = useState<Organization[]>([])
  const [activeOrgId, setActiveOrgId] = useState<string | null>(
    localStorage.getItem('veridesk_org_id'),
  )
  const [loading, setLoading] = useState(true)

  const loadSession = async () => {
    const token = localStorage.getItem('veridesk_token')
    if (!token) {
      setLoading(false)
      return
    }
    try {
      const me = await apiFetch<{ user: User; active_organization: Organization | null }>(
        '/auth/me',
      )
      setUser(me.user)
      const orgs = await apiFetch<Organization[]>('/orgs')
      setOrganizations(orgs)

      if (me.user.role === 'super_admin') {
        const stored = localStorage.getItem('veridesk_org_id')
        const target = orgs.find((o) => o.id === stored) || orgs[0] || null
        if (target) {
          localStorage.setItem('veridesk_org_id', target.id)
          setActiveOrgId(target.id)
          setOrganization(target)
        }
      } else {
        const target = me.active_organization || orgs[0] || null
        if (target) {
          localStorage.setItem('veridesk_org_id', target.id)
          setActiveOrgId(target.id)
          setOrganization(target)
        }
      }
    } catch {
      localStorage.removeItem('veridesk_token')
      localStorage.removeItem('veridesk_org_id')
      setUser(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadSession()
  }, [])

  const login = async (email: string, password: string) => {
    const res = await apiFetch<{
      access_token: string
      user: User
      organization: Organization | null
    }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    })
    localStorage.setItem('veridesk_token', res.access_token)
    if (res.organization) {
      localStorage.setItem('veridesk_org_id', res.organization.id)
      setActiveOrgId(res.organization.id)
    } else {
      localStorage.removeItem('veridesk_org_id')
      setActiveOrgId(null)
    }
    setUser(res.user)
    setOrganization(res.organization)

    const orgs = await apiFetch<Organization[]>('/orgs')
    setOrganizations(orgs)
    if (res.user.role === 'super_admin' && orgs.length > 0) {
      localStorage.setItem('veridesk_org_id', orgs[0].id)
      setActiveOrgId(orgs[0].id)
      setOrganization(orgs[0])
    }
  }

  const logout = () => {
    localStorage.removeItem('veridesk_token')
    localStorage.removeItem('veridesk_org_id')
    setUser(null)
    setOrganization(null)
    setOrganizations([])
    setActiveOrgId(null)
  }

  const switchOrganization = (orgId: string) => {
    localStorage.setItem('veridesk_org_id', orgId)
    setActiveOrgId(orgId)
    const found = organizations.find((o) => o.id === orgId) || null
    setOrganization(found)
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        organization,
        organizations,
        activeOrgId,
        loading,
        login,
        logout,
        switchOrganization,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
