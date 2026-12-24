export type ProxyProtocol = 'http' | 'https' | 'socks5'
export type ProxyStrategy = 'random' | 'round_robin'
export type BrowserWindowMode = 'default' | 'headed' | 'headless'

export interface BrowserProxy {
  id: number
  name: string
  proxy_enabled: boolean
  window_mode: BrowserWindowMode
  protocol: ProxyProtocol
  host: string
  port: number
  username: string
  has_password: boolean
  user_agent: string
  accept_language: string
  locale: string
  timezone: string
  viewport_width: number
  viewport_height: number
  screen_width: number
  screen_height: number
  device_scale_factor: number
  is_mobile: boolean
  has_touch: boolean
  navigator_platform: string
  hardware_concurrency: number
  device_memory: number
  color_scheme: 'light' | 'dark' | 'no-preference'
  extra_http_headers: Record<string, string>
  enabled: boolean
  remark: string
  created_at: string
  updated_at: string
}

export interface BrowserProxyCreate {
  name: string
  proxy_enabled?: boolean
  window_mode?: BrowserWindowMode
  protocol?: ProxyProtocol
  host?: string
  port?: number
  username?: string
  password?: string
  user_agent?: string
  accept_language?: string
  locale?: string
  timezone?: string
  viewport_width?: number
  viewport_height?: number
  screen_width?: number
  screen_height?: number
  device_scale_factor?: number
  is_mobile?: boolean
  has_touch?: boolean
  navigator_platform?: string
  hardware_concurrency?: number
  device_memory?: number
  color_scheme?: 'light' | 'dark' | 'no-preference'
  extra_http_headers?: Record<string, string>
  enabled?: boolean
  remark?: string
}

export type BrowserProxyUpdate = Partial<BrowserProxyCreate>

export interface ProxySetting {
  enabled: boolean
  strategy: ProxyStrategy
  proxy_count: number
  enabled_count: number
}
