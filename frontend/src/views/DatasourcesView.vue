<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useDatasourceStore } from '@/stores/datasourceStore'
import { formatDateTime } from '@/utils/format'
import { ElMessage, ElMessageBox } from 'element-plus'
import { testDatasource, testDatasourceById } from '@/api/datasources'
import type { DatasourceTestResult } from '@/types/datasource'
import { Refresh, Search } from '@element-plus/icons-vue'

const router = useRouter()
const dsStore = useDatasourceStore()

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const testing = ref(false)
const testingRowId = ref<number | null>(null)
const search = ref('')
const filteredDatasources = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  if (!keyword) return dsStore.datasources
  return dsStore.datasources.filter(ds => [ds.name, ds.host, ds.port, ds.user, ds.database, ds.description].join(' ').toLowerCase().includes(keyword))
})
const exposedCount = computed(() => dsStore.datasources.length)
function resetSearch() { search.value = '' }

const form = reactive({
  name: '',
  host: '',
  port: 3306,
  user: 'root',
  password: '',
  database: '',
  description: '',
})

onMounted(() => {
  dsStore.fetchDatasources()
})

function openCreate() {
  editingId.value = null
  form.name = ''
  form.host = ''
  form.port = 3306
  form.user = 'root'
  form.password = ''
  form.database = ''
  form.description = ''
  dialogVisible.value = true
}

function openEdit(row: any) {
  editingId.value = row.id
  form.name = row.name
  form.host = row.host
  form.port = row.port
  form.user = row.user
  form.password = ''
  form.database = row.database || ''
  form.description = row.description || ''
  dialogVisible.value = true
}

async function handleTestInDialog() {
  if (!form.host.trim() || !form.user.trim()) {
    ElMessage.warning('请先填写主机和用户名')
    return
  }
  testing.value = true
  try {
    const res = await testDatasource({
      host: form.host,
      port: form.port,
      user: form.user,
      password: form.password,
      database: form.database,
    })
    showTestResult(res.data)
  } catch (error) {
    ElMessage.error('测试请求失败')
    console.error(error)
  } finally {
    testing.value = false
  }
}

async function handleTestRow(id: number) {
  testingRowId.value = id
  try {
    const res = await testDatasourceById(id)
    showTestResult(res.data)
  } catch (error) {
    ElMessage.error('测试请求失败')
    console.error(error)
  } finally {
    testingRowId.value = null
  }
}

function showTestResult(result: DatasourceTestResult) {
  if (result.success) {
    ElMessage.success(`连接成功（${result.elapsed_ms}ms，${result.server_version}）`)
  } else {
    ElMessage.error(`连接失败：${result.error || '未知错误'}`)
  }
}

async function handleSave() {
  if (!form.name.trim() || !form.host.trim() || !form.user.trim()) {
    ElMessage.warning('请填写名称、主机和用户名')
    return
  }
  if (!editingId.value && !form.password) {
    ElMessage.warning('请填写密码')
    return
  }
  try {
    if (editingId.value) {
      // 密码留空 = 不修改
      const payload: Record<string, any> = {
        name: form.name,
        host: form.host,
        port: form.port,
        user: form.user,
        database: form.database,
        description: form.description,
      }
      if (form.password) {
        payload.password = form.password
      }
      await dsStore.updateDatasource(editingId.value, payload)
      ElMessage.success('更新成功')
    } else {
      await dsStore.createDatasource({ ...form })
      ElMessage.success('创建成功')
    }
    dialogVisible.value = false
  } catch (error) {
    ElMessage.error('保存失败')
    console.error(error)
  }
}

async function handleDelete(id: number) {
  try {
    await ElMessageBox.confirm('确定删除该数据源吗？', '提示', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await dsStore.deleteDatasource(id)
    ElMessage.success('删除成功')
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
    }
  }
}

function openWorkbench(id: number) {
  router.push(`/datasources/${id}/workbench`)
}
</script>

