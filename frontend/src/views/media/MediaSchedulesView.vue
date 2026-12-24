<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createMediaSchedule,
  createMediaScriptFromTemplate,
  deleteMediaSchedule,
  listMediaRuns,
  listMediaScheduleRuns,
  listMediaSchedules,
  listMediaScriptTemplates,
  runMediaSchedule,
  updateMediaSchedule,
} from '@/api/media'
import { listAccountBindings } from '@/api/accountBindings'
import { listScripts } from '@/api/scripts'
import { apiError } from '@/utils/apiError'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import { useExecutionStore } from '@/stores/executionStore'
import ExecutionPanel from '@/components/ExecutionPanel.vue'
import type { AccountBinding } from '@/types/accountBinding'
import type { Script } from '@/types/script'
import type { MediaScriptTemplate, MediaSchedule, MediaScheduleDraft, MediaTaskRun } from '@/types/media'
import { formatDateTime } from '@/utils/format'
import { ArrowDown, CircleCheckFilled, CircleCloseFilled, Clock, Loading, Plus, Refresh, VideoPlay, EditPen, Delete, Document, Connection } from '@element-plus/icons-vue'

const router = useRouter()
const wsStore = useWorkspaceStore()
const executionStore = useExecutionStore()

const tasks = ref<MediaSchedule[]>([])
const scripts = ref<Script[]>([])
const bindings = ref<AccountBinding[]>([])
const templates = ref<MediaScriptTemplate[]>([])
const loading = ref(false)
const runs = ref<MediaTaskRun[]>([])
const runsTotal = ref(0)
const runsTaskId = ref<number | null>(null)
const runsLoading = ref(false)
const runningIds = ref(new Set<number>())

const panelVisible = ref(false)
const panelExecutionId = ref<number | null>(null)

const presetIntervals = [
  { value: 30, label: '每 30 分钟' },
  { value: 60, label: '每小时' },
  { value: 180, label: '每 3 小时' },
  { value: 360, label: '每 6 小时' },
  { value: 720, label: '每 12 小时' },
  { value: 1440, label: '每天' },
  { value: 10080, label: '每周' },
]

const mediaWorkspace = computed(() => wsStore.workspaces.find(w => w.name === '媒体采集'))
const scheduleWorkspace = computed(() => mediaWorkspace.value ?? wsStore.currentWorkspace)
const currentTasks = computed(() => tasks.value)
const stats = computed(() => ({
  total: tasks.value.length,
  enabled: tasks.value.filter(t => t.enabled).length,
  failed: tasks.value.filter(t => t.last_status === 'failed').length,
  active: tasks.value.filter(t => t.last_status === 'pending').length,
}))

function scriptName(id: number) { return scripts.value.find(s => s.id === id)?.name ?? `脚本 #${id}` }
function bindingLabel(id: number | null) {
  if (!id) return '未指定'
  const b = bindings.value.find(x => x.id === id)
  return b ? `${b.platform_name} · ${b.account_name || b.account_id || `绑定 #${b.id}`}` : `绑定 #${id}`
}
function scheduleLabel(task: MediaSchedule) {
  if (task.schedule_type === 'cron') return `cron ${task.cron_expr}`
  const preset = presetIntervals.find(p => p.value === task.interval_minutes)
  return preset ? preset.label : `每 ${task.interval_minutes} 分钟`
}
function statusClass(status: string) {
  return ({ success: 'is-success', failed: 'is-danger', running: 'is-primary', pending: 'is-info' } as Record<string, string>)[status] ?? ''
}
function statusText(status: string) {
  return ({ success: '成功', failed: '失败', running: '运行中', pending: '排队中' } as Record<string, string>)[status] ?? status
}

async function refresh(silent = false) {
  if (!silent) loading.value = true
  try {
    const [t, s, b, tpl] = await Promise.all([
      listMediaSchedules(),
      listScripts(),
      listAccountBindings(),
      listMediaScriptTemplates(),
    ])
    tasks.value = t.data
    scripts.value = s.data
    bindings.value = b.data
    templates.value = tpl.data
  } catch (e) {
    if (!silent) ElMessage.error(apiError(e))
  } finally {
    loading.value = false
  }
}

// ---- 新建 / 编辑 ----
const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const saving = ref(false)
const form = reactive({
  workspace_id: 0,
  name: '',
  description: '',
  script_id: 0,
  binding_id: null as number | null,
  media_account_id: null as number | null,
  platform: '',
  schedule_type: 'interval' as 'interval' | 'cron',
  interval_minutes: 360,
  cron_expr: '0 9 * * *',
  enabled: true,
  deep_scan_enabled: true,
  deep_scan_interval_days: 7,
  inputsText: '{}',
})

