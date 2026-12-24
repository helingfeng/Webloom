<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Aim,
  ArrowLeft,
  ArrowRight,
  CircleCheckFilled,
  CircleCloseFilled,
  Connection,
  Delete,
  EditPen,
  Key,
  Link,
  Loading,
  Lock,
  MagicStick,
  Plus,
  Refresh,
  Search,
  Stopwatch,
  Timer,
  UserFilled,
  VideoCamera,
  WarningFilled,
  ZoomIn,
  ZoomOut,
} from '@element-plus/icons-vue'
import * as bindingApi from '@/api/accountBindings'
import { apiError } from '@/utils/apiError'
import { formatDateTime, formatDuration } from '@/utils/format'
import type { BindingInputPayload } from '@/api/accountBindings'
import type { AccountBinding, BindingSession, BindPlatform, ProbeSetting } from '@/types/accountBinding'
import douyinCreatorIcon from '@/assets/platforms/douyin-creator.svg'
import douyinIcon from '@/assets/platforms/douyin.svg'
import xiaohongshuIcon from '@/assets/platforms/xiaohongshu.svg'
import bilibiliIcon from '@/assets/platforms/bilibili.svg'
import weixinChannelsIcon from '@/assets/platforms/weixin-channels.svg'

const platformIcons: Record<string, string> = {
  douyin_creator: douyinCreatorIcon,
  douyin: douyinIcon,
  xiaohongshu_creator: xiaohongshuIcon,
  bilibili_creator: bilibiliIcon,
  weixin_channels: weixinChannelsIcon,
}

const platformThemes: Record<string, { accent: string; soft: string }> = {
  douyin_creator: { accent: '#22d3ee', soft: '#e6f7fb' },
  douyin: { accent: '#fe2c55', soft: '#ffe9ee' },
  xiaohongshu_creator: { accent: '#ff4158', soft: '#ffe9ec' },
  bilibili_creator: { accent: '#16c9f0', soft: '#e5f7fd' },
  weixin_channels: { accent: '#20d47e', soft: '#e4f8ee' },
}

const platforms = ref<BindPlatform[]>([])
const bindings = ref<AccountBinding[]>([])
const loading = ref(false)
const dialog = ref(false)
const currentPlatform = ref<BindPlatform | null>(null)
const session = ref<BindingSession | null>(null)
const frameUrl = ref('')
const starting = ref(false)
let pollTimer: ReturnType<typeof setInterval> | null = null
let frameTimer: ReturnType<typeof setInterval> | null = null
let frameLoading = false
let highlightTimer: ReturnType<typeof setTimeout> | null = null
const stageEl = ref<HTMLDivElement | null>(null)
const frameEl = ref<HTMLImageElement | null>(null)
const zoom = ref(100)
const typingText = ref('')
const dragging = ref(false)
const movePos = ref<{ x: number; y: number } | null>(null)
const probeSetting = ref<ProbeSetting | null>(null)
const probeMinutes = ref(5)
const savingProbe = ref(false)
const probingId = ref<number | null>(null)
const probingAll = ref(false)
const rebindTarget = ref<AccountBinding | null>(null)
const confirming = ref(false)
const accountId = ref('')
const accountName = ref('')
const recentlyBoundId = ref<number | null>(null)
const bindingSearch = ref('')
const platformFilter = ref('')
const statusFilter = ref('')
const enabledFilter = ref('')
const accountPage = ref(1)
const accountPageSize = 8
const now = ref(Date.now())
let durationTicker: ReturnType<typeof setInterval> | null = null
let inputChain: Promise<void> = Promise.resolve()

const filteredBindings = computed(() => {
  const query = bindingSearch.value.trim().toLowerCase()
  return bindings.value
    .filter((binding) => {
      if (platformFilter.value && binding.platform !== platformFilter.value) return false
      if (statusFilter.value === 'idle' && binding.last_probe_status) return false
      if (statusFilter.value && statusFilter.value !== 'idle' && binding.last_probe_status !== statusFilter.value) return false
      if (enabledFilter.value === 'enabled' && !binding.enabled) return false
      if (enabledFilter.value === 'disabled' && binding.enabled) return false
      if (!query) return true
      const haystack = [accountLabel(binding), binding.account_id ?? '', binding.platform_name, binding.domain].join(' ').toLowerCase()
      return haystack.includes(query)
    })
    .slice()
    .sort((a, b) => b.id - a.id)
})
const pagedBindings = computed(() => {
  const start = (accountPage.value - 1) * accountPageSize
  return filteredBindings.value.slice(start, start + accountPageSize)
})
const bindingsByPlatform = computed(() => {
  const map = new Map<string, AccountBinding[]>()
  for (const binding of bindings.value) {
    const rows = map.get(binding.platform) ?? []
    rows.push(binding)
    map.set(binding.platform, rows)
  }
  return map
})
const countsByPlatform = computed(() => {
  const counts = new Map<string, number>()
  for (const [key, rows] of bindingsByPlatform.value) counts.set(key, rows.length)
  return counts
})
const activeCount = computed(() => bindings.value.filter(b => b.enabled).length)
const healthyCount = computed(() => bindings.value.filter(b => b.last_probe_status === 'ok').length)
const invalidCount = computed(() => bindings.value.filter(b => b.last_probe_status === 'invalid').length)
const activeSession = computed(() => session.value?.status === 'waiting' || session.value?.status === 'confirming')
const dialogTitle = computed(() => currentPlatform.value
  ? `${rebindTarget.value ? '重新绑定' : '新增账号'} · ${currentPlatform.value.name}`
  : '绑定账号')
const sessionStep = computed(() => {
  const status = session.value?.status
  if (status === 'confirming') return 2
  if (status === 'success') return 3
  if (status === 'failed' || status === 'cancelled') return 0
  return 1
})
const confirmPlatform = computed(() => {
  const key = session.value?.platform ?? currentPlatform.value?.key ?? ''
  return platforms.value.find(p => p.key === key) ?? currentPlatform.value
})

watch([bindingSearch, platformFilter, statusFilter, enabledFilter], () => {
  accountPage.value = 1
})
watch(() => filteredBindings.value.length, (length) => {
  const maxPage = Math.max(1, Math.ceil(length / accountPageSize))
  if (accountPage.value > maxPage) accountPage.value = maxPage
})

function platformIcon(key: string) {
  return platformIcons[key] ?? ''
}
function platformTheme(key: string) {
  return platformThemes[key] ?? { accent: '#138575', soft: '#e7f3f1' }
}
function platformStyle(key: string) {
  const theme = platformTheme(key)
  return { '--platform-accent': theme.accent, '--platform-soft': theme.soft }
}
function platformName(key: string) {
  return platforms.value.find(p => p.key === key)?.name ?? bindings.value.find(b => b.platform === key)?.platform_name ?? key
}
function accountLabel(binding: AccountBinding) {
  return binding.account_name || binding.account_id || `账号 #${binding.id}`
}
function accountInitial(binding: AccountBinding) {
  return accountLabel(binding).trim().slice(0, 1).toUpperCase() || 'A'
}

async function fetchData(silent = false) {
  if (!silent) loading.value = true
  try {
    const [pRes, bRes, sRes] = await Promise.all([bindingApi.listBindPlatforms(), bindingApi.listAccountBindings(), bindingApi.getProbeSettings()])
    platforms.value = pRes.data
    bindings.value = bRes.data
    if (!probeSetting.value) probeMinutes.value = Math.max(1, Math.round(sRes.data.interval_seconds / 60))
    probeSetting.value = sRes.data
  } catch (e) { ElMessage.error(apiError(e)) } finally { loading.value = false }
}

function stopTimers() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null }
  if (frameTimer) { clearInterval(frameTimer); frameTimer = null }
  frameUrl.value = ''
  frameLoading = false
}

function resetSession() {
  stopTimers()
  session.value = null
  accountId.value = ''
  accountName.value = ''
  typingText.value = ''
  movePos.value = null
}

function openBind(platform: BindPlatform, target: AccountBinding | null = null) {
  resetSession()
  currentPlatform.value = platform
  rebindTarget.value = target
  dialog.value = true
  startSession()
}

