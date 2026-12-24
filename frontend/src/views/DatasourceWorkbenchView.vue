<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useDatasourceStore } from '@/stores/datasourceStore'
import {
  clearQueryHistory,
  deleteQueryHistory,
  getQueryHistoryDetail,
  getTableSchema,
  listQueryHistory,
  runQuery,
  testDatasourceById,
} from '@/api/datasources'
import SqlInput from '@/components/SqlInput.vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { formatDateTime } from '@/utils/format'
import { ArrowLeft, Search } from '@element-plus/icons-vue'
import type {
  DatasourceColumn,
  QueryHistoryDetail,
  QueryHistoryItem,
  QueryResult,
} from '@/types/datasource'

const route = useRoute()
const router = useRouter()
const dsStore = useDatasourceStore()

const dsId = computed(() => Number(route.params.id))
const tableSearch = ref('')
const selectedTable = ref('')
const tableColumns = ref<DatasourceColumn[]>([])
const columnsLoading = ref(false)
const currentDatabase = ref('')
const databasesLoading = ref(false)

const sql = ref('SELECT 1')
const executing = ref(false)
const result = ref<QueryResult | null>(null)
const testing = ref(false)

const resultTab = ref('result')
const HISTORY_PAGE_SIZE = 20
const historyItems = ref<QueryHistoryItem[]>([])
const historyTotal = ref(0)
const historyPage = ref(1)
const historyLoading = ref(false)
const historyDetailVisible = ref(false)
const historyDetailLoading = ref(false)
const historyDetail = ref<QueryHistoryDetail | null>(null)

onMounted(async () => {
  await dsStore.fetchDatasource(dsId.value)
  try {
    databasesLoading.value = true
    await dsStore.fetchDatabases(dsId.value)
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '获取数据库列表失败')
  } finally {
    databasesLoading.value = false
  }
  currentDatabase.value =
    dsStore.currentDatasource?.database || dsStore.databases[0] || ''
  try {
    await dsStore.fetchTables(dsId.value, currentDatabase.value || undefined)
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '获取表列表失败')
  }
})

const filteredTables = computed(() => {
  const keyword = tableSearch.value.trim().toLowerCase()
  if (!keyword) return dsStore.tables
  return dsStore.tables.filter((t) => t.name.toLowerCase().includes(keyword))
})

async function loadTableSchema(table: string) {
  selectedTable.value = table
  tableColumns.value = []
  columnsLoading.value = true
  try {
    const res = await getTableSchema(
      dsId.value,
      table,
      currentDatabase.value || undefined
    )
    tableColumns.value = res.data
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '获取表结构失败')
  } finally {
    columnsLoading.value = false
  }
}

async function handleDatabaseChange() {
  selectedTable.value = ''
  tableColumns.value = []
  try {
    await dsStore.fetchTables(dsId.value, currentDatabase.value || undefined)
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '获取表列表失败')
  }
}

function insertTableToSql(table: string) {
  const current = sql.value
  const trimmed = current && !current.endsWith('\n') ? current + '\n' : current
  sql.value = `${trimmed}${table} `
}

async function handleExecute() {
  if (!sql.value.trim()) {
    ElMessage.warning('请输入 SQL 语句')
    return
  }
  executing.value = true
  try {
    const res = await runQuery(dsId.value, {
      sql: sql.value,
      database: currentDatabase.value || undefined,
    })
    result.value = res.data
    resultTab.value = 'result'
    fetchHistory(1)
  } catch (error) {
    console.error(error)
    ElMessage.error('执行请求失败')
  } finally {
    executing.value = false
  }
}

async function fetchHistory(page = historyPage.value) {
  historyLoading.value = true
  try {
    const res = await listQueryHistory(
      dsId.value,
      (page - 1) * HISTORY_PAGE_SIZE,
      HISTORY_PAGE_SIZE
    )
    historyItems.value = res.data.items
    historyTotal.value = res.data.total
    historyPage.value = page
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '获取执行历史失败')
  } finally {
    historyLoading.value = false
  }
}

function handleTabChange(tab: string | number) {
  if (tab === 'history') fetchHistory(1)
}

