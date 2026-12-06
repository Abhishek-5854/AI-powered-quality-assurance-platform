export type UserRole =
  | 'super_admin'
  | 'org_admin'
  | 'quality_manager'
  | 'reviewer'
  | 'support_agent'

export interface Organization {
  id: string
  name: string
  slug: string
  industry: string
  description: string
  is_active: boolean
}

export interface User {
  id: string
  organization_id: string | null
  email: string
  full_name: string
  role: UserRole
  is_active: boolean
}

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ||
  'http://localhost:8000/api/v1'

export function getStoredToken(): string | null {
  return localStorage.getItem('veridesk_token')
}

export function getStoredOrgId(): string | null {
  return localStorage.getItem('veridesk_org_id')
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getStoredToken()
  const orgId = getStoredOrgId()
  const headers = new Headers(options.headers || {})

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (orgId) {
    headers.set('X-Organization-Id', orgId)
  }
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  })

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`
    try {
      const errJson = await resp.json()
      detail = errJson.detail || JSON.stringify(errJson)
    } catch {
      detail = await resp.text()
    }
    throw new Error(detail)
  }

  if (resp.status === 204) {
    return undefined as T
  }
  return resp.json() as Promise<T>
}
