<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useDataViewStore } from '@/stores/dataViewStore'
import { useDatasourceStore } from '@/stores/datasourceStore'
import { formatDateTime } from '@/utils/format'
import { ElMessage, ElMessageBox } from 'element-plus'
import { runDataView } from '@/api/dataViews'
import { listDatabases } from '@/api/datasources'
import SqlInput from '@/components/SqlInput.vue'
import type { QueryResult } from '@/types/datasource'
import type { DataView } from '@/types/dataView'
import { Refresh, Search } from '@element-plus/icons-vue'

const dvStore = useDataViewStore()
const dsStore = useDatasourceStore()

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const saving = ref(false)
const search = ref('')
const statusFilter = ref('')
const enabledCount = computed(() => dvStore.dataViews.filter(v => v.enabled).length)
const filteredDataViews = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  return dvStore.dataViews.filter((row) => {
    if (statusFilter.value === 'enabled' && !row.enabled) return false
    if (statusFilter.value === 'disabled' && row.enabled) return false
    if (!keyword) return true
    return [row.name, row.slug, row.description, row.database, getDatasourceName(row.datasource_id)].join(' ').toLowerCase().includes(keyword)
  })
})
function resetFilters() { search.value = ''; statusFilter.value = '' }
function publicUrl(slug: string) { return `${window.location.origin}/api/data/${slug}` }

const previewVisible = ref(false)
const previewLoading = ref(false)
const previewTitle = ref('')
const previewResult = ref<QueryResult | null>(null)

const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,63}$/

const form = reactive({
  name: '',
  slug: '',
  datasource_id: null as number | null,
  database: '',
  sql: '',
  description: '',
  enabled: true,
})

// 数据库下拉选项（随数据源变化）
const databaseOptions = ref<string[]>([])
const databasesLoading = ref(false)

async function loadDatabaseOptions(dsId: number) {
  databasesLoading.value = true
  try {
    const res = await listDatabases(dsId)
    databaseOptions.value = res.data
  } catch {
    databaseOptions.value = []
  } finally {
    databasesLoading.value = false
  }
}

function handleDatasourceChange(dsId: number) {
  // 仅用户交互触发：切换数据源后旧库失效，清空并重载选项
  form.database = ''
  if (dsId) loadDatabaseOptions(dsId)
}

onMounted(() => {
  dvStore.fetchDataViews()
  dsStore.fetchDatasources()
})

function getDatasourceName(id: number) {
  return dsStore.datasources.find((d) => d.id === id)?.name
}

function openCreate() {
  editingId.value = null
  form.name = ''
  form.slug = ''
  form.datasource_id = dsStore.datasources[0]?.id ?? null
  form.database = ''
  form.sql = 'SELECT '
  form.description = ''
  form.enabled = true
  databaseOptions.value = []
  if (form.datasource_id) loadDatabaseOptions(form.datasource_id)
  dialogVisible.value = true
}

function openEdit(row: DataView) {
  editingId.value = row.id
  form.name = row.name
  form.slug = row.slug
  form.datasource_id = row.datasource_id
  form.database = row.database || ''
  form.sql = row.sql
  form.description = row.description
  form.enabled = row.enabled
  loadDatabaseOptions(row.datasource_id)
  dialogVisible.value = true
}

async function handleSave() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入视图名称')
    return
  }
  if (!SLUG_RE.test(form.slug)) {
    ElMessage.warning('slug 仅允许小写字母、数字和中划线，且以字母或数字开头（最长 64 字符）')
    return
  }
  if (!form.datasource_id) {
    ElMessage.warning('请选择数据源')
    return
  }
  if (!form.sql.trim()) {
    ElMessage.warning('请输入 SQL 语句')
    return
  }
  saving.value = true
  try {
    const payload = { ...form, datasource_id: form.datasource_id }
    if (editingId.value) {
      await dvStore.updateDataView(editingId.value, payload)
      ElMessage.success('更新成功')
    } else {
      await dvStore.createDataView(payload)
      ElMessage.success('创建成功')
    }
    dialogVisible.value = false
  } catch (error: any) {
    const detail = error?.response?.data?.detail
    if (typeof detail === 'string') {
      ElMessage.error(detail)
    } else {
      ElMessage.error('保存失败')
    }
    console.error(error)
  } finally {
    saving.value = false
  }
}