async function openHistoryDetail(item: QueryHistoryItem) {
  historyDetail.value = null
  historyDetailVisible.value = true
  historyDetailLoading.value = true
  try {
    const res = await getQueryHistoryDetail(dsId.value, item.id)
    historyDetail.value = res.data
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '获取历史详情失败')
    historyDetailVisible.value = false
  } finally {
    historyDetailLoading.value = false
  }
}

function loadHistorySql(item: QueryHistoryItem) {
  sql.value = item.sql
}

async function handleDeleteHistory(item: QueryHistoryItem) {
  try {
    await deleteQueryHistory(dsId.value, item.id)
    if (historyItems.value.length === 1 && historyPage.value > 1) {
      fetchHistory(historyPage.value - 1)
    } else {
      fetchHistory()
    }
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '删除失败')
  }
}

async function handleClearHistory() {
  try {
    await ElMessageBox.confirm('确定清空该数据源的全部执行历史吗？', '提示', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await clearQueryHistory(dsId.value)
    fetchHistory(1)
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error('清空失败')
    }
  }
}

// 历史详情结果：二维数组转对象数组（复用结果区逻辑）
const historyDetailRows = computed(() => {
  const d = historyDetail.value
  if (!d || !d.success || d.statement_type !== 'query') return []
  return d.rows.map((row) =>
    Object.fromEntries(d.columns.map((c, i) => [c, row[i]]))
  )
})

async function handleTest() {
  testing.value = true
  try {
    const res = await testDatasourceById(dsId.value)
    if (res.data.success) {
      ElMessage.success(`连接成功（${res.data.elapsed_ms}ms，${res.data.server_version}）`)
    } else {
      ElMessage.error(`连接失败：${res.data.error || '未知错误'}`)
    }
  } finally {
    testing.value = false
  }
}

// 动态列：把 rows（二维数组）转成 el-table 需要的对象数组
const resultRows = computed(() => {
  const r = result.value
  if (!r || !r.success || r.statement_type !== 'query') return []
  return r.rows.map((row) =>
    Object.fromEntries(r.columns.map((c, i) => [c, row[i]]))
  )
})

function formatCell(value: any) {
  if (value === null || value === undefined) return 'NULL'
  return value
}
</script>

