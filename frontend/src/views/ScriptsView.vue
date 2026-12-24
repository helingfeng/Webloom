<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useScriptStore } from '@/stores/scriptStore'
import { useExecutionStore } from '@/stores/executionStore'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import { listExecutions } from '@/api/executions'
import { apiError } from '@/utils/apiError'
import ExecutionPanel from '@/components/ExecutionPanel.vue'
import { formatDateTime } from '@/utils/format'
import type { Execution } from '@/types/execution'
import type { Script } from '@/types/script'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Refresh, Search } from '@element-plus/icons-vue'

const router = useRouter()
const scriptStore = useScriptStore()
const executionStore = useExecutionStore()
const wsStore = useWorkspaceStore()

watch(
  () => wsStore.currentWorkspaceId,
  (id) => scriptStore.fetchScripts(id ?? undefined),
  { immediate: true }
)

const search = ref('')
const inputFilter = ref('')

const filteredScripts = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  return scriptStore.scripts.filter((script) => {
    const inputs = script.inputs?.length ?? 0
    if (inputFilter.value === 'with' && inputs === 0) return false
    if (inputFilter.value === 'without' && inputs > 0) return false
    if (!keyword) return true
    return [script.name, script.description, script.start_url, script.id].join(' ').toLowerCase().includes(keyword)
  })
})
const withInputsCount = computed(() => scriptStore.scripts.filter(s => (s.inputs?.length ?? 0) > 0).length)

// 执行记录弹窗（局部状态，不污染全局 executionStore 分页）
const execDialogVisible = ref(false)
const execDialogScriptName = ref('')
const execItems = ref<Execution[]>([])
const execLoading = ref(false)
const panelVisible = ref(false)

async function openExecDialog(row: { id: number; name: string }) {
  execDialogScriptName.value = row.name
  execDialogVisible.value = true
  execLoading.value = true
  try {
    const res = await listExecutions(0, 100, undefined, row.id)
    execItems.value = res.data.items
  } catch (error) {
    ElMessage.error('获取执行记录失败')
    console.error(error)
  } finally {
    execLoading.value = false
  }
}

async function viewExecution(id: number) {
  execDialogVisible.value = false
  await executionStore.fetchExecution(id)
  panelVisible.value = true
}

function handleEdit(id: number) { router.push(`/scripts/${id}`) }
function handleCreate() { router.push('/scripts/new') }

function statusClass(status: string) {
  return ({ success: 'is-success', failed: 'is-danger', running: 'is-primary', pending: 'is-info' } as Record<string, string>)[status] ?? 'is-info'
}
function statusText(status: string) {
  return ({ success: '成功', failed: '失败', running: '运行中', pending: '排队中' } as Record<string, string>)[status] ?? status
}

async function handleDelete(id: number) {
  try {
    await ElMessageBox.confirm('确定删除该脚本吗？删除后不可恢复。', '删除脚本', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await scriptStore.deleteScript(id)
    ElMessage.success('删除成功')
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error(apiError(error))
      console.error(error)
    }
  }
}

const selectedScripts = ref<Script[]>([])
const runningIds = ref(new Set<number>())

async function handleRun(row: Script) {
  if ((row.inputs?.length ?? 0) > 0) {
    ElMessage.info('该脚本有输入变量，请在运行配置中填写后运行')
    router.push(`/scripts/${row.id}`)
    return
  }
  runningIds.value.add(row.id)
  runningIds.value = new Set(runningIds.value)
  try {
    const result = await scriptStore.runScript(row.id, { mode: 'manual', inputs: {} })
    if (result.execution_id) await executionStore.fetchExecution(result.execution_id)
    panelVisible.value = true
  } catch (error) {
    ElMessage.error('运行请求失败')
    console.error(error)
  } finally {
    runningIds.value.delete(row.id)
    runningIds.value = new Set(runningIds.value)
  }
}

function handleSelectionChange(rows: Script[]) { selectedScripts.value = rows }