async function startSession() {
  const platform = currentPlatform.value
  if (!platform) return
  starting.value = true
  try {
    const res = await bindingApi.startBindingSession(platform.key, rebindTarget.value?.id)
    if (!dialog.value) {
      await bindingApi.cancelBindingSession(res.data.session_id)
      return
    }
    session.value = res.data
    pollTimer = setInterval(pollSession, 1500)
    frameTimer = setInterval(fetchFrame, 500)
    fetchFrame()
  } catch (e) { ElMessage.error(apiError(e)) } finally { starting.value = false }
}

async function pollSession() {
  const id = session.value?.session_id
  if (!id) return
  try {
    const res = await bindingApi.getBindingSession(id)
    await applySession(res.data)
  } catch (e) { console.error(e) }
}

function highlightBinding(id: number | null | undefined) {
  if (highlightTimer) { clearTimeout(highlightTimer); highlightTimer = null }
  recentlyBoundId.value = id ?? null
  if (recentlyBoundId.value != null) {
    highlightTimer = setTimeout(() => { recentlyBoundId.value = null; highlightTimer = null }, 2600)
  }
}

async function revealBinding(id: number | null | undefined) {
  if (id == null) return
  bindingSearch.value = ''
  platformFilter.value = ''
  statusFilter.value = ''
  enabledFilter.value = ''
  await nextTick()
  const index = filteredBindings.value.findIndex(binding => binding.id === id)
  accountPage.value = index >= 0 ? Math.floor(index / accountPageSize) + 1 : 1
  highlightBinding(id)
}

function resetAccountFilters() {
  bindingSearch.value = ''
  platformFilter.value = ''
  statusFilter.value = ''
  enabledFilter.value = ''
  accountPage.value = 1
}

async function applySession(result: BindingSession) {
  if (result.session_id !== session.value?.session_id) return
  const previousStatus = session.value.status
  if (previousStatus === 'success' || previousStatus === 'failed' || previousStatus === 'cancelled') return
  if (previousStatus === 'confirming' && result.status === 'waiting') return
  session.value = result
  if (result.status === 'confirming' && previousStatus !== 'confirming') {
    accountId.value = result.account_id ?? ''
    accountName.value = result.account_name || rebindTarget.value?.account_name || ''
  } else if (result.status === 'success') {
    stopTimers()
    ElMessage.success(result.binding ? `「${accountLabel(result.binding)}」绑定成功` : '账号绑定成功')
    dialog.value = false
    await fetchData(true)
    await revealBinding(result.binding?.id)
  } else if (result.status === 'failed' || result.status === 'cancelled') {
    stopTimers()
    if (result.error) ElMessage.error(result.error)
  }
}

async function confirmBinding() {
  if (session.value?.status !== 'confirming' || confirming.value) return
  if (!accountId.value.trim() || !accountName.value.trim()) {
    ElMessage.warning('请填写平台账号 ID 和账号名称')
    return
  }
  confirming.value = true
  try {
    const res = await bindingApi.confirmBindingSession(session.value.session_id, accountId.value.trim(), accountName.value.trim())
    await applySession(res.data)
  } catch (e) { ElMessage.error(apiError(e)) } finally { confirming.value = false }
}

function fetchFrame() {
  const id = session.value?.session_id
  if (!id || session.value?.status !== 'waiting' || frameLoading) return
  frameLoading = true
  fetch(`/api/account-bindings/binding-sessions/${id}/frame?t=${Date.now()}`)
    .then(async (res) => {
      if (!res.ok) return
      const blob = await res.blob()
      if (frameUrl.value) URL.revokeObjectURL(frameUrl.value)
      frameUrl.value = URL.createObjectURL(blob)
    })
    .catch(() => {})
    .finally(() => { frameLoading = false })
}

/** 页面坐标换算：以图片实际显示区域为准（含缩放后偏移），换算回页面 CSS 像素 */
function toViewport(clientX: number, clientY: number) {
  const el = frameEl.value
  const sessionInfo = session.value
  if (!el || !sessionInfo) return null
  const rect = el.getBoundingClientRect()
  const x = ((clientX - rect.left) / rect.width) * sessionInfo.viewport_width
  const y = ((clientY - rect.top) / rect.height) * sessionInfo.viewport_height
  if (x < 0 || y < 0 || x > sessionInfo.viewport_width || y > sessionInfo.viewport_height) return null
  return { x: Math.round(x), y: Math.round(y) }
}

function sendInput(payload: BindingInputPayload) {
  const id = session.value?.session_id
  if (!id) return
  // 串行队列：保证点击/按下/拖动/抬起顺序不乱，且不丢移动事件
  inputChain = inputChain.then(async () => {
    if (!session.value || session.value.session_id !== id || session.value.status !== 'waiting') return
    try {
      const res = await bindingApi.sendBindingSessionInput(id, payload)
      if (session.value?.session_id === id) {
        await applySession(res.data)
      }
    } catch (e) {
      ElMessage.warning(apiError(e))
    } finally {
      setTimeout(fetchFrame, 100)
    }
  })
}

function onMouseDown(ev: MouseEvent) {
  const pos = toViewport(ev.clientX, ev.clientY)
  if (!pos) return
  dragging.value = true
  stageEl.value?.focus()
  sendInput({ type: 'down', x: pos.x, y: pos.y, button: ev.button === 2 ? 'right' : 'left' })
}

function onMouseUp(ev: MouseEvent) {
  if (!dragging.value) return
  dragging.value = false
  sendInput({ type: 'up', button: ev.button === 2 ? 'right' : 'left' })
}

// 鼠标移动（含按住拖拽）：拖动时逐点转发，悬停时节流转发，供滑块/人机校验拖拽使用
let lastMoveAt = 0
function onMouseMove(ev: MouseEvent) {
  const pos = toViewport(ev.clientX, ev.clientY)
  if (!pos) return
  movePos.value = pos
  const now = Date.now()
  if (!dragging.value && now - lastMoveAt < 60) return
  lastMoveAt = now
  sendInput({ type: 'move', x: pos.x, y: pos.y })
}

function onWheel(ev: WheelEvent) {
  ev.preventDefault()
  sendInput({ type: 'wheel', deltaX: ev.deltaX, deltaY: ev.deltaY })
}

function sendTyping() {
  const text = typingText.value
  typingText.value = ''
  if (text) sendInput({ type: 'type', text })
}

function onStageKeydown(ev: KeyboardEvent) {
  // 输入框聚焦时由 input 处理文本；画面聚焦时转发常用导航/功能键
  if (ev.key === 'Enter' || ev.key === 'Escape' || ev.key === 'Backspace' || ev.key === 'Tab' || ev.key.startsWith('Arrow') || ev.key === 'PageDown' || ev.key === 'PageUp') {
    ev.preventDefault()
    sendInput({ type: 'key', key: ev.key })
  }
}

async function cancelSession() {
  const id = session.value?.session_id
  if (id && activeSession.value) {
    try { await bindingApi.cancelBindingSession(id) } catch (e) { console.error(e) }
  }
  resetSession()
  dialog.value = false
}

async function toggle(row: AccountBinding, value: unknown) {
  try {
    await bindingApi.updateAccountBinding(row.id, Boolean(value))
    await fetchData(true)
  } catch (e) { ElMessage.error(apiError(e)) }
}

async function toggleBindingProbe(row: AccountBinding, value: unknown) {
  try {
    await bindingApi.updateBindingProbe(row.id, Boolean(value))
    await fetchData(true)
  } catch (e) { ElMessage.error(apiError(e)) }
}

async function saveProbeSetting() {
  const setting = probeSetting.value
  if (!setting) return
  savingProbe.value = true
  try {
    const res = await bindingApi.updateProbeSettings({ enabled: setting.enabled, interval_seconds: probeMinutes.value * 60 })
    probeSetting.value = res.data
    probeMinutes.value = Math.max(1, Math.round(res.data.interval_seconds / 60))
    ElMessage.success('探针设置已保存')
  } catch (e) { ElMessage.error(apiError(e)) } finally { savingProbe.value = false }
}

async function probeOne(row: AccountBinding) {
  probingId.value = row.id
  try {
    const res = await bindingApi.probeBindingNow(row.id)
    await fetchData(true)
    const status = res.data.last_probe_status
    if (status === 'ok') ElMessage.success(`${row.platform_name} 登录态有效，已刷新会话`)
    else if (status === 'invalid') ElMessage.warning(`${row.platform_name} 登录态已失效，请重新绑定`)
    else ElMessage.error(res.data.last_probe_error || '探针执行失败')
  } catch (e) { ElMessage.error(apiError(e)) } finally { probingId.value = null }
}