async function handleRun(row: DataView) {
  previewTitle.value = `${row.name}（${row.slug}）`
  previewResult.value = null
  previewVisible.value = true
  previewLoading.value = true
  try {
    const res = await runDataView(row.id)
    previewResult.value = res.data
  } catch (error) {
    ElMessage.error('运行请求失败')
    console.error(error)
  } finally {
    previewLoading.value = false
  }
}

async function handleCopyLink(row: DataView) {
  const url = `${window.location.origin}/api/data/${row.slug}`
  try {
    await navigator.clipboard.writeText(url)
    ElMessage.success(`已复制：${url}`)
  } catch {
    // clipboard API 不可用时降级
    const input = document.createElement('textarea')
    input.value = url
    document.body.appendChild(input)
    input.select()
    document.execCommand('copy')
    document.body.removeChild(input)
    ElMessage.success(`已复制：${url}`)
  }
}

async function handleDelete(id: number) {
  try {
    await ElMessageBox.confirm('确定删除该数据视图吗？', '提示', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await dvStore.deleteDataView(id)
    ElMessage.success('删除成功')
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
    }
  }
}

// 预览结果：二维数组转对象数组
const previewRows = computed(() => {
  const r = previewResult.value
  if (!r || !r.success || r.statement_type !== 'query') return []
  return r.rows.map((row) => Object.fromEntries(r.columns.map((c, i) => [c, row[i]])))
})

function formatCell(value: any) {
  if (value === null || value === undefined) return 'NULL'
  return value
}
</script>