const workspaceScripts = computed(() =>
  scripts.value.filter(s => s.workspace_id === form.workspace_id || s.workspace_id == null),
)
const dialogScript = computed(() => scripts.value.find(s => s.id === form.script_id))
const hasDeepScan = computed(() => {
  const script = dialogScript.value
  return Boolean(script?.code.includes('from app.engine.douyin_public import collect_public_douyin') ||
    script?.inherit_global && script.code.includes('from app.engine.media_scan import MediaScan') &&
    (form.binding_id || script.binding_ids?.length === 1))
})
const dialogScriptInputs = computed(() => dialogScript.value?.inputs ?? [])
const scriptBindings = computed(() => {
  const s = dialogScript.value
  if (!s) return []
  return bindings.value.filter(b => (s.binding_ids ?? []).includes(b.id))
})
const isPublicDouyin = computed(() =>
  Boolean(dialogScript.value?.code.includes('from app.engine.douyin_public import collect_public_douyin')))
const dialogBindingOptions = computed(() => bindings.value.filter(b => isPublicDouyin.value
  ? b.platform === 'douyin' && b.enabled && b.last_probe_status !== 'invalid'
  : !form.platform || b.platform === form.platform))

const cronPreview = ref('')
const cronError = ref('')
function computeCronPreview() {
  cronError.value = ''
  cronPreview.value = ''
  if (form.schedule_type !== 'cron') return
  const parts = form.cron_expr.trim().split(/\s+/)
  if (parts.length !== 5) { cronError.value = 'cron 表达式需为 5 段：分 时 日 月 周'; return }
  const ranges: [number, number][] = [[0, 59], [0, 23], [1, 31], [1, 12], [0, 7]]
  for (let i = 0; i < 5; i++) {
    if (!validCronField(parts[i]!, ranges[i]![0], ranges[i]![1])) {
      cronError.value = `第 ${i + 1} 段格式错误或超出范围 ${ranges[i]![0]}-${ranges[i]![1]}`
      return
    }
  }
  cronPreview.value = '表达式格式正确，保存后由服务端计算下次运行时间'
}
function validCronField(field: string, low: number, high: number) {
  return field.split(',').every(part => {
    const [base, step] = part.split('/')
    if (step !== undefined && !/^\d+$/.test(step)) return false
    if (step !== undefined && Number(step) <= 0) return false
    if (base === '*') return true
    if (base!.includes('-')) {
      const [a, b] = base!.split('-')
      if (!/^\d+$/.test(a ?? '') || !/^\d+$/.test(b ?? '')) return false
      return Number(a) >= low && Number(b) <= high && Number(a) <= Number(b)
    }
    return /^\d+$/.test(base ?? '') && Number(base) >= low && Number(base) <= high
  })
}
watch(() => [form.schedule_type, form.cron_expr], computeCronPreview)

function openCreate() {
  editingId.value = null
  form.workspace_id = scheduleWorkspace.value?.id ?? 0
  form.name = ''
  form.description = ''
  form.script_id = workspaceScripts.value[0]?.id ?? 0
  form.binding_id = null
  form.media_account_id = null
  form.platform = ''
  form.schedule_type = 'interval'
  form.interval_minutes = 360
  form.cron_expr = '0 9 * * *'
  form.enabled = true
  form.deep_scan_enabled = true
  form.deep_scan_interval_days = 7
  form.inputsText = '{}'
  dialogVisible.value = true
  computeCronPreview()
}

function openEdit(row: MediaSchedule) {
  editingId.value = row.id
  form.workspace_id = row.workspace_id
  form.name = row.name
  form.description = row.description
  form.script_id = row.script_id
  form.binding_id = row.binding_id
  form.media_account_id = row.media_account_id
  form.platform = row.platform
  form.schedule_type = row.schedule_type
  form.interval_minutes = row.interval_minutes
  form.cron_expr = row.cron_expr || '0 9 * * *'
  form.enabled = row.enabled
  form.deep_scan_enabled = row.deep_scan_enabled
  form.deep_scan_interval_days = row.deep_scan_interval_days
  form.inputsText = JSON.stringify(row.inputs ?? {}, null, 2)
  dialogVisible.value = true
  computeCronPreview()
}

watch(() => form.script_id, () => {
  if (form.binding_id && !bindings.value.some(b => b.id === form.binding_id)) form.binding_id = null
})

function buildInputs(): Record<string, unknown> | null {
  const text = form.inputsText.trim() || '{}'
  try {
    const parsed = JSON.parse(text)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      ElMessage.warning('输入参数必须是 JSON 对象，例如 {"max_pages": 10}')
      return null
    }
    return parsed
  } catch {
    ElMessage.warning('输入参数不是合法 JSON，请检查格式')
    return null
  }
}