async function probeAll() {
  probingAll.value = true
  try {
    const res = await bindingApi.probeAllNow()
    bindings.value = res.data
    const invalid = res.data.filter(b => b.last_probe_status === 'invalid').length
    ElMessage.success(invalid ? `探测完成，${invalid} 个账号登录态已失效，请重新绑定` : '探测完成，登录态均有效')
  } catch (e) { ElMessage.error(apiError(e)) } finally { probingAll.value = false }
}

function probeStatusText(row: AccountBinding) {
  if (!row.last_probe_at) return '未探测'
  if (row.last_probe_status === 'ok') return '登录态有效'
  if (row.last_probe_status === 'invalid') return '登录态已失效'
  if (row.last_probe_status === 'error') return '访问失败'
  return '未探测'
}

function probeStatusClass(row: AccountBinding) {
  if (row.last_probe_status === 'ok') return 'is-ok'
  if (row.last_probe_status === 'invalid') return 'is-invalid'
  if (row.last_probe_status === 'error') return 'is-error'
  return 'is-idle'
}

function loginStartedAt(row: AccountBinding) {
  return row.session_started_at || row.created_at
}

function loginDurationText(row: AccountBinding) {
  return formatDuration(loginStartedAt(row), now.value)
}

function loginDurationExact(row: AccountBinding) {
  return `本次登录开始于 ${formatDateTime(loginStartedAt(row))}`
}

function loginDurationClass(row: AccountBinding) {
  if (row.last_probe_status === 'invalid') return 'is-invalid'
  if (row.last_probe_status === 'ok') return 'is-ok'
  return ''
}

function refreshNow() {
  now.value = Date.now()
}

async function remove(row: AccountBinding) {
  try {
    await ElMessageBox.confirm(`确定解绑「${row.platform_name} · ${accountLabel(row)}」？`, '解绑账号', { type: 'warning' })
  } catch { return }
  try { await bindingApi.deleteAccountBinding(row.id); ElMessage.success('已解绑'); await fetchData(true) }
  catch (e) { ElMessage.error(apiError(e)) }
}

function handleClosed() {
  if (activeSession.value && session.value) {
    const id = session.value.session_id
    bindingApi.cancelBindingSession(id).catch(() => {})
  }
  resetSession()
}

onMounted(() => {
  durationTicker = setInterval(refreshNow, 60_000)
  fetchData()
})
onBeforeUnmount(() => {
  stopTimers()
  if (durationTicker) { clearInterval(durationTicker); durationTicker = null }
  if (highlightTimer) { clearTimeout(highlightTimer); highlightTimer = null }
  if (activeSession.value && session.value) bindingApi.cancelBindingSession(session.value.session_id).catch(() => {})
})
</script>

