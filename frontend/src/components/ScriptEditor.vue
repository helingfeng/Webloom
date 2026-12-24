<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage, ElTabPane, ElTabs } from 'element-plus'
import type { ScriptCreate, VariableDefinition, OutputDefinition } from '@/types/script'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import ParameterValue from './ParameterValue.vue'
import RecordDialog from './RecordDialog.vue'
import CodeEditor from './CodeEditor.vue'
import { listAccountBindings } from '@/api/accountBindings'
import type { AccountBinding } from '@/types/accountBinding'
import type { Component } from 'vue'
import { onMounted } from 'vue'
import { Cpu, DataAnalysis, Document, EditPen, InfoFilled, Key, Plus, UserFilled, VideoCamera, VideoPlay } from '@element-plus/icons-vue'
const props = defineProps<{ initialData?: ScriptCreate; running?: boolean; saving?: boolean }>()
const emit = defineEmits<{
  save: [data: ScriptCreate]
  cancel: []
  run: [data: { script: ScriptCreate; mode: 'manual'; inputs: Record<string, unknown> }]
}>()
const wsStore = useWorkspaceStore()
const empty = (): ScriptCreate => ({ workspace_id: 0, name: '', description: '', start_url: '', inputs: [], outputs: [], code: '', inherit_global: true, binding_ids: [], run_mode: 'manual' })
const accountBindings = ref<AccountBinding[]>([])
onMounted(async () => {
  try { accountBindings.value = (await listAccountBindings()).data } catch { accountBindings.value = [] }
})
function bindingLabel(b: AccountBinding) {
  const status = b.last_probe_status === 'invalid' ? '（登录态已失效）' : b.last_probe_status === 'ok' ? '（有效）' : ''
  const account = b.account_name || b.account_id || `账号 #${b.id}`
  const identifier = b.account_name && b.account_id ? `（${b.account_id}）` : ''
  return `${b.platform_name} · ${account}${identifier}${status}`
}

function bindingUnavailable(binding: AccountBinding) {
  const selected = form.value.binding_ids ?? []
  return !binding.enabled || accountBindings.value.some(other =>
    other.platform === binding.platform && other.id !== binding.id && selected.includes(other.id),
  )
}
const form = ref<ScriptCreate>(empty())
const runInputs = ref<Record<string, unknown>>({})
const activeTab = ref('code')
const recordDialogRef = ref<InstanceType<typeof RecordDialog> | null>(null)
const types: { value: VariableDefinition['type']; label: string }[] = [
  { value: 'string', label: '字符串' }, { value: 'number', label: '数字' }, { value: 'boolean', label: '布尔值' },
  { value: 'secret', label: '密码 / 密钥' }, { value: 'header', label: '请求头 Header' }, { value: 'cookie', label: '登录 Cookie' }, { value: 'localStorage', label: '登录 localStorage' },
]
watch(() => props.initialData, (value, old) => {
  if (!value) return
  if ((old as { id?: number })?.id === undefined || (old as { id?: number })?.id !== (value as { id?: number }).id) {
    form.value = { ...empty(), ...JSON.parse(JSON.stringify(value)), binding_ids: [...(value.binding_ids ?? [])], run_mode: 'manual' }
    form.value.inputs?.forEach(input => {
      if (input.type === 'number' && typeof input.default === 'string') input.default = Number(input.default)
      if (input.type === 'boolean' && typeof input.default === 'string') input.default = input.default.toLowerCase() === 'true'
    })
    runInputs.value = {}
  }
}, { immediate: true })
const inputs = computed(() => form.value.inputs ?? [])
const outputs = computed(() => form.value.outputs ?? [])
function addInput() { (form.value.inputs ??= []).push({ name: '', type: 'string', required: true, description: '' }) }
function addOutput() { (form.value.outputs ??= []).push({ name: '', description: '' }) }
function hasDefault(row: VariableDefinition) { return row.default !== undefined && row.default !== null }
function toggleDefault(row: VariableDefinition, enabled: unknown) {
  row.default = enabled ? row.type === 'boolean' ? false : row.type === 'number' ? 0 : '' : undefined
}
function changeType(row: VariableDefinition) { row.default = undefined; delete runInputs.value[row.name] }
function payload(): ScriptCreate {
  return JSON.parse(JSON.stringify({ ...form.value, name: form.value.name.trim(), start_url: form.value.start_url?.trim(), binding_ids: form.value.binding_ids ?? [], run_mode: 'manual', inputs: inputs.value.map(i => ({ ...i, name: i.name.trim() })), outputs: outputs.value.map(o => ({ ...o, name: o.name.trim() })) }))
}
function valid() {
  if (!form.value.name.trim() || !form.value.workspace_id) { activeTab.value = 'basic'; ElMessage.warning('请填写脚本名称并选择项目空间'); return false }
  return true
}
function save() { if (valid()) emit('save', payload()) }
function run() {
  if (!valid()) return
  const values = Object.fromEntries(inputs.value.filter(i => runInputs.value[i.name] !== undefined).map(i => [i.name.trim(), runInputs.value[i.name]]))
  emit('run', { script: payload(), mode: 'manual', inputs: values })
}
function applyRecorded(data: { code: string; start_url: string }) { form.value.code = data.code; if (data.start_url) form.value.start_url = data.start_url; activeTab.value = 'code' }
function defaultHint(input: VariableDefinition) {
  if (!hasDefault(input)) return '未指定；必填参数需提供值'
  return ['secret', 'header', 'cookie', 'localStorage'].includes(input.type) ? '已配置默认值，留空使用默认值' : `默认：${String(input.default)}`
}

