export interface McpTool {
  name: string
  description: string
  input_schema: Record<string, unknown>
}

export interface BrowserStatus {
  engine: 'playwright'
  ready: boolean
  proxy_configured: boolean
  identity_configured: boolean
  message: string
}

export interface McpStatus {
  collection_policy?: {
    min_interval_seconds: number
    cooldown_seconds: number
    max_requests: number
    max_wait_seconds: number
  }
  browser?: BrowserStatus
  server_name: string
  transport: string
  endpoint: { direct: string; proxied: string }
  tool_count: number
  tools: McpTool[]
  client_config: {
    mcp_servers_json: Record<string, unknown>
    claude_cli_command: string
    trae_cli_command: string
  }
}