async function handleBatchDelete() {
  if (selectedScripts.value.length === 0) {
    ElMessage.warning('请先选择要删除的脚本')
    return
  }
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selectedScripts.value.length} 个脚本吗？删除后不可恢复。`, '批量删除', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await scriptStore.batchDeleteScripts(selectedScripts.value.map((s) => s.id))
    selectedScripts.value = []
    ElMessage.success('批量删除成功')
  } catch (error) {
    if (error !== 'cancel') console.error(error)
  }
}
</script>

<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><Document /></el-icon></span>
        <div>
          <h2 class="wb-page-title">脚本管理 <span class="scripts-count">{{ scriptStore.scripts.length }}</span></h2>
          <p class="wb-page-subtitle">管理、运行和调试当前项目空间的 Playwright 采集脚本。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button type="primary" @click="handleCreate"><el-icon><Plus /></el-icon> 新建脚本</el-button>
      </div>
    </div>

    <div class="wb-hero scripts-hero">
      <div class="wb-hero__main">
        <div class="wb-page-icon is-dark"><el-icon><Document /></el-icon></div>
        <div>
          <h1 class="wb-hero__title">把网页操作沉淀成可复用脚本</h1>
          <p class="wb-hero__desc">脚本通过 MCP 创作与验证，也可在编辑器内直接调试；保存并运行后可在执行记录中查看日志和输出。</p>
        </div>
      </div>
      <div class="wb-hero__aside">
        <div class="wb-stat-row">
          <div class="wb-stat"><span class="wb-stat__value">{{ scriptStore.scripts.length }}</span><span class="wb-stat__label">全部脚本</span></div>
          <div class="wb-stat"><span class="wb-stat__value">{{ withInputsCount }}</span><span class="wb-stat__label">带输入参数</span></div>
          <div class="wb-stat is-ok"><span class="wb-stat__value">{{ executionStore.total }}</span><span class="wb-stat__label">执行记录</span></div>
        </div>
        <el-button class="scripts-refresh" :icon="Refresh" :loading="scriptStore.loading" @click="scriptStore.fetchScripts(wsStore.currentWorkspaceId ?? undefined)">刷新</el-button>
      </div>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <el-input v-model="search" class="wb-search" placeholder="搜索脚本名称、描述或起始 URL" clearable :prefix-icon="Search" />
          <el-select v-model="inputFilter" class="wb-filter" clearable placeholder="输入参数">
            <el-option label="带输入参数" value="with" />
            <el-option label="无输入参数" value="without" />
          </el-select>
        </div>
        <div class="wb-toolbar__actions">
          <span class="wb-result-count">显示 {{ filteredScripts.length }} / {{ scriptStore.scripts.length }} 个脚本 · 已选 {{ selectedScripts.length }} 项</span>
          <el-button size="small" type="danger" plain :disabled="selectedScripts.length === 0" @click="handleBatchDelete">
            <el-icon><Delete /></el-icon> 批量删除
          </el-button>
        </div>
      </div>

      <div class="wb-panel__body is-flush">
        <el-empty v-if="!scriptStore.loading && !scriptStore.scripts.length" class="scripts-empty" description="当前空间还没有采集脚本。">
          <el-button type="primary" @click="handleCreate">新建第一个脚本</el-button>
        </el-empty>
        <el-empty v-else-if="!scriptStore.loading && !filteredScripts.length" class="scripts-empty" description="没有匹配的脚本，请调整筛选条件。" />
        <div v-else v-loading="scriptStore.loading" class="scripts-table-scroll">
          <div class="scripts-table">
            <div class="scripts-table-head" aria-hidden="true">
              <span>脚本</span>
              <span>起始 URL</span>
              <span>输入参数</span>
              <span>描述</span>
              <span>操作</span>
            </div>
            <article v-for="row in filteredScripts" :key="row.id" class="scripts-row">
              <div class="scripts-col scripts-main">
                <el-checkbox
                  :model-value="selectedScripts.some(s => s.id === row.id)"
                  :aria-label="`选择脚本 ${row.name}`"
                  @change="(checked: unknown) => { if (checked) selectedScripts = [...selectedScripts, row]; else selectedScripts = selectedScripts.filter(s => s.id !== row.id) }"
                />
                <span class="scripts-icon"><el-icon><Document /></el-icon></span>
                <div class="wb-stack scripts-ident">
                  <strong class="wb-ellipsis" :title="row.name">{{ row.name }}</strong>
                  <span class="scripts-meta">脚本 #{{ row.id }} · 更新于 {{ formatDateTime(row.updated_at) }}</span>
                </div>
              </div>
              <div class="scripts-col scripts-url">
                <span class="wb-chip is-primary">{{ row.start_url ? '网页' : '无固定地址' }}</span>
                <span class="wb-ellipsis wb-small wb-muted" :title="row.start_url">{{ row.start_url || '由输入变量 url 决定' }}</span>
              </div>
              <div class="scripts-col">
                <span class="wb-chip" :class="row.inputs?.length ? 'is-info' : ''">{{ row.inputs?.length || 0 }} 个输入</span>
                <span class="wb-chip">{{ row.outputs?.length || 0 }} 个输出</span>
              </div>
              <div class="scripts-col scripts-desc wb-small wb-muted" :title="row.description">{{ row.description || '暂无说明' }}</div>
              <div class="scripts-col scripts-actions">
                <el-button size="small" type="success" :loading="runningIds.has(row.id)" @click="handleRun(row)">运行</el-button>
                <el-button size="small" @click="openExecDialog(row)">记录</el-button>
                <el-button size="small" @click="handleEdit(row.id)">编辑</el-button>
                <el-button size="small" type="danger" plain :icon="Delete" aria-label="删除脚本" @click="handleDelete(row.id)" />
              </div>
            </article>
          </div>
        </div>
      </div>
      <div class="wb-panel__foot">
        <span class="wb-panel__hint">带输入变量的脚本会跳转到编辑页填写参数后运行；无输入脚本可直接运行。</span>
      </div>
    </div>

    <el-dialog v-model="execDialogVisible" :title="`执行记录 · ${execDialogScriptName}`" width="min(920px, 94vw)">
      <div class="exec-dialog-body">
        <el-table v-loading="execLoading" :data="execItems" empty-text="暂无执行记录">
          <el-table-column prop="id" label="ID" width="74" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <span class="wb-chip" :class="statusClass(row.status)"><i class="wb-dot" />{{ statusText(row.status) }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="mode" label="模式" width="96" />
          <el-table-column label="开始时间" min-width="150">
            <template #default="{ row }">{{ formatDateTime(row.started_at) }}</template>
          </el-table-column>
          <el-table-column label="结束时间" min-width="150">
            <template #default="{ row }">{{ formatDateTime(row.finished_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="90" fixed="right">
            <template #default="{ row }">
              <el-button size="small" type="primary" plain @click="viewExecution(row.id)">查看</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </el-dialog>

    <ExecutionPanel v-model:visible="panelVisible" :execution="executionStore.currentExecution" />
  </div>
</template>

<style scoped>
.scripts-count { display: inline-flex; margin-left: 6px; padding: 1px 8px; border-radius: 999px; background: #e7f3f1; color: #138575; font-size: 11px; vertical-align: middle; }
.scripts-hero { padding: 21px 24px; }
.scripts-refresh { background: rgba(255,255,255,.12) !important; border-color: rgba(255,255,255,.25) !important; color: #f0fff8 !important; }
.scripts-refresh:hover { background: rgba(255,255,255,.2) !important; }
.scripts-empty { padding: 42px 16px; }
.scripts-table-scroll { overflow-x: auto; scrollbar-width: thin; scrollbar-color: #c9dcd7 transparent; }
.scripts-table-scroll::-webkit-scrollbar { height: 8px; }
.scripts-table-scroll::-webkit-scrollbar-thumb { background: #c9dcd7; border-radius: 999px; }
.scripts-table { min-width: 990px; }
.scripts-table-head, .scripts-row {
  display: grid;
  grid-template-columns: minmax(230px, 1.3fr) minmax(150px, 1fr) 116px minmax(140px, .9fr) 284px;
  align-items: center;
  gap: 14px;
  padding: 0 16px;
}
.scripts-table-head { padding-top: 9px; padding-bottom: 9px; border-bottom: 1px solid #edf4f2; background: #f7faf9; color: #95a39f; font-size: 11px; }
.scripts-row { padding-top: 12px; padding-bottom: 12px; border-bottom: 1px solid #eef5f3; }
.scripts-row:last-child { border-bottom: none; }
.scripts-row:hover { background: #fbfdfc; }
.scripts-col { display: flex; align-items: center; gap: 7px; min-width: 0; }
.scripts-main { gap: 9px; }
.scripts-icon { width: 32px; height: 32px; border-radius: 10px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; background: #e7f3f1; color: #138575; }
.scripts-ident { gap: 2px; min-width: 0; flex: 1; }
.scripts-ident strong { color: #173f36; font-size: 12px; font-weight: 600; }
.scripts-meta { font-size: 10px; color: #98aaa4; white-space: nowrap; }
.scripts-url { min-width: 0; }
.scripts-url > span:first-child { flex-shrink: 0; }
.scripts-desc { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.scripts-actions { justify-content: flex-end; gap: 5px; }
.scripts-actions .el-button { margin-left: 0; border-radius: 8px; padding: 5px 8px; }
.scripts-actions .el-button:last-child { padding: 5px 7px; }
.exec-dialog-body { min-height: 120px; }

@media (max-width: 760px) {
  .scripts-hero { padding: 19px 18px; }
  .scripts-table-head { display: none; }
  .scripts-row { min-width: 760px; }
}
</style>
