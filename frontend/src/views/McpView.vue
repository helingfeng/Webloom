<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { getMcpStatus } from '@/api/mcp'
import type { McpStatus } from '@/types/mcp'
import { ElMessage } from 'element-plus'
import { CopyDocument, Refresh } from '@element-plus/icons-vue'

const status = ref<McpStatus | null>(null)
const loading = ref(false)

const configJson = computed(() =>
  status.value ? JSON.stringify(status.value.client_config.mcp_servers_json, null, 2) : ''
)

onMounted(() => {
  fetchData()
})

async function fetchData() {
  loading.value = true
  try {
    const { data } = await getMcpStatus()
    status.value = data
  } catch (error: any) {
    const detail = error?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '获取 MCP 服务状态失败')
    console.error(error)
  } finally {
    loading.value = false
  }
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.error('复制失败，请手动选择复制')
  }
}

</script>

<template>
  <div v-loading="loading" class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><Connection /></el-icon></span>
        <div>
          <h2 class="wb-page-title">MCP 服务 <span v-if="status" class="wb-chip is-success"><i class="wb-dot" />在线</span></h2>
          <p class="wb-page-subtitle">AgentHarness 连接 MCP 后即可探索网页、编写并保存采集脚本、运行验证。编写规范已内置，无需额外安装 Skills。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :icon="Refresh" :loading="loading" @click="fetchData">刷新状态</el-button>
      </div>
    </div>

    <section class="wb-hero mcp-hero">
      <div class="wb-hero__main">
        <div class="wb-page-icon is-dark"><el-icon><Connection /></el-icon></div>
        <div>
          <h1 class="wb-hero__title">让 Agent 直接接入网页采集工作台</h1>
          <p class="wb-hero__desc">MCP 直连本地服务，探索、脚本创作、试跑和持久执行形成完整闭环。</p>
        </div>
      </div>
      <div class="wb-hero__aside" v-if="status">
        <div class="wb-stat"><span class="wb-stat__value">{{ status.tool_count }}</span><span class="wb-stat__label">可用工具</span></div>
        <div class="wb-stat"><span class="wb-stat__value">{{ status.transport }}</span><span class="wb-stat__label">传输协议</span></div>
        <div class="wb-stat" :class="status.browser?.ready ? 'is-ok' : ''"><span class="wb-stat__value">{{ status.browser?.ready ? '就绪' : '未就绪' }}</span><span class="wb-stat__label">采集浏览器</span></div>
      </div>
    </section>

    <div v-if="status?.collection_policy" class="mcp-stat-grid">
      <div class="mcp-stat-card"><span class="mcp-stat-label">同域访问间隔</span><strong>{{ status.collection_policy.min_interval_seconds }}<small> 秒</small></strong></div>
      <div class="mcp-stat-card"><span class="mcp-stat-label">单任务请求预算</span><strong>{{ status.collection_policy.max_requests }}<small> 次</small></strong></div>
      <div class="mcp-stat-card"><span class="mcp-stat-label">默认冷却时间</span><strong>{{ status.collection_policy.cooldown_seconds }}<small> 秒</small></strong></div>
      <div class="mcp-stat-card"><span class="mcp-stat-label">最大等待时间</span><strong>{{ status.collection_policy.max_wait_seconds }}<small> 秒</small></strong></div>
    </div>

    <div v-if="status" class="mcp-two-col">
      <section class="wb-panel">
        <div class="wb-panel__head">
          <h2 class="wb-panel__title"><el-icon><Connection /></el-icon>服务状态</h2>
          <span class="wb-chip is-success"><i class="wb-dot" />运行中</span>
        </div>
        <div class="wb-panel__body mcp-status-body">
          <div class="mcp-status-row"><span>服务名</span><strong>{{ status.server_name }}</strong></div>
          <div class="mcp-status-row"><span>传输协议</span><span class="wb-chip is-primary">{{ status.transport }}</span></div>
          <div class="mcp-status-row is-stack"><span>端点（直连，推荐）</span><code class="mcp-endpoint">{{ status.endpoint.direct }}</code></div>
          <div class="mcp-status-row is-stack"><span>端点（前端代理）</span><code class="mcp-endpoint">{{ status.endpoint.proxied }}</code><small>仅前端开发态可用</small></div>
          <div v-if="status.browser" class="mcp-status-row"><span>采集浏览器</span><strong>Playwright Chromium · {{ status.browser.message }}</strong></div>
          <div v-if="status.collection_policy" class="mcp-status-row is-stack">
            <span>采集策略</span>
            <p class="mcp-policy-text">站点拒绝或限流后至少冷却 {{ status.collection_policy.cooldown_seconds }} 秒，并遵守站点返回的更长等待时间；验证码需要人工处理。</p>
          </div>
        </div>
      </section>

      <section class="wb-panel">
        <div class="wb-panel__head">
          <h2 class="wb-panel__title"><el-icon><Cpu /></el-icon>脚本创作闭环</h2>
          <span class="wb-panel__hint">推荐调用顺序</span>
        </div>
        <div class="wb-panel__body">
          <el-steps direction="vertical" :active="5" finish-status="success" class="mcp-steps">
            <el-step title="list_workspaces" description="选择项目空间，确认脚本归属" />
            <el-step title="inspect_page" description="探索页面并自动注入已配置登录态" />
            <el-step title="preview_script / create_script" description="预览、验证并保存 Playwright 脚本" />
            <el-step title="run_script / get_execution" description="执行并读取实时日志与结果数据" />
          </el-steps>
          <div class="wb-notice">
            <el-icon><InfoFilled /></el-icon>
            <div>工具说明包含 Playwright 代码约定、登录态注入方式、低负载采集策略和采集稳定性建议。</div>
          </div>
        </div>
      </section>
    </div>

    <section v-if="status" class="wb-panel">
      <div class="wb-panel__head">
        <h2 class="wb-panel__title"><el-icon><Setting /></el-icon>客户端配置</h2>
        <span class="wb-panel__hint">Claude Code / Cursor / Trae</span>
      </div>
      <div class="wb-panel__body mcp-config-grid">
        <div class="mcp-config-block is-compact">
          <div class="mcp-config-label"><span>mcpServers 配置</span><el-button size="small" :icon="CopyDocument" @click="copyText(configJson)">复制 JSON</el-button></div>
          <pre class="wb-code-block">{{ configJson }}</pre>
        </div>
        <div class="mcp-config-block">
          <div class="mcp-config-label"><span>Claude Code 命令行</span><el-button size="small" :icon="CopyDocument" @click="copyText(status.client_config.claude_cli_command)">复制</el-button></div>
          <pre class="wb-code-block is-dark">{{ status.client_config.claude_cli_command }}</pre>
        </div>
        <div class="mcp-config-block">
          <div class="mcp-config-label"><span>Trae CLI 命令行</span><el-button size="small" :icon="CopyDocument" @click="copyText(status.client_config.trae_cli_command)">复制</el-button></div>
          <pre class="wb-code-block is-dark">{{ status.client_config.trae_cli_command }}</pre>
        </div>
      </div>
    </section>

    <section v-if="status" class="wb-panel">
      <div class="wb-panel__head">
        <h2 class="wb-panel__title"><el-icon><MagicStick /></el-icon>MCP 工具</h2>
        <span class="wb-chip is-primary">{{ status.tools.length }} 个工具</span>
      </div>
      <div class="wb-panel__body is-flush mcp-tools-scroll">
        <el-table :data="status.tools" row-key="name">
          <el-table-column type="expand">
            <template #default="{ row }"><pre class="wb-code-block mcp-schema">{{ JSON.stringify(row.input_schema, null, 2) }}</pre></template>
          </el-table-column>
          <el-table-column prop="name" label="工具名" width="200">
            <template #default="{ row }"><code class="wb-chip is-primary mcp-tool-name">{{ row.name }}</code></template>
          </el-table-column>
          <el-table-column prop="description" label="说明" show-overflow-tooltip />
        </el-table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.mcp-hero { padding: 21px 24px; }
