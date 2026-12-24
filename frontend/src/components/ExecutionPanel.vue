<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import { useExecutionStore } from '@/stores/executionStore'
import { formatDateTime } from '@/utils/format'
import type { Execution } from '@/types/execution'

const props = defineProps<{
  visible: boolean
  execution: Execution | null
}>()

const emit = defineEmits<{
  'update:visible': [value: boolean]
}>()

const executionStore = useExecutionStore()

const dialogVisible = computed({
  get: () => props.visible,
  set: (val) => emit('update:visible', val),
})

const liveLogs = ref('')
const ws = ref<WebSocket | null>(null)
const logBlockRef = ref<HTMLPreElement | null>(null)
let pollTimer: number | null = null

// 实时画面：轮询后端帧图接口（子进程 screencast 持续覆写帧文件）
const liveFrameUrl = ref('')
const frameVisible = ref(false)
let frameTimer: number | null = null
let frameLoading = false
let frameExecId = 0

const statusText = computed(() => ({ success: '成功', failed: '失败', running: '运行中', pending: '排队中' } as Record<string, string>)[props.execution?.status ?? ''] ?? props.execution?.status ?? '')

const statusType = computed(() => {
  if (!props.execution) return ''
  const map: Record<string, string> = {
    success: 'success',
    failed: 'danger',
    running: 'primary',
    pending: 'info',
  }
  return map[props.execution.status] || 'info'
})

const formattedOutputs = computed(() => {
  if (!props.execution?.outputs) return ''
  return JSON.stringify(props.execution.outputs, null, 2)
})

const displayLogs = computed(() => {
  if (liveLogs.value) {
    return liveLogs.value
  }
  return props.execution?.logs || '暂无日志'
})

const isRunning = computed(() => {
  return props.execution?.status === 'running' || props.execution?.status === 'pending'
})

