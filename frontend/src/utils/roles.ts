import { UserRole } from '../api/client'

export const ROLE_LABELS: Record<UserRole, string> = {
  super_admin: 'Super Admin',
  org_admin: 'Organization Admin',
  quality_manager: 'Quality Manager',
  reviewer: 'Reviewer',
  support_agent: 'Support Agent',
}

export function formatRoleLabel(role?: UserRole | string | null): string {
  if (!role) return ''
  return ROLE_LABELS[role as UserRole] || role
}