.mcp-stat-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.mcp-stat-card { display: flex; flex-direction: column; gap: 5px; padding: 13px 15px; border: 1px solid #e3eeeb; border-radius: 14px; background: #fff; box-shadow: 0 2px 10px rgba(23,58,50,.04); }
.mcp-stat-label { color: #8ca09a; font-size: 11px; }
.mcp-stat-card strong { color: #173f36; font-size: 21px; font-weight: 700; line-height: 1.2; }
.mcp-stat-card small { color: #82968f; font-size: 11px; font-weight: 400; }
.mcp-two-col { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(280px, .85fr); gap: 16px; align-items: start; }
.mcp-status-body { display: flex; flex-direction: column; }
.mcp-status-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; min-height: 46px; padding: 8px 0; border-bottom: 1px solid #eef5f3; font-size: 12px; }
.mcp-status-row:last-child { border-bottom: 0; }
.mcp-status-row > span:first-child { color: #80958e; flex-shrink: 0; }
.mcp-status-row strong { color: #26483f; font-weight: 600; text-align: right; }
.mcp-status-row.is-stack { align-items: flex-start; flex-direction: column; gap: 6px; }
.mcp-status-row.is-stack small { color: #9aaca6; font-size: 10px; }
.mcp-endpoint { display: block; width: 100%; padding: 7px 10px; border-radius: 8px; background: #f4f9f8; color: #31584e; font-family: var(--wb-font-mono); font-size: 11px; overflow-wrap: anywhere; }
.mcp-policy-text { margin: 0; color: #607a72; font-size: 11px; line-height: 1.7; }
.mcp-steps { margin-bottom: 14px; }
.mcp-steps :deep(.el-step__title) { font-size: 12px; font-weight: 600; }
.mcp-steps :deep(.el-step__description) { font-size: 11px; }
.mcp-config-grid { display: grid; grid-template-columns: 1.15fr 1fr 1fr; gap: 14px; }
.mcp-config-block { display: flex; flex-direction: column; gap: 7px; min-width: 0; }
.mcp-config-label { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: #49675e; font-size: 12px; font-weight: 600; }
.mcp-config-block .wb-code-block { max-height: 235px; margin: 0; }
.mcp-schema { margin: 8px 20px; max-height: 300px; }
.mcp-tools-scroll { overflow-x: auto; }
.mcp-tool-name { display: inline-block; font-size: 10px; max-width: 170px; }
@media (max-width: 1020px) { .mcp-config-grid { grid-template-columns: 1fr; } .mcp-two-col { grid-template-columns: 1fr; } }
@media (max-width: 720px) { .mcp-stat-grid { grid-template-columns: 1fr 1fr; } .mcp-hero { padding: 19px 18px; } }
</style>