<template>
  <div class="wb-page workbench">
    <div class="wb-page-header workbench-head">
      <div class="wb-page-header__main">
        <el-button circle plain :icon="ArrowLeft" aria-label="返回数据源" @click="router.push('/datasources')" />
        <span class="wb-page-icon"><el-icon><Coin /></el-icon></span>
        <div class="workbench-head-copy">
          <h2 class="wb-page-title">{{ dsStore.currentDatasource?.name || '数据源工作台' }}</h2>
          <p class="wb-page-subtitle">
            <span v-if="dsStore.currentDatasource" class="wb-chip is-primary"><el-icon><Link /></el-icon>{{ dsStore.currentDatasource.user }}@{{ dsStore.currentDatasource.host }}:{{ dsStore.currentDatasource.port }}/{{ dsStore.currentDatasource.database || '-' }}</span>
            <span v-else>浏览数据库表结构并执行只读 SQL 查询。</span>
          </p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :loading="testing" @click="handleTest"><el-icon><Connection /></el-icon> 测试连接</el-button>
      </div>
    </div>

    <div class="workbench-layout">
      <aside class="wb-panel table-panel">
        <div class="wb-panel__head table-panel-head">
          <h3 class="wb-panel__title"><el-icon><Coin /></el-icon>数据库对象</h3>
          <span class="wb-chip is-primary">{{ filteredTables.length }} / {{ dsStore.tables.length }}</span>
        </div>
        <div class="table-panel-controls">
          <el-select v-model="currentDatabase" filterable placeholder="选择数据库" :loading="databasesLoading" style="width: 100%" @change="handleDatabaseChange">
            <el-option v-for="db in dsStore.databases" :key="db" :label="db" :value="db" />
          </el-select>
          <el-input v-model="tableSearch" placeholder="搜索表名" clearable :prefix-icon="Search" />
        </div>
        <div v-loading="dsStore.loading" class="table-list">
          <div v-for="t in filteredTables" :key="t.name" class="table-item" :class="{ active: selectedTable === t.name }" @click="loadTableSchema(t.name)">
            <span class="table-item-icon"><el-icon><Tickets /></el-icon></span>
            <div class="table-item-copy">
              <span class="table-name">{{ t.name }}</span>
              <span v-if="t.comment" class="table-comment">{{ t.comment }}</span>
            </div>
            <span v-if="t.table_type === 'VIEW'" class="wb-chip is-warning">VIEW</span>
            <span v-else-if="t.table_rows !== null" class="table-rows">约 {{ t.table_rows }}</span>
            <el-button class="insert-btn" size="small" text type="primary" title="插入到 SQL 编辑器" @click.stop="insertTableToSql(t.name)">+</el-button>
          </div>
          <el-empty v-if="!dsStore.loading && !filteredTables.length" description="暂无表" :image-size="58" />
        </div>

        <div v-if="selectedTable" class="schema-panel" v-loading="columnsLoading">
          <div class="schema-head">
            <h4>{{ selectedTable }}</h4>
            <span class="wb-chip">{{ tableColumns.length }} 字段</span>
          </div>
          <el-table :data="tableColumns" size="small" max-height="240">
            <el-table-column prop="name" label="字段" min-width="100" show-overflow-tooltip />
            <el-table-column prop="column_type" label="类型" min-width="100" show-overflow-tooltip />
            <el-table-column label="Key" width="56">
              <template #default="{ row }">
                <span v-if="row.column_key === 'PRI'" class="wb-chip is-danger">PRI</span>
                <span v-else-if="row.column_key" class="wb-chip is-warning">{{ row.column_key }}</span>
              </template>
            </el-table-column>
            <el-table-column label="可空" width="52"><template #default="{ row }">{{ row.nullable ? '是' : '否' }}</template></el-table-column>
            <el-table-column prop="comment" label="注释" min-width="90" show-overflow-tooltip />
          </el-table>
        </div>
      </aside>

      <main class="query-panel">
        <section class="wb-panel editor-area">
          <div class="editor-toolbar">
            <div>
              <h3 class="wb-panel__title"><el-icon><EditPen /></el-icon>SQL 查询</h3>
              <span class="wb-hint">Ctrl/⌘ + Enter 执行 · 仅允许只读语句</span>
            </div>
            <div class="wb-inline">
              <span class="wb-chip is-primary">{{ currentDatabase || '默认数据库' }}</span>
              <el-button type="primary" :loading="executing" @click="handleExecute"><el-icon><VideoPlay /></el-icon> 执行 SQL</el-button>
            </div>
          </div>
          <SqlInput v-model="sql" :rows="10" placeholder="输入 SQL，如：SELECT * FROM your_table LIMIT 100" @execute="handleExecute" />
        </section>

        <section class="wb-panel result-area">
          <el-tabs v-model="resultTab" class="result-tabs" @tab-change="handleTabChange">
            <el-tab-pane label="执行结果" name="result">
              <template v-if="result">
                <div class="result-status">
                  <span class="wb-chip" :class="result.success ? 'is-success' : 'is-danger'"><i class="wb-dot" />{{ result.success ? '成功' : '失败' }}</span>
                  <span class="status-item">耗时 {{ result.elapsed_ms }} ms</span>
                  <span v-if="result.success && result.statement_type === 'query'" class="status-item">返回 {{ result.row_count }} 行</span>
                  <span v-else-if="result.success" class="status-item">影响 {{ result.affected_rows }} 行</span>
                  <span v-if="result.truncated" class="wb-chip is-warning">结果超过 1000 行，已截断</span>
                </div>
                <pre v-if="result.error" class="error-block">{{ result.error }}</pre>
                <el-table v-else-if="result.statement_type === 'query'" :data="resultRows" size="small" max-height="360">
                  <el-table-column v-for="(col, i) in result.columns" :key="col + i" :prop="col" :label="col" min-width="140" show-overflow-tooltip>
                    <template #default="{ row }">{{ formatCell(row[col]) }}</template>
                  </el-table-column>
                </el-table>
              </template>
              <el-empty v-else description="执行 SQL 后在此查看结果" :image-size="72" />
            </el-tab-pane>

            <el-tab-pane label="执行历史" name="history">
              <div class="history-toolbar">
                <span class="status-item">共 {{ historyTotal }} 条，点击行查看 SQL 与结果</span>
                <el-button size="small" :disabled="!historyTotal" @click="handleClearHistory">清空历史</el-button>
              </div>
              <el-table :data="historyItems" v-loading="historyLoading" size="small" class="history-table" @row-click="openHistoryDetail">
                <el-table-column label="时间" width="150"><template #default="{ row }">{{ formatDateTime(row.created_at) }}</template></el-table-column>
                <el-table-column label="状态" width="74"><template #default="{ row }"><span class="wb-chip" :class="row.success ? 'is-success' : 'is-danger'">{{ row.success ? '成功' : '失败' }}</span></template></el-table-column>
                <el-table-column prop="sql" label="SQL" min-width="210" show-overflow-tooltip />
                <el-table-column prop="database" label="库" width="100" show-overflow-tooltip />
                <el-table-column label="结果" width="94"><template #default="{ row }"><span v-if="row.success && row.statement_type === 'query'">{{ row.row_count }} 行</span><span v-else-if="row.success">影响 {{ row.affected_rows }} 行</span><span v-else class="cell-error">-</span></template></el-table-column>
                <el-table-column label="耗时" width="76"><template #default="{ row }">{{ row.elapsed_ms }} ms</template></el-table-column>
                <el-table-column label="操作" width="176" fixed="right">
                  <template #default="{ row }">
                    <div class="history-actions">
                      <el-button size="small" text type="primary" @click.stop="openHistoryDetail(row)">详情</el-button>
                      <el-button size="small" text type="primary" @click.stop="loadHistorySql(row)">载入</el-button>
                      <el-button size="small" text type="danger" @click.stop="handleDeleteHistory(row)">删除</el-button>
                    </div>
                  </template>
                </el-table-column>
              </el-table>
              <div v-if="historyTotal > HISTORY_PAGE_SIZE" class="history-pagination">
                <el-pagination v-model:current-page="historyPage" :page-size="HISTORY_PAGE_SIZE" :total="historyTotal" layout="total, prev, pager, next" background small @current-change="fetchHistory" />
              </div>
            </el-tab-pane>
          </el-tabs>
        </section>
      </main>
    </div>

    <el-dialog v-model="historyDetailVisible" title="执行历史详情" width="min(1100px, 94vw)">
      <div v-loading="historyDetailLoading" class="history-detail">
        <template v-if="historyDetail">
          <div class="result-status">
            <span class="wb-chip" :class="historyDetail.success ? 'is-success' : 'is-danger'"><i class="wb-dot" />{{ historyDetail.success ? '成功' : '失败' }}</span>
            <span class="status-item">{{ formatDateTime(historyDetail.created_at) }}</span>
            <span v-if="historyDetail.database" class="status-item">库：{{ historyDetail.database }}</span>
            <span class="status-item">耗时 {{ historyDetail.elapsed_ms }} ms</span>
            <span v-if="historyDetail.success && historyDetail.statement_type === 'query'" class="status-item">返回 {{ historyDetail.row_count }} 行</span>
            <span v-else-if="historyDetail.success" class="status-item">影响 {{ historyDetail.affected_rows }} 行</span>
            <span v-if="historyDetail.truncated" class="wb-chip is-warning">结果超过 1000 行，已截断</span>
          </div>
          <pre class="sql-block">{{ historyDetail.sql }}</pre>
          <pre v-if="historyDetail.error" class="error-block">{{ historyDetail.error }}</pre>
          <template v-else-if="historyDetail.statement_type === 'query'">
            <div v-if="historyDetail.rows.length < historyDetail.row_count" class="sample-tip">历史记录仅保留前 {{ historyDetail.rows.length }} 行样本（当时共 {{ historyDetail.row_count }} 行）</div>
            <el-table :data="historyDetailRows" size="small" max-height="420">
              <el-table-column v-for="(col, i) in historyDetail.columns" :key="col + i" :prop="col" :label="col" min-width="140" show-overflow-tooltip>
                <template #default="{ row }">{{ formatCell(row[col]) }}</template>
              </el-table-column>
            </el-table>
          </template>
        </template>
        <el-empty v-else-if="!historyDetailLoading" description="无内容" :image-size="60" />
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
.workbench { height: calc(100vh - 100px); gap: 14px; }
.workbench-head { flex-shrink: 0; }
.workbench-head-copy { min-width: 0; }
.workbench-head-copy .wb-page-subtitle { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.workbench-layout { display: flex; gap: 14px; min-height: 0; flex: 1; }
.table-panel { width: 286px; flex-shrink: 0; display: flex; flex-direction: column; overflow: hidden; }
.table-panel-head { padding: 12px 14px; }
.table-panel-controls { display: flex; flex-direction: column; gap: 8px; padding: 12px 14px; border-bottom: 1px solid #edf4f2; }
.table-list { flex: 1; min-height: 120px; overflow-y: auto; padding: 7px; }
.table-item { position: relative; display: flex; align-items: center; gap: 8px; padding: 8px 30px 8px 8px; border-radius: 9px; cursor: pointer; transition: background-color .15s ease; }
.table-item:hover { background: #f4f9f8; }
.table-item.active { background: #e7f3f1; }
.table-item-icon { width: 26px; height: 26px; border-radius: 8px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; background: #f1f6f5; color: #7c928b; font-size: 13px; }
.table-item.active .table-item-icon { background: #ffffff; color: #138575; }
.table-item-copy { display: flex; flex-direction: column; gap: 1px; min-width: 0; flex: 1; }
.table-name { font-size: 12px; color: #274c43; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.table-comment { font-size: 10px; color: #94a69f; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.table-rows { font-size: 10px; color: #a3b3ae; white-space: nowrap; }
.insert-btn { position: absolute; right: 4px; top: 50%; transform: translateY(-50%); opacity: 0; padding: 3px 5px !important; }
.table-item:hover .insert-btn, .table-item.active .insert-btn { opacity: 1; }
.schema-panel { flex-shrink: 0; max-height: 310px; margin: 0 10px 10px; padding-top: 10px; border-top: 1px solid #edf4f2; display: flex; flex-direction: column; min-height: 0; }
.schema-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 7px; }
.schema-head h4 { margin: 0; color: #36574e; font-size: 12px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.query-panel { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 14px; }
.editor-area { padding: 14px 16px; }
.editor-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.editor-toolbar > div:first-child { display: flex; flex-direction: column; gap: 2px; }
.result-area { flex: 1; min-height: 210px; padding: 0 16px 16px; overflow: hidden; }
.result-tabs { display: flex; flex-direction: column; height: 100%; }
.result-tabs :deep(.el-tabs__header) { margin: 0 0 12px; padding-top: 4px; }
.result-tabs :deep(.el-tabs__content) { flex: 1; min-height: 0; overflow: auto; }
.result-status { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; margin-bottom: 10px; }
.status-item { font-size: 11px; color: #71877f; }
.error-block { margin: 0; padding: 13px; border-radius: 10px; background: #14332c; color: #ffb4b4; font-family: var(--wb-font-mono); font-size: 12px; line-height: 1.7; white-space: pre-wrap; word-break: break-all; }
.history-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 9px; }
.history-table { cursor: pointer; }
.history-actions { display: flex; align-items: center; gap: 1px; }
.history-actions .el-button { margin-left: 0; }
.cell-error { color: #c0c4cc; }
.history-pagination { display: flex; justify-content: flex-end; margin-top: 10px; }
.history-detail { min-height: 120px; }
.sql-block { margin: 0 0 10px; padding: 12px 14px; border-radius: 10px; background: #f5faf8; border: 1px solid #e0ede9; color: #36574e; font-family: var(--wb-font-mono); font-size: 12px; line-height: 1.7; white-space: pre-wrap; word-break: break-all; }
.sample-tip { padding: 8px 10px; margin-bottom: 8px; border-radius: 9px; background: #fdf6e8; color: #94671e; font-size: 11px; }
@media (max-width: 980px) {
  .workbench { height: auto; }
  .workbench-layout { flex-direction: column; }
  .table-panel { width: 100%; max-height: 360px; }
  .query-panel { min-height: 650px; }
}
</style>