const tabHeader = computed<{ name: string; label: string; icon: Component; hint: string }[]>(() => [
  { name: 'basic', label: '脚本信息', icon: Document, hint: '基础信息与全局继承' },
  { name: 'inputs', label: '输入参数', icon: EditPen, hint: `${inputs.value.length} 个参数` },
  { name: 'outputs', label: '输出字段', icon: DataAnalysis, hint: `${outputs.value.length} 个字段` },
  { name: 'code', label: '脚本代码', icon: Cpu, hint: 'Playwright Python' },
  { name: 'run', label: '调试运行', icon: VideoPlay, hint: '填写本次输入' },
])
</script>

<template>
  <div class="script-editor">
    <el-tabs v-model="activeTab" class="editor-tabs">
      <el-tab-pane v-for="tab in tabHeader" :key="tab.name" :name="tab.name">
        <template #label>
          <span class="editor-tab-label">
            <el-icon><component :is="tab.icon" /></el-icon>
            <span class="editor-tab-copy">
              <strong>{{ tab.label }}</strong>
              <small>{{ tab.hint }}</small>
            </span>
            <span v-if="tab.name === 'basic' && !form.name.trim()" class="editor-tab-dot" aria-hidden="true" />
          </span>
        </template>

        <div v-if="tab.name === 'basic'" class="editor-pane">
          <div class="editor-pane-head">
            <div>
              <h3 class="editor-pane-title">脚本基础信息</h3>
              <p class="editor-pane-desc">名称、归属空间与默认页面决定脚本如何被执行与被检索。</p>
            </div>
          </div>
          <el-form label-position="top" class="editor-form">
            <div class="form-grid">
              <el-form-item label="脚本名称" required>
                <el-input v-model="form.name" maxlength="255" placeholder="描述此脚本采集的内容" />
              </el-form-item>
              <el-form-item label="所属空间" required>
                <el-select v-model="form.workspace_id" placeholder="选择项目空间" style="width: 100%">
                  <el-option v-for="ws in wsStore.workspaces" :key="ws.id" :label="ws.name" :value="ws.id" />
                </el-select>
              </el-form-item>
            </div>
            <el-form-item label="说明">
              <el-input v-model="form.description" type="textarea" :rows="2" placeholder="说明脚本采集的目标与输出用途" />
            </el-form-item>
            <el-form-item label="默认页面 URL">
              <el-input v-model="form.start_url" placeholder="https://example.com，可留空由代码自行导航" />
              <div class="editor-hint">提供名为 url 的运行参数时，START_URL 与域名登录态匹配都以该参数为准；否则使用此默认地址。</div>
            </el-form-item>
            <div class="editor-option-grid">
              <div class="editor-option-card">
                <div class="editor-option-head">
                  <span class="editor-option-icon"><el-icon><Key /></el-icon></span>
                  <div><strong>继承全局配置</strong><span>加载匹配域名的 Header、Cookie、localStorage 和 GLOBAL_VARS</span></div>
                  <el-switch v-model="form.inherit_global" aria-label="继承全局配置" />
                </div>
                <div class="editor-hint">输入参数中的同名浏览器配置优先。</div>
              </div>
              <div class="editor-option-card">
                <div class="editor-option-head">
                  <span class="editor-option-icon"><el-icon><UserFilled /></el-icon></span>
                  <div><strong>使用账号绑定</strong><span>指定每个平台固定使用的账号</span></div>
                </div>
                <el-select v-model="form.binding_ids" multiple clearable collapse-tags collapse-tags-tooltip placeholder="留空：按起始 URL 域名自动匹配" style="width: 100%" :disabled="!form.inherit_global">
                  <el-option v-for="b in accountBindings" :key="b.id" :label="bindingLabel(b)" :value="b.id" :disabled="bindingUnavailable(b)" />
                </el-select>
                <div class="editor-hint">每个平台可指定一个账号。留空时按起始 URL 域名匹配该平台最早绑定且启用的账号。需开启「继承全局配置」。</div>
                <div v-if="!accountBindings.length" class="editor-hint">尚未绑定任何账号，请先在「账号绑定」页完成扫码绑定。</div>
              </div>
            </div>
          </el-form>
        </div>

        <div v-else-if="tab.name === 'inputs'" class="editor-pane">
          <div class="editor-pane-head">
            <div>
              <h3 class="editor-pane-title">输入参数 <span class="editor-count">{{ inputs.length }}</span></h3>
              <p class="editor-pane-desc">参数名与 INPUTS 的键一致，不可重复。Header / Cookie / localStorage 参数按名称注入浏览器，默认值在前端、MCP 和外部接口中统一生效。</p>
            </div>
            <el-button type="primary" :icon="Plus" @click="addInput">添加参数</el-button>
          </div>
          <div class="editor-table-scroll">
            <el-table :data="inputs" :empty-text="'还没有输入参数，点击右上角添加。'">
              <el-table-column label="参数名" min-width="150"><template #default="{ row }"><el-input v-model="row.name" placeholder="url / max_pages" /></template></el-table-column>
              <el-table-column label="类型" width="174"><template #default="{ row }"><el-select v-model="row.type" style="width: 100%" @change="changeType(row)"><el-option v-for="t in types" :key="t.value" :label="t.label" :value="t.value" /></el-select></template></el-table-column>
              <el-table-column label="说明" min-width="190"><template #default="{ row }"><el-input v-model="row.description" placeholder="面向调用方的参数说明" /></template></el-table-column>
              <el-table-column label="默认值" min-width="250"><template #default="{ row }"><div class="editor-default"><el-checkbox :model-value="hasDefault(row)" @change="(v: unknown) => toggleDefault(row, v)">设置默认值</el-checkbox><ParameterValue v-if="hasDefault(row)" v-model="row.default" :definition="row" placeholder="默认值" /></div></template></el-table-column>
              <el-table-column label="必填" width="72"><template #default="{ row }"><el-checkbox v-model="row.required" /></template></el-table-column>
              <el-table-column label="操作" width="80" fixed="right"><template #default="{ $index }"><el-button size="small" type="danger" plain @click="form.inputs?.splice($index, 1)">删除</el-button></template></el-table-column>
            </el-table>
          </div>
        </div>

        <div v-else-if="tab.name === 'outputs'" class="editor-pane">
          <div class="editor-pane-head">
            <div>
              <h3 class="editor-pane-title">输出字段 <span class="editor-count">{{ outputs.length }}</span></h3>
              <p class="editor-pane-desc">字段名应对应 OUTPUTS 的键，用于生成接口文档；数据可为列表、对象或标量。</p>
            </div>
            <el-button type="primary" :icon="Plus" @click="addOutput">添加输出字段</el-button>
          </div>
          <div class="editor-table-scroll">
            <el-table :data="outputs" :empty-text="'还没有输出字段，点击右上角添加。'">
              <el-table-column label="字段名" min-width="180"><template #default="{ row }"><el-input v-model="row.name" placeholder="items" /></template></el-table-column>
              <el-table-column label="说明" min-width="300"><template #default="{ row }"><el-input v-model="row.description" placeholder="例如商品名称、价格与链接列表" /></template></el-table-column>
              <el-table-column label="操作" width="90" fixed="right"><template #default="{ $index }"><el-button type="danger" plain size="small" @click="form.outputs?.splice($index, 1)">删除</el-button></template></el-table-column>
            </el-table>
          </div>
        </div>

        <div v-else-if="tab.name === 'code'" class="editor-pane is-code">
          <div class="editor-pane-head">
            <div>
              <h3 class="editor-pane-title">Playwright Python 代码</h3>
              <p class="editor-pane-desc">代码在 async main() 内执行，可使用 page、INPUTS、OUTPUTS、START_URL、GLOBAL_VARS、DATA_VIEWS 和 expect。将结果写入 OUTPUTS。</p>
            </div>
            <el-button :icon="VideoCamera" @click="recordDialogRef?.open(form.start_url || '')">录制操作</el-button>
          </div>
          <CodeEditor v-model="form.code" />
        </div>

        <div v-else-if="tab.name === 'run'" class="editor-pane">
          <div class="editor-pane-head">
            <div>
              <h3 class="editor-pane-title">调试输入</h3>
              <p class="editor-pane-desc">运行前会自动保存当前脚本；参数留空时使用默认值。调试参数不会作为默认值保存。</p>
            </div>
          </div>
          <div class="wb-notice">
            <el-icon><InfoFilled /></el-icon>
            <div>点击底部「保存并运行」将先持久化当前脚本，再以这里填写的输入提交执行。</div>
          </div>
          <el-form v-if="inputs.length" label-position="top" class="run-form">
            <el-form-item v-for="input in inputs" :key="input.name" :label="input.name" :required="input.required && !hasDefault(input)">
              <ParameterValue v-model="runInputs[input.name]" :definition="input" :placeholder="defaultHint(input)" />
              <div class="editor-hint">{{ input.description || '暂无说明' }}</div>
            </el-form-item>
          </el-form>
          <el-empty v-else description="当前脚本未声明输入参数，直接保存并运行即可。" :image-size="70" />
        </div>
      </el-tab-pane>
    </el-tabs>

    <div class="editor-actions">
      <div class="editor-actions-info"><el-icon><InfoFilled /></el-icon><span>脚本与运行请求均使用 manual 模式；保存后按实际输入执行。</span></div>
      <div class="editor-actions-buttons">
        <el-button @click="emit('cancel')">返回列表</el-button>
        <el-button type="primary" :loading="saving" :disabled="running" @click="save">保存脚本</el-button>
        <el-button type="success" :loading="running" :disabled="saving" @click="run"><el-icon><VideoPlay /></el-icon> 保存并运行</el-button>
      </div>
    </div>
    <RecordDialog ref="recordDialogRef" @apply="applyRecorded" />
  </div>