function getWsUrl(executionId: number): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/api/ws/executions/${executionId}`
}

function connectWebSocket(executionId: number) {
  closeWebSocket()
  liveLogs.value = ''
  const socket = new WebSocket(getWsUrl(executionId))
  ws.value = socket

  socket.onmessage = (event) => {
    liveLogs.value += event.data
    scrollToBottom()
  }

  socket.onerror = () => {
    liveLogs.value += '\n[WebSocket 连接错误]'
  }

  socket.onclose = () => {
    ws.value = null
  }
}

function closeWebSocket() {
  if (ws.value) {
    ws.value.close()
    ws.value = null
  }
}

function scrollToBottom() {
  nextTick(() => {
    const el = logBlockRef.value
    if (el) {
      el.scrollTop = el.scrollHeight
    }
  })
}

function startPolling(executionId: number) {
  stopPolling()
  pollTimer = window.setInterval(() => {
    executionStore.fetchExecution(executionId)
  }, 1000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function startFramePolling(executionId: number) {
  stopFramePolling()
  frameExecId = executionId
  frameVisible.value = true
  fetchFrame()
  frameTimer = window.setInterval(fetchFrame, 400)
}

function stopFramePolling() {
  if (frameTimer) {
    clearInterval(frameTimer)
    frameTimer = null
  }
  frameVisible.value = false
  if (liveFrameUrl.value) {
    URL.revokeObjectURL(liveFrameUrl.value)
  }
  liveFrameUrl.value = ''
  frameLoading = false
}

function fetchFrame() {
  if (frameLoading || !frameExecId) return
  frameLoading = true
  const url = `/api/executions/${frameExecId}/frame?t=${Date.now()}`
  fetch(url)
    .then(async (res) => {
      if (res.ok) {
        const blob = await res.blob()
        if (liveFrameUrl.value) {
          URL.revokeObjectURL(liveFrameUrl.value)
        }
        liveFrameUrl.value = URL.createObjectURL(blob)
      }
    })
    .catch(() => {})
    .finally(() => {
      frameLoading = false
    })
}

watch(
  () => props.execution?.id,
  (id) => {
    if (id) {
      connectWebSocket(id)
    } else {
      closeWebSocket()
    }
  },
  { immediate: true }
)

watch(
  [() => isRunning.value, () => props.execution?.id, () => props.visible],
  ([running, id, visible]) => {
    if (running && id && visible) {
      startPolling(id as number)
      startFramePolling(id as number)
    } else {
      stopPolling()
      stopFramePolling()
    }
  },
  { immediate: true }
)

watch(
  () => props.execution?.status,
  (newStatus, oldStatus) => {
    if (oldStatus === 'running' && (newStatus === 'success' || newStatus === 'failed')) {
      liveLogs.value = ''
    }
  }
)

watch(dialogVisible, (visible) => {
  if (visible) {
    const id = props.execution?.id
    if (id && !ws.value) {
      connectWebSocket(id)
    }
  } else {
    closeWebSocket()
    stopPolling()
  }
})
</script>

<template>
  <el-dialog v-model="dialogVisible" title="执行详情" width="min(1000px, 94vw)" destroy-on-close class="execution-dialog">
    <div v-if="execution" class="execution-panel">
      <div class="execution-meta">
        <el-descriptions :column="3" border>
          <el-descriptions-item label="执行 ID">#{{ execution.id }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="statusType">
              <el-icon v-if="isRunning" class="is-loading"><Loading /></el-icon>
              {{ statusText }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="模式">{{ execution.mode }}</el-descriptions-item>
          <el-descriptions-item label="开始时间">{{ formatDateTime(execution.started_at) }}</el-descriptions-item>
          <el-descriptions-item label="结束时间">{{ formatDateTime(execution.finished_at) }}</el-descriptions-item>
        </el-descriptions>
      </div>

      <div v-if="frameVisible" class="execution-section">
        <h4 class="execution-section-title"><span>实时画面</span><el-tag size="small" type="danger" effect="dark" class="live-tag">LIVE</el-tag></h4>
        <div class="frame-wrap">
          <img v-if="liveFrameUrl" :src="liveFrameUrl" class="frame-block" alt="浏览器实时画面" />
          <div v-else class="frame-placeholder">正在连接浏览器画面...</div>
        </div>
      </div>

      <div class="execution-grid">
        <div class="execution-section">
          <h4 class="execution-section-title">输入参数</h4>
          <pre class="json-block">{{ JSON.stringify(execution.inputs, null, 2) }}</pre>
        </div>
        <div class="execution-section">
          <h4 class="execution-section-title">输出结果</h4>
          <pre class="json-block">{{ formattedOutputs }}</pre>
        </div>
      </div>

      <div class="execution-section">
        <h4 class="execution-section-title">执行日志</h4>
        <pre ref="logBlockRef" class="log-block">{{ displayLogs }}</pre>
      </div>
    </div>
  </el-dialog>
</template>

<style scoped>
.execution-panel { display:flex; flex-direction:column; gap:16px; }
.execution-meta { margin:0; }
.execution-grid { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
.execution-section { min-width:0; margin:0; }
.execution-section-title { display:flex; align-items:center; gap:7px; margin:0 0 8px; color:#274c43; font-size:12px; font-weight:600; }
.json-block,.log-block { margin:0; padding:13px 14px; border-radius:11px; font-family:var(--wb-font-mono); font-size:11px; line-height:1.7; white-space:pre-wrap; word-break:break-all; max-height:280px; overflow:auto; }
.json-block { border:1px solid #dfece9; background:#f6faf9; color:#36584f; }
.log-block { background:#14332c; color:#d3eee5; min-height:130px; }
.live-tag { margin-left:3px; vertical-align:middle; }
.frame-wrap { border:1px solid #d7e7e3; border-radius:12px; background:#14332c; min-height:200px; display:flex; align-items:center; justify-content:center; overflow:hidden; }
.frame-block { display:block; width:100%; max-height:480px; object-fit:contain; }
.frame-placeholder { color:#84a69c; font-size:12px; padding:60px 0; }
.is-loading { animation:rotating 2s linear infinite; margin-right:4px; }
@keyframes rotating { from { transform:rotate(0deg); } to { transform:rotate(360deg); } }
@media(max-width:760px) { .execution-grid { grid-template-columns:1fr; } }
</style>
