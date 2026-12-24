import client from './client'
import type { AccountBinding, BindingSession, BindPlatform, ProbeSetting } from '@/types/accountBinding'

export const listBindPlatforms = () => client.get<BindPlatform[]>('/account-bindings/platforms')

export const listAccountBindings = () => client.get<AccountBinding[]>('/account-bindings')

export const startBindingSession = (platform: string, bindingId?: number) =>
  client.post<BindingSession>('/account-bindings/binding-sessions', { platform, binding_id: bindingId })

export const getBindingSession = (sessionId: number) =>
  client.get<BindingSession>(`/account-bindings/binding-sessions/${sessionId}`)

export const cancelBindingSession = (sessionId: number) =>
  client.post<BindingSession>(`/account-bindings/binding-sessions/${sessionId}/cancel`)

export const confirmBindingSession = (sessionId: number, accountId: string, accountName: string) =>
  client.post<BindingSession>(`/account-bindings/binding-sessions/${sessionId}/confirm`, {
    account_id: accountId || null,
    account_name: accountName,
  })

export interface BindingInputPayload {
  type: 'click' | 'move' | 'down' | 'up' | 'wheel' | 'type' | 'key' | 'back' | 'forward' | 'reload'
  x?: number
  y?: number
  button?: string
  count?: number
  deltaX?: number
  deltaY?: number
  steps?: number
  text?: string
  key?: string
}

export const sendBindingSessionInput = (sessionId: number, payload: BindingInputPayload) =>
  client.post<BindingSession>(`/account-bindings/binding-sessions/${sessionId}/input`, payload)

export const updateAccountBinding = (id: number, enabled: boolean) =>
  client.put<AccountBinding>(`/account-bindings/${id}`, { enabled })

export const updateBindingProbe = (id: number, probeEnabled: boolean) =>
  client.put<AccountBinding>(`/account-bindings/${id}`, { probe_enabled: probeEnabled })

export const getProbeSettings = () => client.get<ProbeSetting>('/account-bindings/probe-settings')

export const updateProbeSettings = (data: Partial<ProbeSetting>) =>
  client.put<ProbeSetting>('/account-bindings/probe-settings', data)

export const probeBindingNow = (id: number) =>
  client.post<AccountBinding>(`/account-bindings/${id}/probe`)

export const probeAllNow = () => client.post<AccountBinding[]>('/account-bindings/probe-now')

export const deleteAccountBinding = (id: number) => client.delete(`/account-bindings/${id}`)