async function saveSchedule() {
  if (!form.name.trim()) { ElMessage.warning('请填写任务名称'); return }
  if (!form.workspace_id) { ElMessage.warning('请选择项目空间'); return }
  if (!form.script_id) { ElMessage.warning('请选择采集脚本'); return }
  if (form.schedule_type === 'cron' && cronError.value) { ElMessage.warning(cronError.value); return }
  if (hasDeepScan.value && form.deep_scan_enabled &&
    (!Number.isInteger(form.deep_scan_interval_days) || form.deep_scan_interval_days < 1 || form.deep_scan_interval_days > 365)) {
    ElMessage.warning('深扫间隔须为 1 到 365 天')
    return
  }
  const inputs = buildInputs()
  if (inputs === null) return
  const payload: MediaScheduleDraft = {
    workspace_id: form.workspace_id,
    name: form.name.trim(),
    description: form.description,
    script_id: form.script_id,
    binding_id: form.binding_id ?? null,
    media_account_id: form.media_account_id,
    platform: form.platform,
    inputs,
    schedule_type: form.schedule_type,
    interval_minutes: Number(form.interval_minutes) || 360,
    cron_expr: form.schedule_type === 'cron' ? form.cron_expr.trim() : '',
    enabled: form.enabled,
    deep_scan_enabled: form.deep_scan_enabled,
    deep_scan_interval_days: form.deep_scan_interval_days,
  }
  saving.value = true
  try {
    if (editingId.value) {
      await updateMediaSchedule(editingId.value, payload)
      ElMessage.success('任务已更新')
    } else {
      await createMediaSchedule(payload)
      ElMessage.success('任务已创建')
    }
    dialogVisible.value = false
    await refresh(true)
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    saving.value = false
  }
}

async function toggleEnabled(row: MediaSchedule, value: boolean) {
  const payload: MediaScheduleDraft = {
    workspace_id: row.workspace_id,
    name: row.name,
    description: row.description,
    script_id: row.script_id,
    binding_id: row.binding_id,
    media_account_id: row.media_account_id,
    platform: row.platform,
    inputs: row.inputs,
    schedule_type: row.schedule_type,
    interval_minutes: row.interval_minutes,
    cron_expr: row.cron_expr,
    enabled: value,
  }
  try {
    const response = await updateMediaSchedule(row.id, payload)
    Object.assign(row, response.data)
  } catch (e) {
    ElMessage.error(apiError(e))
    await refresh(true)
  }
}

async function runNow(row: MediaSchedule, mode: 'normal' | 'deep' = 'normal') {
  runningIds.value.add(row.id)
  runningIds.value = new Set(runningIds.value)
  try {
    const r = (await runMediaSchedule(row.id, mode)).data
    if (r.status === 'failed') {
      ElMessage.error(r.error || '触发失败')
    } else {
      ElMessage.success(mode === 'deep' ? '已提交历史深扫' : '已提交执行')
      if (r.execution_id) {
        panelExecutionId.value = r.execution_id
        await executionStore.fetchExecution(r.execution_id)
        panelVisible.value = true
      }
    }
    await refresh(true)
    if (runsTaskId.value === row.id) await openRuns(row.id)
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    runningIds.value.delete(row.id)
    runningIds.value = new Set(runningIds.value)
  }
}

async function removeTask(row: MediaSchedule) {
  try {
    await ElMessageBox.confirm(`确定删除定时采集任务「${row.name}」吗？已产生的执行记录会保留。`, '删除任务', {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消',
    })
    await deleteMediaSchedule(row.id)
    ElMessage.success('任务已删除')
    if (runsTaskId.value === row.id) { runsTaskId.value = null; runs.value = [] }
    await refresh(true)
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(apiError(e))
  }
}

async function openRuns(taskId: number | null) {
  runsTaskId.value = taskId
  runsLoading.value = true
  try {
    const r = taskId ? (await listMediaScheduleRuns(taskId, 0, 20)).data : (await listMediaRuns(0, 20)).data
    runs.value = r.items
    runsTotal.value = r.total
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    runsLoading.value = false
  }
}

async function viewRunExecution(run: MediaTaskRun) {
  if (!run.execution_id) { ElMessage.info(run.error || '该次运行没有执行记录'); return }
  panelExecutionId.value = run.execution_id
  await executionStore.fetchExecution(run.execution_id)
  panelVisible.value = true
}

// ---- 脚本模板 ----
const templateVisible = ref(false)
const templateKey = ref('')
const templateWorkspace = ref(0)
const templateBinding = ref<number | null>(null)
const creatingTemplate = ref(false)
const selectedTemplate = computed(() => templates.value.find(t => t.key === templateKey.value))
const templateBindingOptions = computed(() =>
  bindings.value.filter(b => !selectedTemplate.value?.platform || b.platform === selectedTemplate.value.platform),
)

