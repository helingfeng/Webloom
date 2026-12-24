<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useExecutionStore } from '@/stores/executionStore'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import ExecutionPanel from '@/components/ExecutionPanel.vue'
import { formatDateTime } from '@/utils/format'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Folder, Refresh, Search } from '@element-plus/icons-vue'

const executionStore = useExecutionStore()
const wsStore = useWorkspaceStore()
const showPanel = ref(false)
const search = ref('')
const statusFilter = ref('')

const statuses = [
  { value: 'success', label: '成功' },
  { value: 'failed', label: '失败' },
  { value: 'running', label: '运行中' },
  { value: 'pending', label: '排队中' },
]

const filteredExecutions = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  return executionStore.executions.filter((row) => {
    if (statusFilter.value && row.status !== statusFilter.value) return false
    if (!keyword) return true
    return [row.id, row.target_type, row.target_id, row.mode, row.status].join(' ').toLowerCase().includes(keyword)
  })
})

const stats = computed(() => ({
  success: executionStore.executions.filter(r => r.status === 'success').length,
  failed: executionStore.executions.filter(r => r.status === 'failed').length,
  running: executionStore.executions.filter(r => r.status === 'running' || r.status === 'pending').length,
}))

watch(
  () => wsStore.currentWorkspaceId,
  (id) => executionStore.fetchExecutions(1, id ?? undefined),
  { immediate: true }
)

function viewExecution(id: number) {
  executionStore.fetchExecution(id)
  showPanel.value = true
}

