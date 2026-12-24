export interface MediaAccount {
  id: number
  binding_id: number | null
  platform: string
  platform_name: string
  account_id: string | null
  account_name: string
  avatar_url: string
  bio: string
  follower_count: number | null
  following_count: number | null
  works_count: number
  claimed_works_count: number | null
  total_play_count: number
  total_digg_count: number
  total_comment_count: number
  total_share_count: number
  total_collect_count: number
  latest_collection_at: string | null
  extra: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface MediaAccountDetail extends MediaAccount {
  binding_enabled?: boolean | null
  binding_probe_status?: string
  latest_work_at?: string | null
  avg_play_count?: number
}

export interface MediaWork {
  id: number
  media_account_id: number
  binding_id: number | null
  platform: string
  platform_name: string
  account_name: string
  work_id: string
  title: string
  description: string
  media_type: string
  duration_seconds: number
  image_count: number
  publish_at: string | null
  url: string
  cover_url: string
  play_count: number
  digg_count: number
  comment_count: number
  share_count: number
  collect_count: number
  missing_metrics?: string[]
  first_collected_at: string
  last_collected_at: string
  created_at: string
  updated_at: string
}

export interface MediaWorkDetail extends MediaWork {
  raw: Record<string, unknown>
}

export interface MediaPage<T> {
  items: T[]
  total: number
}

export interface MediaWorkPage extends MediaPage<MediaWork> {
  summary: {
    play_count: number
    digg_count: number
    engagement: number
  }
}

export interface MediaIngestResult {
  executions: number
  works_created: number
  works_updated: number
  accounts_affected: number
}

export interface MediaSchedule {
  id: number
  workspace_id: number
  name: string
  description: string
  script_id: number
  binding_id: number | null
  media_account_id: number | null
  platform: string
  inputs: Record<string, unknown>
  schedule_type: 'interval' | 'cron'
  interval_minutes: number
  cron_expr: string
  enabled: boolean
  next_run_at: string | null
  deep_scan_enabled: boolean
  deep_scan_interval_days: number
  next_deep_scan_at: string | null
  supports_deep_scan: boolean
  last_run_at: string | null
  last_execution_id: number | null
  last_status: string
  last_error: string
  created_at: string
  updated_at: string
}

export interface MediaScheduleDraft {
  workspace_id: number
  name: string
  description?: string
  script_id: number
  binding_id?: number | null
  media_account_id?: number | null
  platform?: string
  inputs?: Record<string, unknown>
  schedule_type?: 'interval' | 'cron'
  interval_minutes?: number
  cron_expr?: string
  enabled?: boolean
  deep_scan_enabled?: boolean
  deep_scan_interval_days?: number
}

export interface MediaTaskRun {
  id: number
  task_id: number
  execution_id: number | null
  trigger: string
  status: string
  error: string
  started_at: string
  finished_at: string | null
  execution_status: string | null
  execution_finished_at: string | null
}

export interface MediaScriptTemplate {
  key: string
  name: string
  platform: string
  platform_name: string
  description: string
  start_url: string
  inputs: { name: string; type: string; description?: string; default?: unknown; required?: boolean }[]
  outputs: { name: string; description?: string }[]
  code: string
  suggested_interval_minutes: number
  recommended_bindings: string[]
}

export interface DashboardWidget {
  id: string
  type: 'stat' | 'bar' | 'line' | 'ranking' | 'accounts' | 'recent'
  title: string
  span: number
  config: Record<string, any>
}

export interface MediaDashboard {
  id: number
  name: string
  description: string
  is_default: boolean
  widgets: DashboardWidget[]
  created_at: string
  updated_at: string
}

export interface MediaAnalyticsTotals {
  accounts: number
  works: number
  play_count: number
  digg_count: number
  comment_count: number
  share_count: number
  collect_count: number
  engagement: number
  avg_play_count: number
  avg_engagement: number
  latest_publish_at: string | null
  follower_count: number
}

export interface MediaAnalytics {
  totals: MediaAnalyticsTotals
  platforms: { platform: string; platform_name: string; accounts: number; works: number; play_count: number; digg_count: number; engagement: number }[]
  accounts: {
    id: number
    binding_id: number | null
    platform: string
    platform_name: string
    account_id: string | null
    account_name: string
    works: number
    claimed_works_count: number | null
    play_count: number
    digg_count: number
    comment_count: number
    share_count: number
    collect_count: number
    engagement: number
    avg_play_count: number
    follower_count: number | null
    latest_collection_at: string | null
  }[]
  media_types: { media_type: string; works: number; play_count: number; engagement: number }[]
  trend: { date: string; works: number; play_count: number; engagement: number }[]
  top_works: MediaAnalyticsWork[]
  recent_works: MediaAnalyticsWork[]
  schedule: { total: number; enabled: number; failed: number; last_run_at: string | null; next_run_at: string | null }
  filters: { platform: string; media_account_id: number | null; days: number }
}

export interface MediaAnalyticsWork {
  id: number
  media_account_id: number
  platform: string
  platform_name: string
  account_name: string
  work_id: string
  title: string
  media_type: string
  publish_at: string | null
  url: string
  duration_seconds: number
  play_count: number
  digg_count: number
  comment_count: number
  share_count: number
  collect_count: number
  engagement: number
  last_collected_at: string | null
}