<template>
  <div class="bindings-page">
    <!-- 顶部概览 -->
    <section class="hero">
      <div class="hero-glow hero-glow-a" aria-hidden="true" />
      <div class="hero-glow hero-glow-b" aria-hidden="true" />
      <div class="hero-main">
        <div class="hero-badge">
          <el-icon :size="26"><UserFilled /></el-icon>
        </div>
        <div>
          <h2>账号绑定</h2>
          <p>扫码授权媒体平台账号，登录态自动识别并保存，供采集脚本与探索会话按域名注入。</p>
        </div>
      </div>
      <div class="hero-side">
        <div class="hero-stats">
          <div class="stat-pill">
            <span class="stat-value">{{ bindings.length }}</span>
            <span class="stat-label">已绑定账号</span>
          </div>
          <div class="stat-pill is-ok">
            <span class="stat-value">{{ healthyCount }}</span>
            <span class="stat-label">登录态有效</span>
          </div>
          <div class="stat-pill" :class="{ 'is-danger': invalidCount > 0 }">
            <span class="stat-value">{{ invalidCount }}</span>
            <span class="stat-label">需重新绑定</span>
          </div>
        </div>
        <el-button class="refresh-btn" @click="$router.push({ path: '/media/accounts', query: { add_public: 'douyin' } })">添加公开账号</el-button>
        <el-button class="refresh-btn" :icon="Refresh" :loading="loading" @click="fetchData()">刷新</el-button>
      </div>
    </section>

    <!-- 探针保活 -->
    <section v-if="probeSetting" class="probe-panel" :class="{ 'is-enabled': probeSetting.enabled }">
      <div class="probe-head">
        <div class="probe-icon">
          <el-icon :size="20"><Timer /></el-icon>
          <span v-if="probeSetting.enabled" class="pulse-dot" aria-hidden="true" />
        </div>
        <div class="probe-copy">
          <div class="probe-title">
            登录态探针保活
            <span class="probe-state" :class="probeSetting.enabled ? 'is-on' : 'is-off'">
              {{ probeSetting.enabled ? '运行中' : '已暂停' }}
            </span>
          </div>
          <div class="probe-desc">定时以已保存的登录态访问平台页面并刷新会话，降低账号失效概率（默认每 5 分钟一次）。</div>
        </div>
        <div class="probe-actions">
          <span class="probe-label">自动探针</span>
          <el-switch v-model="probeSetting.enabled" aria-label="自动探针" />
        </div>
      </div>
      <div class="probe-body">
        <div class="probe-interval">
          <el-icon class="muted-icon"><Stopwatch /></el-icon>
          <span class="probe-label">探测间隔</span>
          <el-input-number v-model="probeMinutes" :min="1" :max="1440" :step="1" controls-position="right" style="width: 130px" />
          <span class="probe-unit">分钟 / 次</span>
          <span class="probe-hint">当前每 {{ probeMinutes }} 分钟探测一次</span>
        </div>
        <div class="probe-buttons">
          <el-button type="primary" :icon="CircleCheckFilled" :loading="savingProbe" @click="saveProbeSetting">保存设置</el-button>
          <el-button :icon="Aim" :loading="probingAll" @click="probeAll">立即探测全部</el-button>
        </div>
      </div>
    </section>

    <!-- 平台列表 -->
    <section class="section">
      <div class="section-head">
        <div class="section-title">
          <span class="section-mark"><el-icon><Connection /></el-icon></span>
          <span>选择平台开始绑定</span>
        </div>
        <span class="section-hint">共 {{ platforms.length }} 个平台 · 已绑定 {{ activeCount }} 个启用账号</span>
      </div>
      <div class="platform-grid" v-loading="loading">
        <article
          v-for="(platform, index) in platforms"
          :key="platform.key"
          class="platform-card"
          :style="{ ...platformStyle(platform.key), '--stagger': `${index * 55}ms` }"
        >
          <div class="platform-accent" aria-hidden="true" />
          <div class="platform-top">
            <div class="platform-logo">
              <img v-if="platformIcon(platform.key)" :src="platformIcon(platform.key)" :alt="platform.name" width="52" height="52" />
              <el-icon v-else :size="24"><Connection /></el-icon>
            </div>
            <div class="platform-meta">
              <div class="platform-name">{{ platform.name }}</div>
              <div class="platform-domain">
                <el-icon><Link /></el-icon>
                <span>{{ platform.domain }}</span>
              </div>
            </div>
            <span class="platform-status" :class="countsByPlatform.get(platform.key) ? 'is-bound' : 'is-empty'">
              <el-icon v-if="countsByPlatform.get(platform.key)"><CircleCheckFilled /></el-icon>
              <el-icon v-else><Plus /></el-icon>
              {{ countsByPlatform.get(platform.key) ? `已绑定 ${countsByPlatform.get(platform.key)}` : '未绑定' }}
            </span>
          </div>
          <p class="platform-desc">{{ platform.description }}</p>
          <div class="platform-foot">
            <div class="platform-avatars">
              <template v-if="(bindingsByPlatform.get(platform.key) ?? []).length">
                <span
                  v-for="row in (bindingsByPlatform.get(platform.key) ?? []).slice(0, 3)"
                  :key="row.id"
                  class="mini-avatar"
                  :class="probeStatusClass(row)"
                  :title="accountLabel(row)"
                >{{ accountInitial(row) }}</span>
                <span v-if="(bindingsByPlatform.get(platform.key) ?? []).length > 3" class="mini-more">
                  +{{ (bindingsByPlatform.get(platform.key) ?? []).length - 3 }}
                </span>
              </template>
              <span v-else class="platform-empty-text">尚未绑定账号</span>
            </div>
            <el-button type="primary" :icon="Plus" class="bind-btn" @click="openBind(platform)">新增账号</el-button>
          </div>
        </article>
      </div>
    </section>

    <!-- 已绑定账号 -->
    <section class="section">
      <div class="section-head">
        <div class="section-title">
          <span class="section-mark"><el-icon><Key /></el-icon></span>
          <span>已绑定账号</span>
          <span class="count-chip">{{ bindings.length }}</span>
        </div>
        <span class="section-hint">账号较多时可搜索、筛选或分页查看，登录态不会出现在列表中。</span>
      </div>

      <div v-if="filteredBindings.length" class="account-panel">
        <div class="account-toolbar">
          <div class="account-filters">
            <el-input
              v-model="bindingSearch"
              class="binding-search"
              placeholder="搜索账号名称、ID 或域名"
              clearable
              :prefix-icon="Search"
            />
            <el-select v-model="platformFilter" class="binding-filter" clearable placeholder="全部平台">
              <el-option v-for="platform in platforms" :key="platform.key" :label="platform.name" :value="platform.key" />
            </el-select>
            <el-select v-model="statusFilter" class="binding-filter" clearable placeholder="全部状态">
              <el-option label="登录态有效" value="ok" />
              <el-option label="需重新绑定" value="invalid" />
              <el-option label="访问失败" value="error" />
              <el-option label="未探测" value="idle" />
            </el-select>
            <el-select v-model="enabledFilter" class="binding-filter" clearable placeholder="启用状态">
              <el-option label="已启用" value="enabled" />
              <el-option label="已停用" value="disabled" />
            </el-select>
          </div>
          <span class="filter-summary">显示 {{ filteredBindings.length }} / {{ bindings.length }} 个账号</span>
        </div>

        <div class="account-table-scroll">
          <div class="account-table">
            <div class="account-table-head" aria-hidden="true">
              <span>账号</span>
              <span>登录态</span>
              <span>已登录时长</span>
              <span>生效范围</span>
              <span>会话数据</span>
              <span>开关</span>
              <span>操作</span>
            </div>
            <article
              v-for="(row, index) in pagedBindings"
              :key="row.id"
              class="account-row"
              :class="[
                probeStatusClass(row),
                { 'is-disabled': !row.enabled, 'is-new': recentlyBoundId === row.id },
              ]"
              :style="{ ...platformStyle(row.platform), '--stagger': `${index * 35}ms` }"
            >
              <div class="account-col account-main">
                <div class="account-avatar">
                  <img v-if="platformIcon(row.platform)" :src="platformIcon(row.platform)" :alt="row.platform_name" width="36" height="36" />
                  <el-icon v-else :size="18"><UserFilled /></el-icon>
                  <span class="account-avatar-dot" aria-hidden="true" />
                </div>
                <div class="account-ident">
                  <div class="account-name" :title="accountLabel(row)">{{ accountLabel(row) }}</div>
                  <div class="account-sub">
                    <span class="account-platform">{{ row.platform_name }}</span>
                    <span v-if="row.account_id" class="account-id" :title="`ID ${row.account_id}`">
                      <el-icon><UserFilled /></el-icon>
                      <span class="account-id-text">ID {{ row.account_id }}</span>
                    </span>
                  </div>
                </div>
              </div>

              <div class="account-col account-status-col">
                <div class="account-status" :class="probeStatusClass(row)">
                  <span class="status-dot" aria-hidden="true" />
                  {{ probeStatusText(row) }}
                </div>
                <div class="account-probe-time">
                  {{ row.last_probe_at ? formatDateTime(row.last_probe_at) : '尚未探测' }}
                </div>
                <el-tooltip v-if="row.last_probe_error" :content="row.last_probe_error" placement="top">
                  <div class="account-error">
                    <el-icon><WarningFilled /></el-icon>
                    <span>{{ row.last_probe_error }}</span>
                  </div>
                </el-tooltip>
              </div>

              <div class="account-col account-login-duration">
                <el-tooltip :content="loginDurationExact(row)" placement="top">
                  <div class="login-duration" :class="loginDurationClass(row)">
                    <el-icon><Timer /></el-icon>
                    <span>{{ loginDurationText(row) }}</span>
                  </div>
                </el-tooltip>
                <span class="login-since">自 {{ formatDateTime(loginStartedAt(row)).slice(0, 10) }}</span>
              </div>

              <div class="account-col account-scope">
                <el-icon><Link /></el-icon>
                <span class="account-scope-text" :title="row.domain">{{ row.domain }}</span>
              </div>

              <div class="account-col account-sessions">
                <span class="metric-chip" :title="`${row.cookie_count} 条 Cookie`">
                  <el-icon><Lock /></el-icon>
                  Cookie <strong>{{ row.cookie_count }}</strong>
                </span>
                <span class="metric-chip" :title="`${row.storage_count} 项 localStorage`">
                  <el-icon><Key /></el-icon>
                  localStorage <strong>{{ row.storage_count }}</strong>
                </span>
              </div>

              <div class="account-col account-switches">
                <label class="control-item">
                  <span>启用</span>
                  <el-switch :model-value="row.enabled" size="small" :aria-label="`启用 ${accountLabel(row)}`" @change="(v: unknown) => toggle(row, v)" />
                </label>
                <label class="control-item">
                  <span>探针</span>
                  <el-switch :model-value="row.probe_enabled" size="small" :aria-label="`${accountLabel(row)} 自动探针`" @change="(v: unknown) => toggleBindingProbe(row, v)" />
                </label>
              </div>

              <div class="account-col account-actions">
                <el-button
                  size="small"
                  :icon="Aim"
                  :loading="probingId === row.id"
                  @click="probeOne(row)"
                >探测</el-button>
                <el-button
                  size="small"
                  :icon="EditPen"
                  @click="openBind(platforms.find(p => p.key === row.platform) ?? { key: row.platform, name: row.platform_name, domain: row.domain, login_url: '', description: '' }, row)"
                >重新绑定</el-button>
                <el-button size="small" type="danger" plain :icon="Delete" @click="remove(row)">解绑</el-button>
              </div>
            </article>
          </div>
        </div>

        <div class="account-footer">
          <span class="account-footer-hint">登录态仅在执行采集时按域名注入，列表不回传明文。</span>
          <el-pagination
            v-if="filteredBindings.length > accountPageSize"
            v-model:current-page="accountPage"
            :page-size="accountPageSize"
            :total="filteredBindings.length"
            layout="prev, pager, next"
            background
            small
          />
        </div>
      </div>

      <div v-else-if="!bindings.length" class="empty-state">
        <div class="empty-illustration">
          <span class="empty-ring ring-1" aria-hidden="true" />
          <span class="empty-ring ring-2" aria-hidden="true" />
          <img src="/brand-mark.svg" alt="" width="56" height="56" />
        </div>
        <div class="empty-title">还没有绑定账号</div>
        <div class="empty-desc">选择上方平台卡片，使用内置浏览器扫码登录。识别到账号 ID 和名称后会自动保存。</div>
      </div>

      <div v-else class="empty-state filter-empty">
        <div class="filter-empty-icon"><el-icon><Search /></el-icon></div>
        <div class="empty-title">没有匹配的账号</div>
        <div class="empty-desc">可以调整搜索关键词或筛选条件后再试。</div>
        <el-button plain @click="resetAccountFilters">清除筛选</el-button>
      </div>
    </section>

    <!-- 扫码绑定弹窗 -->
    <el-dialog
      v-model="dialog"
      width="1080px"
      top="3vh"
      class="bind-dialog"
      :close-on-click-modal="false"
      @closed="handleClosed"
    >
      <template #header>
        <div class="dialog-head" v-if="currentPlatform" :style="platformStyle(currentPlatform.key)">
          <div class="dialog-logo">
            <img v-if="platformIcon(currentPlatform.key)" :src="platformIcon(currentPlatform.key)" :alt="currentPlatform.name" width="40" height="40" />
            <el-icon v-else :size="20"><UserFilled /></el-icon>
          </div>
          <div class="dialog-copy">
            <div class="dialog-title">{{ dialogTitle }}</div>
            <div class="dialog-domain"><el-icon><Link /></el-icon>{{ currentPlatform.domain }}</div>
          </div>
          <div class="dialog-steps" aria-label="绑定进度">
            <div class="step" :class="{ 'is-active': sessionStep === 1, 'is-done': sessionStep > 1 }">
              <span class="step-dot"><el-icon v-if="sessionStep > 1"><CircleCheckFilled /></el-icon><span v-else>1</span></span>
              <span class="step-label">扫码登录</span>
            </div>
            <span class="step-line" :class="{ 'is-done': sessionStep > 2 }" aria-hidden="true" />
            <div class="step" :class="{ 'is-active': sessionStep === 2, 'is-done': sessionStep > 2 }">
              <span class="step-dot"><el-icon v-if="sessionStep > 2"><CircleCheckFilled /></el-icon><span v-else>2</span></span>
              <span class="step-label">识别账号</span>
            </div>
            <span class="step-line" :class="{ 'is-done': sessionStep > 3 }" aria-hidden="true" />
            <div class="step" :class="{ 'is-active': sessionStep === 3 }">
              <span class="step-dot"><el-icon v-if="sessionStep === 3"><CircleCheckFilled /></el-icon><span v-else>3</span></span>
              <span class="step-label">保存完成</span>
            </div>
          </div>
        </div>
      </template>

      <!-- 补填账号信息 -->
      <div v-if="session?.status === 'confirming'" class="confirm-panel">
        <div class="confirm-banner">
          <div class="confirm-banner-icon"><el-icon :size="20"><MagicStick /></el-icon></div>
          <div>
            <div class="confirm-banner-title">登录成功，请补齐账号信息</div>
            <div class="confirm-banner-desc">未能从页面完整识别账号资料，请确认账号 ID 与名称后保存。</div>
          </div>
        </div>
        <div class="confirm-card" v-if="confirmPlatform" :style="platformStyle(confirmPlatform.key)">
          <div class="confirm-platform">
            <img v-if="platformIcon(confirmPlatform.key)" :src="platformIcon(confirmPlatform.key)" :alt="confirmPlatform.name" width="36" height="36" />
            <div>
              <div class="confirm-platform-name">{{ confirmPlatform.name }}</div>
              <div class="confirm-platform-domain">{{ confirmPlatform.domain }}</div>
            </div>
          </div>
          <el-form label-position="top" @submit.prevent="confirmBinding">
            <el-form-item label="账号名称" required>
              <el-input v-model="accountName" maxlength="255" placeholder="填写昵称或用来区分账号的名称" :prefix-icon="UserFilled" />
            </el-form-item>
            <el-form-item label="平台账号 ID" required>
              <el-input v-model="accountId" maxlength="128" :readonly="!!session.account_id" placeholder="填写平台个人资料中显示的账号 ID" :prefix-icon="Lock" />
            </el-form-item>
            <div class="bind-hint" v-if="rebindTarget?.account_id">
              <el-icon><WarningFilled /></el-icon>
              重新登录的是「{{ accountLabel(rebindTarget) }}」时，请确认平台账号 ID 为 {{ rebindTarget.account_id }}。
            </div>
            <div class="bind-hint" v-else>
              <el-icon><MagicStick /></el-icon>
              请补齐账号 ID 和账号名称后保存。
            </div>
          </el-form>
        </div>
      </div>

      <!-- 扫码登录 -->
      <template v-else>
        <div class="scan-hint">
          <span class="scan-hint-icon"><el-icon><VideoCamera /></el-icon></span>
          <span>请在下方内置浏览器中扫码登录。识别到账号 ID 和名称后会自动保存。</span>
          <span v-if="session?.status === 'waiting'" class="scan-live"><span class="live-dot" aria-hidden="true" />实时画面</span>
        </div>
        <div class="browser-toolbar">
          <el-button-group size="small">
            <el-button :icon="ArrowLeft" :disabled="!session || session.status !== 'waiting'" @click="sendInput({ type: 'back' })">后退</el-button>
            <el-button :disabled="!session || session.status !== 'waiting'" @click="sendInput({ type: 'forward' })">前进<el-icon class="el-icon--right"><ArrowRight /></el-icon></el-button>
            <el-button :icon="Refresh" :disabled="!session || session.status !== 'waiting'" @click="sendInput({ type: 'reload' })">刷新</el-button>
          </el-button-group>
          <el-input
            v-model="typingText"
            size="small"
            class="type-input"
            placeholder="在此输入文字后回车，发送到页面当前焦点（验证码/密码框请先在画面中点击聚焦）"
            :disabled="!session || session.status !== 'waiting'"
            @keyup.enter="sendTyping"
          >
            <template #prefix><el-icon><EditPen /></el-icon></template>
          </el-input>
          <el-button size="small" type="primary" plain :disabled="!typingText" @click="sendTyping">输入到页面</el-button>
          <el-button-group size="small">
            <el-button :icon="ZoomOut" @click="zoom = Math.max(100, zoom - 25)">缩小</el-button>
            <el-button @click="zoom = Math.min(300, zoom + 25)">放大 {{ zoom }}%<el-icon class="el-icon--right"><ZoomIn /></el-icon></el-button>
          </el-button-group>
          <span v-if="movePos" class="coord">坐标 {{ movePos.x }}, {{ movePos.y }}</span>
        </div>
        <div
          ref="stageEl"
          class="browser-stage"
          :class="{ 'has-frame': !!frameUrl }"
          tabindex="0"
          @mousedown="onMouseDown"
          @mouseup="onMouseUp"
          @mouseleave="onMouseUp"
          @mousemove="onMouseMove"
          @wheel="onWheel"
          @contextmenu.prevent
          @keydown="onStageKeydown"
        >
          <img
            v-if="frameUrl"
            ref="frameEl"
            :src="frameUrl"
            alt="绑定登录页面"
            class="browser-frame"
            draggable="false"
            :style="{ width: `${zoom}%` }"
          />
          <div v-else class="qr-placeholder">
            <div class="placeholder-orb" :style="currentPlatform ? platformStyle(currentPlatform.key) : {}">
              <img v-if="currentPlatform && platformIcon(currentPlatform.key)" :src="platformIcon(currentPlatform.key)" :alt="currentPlatform.name" width="46" height="46" />
              <el-icon v-else :size="26"><Loading class="is-loading" /></el-icon>
            </div>
            <div class="placeholder-text">
              <el-icon v-if="starting" class="is-loading"><Loading /></el-icon>
              {{ starting ? '正在打开登录页面...' : '等待登录画面...' }}
            </div>
          </div>
          <div v-if="session?.status === 'waiting'" class="stage-scanline" aria-hidden="true" />
        </div>
        <div class="bind-status" v-if="session">
          <span v-if="session.status === 'waiting'" class="status-pill is-waiting">
            <span class="live-dot" aria-hidden="true" />等待扫码或人工操作...
          </span>
          <span v-else-if="session.status === 'success'" class="status-pill is-success">
            <el-icon><CircleCheckFilled /></el-icon>绑定成功
          </span>
          <span v-else class="status-pill is-error">
            <el-icon><CircleCloseFilled /></el-icon>{{ session.error || '绑定未完成' }}
          </span>
        </div>
      </template>

      <template #footer>
        <div class="dialog-footer">
          <span class="footer-tip">
            <el-icon><MagicStick /></el-icon>
            扫码成功后自动识别账号资料并保存登录态
          </span>
          <div>
            <el-button @click="cancelSession">取消绑定</el-button>
            <el-button v-if="session?.status === 'confirming'" type="primary" :icon="CircleCheckFilled" :loading="confirming" @click="confirmBinding">保存账号</el-button>
          </div>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.bindings-page { display: flex; flex-direction: column; gap: 20px; }