<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><DataAnalysis /></el-icon></span>
        <div>
          <h2 class="wb-page-title">数据视图 <span class="dv-count">{{ dvStore.dataViews.length }}</span></h2>
          <p class="wb-page-subtitle">用数据源 + 只读 SQL 构建可复用数据接口；外部系统通过 GET /api/data/{slug} 获取 JSON。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :icon="Refresh" :loading="dvStore.loading" @click="dvStore.fetchDataViews">刷新</el-button>
        <el-button type="primary" @click="openCreate"><el-icon><Plus /></el-icon> 新建视图</el-button>
      </div>
    </div>

    <div class="dv-overview">
      <div class="dv-stat"><span class="dv-stat-icon"><el-icon><DataAnalysis /></el-icon></span><div><strong>{{ dvStore.dataViews.length }}</strong><span>全部数据视图</span></div></div>
      <div class="dv-stat"><span class="dv-stat-icon is-success"><el-icon><CircleCheckFilled /></el-icon></span><div><strong>{{ enabledCount }}</strong><span>对外可用</span></div></div>
      <div class="dv-stat"><span class="dv-stat-icon is-info"><el-icon><Key /></el-icon></span><div><strong>GET</strong><span>无需鉴权公开读取</span></div></div>
      <div class="dv-stat"><span class="dv-stat-icon is-warning"><el-icon><Timer /></el-icon></span><div><strong>30s</strong><span>脚本引用缓存 TTL</span></div></div>
    </div>

    <div class="wb-notice is-warning">
      <el-icon><WarningFilled /></el-icon>
      <div><strong>对外访问无需鉴权：</strong>停用的视图对外表现为不存在，请勿在视图 SQL 中暴露敏感数据。脚本可通过 <code>DATA_VIEWS["slug"]</code> 直接读取启用中的视图，<code>DATA_VIEWS_ONE["slug"]</code> 取首行对象（空结果为 None）。</div>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <el-input v-model="search" class="wb-search" placeholder="搜索视图名称、Slug 或数据源" clearable :prefix-icon="Search" />
          <el-select v-model="statusFilter" class="wb-filter" clearable placeholder="启用状态">
            <el-option label="已启用" value="enabled" />
            <el-option label="已停用" value="disabled" />
          </el-select>
        </div>
        <span class="wb-result-count">显示 {{ filteredDataViews.length }} / {{ dvStore.dataViews.length }} 个视图</span>
      </div>
      <div class="wb-panel__body is-flush">
        <el-empty v-if="!dvStore.loading && !dvStore.dataViews.length" class="dv-empty" description="还没有数据视图，创建一个只读 SQL 并交给外部系统调用。">
          <el-button type="primary" @click="openCreate">新建视图</el-button>
        </el-empty>
        <el-empty v-else-if="!dvStore.loading && !filteredDataViews.length" class="dv-empty" description="没有匹配的数据视图。">
          <el-button plain @click="resetFilters">清除筛选</el-button>
        </el-empty>
        <div v-else v-loading="dvStore.loading" class="dv-table-scroll">
          <el-table :data="filteredDataViews" row-key="id">
            <el-table-column label="视图" min-width="190">
              <template #default="{ row }">
                <div class="dv-name-cell">
                  <span class="dv-row-icon"><el-icon><DataAnalysis /></el-icon></span>
                  <div class="wb-stack">
                    <strong class="wb-ellipsis" :title="row.name">{{ row.name }}</strong>
                    <span class="dv-meta">视图 #{{ row.id }} · {{ row.description || '暂无描述' }}</span>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="调用地址" min-width="220">
              <template #default="{ row }">
                <code class="wb-chip is-primary dv-slug" :title="publicUrl(row.slug)">/api/data/{{ row.slug }}</code>
              </template>
            </el-table-column>
            <el-table-column label="数据源 / 数据库" min-width="170">
              <template #default="{ row }">
                <div class="wb-stack">
                  <span class="dv-source" :class="{ 'is-danger': !getDatasourceName(row.datasource_id) }">{{ getDatasourceName(row.datasource_id) || '数据源已删除' }}</span>
                  <span class="dv-meta">{{ row.database || '默认库' }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="SQL" min-width="190" show-overflow-tooltip>
              <template #default="{ row }"><code class="wb-mono dv-sql">{{ row.sql }}</code></template>
            </el-table-column>
            <el-table-column label="状态" width="88">
              <template #default="{ row }">
                <span class="wb-chip" :class="row.enabled ? 'is-success' : ''"><i class="wb-dot" />{{ row.enabled ? '启用' : '停用' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="更新时间" width="152">
              <template #default="{ row }"><span class="dv-time">{{ formatDateTime(row.updated_at) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="290" fixed="right">
              <template #default="{ row }">
                <div class="dv-actions">
                  <el-button size="small" type="success" @click="handleRun(row)">运行</el-button>
                  <el-button size="small" @click="handleCopyLink(row)">复制链接</el-button>
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" type="danger" plain @click="handleDelete(row.id)">删除</el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
      <div class="wb-panel__foot">
        <span class="wb-panel__hint">预览与运行结果可直接检查 SQL 输出；外部公开取数不走脚本缓存。</span>
      </div>
    </div>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑数据视图' : '新建数据视图'" width="min(660px, 94vw)">
      <el-form label-position="top">
        <div class="form-grid">
          <el-form-item label="名称" required><el-input v-model="form.name" placeholder="视图名称，如：用户列表" /></el-form-item>
          <el-form-item label="Slug" required><el-input v-model="form.slug" placeholder="users-list（小写字母/数字/中划线）" /></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="数据源" required>
            <el-select v-model="form.datasource_id" placeholder="选择数据源" style="width: 100%" @change="handleDatasourceChange">
              <el-option v-for="ds in dsStore.datasources" :key="ds.id" :label="`${ds.name} (${ds.host}:${ds.port}/${ds.database || '-'})`" :value="ds.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="数据库">
            <el-select v-model="form.database" filterable clearable placeholder="沿用数据源默认库" :loading="databasesLoading" :disabled="!form.datasource_id" style="width: 100%">
              <el-option v-for="db in databaseOptions" :key="db" :label="db" :value="db" />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="只读 SQL" required>
          <SqlInput v-model="form.sql" :rows="8" placeholder="仅允许只读查询：SELECT / SHOW / DESC / DESCRIBE / EXPLAIN / WITH / VALUES / TABLE" />
        </el-form-item>
        <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="2" placeholder="说明视图用途" /></el-form-item>
        <el-form-item label="启用"><el-switch v-model="form.enabled" aria-label="启用数据视图" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="previewVisible" :title="`运行预览 · ${previewTitle}`" width="min(1100px, 94vw)">
      <div v-loading="previewLoading" class="dv-preview">
        <template v-if="previewResult">
          <div class="result-status">
            <span class="wb-chip" :class="previewResult.success ? 'is-success' : 'is-danger'"><i class="wb-dot" />{{ previewResult.success ? '成功' : '失败' }}</span>
            <span class="result-meta">耗时 {{ previewResult.elapsed_ms }} ms</span>
            <span v-if="previewResult.success" class="result-meta">返回 {{ previewResult.row_count }} 行</span>
            <span v-if="previewResult.truncated" class="wb-chip is-warning">结果超过 1000 行，已截断</span>
          </div>
          <pre v-if="previewResult.error" class="error-block">{{ previewResult.error }}</pre>
          <el-table v-else :data="previewRows" size="small" border max-height="480">
            <el-table-column v-for="(col, i) in previewResult.columns" :key="col + i" :prop="col" :label="col" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ formatCell(row[col]) }}</template>
            </el-table-column>
          </el-table>
        </template>
        <el-empty v-else-if="!previewLoading" description="无结果" :image-size="60" />
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
.dv-count { display:inline-flex; margin-left:6px; padding:1px 8px; border-radius:999px; background:#e7f3f1; color:#138575; font-size:11px; vertical-align:middle; }
.dv-overview { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; }
.dv-stat { display:flex; align-items:center; gap:11px; padding:12px 14px; border:1px solid #e3eeeb; border-radius:14px; background:#fff; box-shadow:0 2px 10px rgba(23,58,50,.04); min-width:0; }
.dv-stat-icon { width:34px; height:34px; border-radius:10px; display:inline-flex; align-items:center; justify-content:center; flex-shrink:0; background:#e7f3f1; color:#138575; }
.dv-stat-icon.is-success { background:#e6f5ef; color:#138575; }
.dv-stat-icon.is-info { background:#edf2fa; color:#42628f; }
.dv-stat-icon.is-warning { background:#fdf3e1; color:#a56d13; }
.dv-stat div { display:flex; flex-direction:column; gap:1px; min-width:0; }
.dv-stat strong { color:#173f36; font-size:18px; font-weight:700; line-height:1.25; }
.dv-stat span:last-child { color:#8ca09a; font-size:11px; white-space:nowrap; }
.dv-empty { padding:42px 16px; }
.dv-table-scroll { overflow-x:auto; }
.dv-name-cell { display:flex; align-items:center; gap:9px; min-width:0; }
.dv-row-icon { width:30px; height:30px; border-radius:9px; flex-shrink:0; display:inline-flex; align-items:center; justify-content:center; background:#e7f3f1; color:#138575; }
.dv-name-cell strong { color:#173f36; font-size:12px; font-weight:600; }
.dv-meta { color:#98aaa4; font-size:10px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:100%; }
.dv-slug { max-width:100%; display:inline-block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-family:var(--wb-font-mono); font-size:10px; }
.dv-source { color:#405a53; font-size:12px; font-weight:500; }
.dv-source.is-danger { color:#c54141; }
.dv-sql { display:block; max-width:100%; color:#5d756d; font-size:10px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.dv-time { font-size:11px; color:#7a8f89; white-space:nowrap; }
.dv-actions { display:flex; align-items:center; justify-content:flex-end; gap:5px; }
.dv-actions .el-button { margin-left:0; border-radius:8px; padding:5px 8px; }
.form-grid { display:grid; grid-template-columns:1fr 1fr; gap:0 14px; }
.dv-preview { min-height:120px; }
.result-status { display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:12px; }
.result-meta { color:#657d76; font-size:12px; }
.error-block { margin:0; padding:13px; border-radius:10px; background:#14332c; color:#ffb4b4; font-family:var(--wb-font-mono); font-size:12px; line-height:1.7; white-space:pre-wrap; word-break:break-all; }
@media(max-width:900px) { .dv-overview { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media(max-width:600px) { .form-grid { grid-template-columns:1fr; } }
</style>
