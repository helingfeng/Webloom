export interface BindPlatform {
  key: string
  name: string
  domain: string
  login_url: string
  description: string
}

export interface AccountBinding {
  id: number
  platform: string
  platform_name: string
  account_id: string | null
  account_name: string
  domain: string
  enabled: boolean
  cookie_count: number
  storage_count: number
  probe_enabled: boolean
  last_probe_at: string | null
  last_probe_status: '' | 'ok' | 'invalid' | 'error'
  last_probe_error: string
  session_started_at: string
  created_at: string
  updated_at: string
}

export interface ProbeSetting {
  enabled: boolean
  interval_seconds: number
}

export interface BindingSession {
  session_id: number
  platform: string
  platform_name: string
  domain: string
  login_url: string
  status: 'waiting' | 'confirming' | 'success' | 'failed' | 'cancelled'
  error: string
  viewport_width: number
  viewport_height: number
  account_id: string | null
  account_name: string
  binding: AccountBinding | null
}