async function handleDelete(id: number) {
  try {
    await ElMessageBox.confirm('确定删除该执行记录吗？', '删除执行记录', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await executionStore.deleteExecution(id)
    ElMessage.success('删除成功')
  } catch (error) {
    if (error !== 'cancel') console.error(error)
  }
}

async function handleClear() {
  try {
    await ElMessageBox.confirm(
      `确定清空全部 ${executionStore.total} 条执行记录吗？此操作不可恢复。`,
      '清空执行记录',
      {
        confirmButtonText: '清空',
        cancelButtonText: '取消',
        type: 'warning',
        confirmButtonClass: 'el-button--danger',
      }
    )
    await executionStore.clearExecutions()
    ElMessage.success('已清空')
  } catch (error) {
    if (error !== 'cancel') console.error(error)
  }
}

function handlePageChange(targetPage: number) {
  executionStore.fetchExecutions(targetPage, wsStore.currentWorkspaceId ?? undefined)
}

function statusClass(status: string) {
  return ({ success: 'is-success', failed: 'is-danger', running: 'is-primary', pending: 'is-info' } as Record<string, string>)[status] ?? 'is-info'
}
function statusText(status: string) {
  return ({ success: '成功', failed: '失败', running: '运行中', pending: '排队中' } as Record<string, string>)[status] ?? status
}
function resetFilters() { search.value = ''; statusFilter.value = '' }
</script>

<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><List /></el-icon></span>
        <div>
          <h2 class="wb-page-title">执行记录 <span class="execution-total">共 {{ executionStore.total }} 条</span></h2>
          <p class="wb-page-subtitle">查看脚本运行状态、实时日志和输出数据，可按当前项目空间查看。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :icon="Refresh" :loading="executionStore.loading" @click="executionStore.fetchExecutions(executionStore.page, wsStore.currentWorkspaceId ?? undefined)">刷新</el-button>
        <el-button type="danger" plain :disabled="executionStore.total === 0" @click="handleClear">
          <el-icon><Delete /></el-icon> 清空记录
        </el-button>
      </div>
    </div>

    <div class="execution-overview">
      <div class="execution-stat"><span class="execution-stat-icon is-success"><el-icon><CircleCheckFilled /></el-icon></span><div><strong>{{ stats.success }}</strong><span>本页成功</span></div></div>
      <div class="execution-stat"><span class="execution-stat-icon is-danger"><el-icon><CircleCloseFilled /></el-icon></span><div><strong>{{ stats.failed }}</strong><span>本页失败</span></div></div>
      <div class="execution-stat"><span class="execution-stat-icon is-primary"><el-icon><Loading /></el-icon></span><div><strong>{{ stats.running }}</strong><span>运行 / 排队</span></div></div>
      <div class="execution-stat is-wide"><span class="execution-stat-icon is-neutral"><el-icon><Folder /></el-icon></span><div><strong class="wb-ellipsis">{{ wsStore.currentWorkspace?.name || '全部空间' }}</strong><span>当前筛选范围</span></div></div>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <el-input v-model="search" class="wb-search" placeholder="搜索 ID、目标或模式" clearable :prefix-icon="Search" />
          <el-select v-model="statusFilter" class="wb-filter" clearable placeholder="全部状态">
            <el-option v-for="item in statuses" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </div>
        <span class="wb-result-count">显示 {{ filteredExecutions.length }} / {{ executionStore.executions.length }} 条</span>
      </div>

      <div class="wb-panel__body is-flush">
        <el-empty v-if="!executionStore.loading && !executionStore.executions.length" class="execution-empty" description="还没有执行记录，运行脚本后会出现在这里。" />
        <el-empty v-else-if="!executionStore.loading && !filteredExecutions.length" class="execution-empty" description="没有匹配的执行记录。">
          <el-button plain @click="resetFilters">清除筛选</el-button>
        </el-empty>
        <div v-else v-loading="executionStore.loading" class="execution-table-scroll">
          <div class="execution-table">
            <el-table :data="filteredExecutions" row-key="id">
              <el-table-column prop="id" label="ID" width="82">
                <template #default="{ row }"><span class="wb-mono">#{{ row.id }}</span></template>
              </el-table-column>
              <el-table-column label="目标" min-width="150">
                <template #default="{ row }">
                  <div class="wb-stack">
                    <strong class="execution-target">{{ row.target_type }}</strong>
                    <span class="wb-faint wb-small">目标 #{{ row.target_id }}</span>
                  </div>
                </template>
              </el-table-column>
              <el-table-column prop="mode" label="模式" min-width="100" />
              <el-table-column label="状态" width="116">
                <template #default="{ row }">
                  <span class="wb-chip" :class="statusClass(row.status)"><i class="wb-dot" />{{ statusText(row.status) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="开始时间" min-width="162">
                <template #default="{ row }"><span class="execution-time">{{ formatDateTime(row.started_at) }}</span></template>
              </el-table-column>
              <el-table-column label="结束时间" min-width="162">
                <template #default="{ row }"><span class="execution-time">{{ formatDateTime(row.finished_at) }}</span></template>
              </el-table-column>
              <el-table-column label="操作" width="156" fixed="right">
                <template #default="{ row }">
                  <div class="execution-actions">
                    <el-button size="small" type="primary" plain @click="viewExecution(row.id)">查看</el-button>
                    <el-button size="small" type="danger" plain :icon="Delete" aria-label="删除执行记录" @click="handleDelete(row.id)" />
                  </div>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </div>
      </div>
      <div class="wb-panel__foot">
        <span class="wb-panel__hint">点击查看可打开实时日志、浏览器画面与输出结果。</span>
        <el-pagination
          v-model:current-page="executionStore.page"
          :page-size="executionStore.pageSize"
          :total="executionStore.total"
          layout="total, prev, pager, next"
          background
          small
          @current-change="handlePageChange"
        />
      </div>
    </div>

    <ExecutionPanel v-model:visible="showPanel" :execution="executionStore.currentExecution" />
  </div>
</template>

<style scoped>
.execution-total { display: inline-flex; margin-left: 6px; padding: 1px 8px; border-radius: 999px; background: #e7f3f1; color: #138575; font-size: 11px; vertical-align: middle; }
.execution-overview { display: grid; grid-template-columns: repeat(3, minmax(140px, .7fr)) minmax(180px, 1.2fr); gap: 12px; }
.execution-stat { display: flex; align-items: center; gap: 11px; padding: 13px 14px; border: 1px solid #e3eeeb; border-radius: 14px; background: #ffffff; box-shadow: 0 2px 10px rgba(23, 58, 50, .04); min-width: 0; }
.execution-stat-icon { width: 34px; height: 34px; border-radius: 10px; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; background: #eef5f3; color: #728b84; }
.execution-stat-icon.is-success { background: #e6f5ef; color: #138575; }
.execution-stat-icon.is-danger { background: #fdeaea; color: #d64545; }
.execution-stat-icon.is-primary { background: #e7f3f1; color: #138575; }
.execution-stat div { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.execution-stat strong { color: #173f36; font-size: 18px; font-weight: 700; line-height: 1.25; }
.execution-stat span:last-child { color: #8ca09a; font-size: 11px; white-space: nowrap; }
.execution-empty { padding: 42px 16px; }
.execution-table-scroll { overflow-x: auto; }
.execution-table { min-width: 920px; }
.execution-target { color: #173f36; font-size: 12px; font-weight: 600; }
.execution-time { font-size: 11px; color: #6f8580; white-space: nowrap; }
.execution-actions { display: flex; align-items: center; justify-content: flex-end; gap: 5px; }
.execution-actions .el-button { margin-left: 0; border-radius: 8px; padding: 5px 8px; }
.execution-actions .el-button:last-child { padding: 5px 7px; }
@media (max-width: 950px) { .execution-overview { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 560px) { .execution-overview { grid-template-columns: 1fr 1fr; } .execution-stat { padding: 10px; } }
</style>
