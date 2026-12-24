import client from './client'
import type {
  MediaAccount,
  MediaAccountDetail,
  MediaAnalytics,
  MediaDashboard,
  MediaIngestResult,
  MediaPage,
  MediaSchedule,
  MediaScheduleDraft,
  MediaScriptTemplate,
  MediaTaskRun,
  MediaWorkPage,
  MediaWorkDetail,
  DashboardWidget,
} from '@/types/media'

export const listMediaAccounts = (platform?: string) =>
  client.get<MediaAccount[]>('/media/accounts', { params: platform ? { platform } : {} })
export const addPublicDouyinAccount = (profile_url: string, viewer_binding_id?: number | null) =>
  client.post<{ account_id: number; schedule_id: number; execution_id: number | null; error: string }>(
    '/media/accounts/public/douyin', { profile_url, viewer_binding_id },
  )
export const getMediaAccount = (id: number) => client.get<MediaAccountDetail>(`/media/accounts/${id}`)
export const updateMediaAccount = (id: number, data: Partial<MediaAccount>) =>
  client.put<MediaAccount>(`/media/accounts/${id}`, data)

export const listMediaWorks = (params: Record<string, unknown>) =>
  client.get<MediaWorkPage>('/media/works', { params })
export const getMediaWork = (id: number) => client.get<MediaWorkDetail>(`/media/works/${id}`)
export const importMediaWorks = (executionIds?: number[]) =>
  client.post<MediaIngestResult>('/media/works/import', executionIds ? { execution_ids: executionIds } : {})

export const getMediaAnalytics = (params: Record<string, unknown>) =>
  client.get<MediaAnalytics>('/media/analytics', { params })

export const listMediaDashboards = () => client.get<MediaDashboard[]>('/media/dashboards')
export const getMediaDashboard = (id: number) => client.get<MediaDashboard>(`/media/dashboards/${id}`)
export const createMediaDashboard = (data: { name: string; description?: string; widgets: DashboardWidget[]; is_default?: boolean }) =>
  client.post<MediaDashboard>('/media/dashboards', data)
export const updateMediaDashboard = (id: number, data: { name: string; description?: string; widgets: DashboardWidget[] }) =>
  client.put<MediaDashboard>(`/media/dashboards/${id}`, data)
export const duplicateMediaDashboard = (id: number, name: string) =>
  client.post<MediaDashboard>(`/media/dashboards/${id}/duplicate`, { name })
export const setDefaultMediaDashboard = (id: number) =>
  client.post<MediaDashboard>(`/media/dashboards/${id}/set-default`)
export const deleteMediaDashboard = (id: number) => client.delete(`/media/dashboards/${id}`)

export const listMediaSchedules = (workspaceId?: number) =>
  client.get<MediaSchedule[]>('/media/schedules', { params: workspaceId !== undefined ? { workspace_id: workspaceId } : {} })
export const createMediaSchedule = (data: MediaScheduleDraft) =>
  client.post<MediaSchedule>('/media/schedules', data)
export const updateMediaSchedule = (id: number, data: MediaScheduleDraft) =>
  client.put<MediaSchedule>(`/media/schedules/${id}`, data)
export const deleteMediaSchedule = (id: number) => client.delete(`/media/schedules/${id}`)
export const runMediaSchedule = (id: number, mode: 'normal' | 'deep' = 'normal') =>
  client.post<{ run_id: number; execution_id: number | null; status: string; error: string }>(
    `/media/schedules/${id}/run`, null, { params: { mode } },
  )
export const listMediaScheduleRuns = (id: number, skip = 0, limit = 20) =>
  client.get<MediaPage<MediaTaskRun>>(`/media/schedules/${id}/runs`, { params: { skip, limit } })
export const listMediaRuns = (skip = 0, limit = 20) =>
  client.get<MediaPage<MediaTaskRun>>('/media/runs', { params: { skip, limit } })

export const listMediaScriptTemplates = () => client.get<MediaScriptTemplate[]>('/media/script-templates')
export const createMediaScriptFromTemplate = (key: string, workspaceId?: number, bindingId?: number | null) =>
  client.post(`/media/script-templates/${key}/scripts`, { workspace_id: workspaceId, binding_id: bindingId ?? null })