function openTemplate(key?: string) {
  templateKey.value = key || templates.value[0]?.key || ''
  templateWorkspace.value = wsStore.currentWorkspaceId ?? 0
  templateBinding.value = null
  templateVisible.value = true
}

async function createFromTemplate() {
  if (!templateKey.value) { ElMessage.warning('请选择脚本模板'); return }
  if (!selectedTemplate.value?.platform && !templateWorkspace.value) { ElMessage.warning('请选择项目空间'); return }
  creatingTemplate.value = true
  try {
    const res = await createMediaScriptFromTemplate(templateKey.value, selectedTemplate.value?.platform ? undefined : templateWorkspace.value, templateBinding.value)
    ElMessage.success('采集脚本已创建，可继续编辑并运行验证')
    templateVisible.value = false
    router.push(`/scripts/${res.data.id}`)
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    creatingTemplate.value = false
  }
}

onMounted(async () => {
  await wsStore.fetchWorkspaces()
  await refresh()
})
</script>

<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><Clock /></el-icon></span>
        <div>
          <h2 class="wb-page-title">定时采集 <span class="media-count">{{ stats.total }}</span></h2>
          <p class="wb-page-subtitle">内置平台脚本定时优先查新，并按账号错峰刷新历史作品。立即运行按脚本设置采集。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :icon="Document" @click="openTemplate()">从模板创建脚本</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="refresh()">刷新</el-button>
        <el-button type="primary" :icon="Plus" @click="openCreate">新建定时任务</el-button>
      </div>
    </div>

    <div class="media-overview">
      <div class="media-stat"><span class="media-stat-icon"><el-icon><Clock /></el-icon></span><div><strong>{{ stats.total }}</strong><span>定时任务</span></div></div>
      <div class="media-stat"><span class="media-stat-icon is-success"><el-icon><CircleCheckFilled /></el-icon></span><div><strong>{{ stats.enabled }}</strong><span>已启用</span></div></div>
      <div class="media-stat"><span class="media-stat-icon is-primary"><el-icon><Loading /></el-icon></span><div><strong>{{ stats.active }}</strong><span>最近运行中 / 排队</span></div></div>
      <div class="media-stat"><span class="media-stat-icon is-danger"><el-icon><CircleCloseFilled /></el-icon></span><div><strong>{{ stats.failed }}</strong><span>最近失败</span></div></div>
    </div>

    <div class="wb-notice">
      <el-icon><Connection /></el-icon>
      <div><strong>作品字段约定：</strong>脚本输出 <code>OUTPUTS["items"]</code> 为作品列表（含 <code>work_id/aweme_id</code>、标题、播放/点赞/评论/分享/收藏、发布时间的常见字段别名），执行成功后自动按 (账号, 作品 ID) 幂等入库并更新账号统计；可只读 <code>OUTPUTS["account_total"]</code> 与 <code>OUTPUTS["account_name"]</code>。定时任务可指定账号绑定，未指定时按脚本绑定/起始域名自动匹配。</div>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <span class="wb-muted wb-small">默认空间：{{ scheduleWorkspace?.name || '—' }}</span>
        </div>
        <span class="wb-result-count">共 {{ currentTasks.length }} 个任务</span>
      </div>
      <div class="wb-panel__body is-flush">
        <el-empty v-if="!loading && !currentTasks.length" class="media-empty" description="还没有定时采集任务，创建任务前可以先从采集脚本模板生成一个作品采集脚本。">
          <el-button :icon="Document" @click="openTemplate()">从模板创建脚本</el-button>
          <el-button type="primary" :icon="Plus" @click="openCreate">新建定时任务</el-button>
        </el-empty>
        <div v-else v-loading="loading" class="media-table-scroll">
          <el-table :data="currentTasks" row-key="id">
            <el-table-column label="任务" min-width="210">
              <template #default="{ row }">
                <div class="wb-stack">
                  <strong class="task-name">{{ row.name }}</strong>
                  <span class="wb-faint wb-small wb-ellipsis">{{ row.description || `脚本：${scriptName(row.script_id)}` }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="脚本" min-width="170">
              <template #default="{ row }">
                <div class="wb-stack">
                  <span class="task-script">{{ scriptName(row.script_id) }}</span>
                  <span class="wb-faint wb-small">输入 {{ Object.keys(row.inputs || {}).length ? JSON.stringify(row.inputs) : '默认' }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="账号绑定" min-width="150">
              <template #default="{ row }"><span class="task-binding">{{ scripts.find(script => script.id === row.script_id)?.code.includes('from app.engine.douyin_public import collect_public_douyin') ? '公开主页' : bindingLabel(row.binding_id) }}</span></template>
            </el-table-column>
            <el-table-column label="调度" width="150">
              <template #default="{ row }">
                <div class="wb-stack">
                  <span class="task-schedule">{{ scheduleLabel(row) }}</span>
                  <span class="wb-faint wb-small">{{ row.enabled ? `下次 ${formatDateTime(row.next_run_at)}` : '已停用' }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="下次深扫" width="172">
              <template #default="{ row }">
                <span v-if="row.next_deep_scan_at" :title="formatDateTime(row.next_deep_scan_at)">{{ formatDateTime(row.next_deep_scan_at) }}</span>
                <span v-else class="wb-faint wb-small">{{ !row.enabled ? '已停用' : row.deep_scan_enabled ? '—' : '已关闭' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="最近运行" width="180">
              <template #default="{ row }">
                <div class="wb-stack">
                  <span v-if="row.last_status" class="wb-chip" :class="statusClass(row.last_status)"><i class="wb-dot" />{{ statusText(row.last_status) }}</span>
                  <span v-else class="wb-faint wb-small">尚未运行</span>
                  <span v-if="row.last_run_at" class="wb-faint wb-small">{{ formatDateTime(row.last_run_at) }}</span>
                  <span v-if="row.last_error" class="task-error" :title="row.last_error">{{ row.last_error }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="启用" width="86">
              <template #default="{ row }">
                <el-switch :model-value="row.enabled" @change="(v: boolean) => toggleEnabled(row, v)" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="235" fixed="right">
              <template #default="{ row }">
                <div class="task-actions">
                  <div class="task-run-controls">
                    <el-button class="task-run-action" :class="{ 'has-options': row.supports_deep_scan }"
                      type="primary" :icon="VideoPlay" :loading="runningIds.has(row.id)" @click="runNow(row)">立即运行</el-button>
                    <el-dropdown v-if="row.supports_deep_scan" trigger="click" :disabled="runningIds.has(row.id)"
                      @command="runNow(row, 'deep')">
                      <button type="button" class="task-run-options" aria-label="更多运行选项" title="更多运行选项"
                        :disabled="runningIds.has(row.id)">
                        <el-icon><ArrowDown /></el-icon>
                      </button>
                      <template #dropdown>
                        <el-dropdown-menu><el-dropdown-item command="deep">立即深扫</el-dropdown-item></el-dropdown-menu>
                      </template>
                    </el-dropdown>
                  </div>
                  <div class="task-secondary-actions" role="group" aria-label="任务管理">
                    <button type="button" class="task-icon-action" aria-label="编辑任务" title="编辑任务" @click="openEdit(row)">
                      <el-icon><EditPen /></el-icon>
                    </button>
                    <button type="button" class="task-icon-action" aria-label="运行记录" title="运行记录" @click="openRuns(row.id)">
                      <el-icon><Clock /></el-icon>
                    </button>
                    <button type="button" class="task-icon-action is-danger" aria-label="删除任务" title="删除任务" @click="removeTask(row)">
                      <el-icon><Delete /></el-icon>
                    </button>
                  </div>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
      <div class="wb-panel__foot">
        <span class="wb-panel__hint">固定间隔任务以保存时间为起点计算下次运行；cron 任务按 5 段表达式（分 时 日 月 周）计算，时区为服务器本地时间。</span>
        <el-button link type="primary" @click="openRuns(null)">查看全部运行记录</el-button>
      </div>
    </div>

    <!-- 运行记录面板 -->
    <div v-if="runsTaskId !== null || runs.length" class="wb-panel">
      <div class="wb-panel__head">
        <h2 class="wb-panel__title"><el-icon><Clock /></el-icon>运行记录</h2>
        <div class="wb-inline">
          <span class="wb-panel__hint">{{ runsTaskId ? `任务 #${runsTaskId}` : '全部定时任务' }} · 共 {{ runsTotal }} 条</span>
          <el-button size="small" @click="openRuns(runsTaskId)">刷新</el-button>
          <el-button size="small" link @click="runsTaskId = null; runs = []; runsTotal = 0">收起</el-button>
        </div>
      </div>
      <div class="wb-panel__body is-flush">
        <el-empty v-if="!runsLoading && !runs.length" description="暂无运行记录" :image-size="60" />
        <div v-else v-loading="runsLoading" class="media-table-scroll">
          <el-table :data="runs" row-key="id">
            <el-table-column label="运行 ID" width="90"><template #default="{ row }"><span class="wb-mono">#{{ row.id }}</span></template></el-table-column>
            <el-table-column label="任务" width="110"><template #default="{ row }"><span class="wb-mono">#{{ row.task_id }}</span></template></el-table-column>
            <el-table-column label="触发方式" width="90"><template #default="{ row }"><span class="wb-chip" :class="row.trigger === 'manual' ? 'is-info' : 'is-primary'">{{ row.trigger === 'manual' ? '手动' : '定时' }}</span></template></el-table-column>
            <el-table-column label="状态" width="110">
              <template #default="{ row }"><span v-if="row.status" class="wb-chip" :class="statusClass(row.status)"><i class="wb-dot" />{{ statusText(row.status) }}</span></template>
            </el-table-column>
            <el-table-column label="执行 ID" width="100"><template #default="{ row }"><span class="wb-mono">{{ row.execution_id ? `#${row.execution_id}` : '—' }}</span></template></el-table-column>
            <el-table-column label="触发时间" width="160"><template #default="{ row }"><span class="media-time">{{ formatDateTime(row.started_at) }}</span></template></el-table-column>
            <el-table-column label="结束时间" width="160"><template #default="{ row }"><span class="media-time">{{ formatDateTime(row.finished_at) }}</span></template></el-table-column>
            <el-table-column label="错误" min-width="180" show-overflow-tooltip><template #default="{ row }"><span :class="row.error ? 'task-error' : 'wb-faint'">{{ row.error || '—' }}</span></template></el-table-column>
            <el-table-column label="操作" width="110" fixed="right">
              <template #default="{ row }">
                <el-button size="small" type="primary" plain :disabled="!row.execution_id" @click="viewRunExecution(row)">执行详情</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
    </div>

    <!-- 新建 / 编辑任务 -->
    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑定时采集任务' : '新建定时采集任务'" width="min(660px, 94vw)" top="6vh">
      <el-form label-width="96px">
        <el-form-item label="所属空间">
          <el-select v-model="form.workspace_id" style="width:100%" @change="form.script_id = workspaceScripts[0]?.id ?? 0">
            <el-option v-for="w in wsStore.workspaces" :key="w.id" :label="w.name" :value="w.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="任务名称"><el-input v-model="form.name" maxlength="255" placeholder="例如：每日抖音账号作品采集" /></el-form-item>
        <el-form-item label="任务说明"><el-input v-model="form.description" type="textarea" :rows="2" placeholder="可选，说明采集目的与注意事项" /></el-form-item>
        <el-form-item label="采集脚本">
          <el-select v-model="form.script_id" filterable style="width:100%" placeholder="选择同一空间下的采集脚本">
            <el-option v-for="s in workspaceScripts" :key="s.id" :label="`${s.name}（#${s.id}）`" :value="s.id" />
          </el-select>
          <div v-if="!workspaceScripts.length" class="wb-hint">当前空间还没有采集脚本，请先 <el-button link type="primary" @click="dialogVisible = false; openTemplate()">从模板创建脚本</el-button> 或到脚本管理新建。</div>
        </el-form-item>
        <el-form-item :label="isPublicDouyin ? '访客账号' : '账号绑定'">
          <el-select v-model="form.binding_id" clearable style="width:100%" placeholder="可选：指定该任务使用的账号绑定（写入脚本绑定）">
            <el-option v-for="b in dialogBindingOptions" :key="b.id" :label="`${b.platform_name} · ${b.account_name || b.account_id || `绑定 #${b.id}`}${b.last_probe_status === 'invalid' ? '（登录态失效）' : ''}`" :value="b.id" />
          </el-select>
          <div class="wb-hint">
            <template v-if="isPublicDouyin">可选。使用你已登录的抖音主站账号浏览目标主页；目标账号无需授权。<router-link v-if="!dialogBindingOptions.length" to="/account-bindings">去登录抖音主站</router-link></template>
            <template v-else-if="scriptBindings.length">脚本已指定绑定：{{ scriptBindings.map(b => b.account_name || `#${b.id}`).join('、') }}；任务绑定为空时沿用脚本绑定。</template>
            <template v-else>未指定时按脚本绑定或起始 URL 域名自动匹配各平台最早启用的绑定。</template>
          </div>
        </el-form-item>
        <el-form-item label="输入参数">
          <el-input v-model="form.inputsText" type="textarea" :rows="3" placeholder='JSON 对象，例如 {"max_pages": 10}' />
          <div v-if="dialogScriptInputs.length" class="wb-hint">
            脚本输入定义：<template v-for="(inp, i) in dialogScriptInputs" :key="inp.name">{{ i ? '、' : '' }}{{ inp.name }}（{{ inp.type }}{{ inp.required === false ? '，可选' : '，必填' }}{{ inp.default !== undefined && inp.default !== null ? `，默认 ${inp.default}` : '' }}）</template>
          </div>
        </el-form-item>
        <el-form-item label="调度方式">
          <el-radio-group v-model="form.schedule_type">
            <el-radio-button value="interval">固定间隔</el-radio-button>
            <el-radio-button value="cron">cron 表达式</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="form.schedule_type === 'interval'" label="运行间隔">
          <div class="schedule-interval-row">
            <el-select v-model="form.interval_minutes" class="wb-filter--wide" filterable allow-create default-first-option>
              <el-option v-for="p in presetIntervals" :key="p.value" :label="p.label" :value="p.value" />
            </el-select>
            <span class="wb-muted wb-small">分钟（{{ form.interval_minutes }} 分钟 = {{ (form.interval_minutes / 60).toFixed(1) }} 小时）</span>
          </div>
        </el-form-item>
        <el-form-item v-else label="cron 表达式">
          <el-input v-model="form.cron_expr" placeholder="分 时 日 月 周，例如 0 9 * * 1-5" />
          <div v-if="cronError" class="task-error">{{ cronError }}</div>
          <div v-else-if="cronPreview" class="wb-hint">{{ cronPreview }}</div>
          <div class="wb-hint">常用：<code>0 9 * * *</code> 每天 9 点 · <code>0 9 * * 1-5</code> 工作日 9 点 · <code>*/30 * * * *</code> 每 30 分钟 · <code>0 3 1 * *</code> 每月 1 日 3 点</div>
        </el-form-item>
        <template v-if="hasDeepScan">
          <el-form-item label="历史深扫">
            <el-switch v-model="form.deep_scan_enabled" aria-label="启用历史深扫" />
            <span class="wb-muted wb-small schedule-enable-hint">到期后的下一次定时运行会刷新历史作品。</span>
          </el-form-item>
          <el-form-item v-if="form.deep_scan_enabled" label="深扫间隔">
            <div class="schedule-interval-row">
              <el-input-number v-model="form.deep_scan_interval_days" :min="1" :max="365" :precision="0" aria-label="深扫间隔天数" />
              <span class="wb-muted wb-small">天</span>
            </div>
          </el-form-item>
        </template>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
          <span class="wb-muted wb-small schedule-enable-hint">{{ form.enabled ? '保存后按计划自动触发' : '保存后不自动触发，可手动运行' }}</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveSchedule">保存任务</el-button>
      </template>
    </el-dialog>

    <!-- 从模板创建脚本 -->
    <el-dialog v-model="templateVisible" title="从媒体采集脚本模板创建" width="min(860px, 95vw)" top="5vh">
      <div class="template-layout">
        <div class="template-list">
          <button
            v-for="t in templates"
            :key="t.key"
            type="button"
            class="template-item"
            :class="{ 'is-active': t.key === templateKey }"
            @click="templateKey = t.key; templateBinding = null"
          >
            <strong>{{ t.name }}</strong>
            <span class="wb-faint wb-small">{{ t.platform_name }} · 建议每 {{ Math.round(t.suggested_interval_minutes / 60) || 1 }} 小时</span>
          </button>
        </div>
        <div v-if="selectedTemplate" class="template-detail">
          <h3>{{ selectedTemplate.name }}</h3>
          <p class="wb-hint">{{ selectedTemplate.description }}</p>
          <div class="template-meta">
            <el-form label-width="90px">
              <el-form-item v-if="!selectedTemplate.platform" label="项目空间">
                <el-select v-model="templateWorkspace" style="width:100%">
                  <el-option v-for="w in wsStore.workspaces" :key="w.id" :label="w.name" :value="w.id" />
                </el-select>
              </el-form-item>
              <el-form-item label="使用账号绑定">
                <el-select v-model="templateBinding" clearable style="width:100%" :placeholder="selectedTemplate.platform ? '可选：选择该平台账号绑定' : '通用模板无需绑定'">
                  <el-option v-for="b in templateBindingOptions" :key="b.id" :label="`${b.platform_name} · ${b.account_name || b.account_id || `绑定 #${b.id}`}`" :value="b.id" />
                </el-select>
                <div v-if="selectedTemplate.platform && !templateBindingOptions.length" class="wb-hint">还没有该平台账号绑定，可创建后在脚本编辑页再选择，或先到「账号绑定」扫码。</div>
              </el-form-item>
            </el-form>
          </div>
          <div class="template-meta-row">
            <span class="wb-chip is-primary">{{ selectedTemplate.platform_name }}</span>
            <span v-if="selectedTemplate.start_url" class="wb-faint wb-small wb-ellipsis">{{ selectedTemplate.start_url }}</span>
          </div>
          <pre class="wb-code-block template-code">{{ selectedTemplate.code }}</pre>
        </div>
      </div>
      <template #footer>
        <el-button @click="templateVisible = false">取消</el-button>
        <el-button type="primary" :loading="creatingTemplate" :disabled="!templateKey" @click="createFromTemplate">创建采集脚本</el-button>
      </template>
    </el-dialog>

    <ExecutionPanel
      v-model:visible="panelVisible"
      :execution="executionStore.currentExecution?.id === panelExecutionId ? executionStore.currentExecution : null"
    />
  </div>
</template>

<style scoped>
.media-count { display:inline-flex; margin-left:6px; padding:1px 8px; border-radius:999px; background:#e7f3f1; color:#138575; font-size:11px; vertical-align:middle; }
.media-overview { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; }
.media-stat { display:flex; align-items:center; gap:11px; padding:12px 14px; border:1px solid #e3eeeb; border-radius:14px; background:#fff; box-shadow:0 2px 10px rgba(23,58,50,.04); min-width:0; }
.media-stat-icon { width:34px; height:34px; border-radius:10px; display:inline-flex; align-items:center; justify-content:center; flex-shrink:0; background:#e7f3f1; color:#138575; }
.media-stat-icon.is-primary { background:#e7f3f1; color:#138575; }
.media-stat-icon.is-success { background:#e6f5ef; color:#0e7661; }
.media-stat-icon.is-danger { background:#fdeaea; color:#d64545; }
.media-stat div { display:flex; flex-direction:column; gap:1px; min-width:0; }
.media-stat strong { color:#173f36; font-size:18px; font-weight:700; line-height:1.25; }
.media-stat span:last-child { color:#8ca09a; font-size:11px; white-space:nowrap; }
.media-empty { padding:42px 16px; }
.media-table-scroll { overflow-x:auto; }
.task-actions { display:flex; align-items:center; gap:8px; white-space:nowrap; }
.task-actions .task-run-action {
  height:30px;
  margin:0;
  padding-inline:8px;
  border-radius:8px;
  font-size:12px;
  font-weight:650;
  flex:none;
  --el-button-bg-color:#e8f5ef;
  --el-button-border-color:#c9e6da;
  --el-button-text-color:#176652;
  --el-button-hover-bg-color:#d8efe5;
  --el-button-hover-border-color:#a9d7c6;
  --el-button-hover-text-color:#13543f;
  --el-button-active-bg-color:#cde8dc;
  --el-button-active-border-color:#a9d7c6;
  --el-button-active-text-color:#13543f;
}
.task-run-controls { display:flex; align-items:center; flex:none; }
.task-run-action.has-options { border-start-end-radius:0; border-end-end-radius:0; }
.task-run-options { display:grid; place-items:center; width:24px; height:30px; padding:0; border:1px solid #c9e6da; border-left:0; border-radius:0 8px 8px 0; background:#e8f5ef; color:#176652; cursor:pointer; }
.task-run-options:hover { background:#d8efe5; }
.task-run-options:disabled { cursor:wait; opacity:.6; }
.task-secondary-actions { display:flex; flex:none; align-items:center; height:30px; padding-inline:2px; border-radius:8px; border:1px solid #e1ebe6; background:#f7faf8; }
.task-icon-action {
  display:grid;
  place-items:center;
  width:26px;
  height:24px;
  padding:0;
  border:0;
  border-radius:5px;
  background:transparent;
  color:#567267;
  font-size:15px;
  cursor:pointer;
  transition:background-color .16s ease, color .16s ease;
}
.task-icon-action:hover { background:#e4f0ea; color:#176652; }
.task-icon-action.is-danger { color:#97615f; }
.task-icon-action.is-danger:hover { background:#fbe9e7; color:#a83030; }
.task-icon-action:focus-visible { outline:2px solid #138575; outline-offset:1px; }
@media (prefers-reduced-motion: reduce) { .task-icon-action { transition:none; } }
.task-name { font-size:12px; color:#173f36; font-weight:600; }
.task-script { font-size:12px; color:#405a53; font-weight:600; }
.task-binding, .task-schedule { font-size:12px; color:#405a53; }
.task-error { font-size:11px; color:#c54141; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:100%; }
.media-time { color:#7a8f89; font-size:11px; white-space:nowrap; }
.schedule-interval-row { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.schedule-enable-hint { margin-left:10px; }
.template-layout { display:grid; grid-template-columns: 220px minmax(0, 1fr); gap:16px; min-height:360px; }
.template-list { display:flex; flex-direction:column; gap:8px; }
.template-item { display:flex; flex-direction:column; gap:3px; text-align:left; padding:10px 12px; border:1px solid #e3eeeb; border-radius:10px; background:#fff; cursor:pointer; }
.template-item strong { font-size:12px; color:#173f36; }
.template-item.is-active { border-color:#138575; background:#eef8f6; }
.template-detail { display:flex; flex-direction:column; gap:10px; min-width:0; }
.template-detail h3 { margin:0; font-size:14px; color:#173f36; }
.template-detail .wb-hint { margin:0; }
.template-meta-row { display:flex; align-items:center; gap:8px; min-width:0; }
.template-code { max-height:260px; font-size:11px; }
@media(max-width:900px) { .media-overview { grid-template-columns:repeat(2,minmax(0,1fr)); } .template-layout { grid-template-columns:1fr; } .template-list { flex-direction:row; overflow-x:auto; } .template-item { min-width:170px; } }
</style>
