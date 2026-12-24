<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useGlobalVariableStore } from '@/stores/globalVariableStore'
import { getGlobalVariable } from '@/api/globalVariables'
import { apiError } from '@/utils/apiError'
import { formatDateTime } from '@/utils/format'
import { Refresh, Search } from '@element-plus/icons-vue'
import type { GlobalVariable, GlobalVariableCreate } from '@/types/globalVariable'

const store = useGlobalVariableStore()
const dialog = ref(false), editingId = ref<number>(), saving = ref(false), replacing = ref(false), clearValue = ref(false), reading = ref(false)
const search = ref(''), typeFilter = ref('')
const kinds = [
  { value: 'variable', label: '脚本变量', help: '代码通过 GLOBAL_VARS["变量名"] 读取，不自动填入 INPUTS。' },
  { value: 'header', label: '请求头 Header', help: '名称为 HTTP Header 名，例如 Authorization；自动注入浏览器。' },
  { value: 'cookie', label: '登录 Cookie', help: '名称为单个 Cookie 名，值只填该 Cookie 的内容，不要粘贴整个 Cookie 请求头。' },
  { value: 'localStorage', label: '登录 localStorage', help: '名称为 localStorage 键，在目标页面脚本加载前写入，适用于登录 token。' },
]
const form = reactive<GlobalVariableCreate>({ name: '', value: '', type: 'variable', domain: '', enabled: true, description: '' })
const visible = computed(() => store.variables.filter(v => (!typeFilter.value || v.type === typeFilter.value) && `${v.name} ${v.domain} ${v.description}`.toLowerCase().includes(search.value.toLowerCase())))
const help = computed(() => kinds.find(k => k.value === form.type)?.help)
const enabledCount = computed(() => store.variables.filter(v => v.enabled).length)
const countByType = computed(() => Object.fromEntries(kinds.map(k => [k.value, store.variables.filter(v => v.type === k.value).length])))
function kindClass(type: string) {
  return ({ variable: 'is-primary', header: 'is-violet', cookie: 'is-warning', localStorage: 'is-info' } as Record<string, string>)[type] ?? ''
}
function clearFilters() { search.value = ''; typeFilter.value = '' }
onMounted(async () => { try { await store.fetchVariables() } catch(e) { ElMessage.error(apiError(e)) } })
function open(row?: GlobalVariable) {
  editingId.value = row?.id; replacing.value = !row; clearValue.value = false
  Object.assign(form, { name: row?.name ?? '', value: '', type: row?.type ?? 'variable', domain: row?.domain ?? '', enabled: row?.enabled ?? true, description: row?.description ?? '' })
  dialog.value = true
}
async function readValue() {
  if (!editingId.value) return
  const id = editingId.value
  reading.value = true
  try { const current = (await getGlobalVariable(id)).data; if (dialog.value && editingId.value === id) { form.value = current.value; replacing.value = true; clearValue.value = false } }
  catch(e) { ElMessage.error(apiError(e)) } finally { reading.value = false }
}
async function save() {
  saving.value = true
  try {
    const { value, ...metadata } = form
    if (editingId.value) await store.updateVariable(editingId.value, { ...metadata, ...(clearValue.value ? { value: '' } : replacing.value ? { value } : {}) })
    else await store.createVariable({ ...metadata, value: value ?? '' })
    dialog.value = false; form.value = ''; ElMessage.success('已保存')
  } catch(e) { ElMessage.error(apiError(e)) } finally { saving.value = false }
}
async function toggle(row: GlobalVariable, value: unknown) {
  try { await store.updateVariable(row.id, { enabled: Boolean(value) }) }
  catch(e) { ElMessage.error(apiError(e)) }
}
async function remove(row: GlobalVariable) {
  try { await ElMessageBox.confirm(`删除「${row.name}」后，依赖此配置的脚本将不再继承该值。`, '删除全局变量', { type: 'warning' }) }
  catch { return }
  try { await store.deleteVariable(row.id); ElMessage.success('已删除') } catch(e) { ElMessage.error(apiError(e)) }
}
</script>
<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><Key /></el-icon></span>
        <div>
          <h2 class="wb-page-title">全局变量与登录态 <span class="gv-count">{{ store.variables.length }}</span></h2>
          <p class="wb-page-subtitle">集中管理脚本公共配置和站点凭证，脚本可单独选择是否继承；列表不回传明文。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :icon="Refresh" :loading="store.loading" @click="store.fetchVariables">刷新</el-button>
        <el-button type="primary" @click="open()"><el-icon><Plus /></el-icon> 新建配置</el-button>
      </div>
    </div>

    <div class="gv-overview">
      <div class="gv-stat"><span class="gv-stat-icon"><el-icon><Key /></el-icon></span><div><strong>{{ store.variables.length }}</strong><span>全部配置</span></div></div>
      <div class="gv-stat"><span class="gv-stat-icon is-success"><el-icon><CircleCheckFilled /></el-icon></span><div><strong>{{ enabledCount }}</strong><span>已启用</span></div></div>
      <div class="gv-stat"><span class="gv-stat-icon is-violet"><el-icon><Connection /></el-icon></span><div><strong>{{ countByType.header || 0 }}</strong><span>请求头 Header</span></div></div>
      <div class="gv-stat"><span class="gv-stat-icon is-warning"><el-icon><Lock /></el-icon></span><div><strong>{{ (countByType.cookie || 0) + (countByType.localStorage || 0) }}</strong><span>登录态凭证</span></div></div>
    </div>

    <div class="wb-notice">
      <el-icon><InfoFilled /></el-icon>
      <div><strong>覆盖顺序：</strong>运行输入 &gt; 更具体域名 &gt; 父域名 &gt; 通用配置。域名匹配忽略端口并包含子域；编辑时默认保留原值，避免误清空凭证。</div>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <el-input v-model="search" class="wb-search" placeholder="搜索名称、域名或说明" clearable :prefix-icon="Search" />
          <el-select v-model="typeFilter" class="wb-filter--wide" clearable placeholder="全部用途">
            <el-option v-for="kind in kinds" :key="kind.value" :label="kind.label" :value="kind.value" />
          </el-select>
        </div>
        <span class="wb-result-count">显示 {{ visible.length }} / {{ store.variables.length }} 项</span>
      </div>
      <div class="wb-panel__body is-flush">
        <el-empty v-if="!store.loading && !store.variables.length" class="gv-empty" description="还没有全局配置，可添加公共 Header、Cookie 或脚本变量。">
          <el-button type="primary" @click="open()">新建第一个配置</el-button>
        </el-empty>
        <el-empty v-else-if="!store.loading && !visible.length" class="gv-empty" description="没有匹配的配置。">
          <el-button plain @click="clearFilters">清除筛选</el-button>
        </el-empty>
        <div v-else v-loading="store.loading" class="gv-table-scroll">
          <el-table :data="visible" row-key="id">
            <el-table-column label="配置名称" min-width="190">
              <template #default="{ row }">
                <div class="gv-name-cell">
                  <span class="gv-row-icon" :class="kindClass(row.type)"><el-icon><Key /></el-icon></span>
                  <div class="wb-stack">
                    <strong class="wb-ellipsis" :title="row.name">{{ row.name }}</strong>
                    <span class="wb-chip" :class="kindClass(row.type)">{{ kinds.find(k => k.value === row.type)?.label }}</span>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="适用域名" min-width="180">
              <template #default="{ row }">
                <span v-if="row.domain" class="wb-chip is-primary"><el-icon><Link /></el-icon>{{ row.domain }}</span>
                <span v-else class="wb-chip">通用（所有站点）</span>
              </template>
            </el-table-column>
            <el-table-column label="配置值" width="116">
              <template #default="{ row }">
                <span v-if="row.has_value" class="gv-masked"><el-icon><Lock /></el-icon>••••••••</span>
                <span v-else class="wb-chip">空值</span>
              </template>
            </el-table-column>
            <el-table-column label="说明" min-width="180" show-overflow-tooltip>
              <template #default="{ row }"><span class="wb-small wb-muted">{{ row.description || '—' }}</span></template>
            </el-table-column>
            <el-table-column label="启用" width="80">
              <template #default="{ row }">
                <el-switch :model-value="row.enabled" :aria-label="`启用 ${row.name}`" @change="(v: unknown) => toggle(row, v)" />
              </template>
            </el-table-column>
            <el-table-column label="更新时间" width="156">
              <template #default="{ row }"><span class="gv-time">{{ formatDateTime(row.updated_at) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="142" fixed="right">
              <template #default="{ row }">
                <div class="gv-actions">
                  <el-button size="small" @click="open(row)">编辑</el-button>
                  <el-button size="small" type="danger" plain @click="remove(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
      <div class="wb-panel__foot">
        <span class="wb-panel__hint">列表仅展示是否已有值，不返回明文；点击编辑后可选择读取或替换原值。</span>
      </div>
    </div>

    <el-dialog v-model="dialog" :title="editingId ? '编辑全局配置' : '新建全局配置'" width="min(620px, 94vw)" @closed="form.value = ''">
      <el-form label-position="top">
        <el-form-item label="用途" required>
          <el-select v-model="form.type" style="width: 100%">
            <el-option v-for="kind in kinds" :key="kind.value" :label="kind.label" :value="kind.value" />
          </el-select>
          <div class="wb-hint">{{ help }}</div>
        </el-form-item>
        <div class="form-grid">
          <el-form-item label="名称" required>
            <el-input v-model="form.name" maxlength="255" placeholder="例如 API_TOKEN、Authorization" />
          </el-form-item>
          <el-form-item label="适用域名">
            <el-input v-model="form.domain" placeholder="example.com，留空通用" />
          </el-form-item>
        </div>
        <div class="wb-hint form-hint">绑定域名时适用于该域及子域；更具体的配置覆盖同名通用项。</div>
        <el-form-item label="配置值">
          <template v-if="editingId">
            <div class="gv-value-options">
              <el-checkbox v-model="replacing" :disabled="clearValue">替换原值</el-checkbox>
              <el-checkbox v-model="clearValue">清空原值</el-checkbox>
              <el-button link type="primary" :loading="reading" @click="readValue">读取当前值</el-button>
            </div>
          </template>
          <el-input v-if="!clearValue" v-model="form.value" type="password" show-password :disabled="!replacing" :placeholder="editingId && !replacing ? '保持原值，无需重新填写' : '填写配置内容'" />
          <div class="wb-hint">无需在修改域名、备注或启停时重新填写凭证。</div>
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="form.description" type="textarea" :rows="2" placeholder="说明该配置用途" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" aria-label="启用全局配置" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.gv-count { display: inline-flex; margin-left: 6px; padding: 1px 8px; border-radius: 999px; background: #e7f3f1; color: #138575; font-size: 11px; vertical-align: middle; }
.gv-overview { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.gv-stat { display: flex; align-items: center; gap: 11px; padding: 12px 14px; border: 1px solid #e3eeeb; border-radius: 14px; background: #ffffff; box-shadow: 0 2px 10px rgba(23, 58, 50, .04); min-width: 0; }
.gv-stat-icon { width: 34px; height: 34px; border-radius: 10px; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; background: #e7f3f1; color: #138575; }
.gv-stat-icon.is-success { background: #e6f5ef; color: #138575; }
.gv-stat-icon.is-violet { background: #f0edfb; color: #6750a4; }
.gv-stat-icon.is-warning { background: #fdf3e1; color: #a56d13; }
.gv-stat div { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.gv-stat strong { color: #173f36; font-size: 18px; font-weight: 700; line-height: 1.25; }
.gv-stat span:last-child { color: #8ca09a; font-size: 11px; white-space: nowrap; }
.gv-empty { padding: 42px 16px; }
.gv-table-scroll { overflow-x: auto; }
.gv-name-cell { display: flex; align-items: center; gap: 9px; min-width: 0; }
.gv-row-icon { width: 30px; height: 30px; border-radius: 9px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; font-size: 13px; background: #e7f3f1; color: #138575; }
.gv-row-icon.is-violet { background: #f0edfb; color: #6750a4; }
.gv-row-icon.is-warning { background: #fdf3e1; color: #a56d13; }
.gv-row-icon.is-info { background: #edf2fa; color: #42628f; }
.gv-name-cell strong { color: #173f36; font-size: 12px; font-weight: 600; }
.gv-name-cell .wb-chip { align-self: flex-start; padding: 1px 7px; font-size: 10px; }
.gv-masked { display: inline-flex; align-items: center; gap: 4px; padding: 2px 7px; border-radius: 7px; background: #f2f6f5; color: #788e87; font-size: 11px; letter-spacing: 1px; }
.gv-time { font-size: 11px; color: #7a8f89; white-space: nowrap; }
.gv-actions { display: flex; align-items: center; justify-content: flex-end; gap: 5px; }
.gv-actions .el-button { margin-left: 0; border-radius: 8px; padding: 5px 8px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px; }
.form-hint { margin: -10px 0 14px; }
.gv-value-options { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
@media (max-width: 900px) { .gv-overview { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 600px) { .form-grid { grid-template-columns: 1fr; } .gv-overview { grid-template-columns: 1fr 1fr; gap: 8px; } }
</style>
