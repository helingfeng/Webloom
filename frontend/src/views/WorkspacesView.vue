<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import { formatDateTime } from '@/utils/format'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { WorkspaceCreate } from '@/types/workspace'
import { Search } from '@element-plus/icons-vue'

const wsStore = useWorkspaceStore()
const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const saving = ref(false)
const search = ref('')

const form = reactive<WorkspaceCreate>({ name: '', description: '' })

const filteredWorkspaces = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  if (!keyword) return wsStore.workspaces
  return wsStore.workspaces.filter(ws =>
    [ws.name, ws.description, ws.id].join(' ').toLowerCase().includes(keyword),
  )
})

onMounted(() => { wsStore.fetchWorkspaces() })

function openCreate() {
  editingId.value = null
  form.name = ''
  form.description = ''
  dialogVisible.value = true
}

function openEdit(row: WorkspaceCreate & { id?: number }) {
  editingId.value = row.id ?? null
  form.name = row.name
  form.description = row.description
  dialogVisible.value = true
}

async function handleSave() {
  if (!form.name.trim()) { ElMessage.warning('请输入空间名称'); return }
  saving.value = true
  try {
    if (editingId.value) {
      await wsStore.updateWorkspace(editingId.value, { ...form })
      ElMessage.success('更新成功')
    } else {
      await wsStore.createWorkspace({ ...form })
      ElMessage.success('创建成功')
    }
    dialogVisible.value = false
  } catch (error: any) {
    const detail = error?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '保存失败')
    console.error(error)
  } finally {
    saving.value = false
  }
}

async function handleDelete(id: number) {
  try {
    await ElMessageBox.confirm('确定删除该项目空间吗？空间下仍有脚本时不可删除。', '删除项目空间', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await wsStore.deleteWorkspace(id)
    ElMessage.success('删除成功')
  } catch (error: any) {
    if (error !== 'cancel') {
      const detail = error?.response?.data?.detail
      ElMessage.error(typeof detail === 'string' ? detail : '删除失败')
      console.error(error)
    }
  }
}

function enterWorkspace(id: number) {
  wsStore.setCurrentWorkspace(id)
  ElMessage.success('已切换当前项目空间')
}
</script>

<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><Folder /></el-icon></span>
        <div>
          <h2 class="wb-page-title">项目空间 <span class="workspace-count">{{ wsStore.workspaces.length }}</span></h2>
          <p class="wb-page-subtitle">用项目空间组织采集脚本；左侧切换空间后，脚本管理、执行记录与首页统计按当前空间过滤。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button type="primary" @click="openCreate"><el-icon><Plus /></el-icon> 新建空间</el-button>
      </div>
    </div>

    <div class="wb-notice">
      <el-icon><InfoFilled /></el-icon>
      <div>项目空间是脚本与执行记录的归属范围。当前空间：<strong>{{ wsStore.currentWorkspace?.name || '未选择' }}</strong>。空间下仍有脚本时不可删除。</div>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <el-input v-model="search" class="wb-search" placeholder="搜索空间名称或描述" clearable :prefix-icon="Search" />
        </div>
        <span class="wb-result-count">显示 {{ filteredWorkspaces.length }} / {{ wsStore.workspaces.length }} 个空间</span>
      </div>
      <div class="wb-panel__body is-flush">
        <el-empty v-if="!wsStore.loading && !wsStore.workspaces.length" description="还没有项目空间，创建一个开始组织脚本。" :image-size="66">
          <el-button type="primary" @click="openCreate">新建空间</el-button>
        </el-empty>
        <el-empty v-else-if="!wsStore.loading && !filteredWorkspaces.length" description="没有匹配的项目空间。" :image-size="66" />
        <div v-else v-loading="wsStore.loading" class="workspace-table-scroll">
          <div class="workspace-table">
            <div class="workspace-head" aria-hidden="true">
              <span>空间</span>
              <span>描述</span>
              <span>创建时间</span>
              <span>操作</span>
            </div>
            <article v-for="row in filteredWorkspaces" :key="row.id" class="workspace-row" :class="{ 'is-current': row.id === wsStore.currentWorkspaceId }">
              <div class="workspace-col workspace-name">
                <span class="workspace-icon"><el-icon><Folder /></el-icon></span>
                <div class="wb-stack">
                  <strong class="wb-ellipsis">{{ row.name }}</strong>
                  <span class="wb-faint wb-small">空间 #{{ row.id }}<template v-if="row.id === wsStore.currentWorkspaceId"> · 当前使用中</template></span>
                </div>
                <span v-if="row.id === wsStore.currentWorkspaceId" class="wb-chip is-success">当前</span>
              </div>
              <div class="workspace-col workspace-desc wb-small wb-muted" :title="row.description">{{ row.description || '暂无描述' }}</div>
              <div class="workspace-col workspace-time wb-small wb-muted">{{ formatDateTime(row.created_at) }}</div>
              <div class="workspace-col workspace-actions">
                <el-button v-if="row.id !== wsStore.currentWorkspaceId" size="small" type="primary" plain @click="enterWorkspace(row.id)">切换</el-button>
                <el-button size="small" @click="openEdit(row)">编辑</el-button>
                <el-button size="small" type="danger" plain @click="handleDelete(row.id)">删除</el-button>
              </div>
            </article>
          </div>
        </div>
      </div>
      <div class="wb-panel__foot">
        <span class="wb-panel__hint">空间数据彼此隔离，删除空间不会删除该空间内仍被引用的脚本。</span>
      </div>
    </div>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑项目空间' : '新建项目空间'" width="480px">
      <el-form :model="form" label-position="top">
        <el-form-item label="空间名称" required>
          <el-input v-model="form.name" placeholder="空间名称，如：电商后台" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" :rows="3" placeholder="说明该空间用途或覆盖的站点" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.workspace-count { display: inline-flex; margin-left: 6px; padding: 1px 8px; border-radius: 999px; background: #e7f3f1; color: #138575; font-size: 11px; vertical-align: middle; }
.workspace-table-scroll { overflow-x: auto; }
.workspace-table { min-width: 850px; }
.workspace-head, .workspace-row {
  display: grid;
  grid-template-columns: minmax(230px, 1.35fr) minmax(180px, 1fr) 160px 226px;
  align-items: center;
  gap: 14px;
  padding: 0 16px;
}
.workspace-head { padding-top: 9px; padding-bottom: 9px; border-bottom: 1px solid #edf4f2; background: #f7faf9; color: #95a39f; font-size: 11px; }
.workspace-row { padding-top: 12px; padding-bottom: 12px; border-bottom: 1px solid #eef5f3; transition: background-color .16s ease; }
.workspace-row:last-child { border-bottom: none; }
.workspace-row:hover { background: #fbfdfc; }
.workspace-row.is-current { background: #f6fbf9; box-shadow: inset 3px 0 0 #138575; }
.workspace-col { min-width: 0; display: flex; align-items: center; gap: 8px; }
.workspace-name { min-width: 0; }
.workspace-name strong { color: #173f36; font-size: 12px; font-weight: 600; }
.workspace-icon { width: 32px; height: 32px; border-radius: 10px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; background: #e7f3f1; color: #138575; }
.workspace-desc { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.workspace-time { font-size: 11px; white-space: nowrap; }
.workspace-actions { justify-content: flex-end; gap: 5px; }
.workspace-actions .el-button { margin-left: 0; border-radius: 8px; padding: 5px 8px; }
@media (max-width: 760px) { .workspace-head { display: none; } .workspace-row { min-width: 760px; } }
</style>