/* ---------- 顶部概览 ---------- */
.hero {
  position: relative;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
  padding: 24px 28px;
  border-radius: 18px;
  background: linear-gradient(120deg, #173a32 0%, #1b5246 55%, #138575 100%);
  color: #f0fff8;
  box-shadow: 0 10px 28px rgba(23, 58, 50, 0.22);
}
.hero-glow { position: absolute; border-radius: 50%; filter: blur(2px); pointer-events: none; }
.hero-glow-a {
  width: 240px; height: 240px; right: -60px; top: -110px;
  background: radial-gradient(circle, rgba(105, 222, 177, 0.35), transparent 68%);
  animation: float-glow 9s ease-in-out infinite;
}
.hero-glow-b {
  width: 180px; height: 180px; right: 180px; bottom: -110px;
  background: radial-gradient(circle, rgba(216, 248, 233, 0.22), transparent 70%);
  animation: float-glow 11s ease-in-out infinite reverse;
}
.hero-main { position: relative; display: flex; align-items: center; gap: 16px; min-width: 260px; }
.hero-badge {
  width: 54px; height: 54px; border-radius: 16px;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(145deg, rgba(216, 248, 233, 0.24), rgba(105, 222, 177, 0.1));
  border: 1px solid rgba(216, 248, 233, 0.28);
  color: #d8f8e9;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18);
}
.hero h2 { margin: 0 0 4px; font-size: 22px; font-weight: 700; letter-spacing: 0.04em; color: #f0fff8; }
.hero p { margin: 0; font-size: 13px; line-height: 1.7; color: #b9dbd0; max-width: 620px; }
.hero-side { position: relative; display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
.hero-stats { display: flex; gap: 10px; }
.stat-pill {
  display: flex; flex-direction: column; align-items: center;
  min-width: 82px; padding: 8px 12px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.12);
  backdrop-filter: blur(4px);
  transition: transform 0.25s ease, background 0.25s ease;
}
.stat-pill:hover { transform: translateY(-2px); background: rgba(255, 255, 255, 0.13); }
.stat-value { font-size: 20px; font-weight: 700; line-height: 1.2; color: #ffffff; }
.stat-label { font-size: 11px; color: #b9dbd0; margin-top: 2px; white-space: nowrap; }
.stat-pill.is-ok .stat-value { color: #8df0c8; }
.stat-pill.is-danger { border-color: rgba(255, 130, 130, 0.55); background: rgba(255, 99, 99, 0.16); }
.stat-pill.is-danger .stat-value { color: #ffc4c4; }
.refresh-btn {
  background: rgba(255, 255, 255, 0.12) !important;
  border-color: rgba(255, 255, 255, 0.25) !important;
  color: #f0fff8 !important;
}
.refresh-btn:hover { background: rgba(255, 255, 255, 0.2) !important; }

/* ---------- 探针保活 ---------- */
.probe-panel {
  border-radius: 16px;
  padding: 18px 22px;
  background: #ffffff;
  border: 1px solid #e3eeeb;
  box-shadow: 0 4px 16px rgba(23, 58, 50, 0.05);
  transition: border-color 0.3s ease, box-shadow 0.3s ease;
}
.probe-panel.is-enabled { border-color: #bfe4dc; box-shadow: 0 6px 20px rgba(19, 133, 117, 0.09); }
.probe-head { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
.probe-icon {
  position: relative; width: 42px; height: 42px; border-radius: 12px;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(145deg, #e7f3f1, #d0e7e3);
  color: #138575; flex-shrink: 0;
}
.pulse-dot {
  position: absolute; right: -2px; top: -2px; width: 11px; height: 11px;
  border-radius: 50%; background: #2fc38a; border: 2px solid #ffffff;
}
.pulse-dot::after {
  content: ''; position: absolute; inset: -4px; border-radius: 50%;
  border: 2px solid rgba(47, 195, 138, 0.55);
  animation: pulse-ring 1.8s ease-out infinite;
}
.probe-copy { flex: 1; min-width: 220px; }
.probe-title { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 600; color: var(--color-heading); }
.probe-state { font-size: 11px; font-weight: 500; padding: 1px 8px; border-radius: 999px; }
.probe-state.is-on { color: #138575; background: #e7f3f1; }
.probe-state.is-off { color: #909399; background: #f1f3f4; }
.probe-desc { font-size: 12px; color: #8a9a95; line-height: 1.7; margin-top: 2px; }
.probe-actions { display: flex; align-items: center; gap: 8px; }
.probe-body {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  margin-top: 14px; padding-top: 14px; border-top: 1px dashed #e3eeeb;
}
.probe-interval { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.probe-label { font-size: 13px; color: #606266; }
.probe-unit { font-size: 12px; color: #909399; }
.probe-hint { font-size: 12px; color: #a0aeaa; margin-left: 4px; }
.probe-buttons { display: flex; gap: 8px; flex-wrap: wrap; }
.muted-icon { color: #9fb0ab; }

/* ---------- 分区标题 ---------- */
.section { display: flex; flex-direction: column; gap: 14px; }
.section-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.section-title { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 600; color: var(--color-heading); }
.section-mark {
  width: 26px; height: 26px; border-radius: 8px;
  display: inline-flex; align-items: center; justify-content: center;
  background: #e7f3f1; color: #138575; font-size: 14px;
}
.count-chip {
  font-size: 11px; font-weight: 600; color: #138575;
  background: #e7f3f1; padding: 1px 8px; border-radius: 999px;
}
.section-hint { font-size: 12px; color: #9aa8a4; }

/* ---------- 平台卡片 ---------- */
.platform-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 16px; }
.platform-card {
  position: relative; overflow: hidden;
  display: flex; flex-direction: column; gap: 12px;
  padding: 18px 18px 16px;
  border-radius: 16px;
  background: #ffffff;
  border: 1px solid #e3eeeb;
  box-shadow: 0 3px 12px rgba(23, 58, 50, 0.05);
  transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.28s ease, border-color 0.28s ease;
  animation: card-rise 0.5s cubic-bezier(0.22, 1, 0.36, 1) both;
  animation-delay: var(--stagger, 0ms);
}
.platform-card:hover {
  transform: translateY(-5px);
  border-color: color-mix(in srgb, var(--platform-accent, #138575) 45%, #e3eeeb);
  box-shadow: 0 14px 30px rgba(23, 58, 50, 0.13);
}
.platform-accent {
  position: absolute; left: 0; top: 0; bottom: 0; width: 4px;
  background: linear-gradient(180deg, var(--platform-accent, #138575), transparent 85%);
  opacity: 0.85;
  transition: width 0.28s ease, opacity 0.28s ease;
}
.platform-card:hover .platform-accent { width: 6px; opacity: 1; }
.platform-top { display: flex; align-items: flex-start; gap: 12px; }
.platform-logo {
  width: 52px; height: 52px; flex-shrink: 0; border-radius: 14px;
  display: flex; align-items: center; justify-content: center;
  background: var(--platform-soft, #e7f3f1);
  transition: transform 0.35s cubic-bezier(0.34, 1.56, 0.64, 1);
}
.platform-logo img { display: block; border-radius: 12px; }
.platform-card:hover .platform-logo { transform: scale(1.06) rotate(-4deg); }
.platform-meta { flex: 1; min-width: 0; }
.platform-name { font-size: 15px; font-weight: 600; color: var(--color-heading); line-height: 1.4; }
.platform-domain {
  display: inline-flex; align-items: center; gap: 4px;
  margin-top: 4px; font-size: 12px; color: #8a9a95;
  max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.platform-status {
  display: inline-flex; align-items: center; gap: 4px;
  font-size: 11px; font-weight: 500; padding: 2px 8px; border-radius: 999px;
  white-space: nowrap; flex-shrink: 0;
}
.platform-status.is-bound { color: #138575; background: #e7f3f1; }
.platform-status.is-empty { color: #9aa8a4; background: #f2f5f4; }
.platform-desc { margin: 0; font-size: 12px; line-height: 1.7; color: #7b8c87; min-height: 40px; }
.platform-foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: auto; }
.platform-avatars { display: flex; align-items: center; }
.mini-avatar {
  width: 26px; height: 26px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: 11px; font-weight: 600; color: #138575;
  background: #e7f3f1; border: 2px solid #ffffff; margin-left: -6px;
  box-shadow: 0 1px 4px rgba(23, 58, 50, 0.12);
}
.mini-avatar:first-child { margin-left: 0; }
.mini-avatar.is-ok { color: #138575; background: #e3f5ef; }
.mini-avatar.is-invalid { color: #d64545; background: #fdeaea; }
.mini-avatar.is-error { color: #c98a1c; background: #fdf3e1; }
.mini-more { margin-left: 6px; font-size: 11px; color: #9aa8a4; }
.platform-empty-text { font-size: 12px; color: #b0bcb8; }
.bind-btn { border-radius: 10px; }

/* ---------- 已绑定账号 ---------- */
.account-panel {
  position: relative;
  overflow: hidden;
  border-radius: 16px;
  border: 1px solid #e3eeeb;
  background: #ffffff;
  box-shadow: 0 4px 18px rgba(23, 58, 50, 0.055);
}
.account-toolbar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  padding: 14px 16px;
  border-bottom: 1px solid #edf4f2;
  background: linear-gradient(180deg, #fbfdfc, #ffffff);
}
.account-filters { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; flex: 1; min-width: 0; }
.binding-search { width: 270px; }
.binding-filter { width: 142px; }
.filter-summary { font-size: 12px; color: #8a9a95; white-space: nowrap; }
.account-table-scroll {
  overflow-x: auto;
  overscroll-behavior-x: contain;
  scrollbar-width: thin;
  scrollbar-color: #c9dcd7 transparent;
}
.account-table-scroll::-webkit-scrollbar { height: 8px; }
.account-table-scroll::-webkit-scrollbar-thumb { background: #c9dcd7; border-radius: 999px; }
.account-table-scroll::-webkit-scrollbar-thumb:hover { background: #a8c8c1; }
.account-table-scroll::-webkit-scrollbar-track { background: transparent; }
.account-table { min-width: 1170px; }
.account-table-head,
.account-row {
  display: grid;
  grid-template-columns: minmax(190px, 1.45fr) 132px 124px minmax(118px, 1fr) 124px 100px 222px;
  align-items: center;
  column-gap: 14px;
}
.account-table-head {
  padding: 9px 18px;
  border-bottom: 1px solid #edf4f2;
  background: #f7faf9;
  color: #95a39f;
  font-size: 11px;
  letter-spacing: 0.01em;
}
.account-row {
  position: relative;
  padding: 13px 18px;
  border-bottom: 1px solid #eef5f3;
  background: #ffffff;
  transition: background-color 0.2s ease, box-shadow 0.2s ease, opacity 0.2s ease;
  animation: card-rise 0.35s cubic-bezier(0.22, 1, 0.36, 1) both;
  animation-delay: var(--stagger, 0ms);
}
.account-row:last-child { border-bottom: none; }
.account-row:hover { background: #fbfdfc; }
.account-row.is-disabled { background: #fafcfb; opacity: 0.74; }
.account-row.is-invalid { box-shadow: inset 3px 0 0 #e25555; }
.account-row.is-new { background: #f1faf7; box-shadow: inset 3px 0 0 var(--platform-accent, #138575); }
.account-row.is-new::after {
  content: '刚刚绑定'; position: absolute; right: 18px; top: 6px;
  font-size: 10px; color: #138575; background: #e7f3f1;
  padding: 1px 7px; border-radius: 999px;
}
.account-col { min-width: 0; }
.account-main { display: flex; align-items: center; gap: 10px; }
.account-avatar {
  position: relative; width: 36px; height: 36px; flex-shrink: 0; border-radius: 10px;
  display: flex; align-items: center; justify-content: center;
  background: var(--platform-soft, #e7f3f1);
}
.account-avatar img { display: block; border-radius: 8px; }
.account-avatar-dot {
  position: absolute; right: -2px; bottom: -2px; width: 10px; height: 10px; border-radius: 50%;
  background: #b8c4c0; border: 2px solid #ffffff;
}
.account-row.is-ok .account-avatar-dot { background: #2fc38a; }
.account-row.is-invalid .account-avatar-dot { background: #e25555; }
.account-row.is-error .account-avatar-dot { background: #e0a23a; }
.account-ident { flex: 1; min-width: 0; }
.account-name { font-size: 13px; font-weight: 600; color: var(--color-heading); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.account-sub { display: flex; align-items: center; gap: 7px; margin-top: 2px; min-width: 0; }
.account-platform { flex-shrink: 0; font-size: 11px; color: #7b8c87; }
.account-id {
  display: inline-flex; align-items: center; gap: 3px; min-width: 0; max-width: 100%;
  font-size: 10px; color: #8a9a95; background: #f2f6f5; padding: 1px 6px; border-radius: 6px;
}
.account-id-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.account-status-col { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
.account-status {
  display: inline-flex; align-items: center; gap: 5px;
  max-width: 100%; font-size: 11px; font-weight: 500; padding: 2px 8px; border-radius: 999px;
  white-space: nowrap;
}
.account-status .status-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex-shrink: 0; }
.account-status.is-ok { color: #138575; background: #e7f3f1; }
.account-status.is-invalid { color: #d64545; background: #fdeaea; }
.account-status.is-error { color: #b47a17; background: #fdf3e1; }
.account-status.is-idle { color: #8a9a95; background: #f2f5f4; }
.account-probe-time { font-size: 10px; color: #9aa8a4; white-space: nowrap; }
.account-login-duration { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
.login-duration {
  display: inline-flex; align-items: center; gap: 5px;
  max-width: 100%; padding: 3px 8px; border-radius: 8px;
  background: #f2f6f5; color: #526c64;
  font-size: 11px; font-weight: 600; white-space: nowrap;
}
.login-duration .el-icon { font-size: 12px; flex-shrink: 0; }
.login-duration.is-ok { background: #e6f5ef; color: #0e7661; }
.login-duration.is-invalid { background: #fdeaea; color: #c54141; }
.login-since { font-size: 10px; color: #9aa8a4; white-space: nowrap; }
.account-error {
  display: flex; align-items: center; gap: 4px; max-width: 138px;
  font-size: 11px; color: #c04545;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.account-scope {
  display: flex; align-items: center; gap: 6px;
  padding: 7px 9px; border-radius: 8px; background: #f7faf9;
  font-size: 11px; color: #6d7f7a;
}
.account-scope .el-icon { flex-shrink: 0; color: #9aa8a4; }
.account-scope-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.account-sessions { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
.metric-chip {
  display: inline-flex; align-items: center; gap: 4px;
  max-width: 100%; font-size: 11px; color: #6d7f7a;
  padding: 2px 7px; border-radius: 7px; background: #f4f8f7;
  white-space: nowrap;
}
.metric-chip strong { color: #173f36; font-weight: 600; }
.account-switches { display: flex; flex-direction: column; align-items: flex-start; gap: 5px; }
.control-item { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: #606266; cursor: pointer; white-space: nowrap; }
.account-actions { display: flex; align-items: center; justify-content: flex-end; gap: 4px; flex-wrap: nowrap; }
.account-actions .el-button { border-radius: 8px; padding: 5px 8px; margin-left: 0; }
.account-footer {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  padding: 11px 16px;
  border-top: 1px solid #edf4f2;
  background: #fbfdfc;
}
.account-footer-hint { font-size: 11px; color: #9aa8a4; }
.filter-empty { padding: 34px 20px; }
.filter-empty-icon {
  width: 42px; height: 42px; border-radius: 13px;
  display: flex; align-items: center; justify-content: center;
  background: #eef8f6; color: #138575; font-size: 19px;
}
.filter-empty .el-button { margin-top: 4px; }

/* ---------- 空状态 ---------- */
.empty-state {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 8px; padding: 46px 20px;
  border-radius: 16px;
  background: linear-gradient(180deg, #ffffff, #f7fbfa);
  border: 1px dashed #cfe3de;
  text-align: center;
}
.empty-illustration { position: relative; width: 108px; height: 108px; display: flex; align-items: center; justify-content: center; margin-bottom: 6px; }
.empty-illustration img { position: relative; z-index: 1; border-radius: 14px; animation: soft-float 4s ease-in-out infinite; }
.empty-ring { position: absolute; border-radius: 50%; border: 1px solid rgba(19, 133, 117, 0.2); }
.ring-1 { inset: 8px; animation: slow-spin 16s linear infinite; border-style: dashed; }
.ring-2 { inset: 0; border-color: rgba(19, 133, 117, 0.1); animation: pulse-ring-soft 3.2s ease-in-out infinite; }
.empty-title { font-size: 15px; font-weight: 600; color: var(--color-heading); }
.empty-desc { font-size: 12px; color: #8a9a95; max-width: 420px; line-height: 1.7; }

/* ---------- 弹窗 ---------- */
.dialog-head { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding-right: 28px; }
.dialog-logo {
  width: 42px; height: 42px; border-radius: 12px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: var(--platform-soft, #e7f3f1);
}
.dialog-logo img { display: block; border-radius: 10px; }
.dialog-copy { flex: 1; min-width: 160px; }
.dialog-title { font-size: 16px; font-weight: 600; color: var(--color-heading); line-height: 1.4; }
.dialog-domain { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: #8a9a95; margin-top: 2px; }
.dialog-steps { display: flex; align-items: center; gap: 6px; }
.step { display: flex; align-items: center; gap: 5px; font-size: 12px; color: #9aa8a4; transition: color 0.3s ease; }
.step-dot {
  width: 22px; height: 22px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: 11px; font-weight: 600;
  background: #eef3f2; color: #8a9a95;
  transition: background 0.3s ease, color 0.3s ease, transform 0.3s ease;
}
.step.is-active { color: #138575; font-weight: 600; }
.step.is-active .step-dot { background: #138575; color: #ffffff; box-shadow: 0 0 0 4px rgba(19, 133, 117, 0.14); animation: step-breathe 2s ease-in-out infinite; }
.step.is-done { color: #138575; }
.step.is-done .step-dot { background: #e7f3f1; color: #138575; }
.step-line { width: 26px; height: 2px; border-radius: 2px; background: #e3eeeb; transition: background 0.3s ease; }
.step-line.is-done { background: #8fd3c6; }

.scan-hint {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  padding: 10px 14px; margin-bottom: 10px;
  border-radius: 10px;
  background: linear-gradient(90deg, #eef8f6, #f7fbfa);
  border: 1px solid #d9ece8;
  font-size: 13px; color: #4c6a63;
}
.scan-hint-icon { display: inline-flex; color: #138575; font-size: 16px; }
.scan-live { display: inline-flex; align-items: center; gap: 5px; margin-left: auto; font-size: 12px; color: #138575; }
.live-dot { width: 7px; height: 7px; border-radius: 50%; background: #2fc38a; display: inline-block; animation: live-pulse 1.6s ease-in-out infinite; }
.browser-toolbar { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
.type-input { flex: 1; min-width: 260px; }
.coord { color: #909399; font-size: 12px; }
.browser-stage {
  position: relative; width: 100%; max-height: 70vh; min-height: 260px;
  background: radial-gradient(circle at 50% 35%, #2a323b, #1a1f25 70%);
  border-radius: 12px; overflow: auto;
  cursor: crosshair; outline: none; user-select: none;
  border: 1px solid #2c3640;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.03), 0 8px 24px rgba(12, 20, 24, 0.18);
  transition: border-color 0.3s ease, box-shadow 0.3s ease;
}
.browser-stage:focus { border-color: #138575; box-shadow: inset 0 0 0 1px rgba(105, 222, 177, 0.3), 0 0 0 3px rgba(19, 133, 117, 0.15); }
.browser-stage.has-frame { cursor: crosshair; }
.browser-frame { display: block; width: 100%; height: auto; margin: 0 auto; pointer-events: none; }
.qr-placeholder {
  position: relative; z-index: 1;
  min-height: 260px; height: 56vh;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 14px;
  color: #9fb0ab; font-size: 13px;
}
.placeholder-orb {
  position: relative; width: 84px; height: 84px; border-radius: 24px;
  display: flex; align-items: center; justify-content: center;
  background: var(--platform-soft, #e7f3f1);
  animation: soft-float 3.6s ease-in-out infinite;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.28);
}
.placeholder-orb::before, .placeholder-orb::after {
  content: ''; position: absolute; inset: -10px; border-radius: 30px;
  border: 1px solid rgba(105, 222, 177, 0.35);
  animation: pulse-ring 2.4s ease-out infinite;
}
.placeholder-orb::after { animation-delay: 1.2s; }
.placeholder-text { display: inline-flex; align-items: center; gap: 6px; color: #b7c8c3; }
.stage-scanline {
  position: absolute; left: 0; right: 0; height: 90px; top: -90px;
  background: linear-gradient(180deg, transparent, rgba(105, 222, 177, 0.12), transparent);
  pointer-events: none;
  animation: scan-sweep 3.4s ease-in-out infinite;
}
.bind-status { margin-top: 12px; display: flex; justify-content: center; }
.status-pill {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 4px 14px; border-radius: 999px; font-size: 12px; font-weight: 500;
}
.status-pill.is-waiting { color: #b47a17; background: #fdf3e1; }
.status-pill.is-success { color: #138575; background: #e7f3f1; }
.status-pill.is-error { color: #d64545; background: #fdeaea; }

/* ---------- 确认补填 ---------- */
.confirm-panel { display: flex; flex-direction: column; gap: 16px; }
.confirm-banner {
  display: flex; align-items: center; gap: 12px;
  padding: 14px 16px; border-radius: 12px;
  background: linear-gradient(90deg, #e7f3f1, #f3faf8);
  border: 1px solid #cfe6e1;
}
.confirm-banner-icon {
  width: 38px; height: 38px; border-radius: 11px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  background: #138575; color: #ffffff;
  box-shadow: 0 4px 12px rgba(19, 133, 117, 0.28);
}
.confirm-banner-title { font-size: 14px; font-weight: 600; color: var(--color-heading); }
.confirm-banner-desc { font-size: 12px; color: #7b8c87; margin-top: 2px; }
.confirm-card {
  padding: 18px 20px 8px; border-radius: 14px;
  background: #ffffff; border: 1px solid #e3eeeb;
  box-shadow: 0 4px 16px rgba(23, 58, 50, 0.05);
}
.confirm-platform {
  display: flex; align-items: center; gap: 10px;
  padding-bottom: 14px; margin-bottom: 14px; border-bottom: 1px dashed #e3eeeb;
}
.confirm-platform img { border-radius: 10px; }
.confirm-platform-name { font-size: 14px; font-weight: 600; color: var(--color-heading); }
.confirm-platform-domain { font-size: 12px; color: #8a9a95; }
.bind-hint {
  display: flex; align-items: flex-start; gap: 6px;
  color: #606266; font-size: 13px; line-height: 1.7; margin-bottom: 8px;
}
.bind-hint .el-icon { margin-top: 3px; color: #138575; flex-shrink: 0; }

.dialog-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.footer-tip { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: #9aa8a4; }
.footer-tip .el-icon { color: #138575; }

/* ---------- 动效 ---------- */
@keyframes card-rise {
  from { opacity: 0; transform: translateY(14px); }
  to { opacity: 1; transform: translateY(0); }
}
@keyframes new-glow {
  0% { box-shadow: 0 0 0 0 rgba(19, 133, 117, 0.35); }
  60% { box-shadow: 0 0 0 8px rgba(19, 133, 117, 0); }
  100% { box-shadow: 0 0 0 0 rgba(19, 133, 117, 0); }
}
@keyframes float-glow {
  0%, 100% { transform: translate3d(0, 0, 0) scale(1); }
  50% { transform: translate3d(-12px, 10px, 0) scale(1.08); }
}
@keyframes soft-float {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-6px); }
}
@keyframes pulse-ring {
  0% { transform: scale(0.85); opacity: 0.8; }
  100% { transform: scale(1.55); opacity: 0; }
}
@keyframes pulse-ring-soft {
  0%, 100% { transform: scale(0.92); opacity: 0.7; }
  50% { transform: scale(1.06); opacity: 0.3; }
}
@keyframes live-pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.45; transform: scale(0.8); }
}
@keyframes step-breathe {
  0%, 100% { box-shadow: 0 0 0 3px rgba(19, 133, 117, 0.14); }
  50% { box-shadow: 0 0 0 6px rgba(19, 133, 117, 0.06); }
}
@keyframes slow-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
@keyframes scan-sweep {
  0% { top: -90px; opacity: 0; }
  15% { opacity: 1; }
  85% { opacity: 1; }
  100% { top: 100%; opacity: 0; }
}

@media (max-width: 720px) {
  .hero { padding: 20px; }
  .hero-stats { width: 100%; }
  .stat-pill { flex: 1; }
  .platform-grid { grid-template-columns: 1fr; }
  .account-toolbar { align-items: flex-start; }
  .account-filters { width: 100%; }
  .binding-search, .binding-filter { width: 100%; }
  .filter-summary { width: 100%; }
  .account-footer { align-items: flex-start; }
  .account-footer-hint { width: 100%; }
  .dialog-steps { display: none; }
}

@media (prefers-reduced-motion: reduce) {
  .platform-card, .account-row, .hero-glow, .pulse-dot::after, .empty-illustration img,
  .empty-ring, .placeholder-orb, .placeholder-orb::before, .placeholder-orb::after,
  .stage-scanline, .live-dot, .step.is-active .step-dot, .account-row.is-new {
    animation: none !important;
  }
  .platform-card, .account-row, .stat-pill { transition: none; }
}
</style>
