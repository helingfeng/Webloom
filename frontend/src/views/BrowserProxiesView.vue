<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import * as proxyApi from '@/api/browserProxies'
import { apiError } from '@/utils/apiError'
import { formatDateTime } from '@/utils/format'
import type { BrowserProxy, BrowserProxyCreate, BrowserWindowMode, ProxyProtocol, ProxySetting, ProxyStrategy } from '@/types/browserProxy'
import { Refresh, Search } from '@element-plus/icons-vue'

const proxies = ref<BrowserProxy[]>([])
const setting = ref<ProxySetting | null>(null)
const loading = ref(false)
const dialog = ref(false)
const editingId = ref<number | null>(null)
const saving = ref(false)
const savingSetting = ref(false)
const replacingPassword = ref(false)
const clearPassword = ref(false)
const search = ref('')
const connectionFilter = ref('')
const enabledFilter = ref('')
const page = ref(1)
const pageSize = 8
const filteredProxies = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  return proxies.value.filter((row) => {
    if (connectionFilter.value === 'proxy' && !row.proxy_enabled) return false
    if (connectionFilter.value === 'direct' && row.proxy_enabled) return false
    if (enabledFilter.value === 'enabled' && !row.enabled) return false
    if (enabledFilter.value === 'disabled' && row.enabled) return false
    if (!keyword) return true
    return [row.name, row.host, row.username, row.remark, row.protocol].join(' ').toLowerCase().includes(keyword)
  })
})
const pagedProxies = computed(() => filteredProxies.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const enabledProxies = computed(() => proxies.value.filter(row => row.enabled).length)
const proxyCount = computed(() => proxies.value.filter(row => row.proxy_enabled).length)
watch([search, connectionFilter, enabledFilter], () => { page.value = 1 })
watch(() => filteredProxies.value.length, (length) => {
  const maxPage = Math.max(1, Math.ceil(length / pageSize))
  if (page.value > maxPage) page.value = maxPage
})
function resetFilters() { search.value = ''; connectionFilter.value = ''; enabledFilter.value = ''; page.value = 1 }
function connectionClass(row: BrowserProxy) { return row.proxy_enabled ? 'is-primary' : 'is-success' }


const protocols: { value: ProxyProtocol; label: string }[] = [
  { value: 'http', label: 'HTTP' },
  { value: 'https', label: 'HTTPS' },
  { value: 'socks5', label: 'SOCKS5' },
]
const strategies: { value: ProxyStrategy; label: string; help: string }[] = [
  { value: 'round_robin', label: '轮询', help: '按顺序使用已启用的客户端配置，用完从头循环' },
  { value: 'random', label: '随机', help: '每次启动浏览器时随机使用一个已启用的客户端配置' },
]
const windowModes: Record<BrowserWindowMode, string> = {
  default: '场景默认',
  headed: '有窗口',
  headless: '无头',
}
const uaPresets = [
  { label: 'Windows Chrome', value: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36' },
  { label: 'macOS Chrome', value: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36' },
  { label: 'iPhone Safari', value: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1' },
]

const empty = (): BrowserProxyCreate & { password: string } => ({
  name: '',
  proxy_enabled: true,
  window_mode: 'default',
  protocol: 'http',
  host: '',
  port: 8080,
  username: '',
  password: '',
  user_agent: '',
  accept_language: 'zh-CN,zh;q=0.9',
  locale: 'zh-CN',
  timezone: 'Asia/Shanghai',
  viewport_width: 1440,
  viewport_height: 900,
  screen_width: 1440,
  screen_height: 900,
  device_scale_factor: 1,
  is_mobile: false,
  has_touch: false,
  navigator_platform: '',
  hardware_concurrency: 8,
  device_memory: 8,
  color_scheme: 'light',
  extra_http_headers: {},
  enabled: true,
  remark: '',
})
const form = reactive<BrowserProxyCreate & { password: string }>(empty())
const identitySummary = computed(() => {
  const parts: string[] = []
  if (form.locale) parts.push(form.locale)
  if (form.timezone) parts.push(form.timezone)
  if (form.viewport_width && form.viewport_height) parts.push(`${form.viewport_width}×${form.viewport_height}`)
  if (form.device_scale_factor) parts.push(`DPR ${form.device_scale_factor}`)
  return parts.join(' · ') || '使用浏览器默认身份'
})
const headerText = computed(() =>
  Object.entries(form.extra_http_headers ?? {}).map(([key, value]) => `${key}=${value}`).join('\n'),
)

function setHeaderText(value: string) {
  const headers: Record<string, string> = {}
  for (const part of value.split('\n')) {
    const index = part.indexOf('=')
    if (index <= 0) continue
    const name = part.slice(0, index).trim()
    const headerValue = part.slice(index + 1).trim()
    if (name) headers[name] = headerValue
  }
  form.extra_http_headers = headers
}

function identityLabel(row: BrowserProxy) {
  if (!row.user_agent && !row.locale && !row.timezone && !row.viewport_width) return '浏览器默认'
  const browser = row.user_agent ? (row.user_agent.includes('iPhone') ? 'iPhone Safari' : row.user_agent.includes('Macintosh') ? 'macOS Chrome' : 'Chrome') : '未指定 UA'
  const viewport = row.viewport_width ? ` · ${row.viewport_width}×${row.viewport_height}` : ''
  const region = row.locale || row.timezone ? ` · ${[row.locale, row.timezone].filter(Boolean).join(' / ')}` : ''
  return browser + viewport + region
}

function applyUaPreset(value: string) {
  form.user_agent = value
  if (value.includes('iPhone')) {
    form.locale = 'zh-CN'
    form.accept_language = 'zh-CN,zh;q=0.9'
    form.timezone = 'Asia/Shanghai'
    form.viewport_width = 390
    form.viewport_height = 844
    form.screen_width = 390
    form.screen_height = 844
    form.device_scale_factor = 3
    form.is_mobile = true
    form.has_touch = true
    form.navigator_platform = 'iPhone'
    form.hardware_concurrency = 6
    form.device_memory = 4
    form.color_scheme = 'light'
  } else if (value.includes('Macintosh')) {
    form.locale = 'zh-CN'
    form.accept_language = 'zh-CN,zh;q=0.9'
    form.timezone = 'Asia/Shanghai'
    form.viewport_width = 1440
    form.viewport_height = 900
    form.screen_width = 1728
    form.screen_height = 1117
    form.device_scale_factor = 2
    form.is_mobile = false
    form.has_touch = false
    form.navigator_platform = 'MacIntel'
    form.hardware_concurrency = 8
    form.device_memory = 8
    form.color_scheme = 'light'
  } else {
    form.locale = 'zh-CN'
    form.accept_language = 'zh-CN,zh;q=0.9'
    form.timezone = 'Asia/Shanghai'
    form.viewport_width = 1920
    form.viewport_height = 1080
    form.screen_width = 1920
    form.screen_height = 1080
    form.device_scale_factor = 1
    form.is_mobile = false
    form.has_touch = false
    form.navigator_platform = 'Win32'
    form.hardware_concurrency = 8
    form.device_memory = 8
    form.color_scheme = 'light'
  }
  if (value.includes('Chrome')) {
    form.extra_http_headers = {
      ...form.extra_http_headers,
      'Sec-CH-UA-Platform': value.includes('Windows') ? '"Windows"' : value.includes('Macintosh') ? '"macOS"' : '"Linux"',
    }
  }
}

async function fetchData() {
  loading.value = true
  try {
    const [pRes, sRes] = await Promise.all([proxyApi.listBrowserProxies(), proxyApi.getProxySetting()])
    proxies.value = pRes.data
    setting.value = sRes.data
  } catch (e) { ElMessage.error(apiError(e)) } finally { loading.value = false }
}

function open(row?: BrowserProxy) {
  editingId.value = row?.id ?? null
  replacingPassword.value = false
  clearPassword.value = false
  Object.assign(form, empty(), row ? {
    ...row,
    password: '',
  } : {})
  dialog.value = true
}

async function save() {
  if (!form.name.trim()) { ElMessage.warning('请填写客户端名称'); return }
  if (form.proxy_enabled && (!form.host?.trim() || !form.port)) { ElMessage.warning('请填写代理主机和端口'); return }
  if (!!form.viewport_width !== !!form.viewport_height) { ElMessage.warning('视口宽度和高度必须同时填写'); return }
  if (!!form.screen_width !== !!form.screen_height) { ElMessage.warning('屏幕宽度和高度必须同时填写'); return }
  if (form.screen_width && !form.viewport_width) { ElMessage.warning('填写屏幕尺寸时必须同时填写视口尺寸'); return }
  saving.value = true
  try {
    const { password, port, ...meta } = form
    const payload = { ...meta, port: port ?? undefined }
    if (editingId.value) {
      await proxyApi.updateBrowserProxy(editingId.value, {
        ...payload,
        password: clearPassword.value ? '' : replacingPassword.value ? password : undefined,
      })
    } else {
      await proxyApi.createBrowserProxy({ ...payload, password })
    }
    dialog.value = false
    ElMessage.success('客户端配置已保存')
    await fetchData()
  } catch (e) { ElMessage.error(apiError(e)) } finally { saving.value = false }
}

async function remove(row: BrowserProxy) {
  try {
    await ElMessageBox.confirm(`确定删除客户端「${row.name}」？`, '删除客户端', { type: 'warning' })
  } catch { return }
  try { await proxyApi.deleteBrowserProxy(row.id); ElMessage.success('已删除'); await fetchData() }
  catch (e) { ElMessage.error(apiError(e)) }
}

async function toggle(row: BrowserProxy, value: unknown) {
  try { await proxyApi.updateBrowserProxy(row.id, { enabled: Boolean(value) }); await fetchData() }
  catch (e) { ElMessage.error(apiError(e)) }
}

async function saveSetting() {
  if (!setting.value) return
  savingSetting.value = true
  try {
    const res = await proxyApi.updateProxySetting({ enabled: setting.value.enabled, strategy: setting.value.strategy })
    setting.value = res.data
    ElMessage.success('切换策略已保存，下次启动浏览器生效')
  } catch (e) { ElMessage.error(apiError(e)) } finally { savingSetting.value = false }
}

const rowPasswordHint = computed(() => editingId.value ? '密码仅保存在本地数据库，列表不回传明文。' : '')

function strategyHelp() {
  return strategies.find(s => s.value === setting.value?.strategy)?.help ?? ''
}

onMounted(fetchData)
</script>

<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><Guide /></el-icon></span>
        <div>
          <h2 class="wb-page-title">浏览器代理 <span class="proxy-count">{{ proxies.length }}</span></h2>
          <p class="wb-page-subtitle">按轮询或随机策略分配客户端身份；每个客户端可独立选择网络代理或直连。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :icon="Refresh" :loading="loading" @click="fetchData">刷新</el-button>
        <el-button type="primary" @click="open()"><el-icon><Plus /></el-icon> 新增客户端</el-button>
      </div>
    </div>

    <section v-if="setting" class="wb-panel proxy-strategy" :class="{ 'is-enabled': setting.enabled }">
      <div class="proxy-strategy-head">
        <div class="wb-panel__head proxy-strategy-title">
          <div class="proxy-strategy-icon"><el-icon><Setting /></el-icon><span v-if="setting.enabled" class="proxy-pulse" /></div>
          <div>
            <h3 class="proxy-strategy-heading">客户端使用策略 <span class="wb-chip" :class="setting.enabled ? 'is-success' : ''">{{ setting.enabled ? '运行中' : '已暂停' }}</span></h3>
            <p class="wb-hint">已配置 {{ setting.proxy_count }} 套客户端，其中 {{ setting.enabled_count }} 套启用。</p>
          </div>
        </div>
        <div class="proxy-strategy-controls">
          <label class="proxy-switch"><span>启用客户端池</span><el-switch v-model="setting.enabled" aria-label="启用客户端池" /></label>
          <el-radio-group v-model="setting.strategy" size="small">
            <el-radio-button v-for="s in strategies" :key="s.value" :value="s.value">{{ s.label }}</el-radio-button>
          </el-radio-group>
          <el-button type="primary" size="small" :loading="savingSetting" @click="saveSetting">保存策略</el-button>
        </div>
      </div>
      <div class="proxy-strategy-body">
        <div class="proxy-strategy-note"><el-icon><InfoFilled /></el-icon><span>{{ strategyHelp() }}。客户端池关闭或没有启用项时使用浏览器默认配置，对后续启动的浏览器生效。</span></div>
        <el-alert v-if="setting.enabled && setting.enabled_count === 0" type="warning" :closable="false" show-icon title="客户端池内没有已启用的客户端。" />
      </div>
    </section>

    <div class="proxy-overview">
      <div class="proxy-stat"><span class="proxy-stat-icon"><el-icon><Monitor /></el-icon></span><div><strong>{{ proxies.length }}</strong><span>全部客户端</span></div></div>
      <div class="proxy-stat"><span class="proxy-stat-icon is-success"><el-icon><CircleCheckFilled /></el-icon></span><div><strong>{{ enabledProxies }}</strong><span>已启用</span></div></div>
      <div class="proxy-stat"><span class="proxy-stat-icon is-primary"><el-icon><Connection /></el-icon></span><div><strong>{{ proxyCount }}</strong><span>经网络代理</span></div></div>
      <div class="proxy-stat"><span class="proxy-stat-icon is-warning"><el-icon><Link /></el-icon></span><div><strong>{{ proxies.length - proxyCount }}</strong><span>直连</span></div></div>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <el-input v-model="search" class="wb-search" placeholder="搜索客户端名称、主机或备注" clearable :prefix-icon="Search" />
          <el-select v-model="connectionFilter" class="wb-filter" clearable placeholder="网络连接">
            <el-option label="使用网络代理" value="proxy" />
            <el-option label="直连" value="direct" />
          </el-select>
          <el-select v-model="enabledFilter" class="wb-filter" clearable placeholder="启用状态">
            <el-option label="已启用" value="enabled" />
            <el-option label="已停用" value="disabled" />
          </el-select>
        </div>
        <span class="wb-result-count">显示 {{ filteredProxies.length }} / {{ proxies.length }} 个客户端</span>
      </div>
      <div class="wb-panel__body is-flush">
        <el-empty v-if="!loading && !proxies.length" class="proxy-empty" description="还没有客户端配置，用不同代理与浏览器身份隔离采集流量。">
          <el-button type="primary" @click="open()">新增第一个客户端</el-button>
        </el-empty>
        <el-empty v-else-if="!loading && !filteredProxies.length" class="proxy-empty" description="没有匹配的客户端配置。">
          <el-button plain @click="resetFilters">清除筛选</el-button>
        </el-empty>
        <div v-else v-loading="loading" class="proxy-table-scroll">
          <div class="proxy-table">
            <div class="proxy-table-head" aria-hidden="true">
              <span>客户端</span>
              <span>网络连接</span>
              <span>客户端身份</span>
              <span>认证与备注</span>
              <span>启用</span>
              <span>操作</span>
            </div>
            <article v-for="row in pagedProxies" :key="row.id" class="proxy-row" :class="{ 'is-disabled': !row.enabled }">
              <div class="proxy-col proxy-main">
                <span class="proxy-avatar" :class="row.proxy_enabled ? 'is-proxy' : 'is-direct'"><el-icon><Monitor /></el-icon></span>
                <div class="wb-stack">
                  <strong class="wb-ellipsis" :title="row.name">{{ row.name }}</strong>
                  <span class="proxy-meta">窗口 · {{ windowModes[row.window_mode] }} · 更新 {{ formatDateTime(row.updated_at) }}</span>
                </div>
              </div>
              <div class="proxy-col proxy-connection">
                <span class="wb-chip" :class="connectionClass(row)">
                  <i class="wb-dot" />
                  {{ row.proxy_enabled ? row.protocol.toUpperCase() : '直连' }}
                </span>
                <span v-if="row.proxy_enabled" class="wb-ellipsis proxy-host wb-mono" :title="`${row.host}:${row.port}`">{{ row.host }}:{{ row.port }}</span>
                <span v-else class="wb-small wb-muted">不经过网络代理</span>
              </div>
              <div class="proxy-col proxy-identity">
                <span class="wb-ellipsis proxy-identity-main" :title="identityLabel(row)">{{ identityLabel(row) }}</span>
                <span class="proxy-meta">{{ row.user_agent ? 'UA 已配置' : 'UA 浏览器默认' }}{{ row.accept_language ? ` · ${row.accept_language}` : '' }}</span>
              </div>
              <div class="proxy-col proxy-auth">
                <template v-if="row.proxy_enabled">
                  <span v-if="row.username" class="wb-chip"><el-icon><Lock /></el-icon>{{ row.username }}{{ row.has_password ? ' · ••••' : ' · 无密码' }}</span>
                  <span v-else class="wb-chip">无认证</span>
                </template>
                <span v-else class="wb-faint">—</span>
                <span class="wb-ellipsis wb-small wb-muted" :title="row.remark">{{ row.remark || '暂无备注' }}</span>
              </div>
              <div class="proxy-col proxy-switch">
                <el-switch :model-value="row.enabled" :aria-label="`启用客户端 ${row.name}`" @change="(v: unknown) => toggle(row, v)" />
              </div>
              <div class="proxy-col proxy-actions">
                <el-button size="small" @click="open(row)">编辑</el-button>
                <el-button size="small" type="danger" plain @click="remove(row)">删除</el-button>
              </div>
            </article>
          </div>
        </div>
      </div>
      <div class="wb-panel__foot">
        <span class="wb-panel__hint">直连客户端仍保留浏览器身份设置，并参与客户端池的轮询或随机选择。</span>
        <el-pagination
          v-if="filteredProxies.length > pageSize"
          v-model:current-page="page"
          :page-size="pageSize"
          :total="filteredProxies.length"
          layout="prev, pager, next"
          background
          small
        />
      </div>
    </div>

    <el-dialog v-model="dialog" :title="editingId ? '编辑浏览器客户端' : '新增浏览器客户端'" width="min(780px, 94vw)" top="5vh">
      <el-form label-position="top" class="proxy-form">
        <div class="proxy-form-section">
          <div class="proxy-form-section-title"><span class="proxy-form-step">1</span>基础配置</div>
          <div class="form-grid">
            <el-form-item label="客户端名称" required>
              <el-input v-model="form.name" maxlength="255" placeholder="例如：桌面客户端 A" />
            </el-form-item>
            <el-form-item label="浏览器窗口模式">
              <el-select v-model="form.window_mode" style="width: 100%">
                <el-option v-for="(label, mode) in windowModes" :key="mode" :label="label" :value="mode" />
              </el-select>
            </el-form-item>
          </div>
          <div class="wb-hint">场景默认在录制时显示窗口，其他场景无头运行。窗口显示在运行采织后端的电脑上。</div>
        </div>

        <div class="proxy-form-section">
          <div class="proxy-form-section-title"><span class="proxy-form-step">2</span>网络代理</div>
          <div class="proxy-network-switch">
            <div>
              <strong>启用网络代理</strong>
              <span class="wb-hint">{{ form.proxy_enabled ? '此客户端通过下方代理配置访问网络。' : '此客户端直连，仍使用下方客户端身份设置。' }}</span>
            </div>
            <el-switch v-model="form.proxy_enabled" aria-label="启用网络代理" />
          </div>
          <div v-if="form.proxy_enabled" class="form-grid proxy-grid">
            <el-form-item label="协议" required>
              <el-select v-model="form.protocol" style="width: 100%">
                <el-option v-for="p in protocols" :key="p.value" :label="p.label" :value="p.value" />
              </el-select>
            </el-form-item>
            <el-form-item label="主机" required>
              <el-input v-model="form.host" placeholder="proxy.example.com 或 127.0.0.1" />
            </el-form-item>
            <el-form-item label="端口" required>
              <el-input-number v-model="form.port" :min="1" :max="65535" controls-position="right" style="width: 100%" />
            </el-form-item>
            <el-form-item label="认证用户名">
              <el-input v-model="form.username" placeholder="可选" />
            </el-form-item>
            <el-form-item label="认证密码" class="span-2">
              <template v-if="editingId">
                <div class="proxy-password-options">
                  <el-checkbox v-model="replacingPassword" :disabled="clearPassword">替换原密码</el-checkbox>
                  <el-checkbox v-model="clearPassword">清空原密码</el-checkbox>
                  <span class="wb-small wb-muted">{{ rowPasswordHint }}</span>
                </div>
                <el-input v-if="!clearPassword" v-model="form.password" type="password" show-password :disabled="!replacingPassword" placeholder="保持原密码，无需重新填写" />
              </template>
              <el-input v-else v-model="form.password" type="password" show-password placeholder="可选" />
            </el-form-item>
          </div>
        </div>

        <div class="proxy-form-section">
          <div class="proxy-form-section-title"><span class="proxy-form-step">3</span>客户端身份</div>
          <div class="wb-alert-inline">
            <el-icon><InfoFilled /></el-icon>
            <span>留空即使用浏览器默认值。建议 UA、语言、时区、视口相互匹配，并与代理地区一致。</span>
          </div>
          <el-form-item label="快速生成常见设备身份" class="preset-field">
            <el-select placeholder="选择模板后仍可微调" style="width: 240px" @change="applyUaPreset">
              <el-option v-for="preset in uaPresets" :key="preset.label" :label="preset.label" :value="preset.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="User-Agent">
            <el-input v-model="form.user_agent" type="textarea" :rows="2" maxlength="1024" placeholder="留空使用浏览器默认 UA" />
          </el-form-item>
          <div class="form-grid">
            <el-form-item label="Accept-Language"><el-input v-model="form.accept_language" placeholder="zh-CN,zh;q=0.9" /></el-form-item>
            <el-form-item label="Locale"><el-input v-model="form.locale" placeholder="zh-CN" /></el-form-item>
            <el-form-item label="时区（IANA）"><el-input v-model="form.timezone" placeholder="Asia/Shanghai" /></el-form-item>
            <el-form-item label="navigator.platform"><el-input v-model="form.navigator_platform" placeholder="Win32 / MacIntel / iPhone" /></el-form-item>
            <el-form-item label="视口宽度 × 高度"><div class="inline-fields"><el-input-number v-model="form.viewport_width" :min="0" :max="16384" controls-position="right" /><span>×</span><el-input-number v-model="form.viewport_height" :min="0" :max="16384" controls-position="right" /></div></el-form-item>
            <el-form-item label="屏幕宽度 × 高度"><div class="inline-fields"><el-input-number v-model="form.screen_width" :min="0" :max="16384" controls-position="right" /><span>×</span><el-input-number v-model="form.screen_height" :min="0" :max="16384" controls-position="right" /></div></el-form-item>
            <el-form-item label="设备像素比 DPR"><el-input-number v-model="form.device_scale_factor" :min="0" :max="5" :step="0.1" controls-position="right" style="width: 100%" /></el-form-item>
            <el-form-item label="CPU 核心数"><el-input-number v-model="form.hardware_concurrency" :min="0" :max="256" controls-position="right" style="width: 100%" /></el-form-item>
            <el-form-item label="设备内存（GB）"><el-input-number v-model="form.device_memory" :min="0" :max="1024" :step="1" controls-position="right" style="width: 100%" /></el-form-item>
            <el-form-item label="设备能力"><div class="switch-line"><el-checkbox v-model="form.is_mobile">移动端</el-checkbox><el-checkbox v-model="form.has_touch">触摸屏</el-checkbox></div></el-form-item>
            <el-form-item label="配色偏好"><el-select v-model="form.color_scheme" style="width: 100%"><el-option label="浅色" value="light" /><el-option label="深色" value="dark" /><el-option label="跟随系统" value="no-preference" /></el-select></el-form-item>
          </div>
          <el-form-item label="附加 HTTP 请求头（每行一个，格式 Header=Value）">
            <el-input :model-value="headerText" type="textarea" :rows="2" placeholder="例如：&#10;DNT=1" @update:model-value="setHeaderText" />
            <div class="wb-hint">脚本/全局 Header 中同名项优先，不会被这里的值覆盖。</div>
          </el-form-item>
          <div class="identity-preview"><el-icon><UserFilled /></el-icon><span>当前身份：{{ identitySummary }}</span></div>
          <el-form-item label="备注"><el-input v-model="form.remark" type="textarea" :rows="2" placeholder="可选" /></el-form-item>
          <el-form-item label="启用客户端"><el-switch v-model="form.enabled" aria-label="启用客户端" /></el-form-item>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.proxy-count { display:inline-flex; margin-left:6px; padding:1px 8px; border-radius:999px; background:#e7f3f1; color:#138575; font-size:11px; vertical-align:middle; }
.proxy-strategy.is-enabled { border-color:#bfe4dc; box-shadow:0 6px 20px rgba(19,133,117,.09); }
.proxy-strategy-head { display:flex; align-items:center; justify-content:space-between; gap:14px; flex-wrap:wrap; padding:16px 18px; }
.proxy-strategy .proxy-strategy-title { border:0; padding:0; background:none; flex:0 1 auto; min-width:240px; margin-right:auto; }
.proxy-strategy-icon { position:relative; width:40px; height:40px; border-radius:12px; display:inline-flex; align-items:center; justify-content:center; flex-shrink:0; background:linear-gradient(145deg,#e7f3f1,#d0e7e3); color:#138575; font-size:18px; }
.proxy-pulse { position:absolute; right:-2px; top:-2px; width:10px; height:10px; border-radius:50%; background:#2fc38a; border:2px solid #fff; }
.proxy-strategy-heading { display:flex; align-items:center; gap:8px; margin:0; color:#173f36; font-size:14px; font-weight:600; }
.proxy-strategy-heading .wb-chip { font-size:10px; padding:1px 7px; }
.proxy-strategy-controls { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.proxy-switch { display:inline-flex; align-items:center; gap:7px; color:#5f7971; font-size:12px; white-space:nowrap; }
.proxy-strategy-body { padding:0 18px 15px 72px; display:flex; flex-direction:column; gap:8px; }
.proxy-strategy-note { display:flex; align-items:flex-start; gap:6px; color:#81958f; font-size:11px; line-height:1.65; }
.proxy-strategy-note .el-icon { margin-top:2px; color:#9eb1ac; flex-shrink:0; }
.proxy-overview { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; }
.proxy-stat { display:flex; align-items:center; gap:11px; padding:12px 14px; border:1px solid #e3eeeb; border-radius:14px; background:#fff; box-shadow:0 2px 10px rgba(23,58,50,.04); min-width:0; }
.proxy-stat-icon { width:34px; height:34px; border-radius:10px; display:inline-flex; align-items:center; justify-content:center; flex-shrink:0; background:#e7f3f1; color:#138575; }
.proxy-stat-icon.is-success { background:#e6f5ef; color:#138575; }
.proxy-stat-icon.is-primary { background:#e7f3f1; color:#138575; }
.proxy-stat-icon.is-warning { background:#fdf3e1; color:#a56d13; }
.proxy-stat div { display:flex; flex-direction:column; gap:1px; min-width:0; }
.proxy-stat strong { color:#173f36; font-size:18px; font-weight:700; line-height:1.25; }
.proxy-stat span:last-child { color:#8ca09a; font-size:11px; white-space:nowrap; }
.proxy-empty { padding:42px 16px; }
.proxy-table-scroll { overflow-x:auto; scrollbar-width:thin; scrollbar-color:#c9dcd7 transparent; }
.proxy-table { min-width:1030px; }
.proxy-table-head,.proxy-row { display:grid; grid-template-columns:minmax(190px,1.2fr) minmax(190px,1.1fr) minmax(180px,1.2fr) minmax(150px,.9fr) 76px 142px; align-items:center; gap:14px; padding:0 16px; }
.proxy-table-head { padding-top:9px; padding-bottom:9px; border-bottom:1px solid #edf4f2; background:#f7faf9; color:#95a39f; font-size:11px; }
.proxy-row { padding-top:12px; padding-bottom:12px; border-bottom:1px solid #eef5f3; transition:background-color .16s ease; }
.proxy-row:last-child { border-bottom:none; }
.proxy-row:hover { background:#fbfdfc; }
.proxy-row.is-disabled { opacity:.68; background:#fafcfb; }
.proxy-col { min-width:0; display:flex; flex-direction:column; align-items:flex-start; gap:4px; }
.proxy-main { flex-direction:row; align-items:center; gap:9px; }
.proxy-main strong { color:#173f36; font-size:12px; font-weight:600; }
.proxy-avatar { width:32px; height:32px; border-radius:10px; flex-shrink:0; display:inline-flex; align-items:center; justify-content:center; background:#e7f3f1; color:#138575; }
.proxy-avatar.is-direct { background:#e6f5ef; color:#0e7661; }
.proxy-meta { font-size:10px; color:#98aaa4; white-space:nowrap; }
.proxy-host { max-width:100%; font-size:11px; color:#526c64; }
.proxy-identity-main { max-width:100%; font-size:11px; font-weight:600; color:#405a53; }
.proxy-auth .wb-chip { font-size:10px; padding:1px 7px; }
.proxy-switch { align-items:center; }
.proxy-actions { flex-direction:row; justify-content:flex-end; align-items:center; gap:5px; }
.proxy-actions .el-button { margin-left:0; border-radius:8px; padding:5px 8px; }
.form-grid { display:grid; grid-template-columns:1fr 1fr; gap:0 16px; }
.proxy-form { display:flex; flex-direction:column; gap:18px; }
.proxy-form-section { padding-bottom:16px; border-bottom:1px dashed #e3eeeb; }
.proxy-form-section:last-child { border-bottom:0; padding-bottom:0; }
.proxy-form-section-title { display:flex; align-items:center; gap:7px; margin-bottom:12px; color:#173f36; font-size:13px; font-weight:600; }
.proxy-form-step { width:20px; height:20px; border-radius:7px; display:inline-flex; align-items:center; justify-content:center; background:#e7f3f1; color:#138575; font-size:11px; font-weight:700; }
.proxy-network-switch { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:10px 12px; margin-bottom:12px; border:1px solid #e1efeb; border-radius:11px; background:#f7fbfa; }
.proxy-network-switch > div { display:flex; flex-direction:column; gap:2px; }
.proxy-network-switch strong { color:#274c43; font-size:12px; font-weight:600; }
.proxy-grid .span-2 { grid-column:1/-1; }
.proxy-password-options { display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:7px; }
.wb-alert-inline { display:flex; align-items:flex-start; gap:6px; padding:9px 11px; margin-bottom:12px; border-radius:10px; background:#f4f9f8; border:1px solid #e1efeb; color:#6c847c; font-size:11px; line-height:1.65; }
.wb-alert-inline .el-icon { margin-top:2px; color:#138575; flex-shrink:0; }
.preset-field { margin-bottom:12px; }
.inline-fields { display:flex; align-items:center; gap:7px; width:100%; }
.inline-fields :deep(.el-input-number) { width:calc(50% - 10px); }
.switch-line { display:flex; align-items:center; min-height:32px; gap:4px; }
.identity-preview { display:flex; align-items:center; gap:7px; margin:0 0 14px; padding:9px 12px; border-radius:10px; background:#edf7f5; border:1px solid #d6e9e4; color:#3f675d; font-size:12px; }
.identity-preview .el-icon { color:#138575; }
@media(max-width:900px) { .proxy-overview { grid-template-columns:repeat(2,minmax(0,1fr)); } .proxy-strategy-body { padding-left:18px; } }
@media(max-width:700px) { .form-grid { grid-template-columns:1fr; } .proxy-strategy-controls { width:100%; } }

</style>
