<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useScriptStore } from '@/stores/scriptStore'
import { useExecutionStore } from '@/stores/executionStore'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import { apiError } from '@/utils/apiError'
import { ArrowLeft, EditPen } from '@element-plus/icons-vue'
import { formatDateTime } from '@/utils/format'
import type { ScriptCreate } from '@/types/script'
import ScriptEditor from '@/components/ScriptEditor.vue'
import ExecutionPanel from '@/components/ExecutionPanel.vue'

const route = useRoute()
const router = useRouter()
const scripts = useScriptStore()
const executions = useExecutionStore()
const workspaces = useWorkspaceStore()
const isNew = computed(() => route.path.endsWith('/new'))
const scriptId = computed(() => Number(route.params.id))
const loading = ref(false)
const saving = ref(false)
const running = ref(false)
const showPanel = ref(false)

watch(() => route.fullPath, async () => {
  if (isNew.value || !scriptId.value) return
  loading.value = true
  try { await scripts.fetchScript(scriptId.value) } catch (e) { ElMessage.error(apiError(e)) }
  finally { loading.value = false }
}, { immediate: true })

const initialData = computed<ScriptCreate>(() => !isNew.value && scripts.currentScript?.id === scriptId.value ? scripts.currentScript : {
  workspace_id: workspaces.currentWorkspaceId ?? 0,
  name: '',
  description: '',
  start_url: '',
  code: '',
  inputs: [],
  outputs: [],
  inherit_global: true,
  run_mode: 'manual',
})

async function persist(data: ScriptCreate): Promise<number> {
  if (isNew.value) {
    const created = await scripts.createScript(data)
    await router.replace(`/scripts/${created.id}`)
    return created.id
  }
  const id = scriptId.value
  await scripts.updateScript(id, data)
  return id
}

async function save(data: ScriptCreate) {
  saving.value = true
  try { await persist(data); ElMessage.success('已保存') } catch (e) { ElMessage.error(apiError(e)) }
  finally { saving.value = false }
}

async function run(data: { script: ScriptCreate; mode: 'manual'; inputs: Record<string, unknown> }) {
  running.value = true
  try {
    const id = await persist(data.script)
    const task = await scripts.runScript(id, { mode: 'manual', inputs: data.inputs })
    await executions.fetchExecution(task.execution_id)
    showPanel.value = true
  } catch (e) { ElMessage.error(apiError(e)) } finally { running.value = false }
}
</script>

<template>
  <div v-loading="loading" class="wb-page editor-page">
    <div class="editor-head">
      <div class="wb-page-header__main">
        <el-button circle plain :icon="ArrowLeft" aria-label="返回脚本列表" @click="router.push('/scripts')" />
        <span class="wb-page-icon"><el-icon><EditPen /></el-icon></span>
        <div>
          <h2 class="wb-page-title">{{ isNew ? '新建采集脚本' : scripts.currentScript?.name || '编辑采集脚本' }}</h2>
          <p class="wb-page-subtitle">
            {{ isNew ? '填写脚本信息、输入参数与 Playwright 代码，保存后可立即运行验证。' : `脚本 #${scriptId} · 最近更新 ${scripts.currentScript?.updated_at ? formatDateTime(scripts.currentScript.updated_at) : '—'}` }}
          </p>
        </div>
      </div>
      <div class="editor-head-badges">
        <span v-if="!isNew" class="wb-chip is-primary">脚本 #{{ scriptId }}</span>
        <span class="wb-chip">manual 模式</span>
      </div>
    </div>

    <ScriptEditor
      :initial-data="initialData"
      :saving="saving"
      :running="running"
      @save="save"
      @run="run"
      @cancel="router.push('/scripts')"
    />
    <ExecutionPanel v-model:visible="showPanel" :execution="executions.currentExecution" />
  </div>
</template>

<style scoped>
.editor-page { gap: 14px; }
.editor-head { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.editor-head :deep(.el-button.is-circle) { flex-shrink: 0; }
.editor-head-badges { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
@media (max-width: 640px) { .editor-head { align-items: flex-start; } .editor-head-badges { padding-left: 44px; } }
</style>