<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><Coin /></el-icon></span>
        <div>
          <h2 class="wb-page-title">数据源 <span class="ds-count">{{ dsStore.datasources.length }}</span></h2>
          <p class="wb-page-subtitle">管理只读查询使用的 MySQL 连接。支持多库切换、表结构浏览和 SQL 工作台。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :icon="Refresh" :loading="dsStore.loading" @click="dsStore.fetchDatasources">刷新</el-button>
        <el-button type="primary" @click="openCreate"><el-icon><Plus /></el-icon> 新建连接</el-button>
      </div>
    </div>

    <div class="wb-hero ds-hero">
      <div class="wb-hero__main">
        <div class="wb-page-icon is-dark"><el-icon><Coin /></el-icon></div>
        <div>
          <h1 class="wb-hero__title">连接数据源，探索表结构与查询结果</h1>
          <p class="wb-hero__desc">在数据源工作台执行只读 SQL、浏览表结构并查看执行历史；数据视图可直接引用这里配置的数据源。</p>
        </div>
      </div>
      <div class="wb-hero__aside ds-hero-stats">
        <div class="wb-stat"><span class="wb-stat__value">{{ dsStore.datasources.length }}</span><span class="wb-stat__label">数据源连接</span></div>
        <div class="wb-stat is-ok"><span class="wb-stat__value">{{ exposedCount }}</span><span class="wb-stat__label">可用于查询</span></div>
      </div>
    </div>

    <div class="wb-notice">
      <el-icon><InfoFilled /></el-icon>
      <div><strong>安全边界：</strong>密码只保存在平台本地库，列表不回传明文；查询路径限制返回行数并阻止多语句执行，数据源删除会清理相关工作台历史。</div>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <el-input v-model="search" class="wb-search" placeholder="搜索数据源名称、主机或数据库" clearable :prefix-icon="Search" />
        </div>
        <span class="wb-result-count">显示 {{ filteredDatasources.length }} / {{ dsStore.datasources.length }} 个数据源</span>
      </div>
      <div class="wb-panel__body is-flush">
        <el-empty v-if="!dsStore.loading && !dsStore.datasources.length" class="ds-empty" description="还没有数据源连接，添加 MySQL 连接开始查询。">
          <el-button type="primary" @click="openCreate">新建连接</el-button>
        </el-empty>
        <el-empty v-else-if="!dsStore.loading && !filteredDatasources.length" class="ds-empty" description="没有匹配的数据源。">
          <el-button plain @click="resetSearch">清除搜索</el-button>
        </el-empty>
        <div v-else v-loading="dsStore.loading" class="ds-table-scroll">
          <div class="ds-table">
            <div class="ds-table-head" aria-hidden="true">
              <span>数据源</span>
              <span>连接地址</span>
              <span>用户 / 数据库</span>
              <span>更新时间</span>
              <span>操作</span>
            </div>
            <article v-for="row in filteredDatasources" :key="row.id" class="ds-row">
              <div class="ds-col ds-main">
                <span class="ds-icon"><el-icon><Coin /></el-icon></span>
                <div class="wb-stack">
                  <strong class="wb-ellipsis" :title="row.name">{{ row.name }}</strong>
                  <span class="ds-meta">数据源 #{{ row.id }} · {{ row.description || '暂无说明' }}</span>
                </div>
              </div>
              <div class="ds-col ds-address">
                <span class="ds-host wb-ellipsis wb-mono" :title="`${row.host}:${row.port}`">{{ row.host }}:{{ row.port }}</span>
                <span class="wb-chip" :class="row.database ? 'is-primary' : ''">{{ row.database || '未指定默认库' }}</span>
              </div>
              <div class="ds-col">
                <span class="wb-chip"><el-icon><UserFilled /></el-icon>{{ row.user }}</span>
                <span class="ds-meta">{{ row.database || '默认数据库' }}</span>
              </div>
              <div class="ds-col ds-time">{{ formatDateTime(row.updated_at) }}</div>
              <div class="ds-col ds-actions">
                <el-button size="small" type="primary" plain @click="openWorkbench(row.id)">工作台</el-button>
                <el-button size="small" :loading="testingRowId === row.id" @click="handleTestRow(row.id)">测试</el-button>
                <el-button size="small" @click="openEdit(row)">编辑</el-button>
                <el-button size="small" type="danger" plain @click="handleDelete(row.id)">删除</el-button>
              </div>
            </article>
          </div>
        </div>
      </div>
      <div class="wb-panel__foot">
        <span class="wb-panel__hint">进入工作台可切换数据库、搜索表、查看字段结构并运行 SQL。</span>
      </div>
    </div>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑数据源' : '新建数据源'" width="min(620px, 94vw)">
      <el-form label-position="top">
        <div class="form-grid">
          <el-form-item label="名称" required><el-input v-model="form.name" placeholder="例如：业务主库" /></el-form-item>
          <el-form-item label="主机" required><el-input v-model="form.host" placeholder="127.0.0.1" /></el-form-item>
          <el-form-item label="端口"><el-input-number v-model="form.port" :min="1" :max="65535" controls-position="right" style="width: 100%" /></el-form-item>
          <el-form-item label="用户名" required><el-input v-model="form.user" /></el-form-item>
          <el-form-item label="密码" :required="!editingId"><el-input v-model="form.password" type="password" show-password :placeholder="editingId ? '留空则保持原密码' : '请输入密码'" /></el-form-item>
          <el-form-item label="默认数据库"><el-input v-model="form.database" placeholder="可选" /></el-form-item>
        </div>
        <el-form-item label="说明"><el-input v-model="form.description" type="textarea" :rows="2" placeholder="说明该数据源用途" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button :loading="testing" @click="handleTestInDialog">测试连接</el-button>
        <el-button type="primary" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.ds-count { display:inline-flex; margin-left:6px; padding:1px 8px; border-radius:999px; background:#e7f3f1; color:#138575; font-size:11px; vertical-align:middle; }
.ds-hero { padding:21px 24px; }
.ds-hero-stats { display:flex; gap:9px; }
.ds-empty { padding:42px 16px; }
.ds-table-scroll { overflow-x:auto; scrollbar-width:thin; scrollbar-color:#c9dcd7 transparent; }
.ds-table { min-width:1000px; }
.ds-table-head,.ds-row { display:grid; grid-template-columns:minmax(180px,1.25fr) minmax(170px,1.1fr) minmax(135px,.9fr) 144px 244px; align-items:center; gap:12px; padding:0 16px; }
.ds-table-head { padding-top:9px; padding-bottom:9px; border-bottom:1px solid #edf4f2; background:#f7faf9; color:#95a39f; font-size:11px; }
.ds-row { padding-top:12px; padding-bottom:12px; border-bottom:1px solid #eef5f3; }
.ds-row:last-child { border-bottom:none; }
.ds-row:hover { background:#fbfdfc; }
.ds-col { display:flex; flex-direction:column; align-items:flex-start; gap:4px; min-width:0; }
.ds-main { flex-direction:row; align-items:center; gap:9px; }
.ds-icon { width:32px; height:32px; border-radius:10px; flex-shrink:0; display:inline-flex; align-items:center; justify-content:center; background:#e7f3f1; color:#138575; }
.ds-main strong { color:#173f36; font-size:12px; font-weight:600; }
.ds-meta { color:#98aaa4; font-size:10px; white-space:nowrap; max-width:100%; overflow:hidden; text-overflow:ellipsis; }
.ds-host { max-width:100%; color:#405a53; font-size:11px; }
.ds-col .wb-chip { font-size:10px; padding:1px 7px; }
.ds-time { font-size:11px; color:#7a8f89; white-space:nowrap; }
.ds-actions { flex-direction:row; align-items:center; justify-content:flex-end; gap:5px; }
.ds-actions .el-button { margin-left:0; border-radius:8px; padding:5px 8px; }
.form-grid { display:grid; grid-template-columns:1fr 1fr; gap:0 14px; }
@media(max-width:700px) { .form-grid { grid-template-columns:1fr; } .ds-hero-stats { width:100%; } }
</style>