</template>

<style scoped>
.script-editor { display: flex; flex-direction: column; gap: 14px; }
.editor-tabs { border: 1px solid #e3eeeb; border-radius: 16px; background: #fff; box-shadow: 0 4px 18px rgba(23, 58, 50, .055); overflow: hidden; }
.editor-tabs :deep(.el-tabs__header) { margin: 0; padding: 0 12px; border-bottom: 1px solid #e7f0ed; background: linear-gradient(180deg, #fbfdfc, #fff); }
.editor-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }
.editor-tabs :deep(.el-tabs__item) { height: 62px; padding: 0 18px; }
.editor-tabs :deep(.el-tabs__active-bar) { height: 3px; border-radius: 3px 3px 0 0; background: #138575; }
.editor-tabs :deep(.el-tabs__content) { padding: 0; }
.editor-tabs :deep(.el-tabs__item.is-active) { color: #138575; }
.editor-tab-label { display: inline-flex; align-items: center; gap: 9px; min-width: 0; }
.editor-tab-label > .el-icon { font-size: 16px; }
.editor-tab-copy { display: flex; flex-direction: column; align-items: flex-start; gap: 1px; line-height: 1.25; }
.editor-tab-copy strong { font-size: 12px; font-weight: 600; }
.editor-tab-copy small { font-size: 10px; font-weight: 400; color: #9aaba5; }
.editor-tabs :deep(.el-tabs__item.is-active) .editor-tab-copy small { color: #7ab4a8; }
.editor-tab-dot { width: 6px; height: 6px; border-radius: 50%; background: #e0a23a; margin-left: 2px; }
.editor-pane { padding: 22px 24px 24px; min-height: 360px; }
.editor-pane-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin-bottom: 18px; }
.editor-pane-title { margin: 0; display: inline-flex; align-items: center; gap: 7px; color: #173f36; font-size: 15px; font-weight: 600; }
.editor-count { display: inline-flex; padding: 1px 7px; border-radius: 999px; background: #e7f3f1; color: #138575; font-size: 10px; font-weight: 600; }
.editor-pane-desc { margin: 4px 0 0; color: #839891; font-size: 12px; line-height: 1.7; max-width: 850px; }
.editor-form { max-width: 980px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 16px; }
.editor-hint { width: 100%; margin-top: 3px; color: #93a59f; font-size: 11px; line-height: 1.65; }
.editor-option-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 2px; }
.editor-option-card { padding: 14px; border: 1px solid #e1eeea; border-radius: 13px; background: #f8fbfa; }
.editor-option-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.editor-option-head > div { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
.editor-option-head strong { color: #274c43; font-size: 12px; font-weight: 600; }
.editor-option-head span:not(.editor-option-icon) { color: #8ca09a; font-size: 11px; line-height: 1.55; }
.editor-option-icon { width: 30px; height: 30px; border-radius: 9px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; background: #e7f3f1; color: #138575; }
.editor-table-scroll { overflow-x: auto; }
.editor-default { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.editor-table-scroll :deep(.el-table) { min-width: 720px; }
.editor-pane.is-code { padding-bottom: 20px; }
.editor-actions { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; padding: 13px 16px 13px 18px; border: 1px solid #e3eeeb; border-radius: 14px; background: #fff; box-shadow: 0 3px 14px rgba(23, 58, 50, .045); }
.editor-actions-info { display: inline-flex; align-items: center; gap: 6px; color: #879c95; font-size: 11px; }
.editor-actions-info .el-icon { color: #138575; }
.editor-actions-buttons { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.editor-actions-buttons .el-button { margin-left: 0; }
.run-form { max-width: 680px; margin-top: 16px; }
@media (max-width: 760px) {
  .form-grid, .editor-option-grid { grid-template-columns: 1fr; }
  .editor-pane { padding: 16px; }
  .editor-tabs :deep(.el-tabs__item) { height: 54px; padding: 0 11px; }
  .editor-tab-copy small { display: none; }
  .editor-actions { align-items: flex-start; }
}
</style>
