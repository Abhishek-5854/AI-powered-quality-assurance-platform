import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client'

export interface SystemModelsResponse {
  provider_mode: string
  baseline_model: string
  candidate_model: string
  models: string[]
}

export function useSystemModels() {
  return useQuery({
    queryKey: ['system-models'],
    queryFn: () => apiFetch<SystemModelsResponse>('/system/models'),
    staleTime: 60_000,
  })
}
