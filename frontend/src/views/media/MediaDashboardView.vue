<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getMediaAnalytics,
  listMediaAccounts,
  listMediaDashboards,
  createMediaDashboard,
  updateMediaDashboard,
  duplicateMediaDashboard,
  setDefaultMediaDashboard,
  deleteMediaDashboard,
} from '@/api/media'
import { apiError } from '@/utils/apiError'
import type { DashboardWidget, MediaAccount, MediaAnalytics, MediaDashboard } from '@/types/media'
import { formatDateTime } from '@/utils/format'
import MediaBarList from '@/components/media/MediaBarList.vue'
import MediaTrendChart from '@/components/media/MediaTrendChart.vue'
import {
  CircleCheckFilled, Clock, CopyDocument, DataAnalysis, Delete, EditPen, Plus, Refresh, Setting,
  Star, StarFilled, TrendCharts, VideoCamera, View,
} from '@element-plus/icons-vue'

const router = useRouter()
const dashboards = ref<MediaDashboard[]>([])
const activeId = ref<number | null>(null)
const accounts = ref<MediaAccount[]>([])
const analytics = ref<MediaAnalytics | null>(null)
const loading = ref(false)
const saving = ref(false)
const days = ref(30)
const platformFilter = ref('')
const accountFilter = ref<number | null>(null)

const activeDashboard = computed(() => dashboards.value.find(d => d.id === activeId.value) ?? null)
const orderedWidgets = computed(() =>
  [...(activeDashboard.value?.widgets ?? [])].sort((a, b) => spanOrder(a) - spanOrder(b) || a.id.localeCompare(b.id))
)
function spanOrder(w: DashboardWidget) { return w.span >= 12 ? 2 : w.span >= 6 ? 1 : 0 }

const metricOptions = [
  { value: 'works', label: '作品数' },
  { value: 'accounts', label: '账号数' },
  { value: 'play_count', label: '播放量' },
  { value: 'digg_count', label: '点赞数' },
  { value: 'comment_count', label: '评论数' },
  { value: 'share_count', label: '分享数' },
  { value: 'collect_count', label: '收藏数' },
  { value: 'engagement', label: '互动总数' },
  { value: 'avg_play_count', label: '平均播放' },
  { value: 'follower_count', label: '粉丝数' },
]
const datasetOptions = [
  { value: 'platforms', label: '平台分布' },
  { value: 'media_types', label: '作品类型分布' },
  { value: 'accounts', label: '账号对比' },
  { value: 'trend', label: '发布/播放趋势' },
  { value: 'top_works', label: '播放排行' },
  { value: 'recent_works', label: '最近作品' },
]
const widgetTypes = [
  { value: 'stat', label: '统计卡片' },
  { value: 'bar', label: '横向条形图' },
  { value: 'line', label: '趋势折线图' },
  { value: 'ranking', label: '作品排行' },
  { value: 'accounts', label: '账号对比表' },
  { value: 'recent', label: '最新作品列表' },
] as const

const platforms = computed(() => {
  const map = new Map<string, string>()
  for (const a of accounts.value) map.set(a.platform, a.platform_name || a.platform)
  for (const p of analytics.value?.platforms ?? []) if (!map.has(p.platform)) map.set(p.platform, p.platform_name)
  return [...map.entries()].map(([value, label]) => ({ value, label }))
})

function formatCount(value: number | null | undefined) {
  if (value === null || value === undefined) return '—'
  if (value >= 100_000_000) return `${(value / 100_000_000).toFixed(2)} 亿`
  if (value >= 10_000) return `${(value / 10_000).toFixed(1)} 万`
  return value.toLocaleString()
}

function metricValue(metric: string): number {
  const totals = analytics.value?.totals as Record<string, number> | undefined
  if (!totals) return 0
  return Number((totals as any)[metric] ?? 0)
}

function statSubtitle(metric: string) {
  const t = analytics.value?.totals
  if (!t) return ''
  if (metric === 'works') return `${t.accounts} 个账号`
  if (metric === 'accounts') return `${analytics.value?.platforms.length ?? 0} 个平台`
  if (metric === 'play_count') return `平均 ${formatCount(t.avg_play_count)} / 条`
  if (metric === 'engagement') return `平均 ${formatCount(t.avg_engagement)} / 条`
  if (metric === 'follower_count') return t.follower_count ? '手动/采集维护' : '尚未维护'
  return '累计'
}

function widgetTitle(w: DashboardWidget) {
  if (w.title) return w.title
  if (w.type === 'stat') return metricOptions.find(m => m.value === w.config?.metric)?.label ?? '统计'
  return datasetOptions.find(d => d.value === w.config?.dataset)?.label ?? '数据'
}

async function loadAnalytics() {
  const params: Record<string, unknown> = { days: days.value }
  if (platformFilter.value) params.platform = platformFilter.value
  if (accountFilter.value) params.media_account_id = accountFilter.value
  analytics.value = (await getMediaAnalytics(params)).data
}

async function refresh(silent = false) {
  if (!silent) loading.value = true
  try {
    const [d, a] = await Promise.all([listMediaDashboards(), listMediaAccounts()])
    dashboards.value = d.data
    accounts.value = a.data
    if (activeId.value === null || !dashboards.value.some(x => x.id === activeId.value)) {
      activeId.value = (dashboards.value.find(x => x.is_default) ?? dashboards.value[0])?.id ?? null
    }
    await loadAnalytics()
  } catch (e) {
    if (!silent) ElMessage.error(apiError(e))
  } finally {
    loading.value = false
  }
}

watch([days, platformFilter, accountFilter], () => { if (dashboards.value.length) loadAnalytics().catch(() => {}) })
watch(activeId, () => {})

// ---- 看板编辑 ----
const editVisible = ref(false)
const editingId = ref<number | null>(null)
const form = reactive({ name: '', description: '', widgets: [] as DashboardWidget[] })

function newWidget(type: DashboardWidget['type']): DashboardWidget {
  const id = `w-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`
  if (type === 'stat') return { id, type, title: '', span: 3, config: { metric: 'works' } }
  if (type === 'line') return { id, type, title: '', span: 6, config: { dataset: 'trend', days: 30, metric: 'works' } }
  return { id, type, title: '', span: 6, config: { dataset: { bar: 'platforms', ranking: 'top_works', accounts: 'accounts', recent: 'recent_works' }[type], limit: 8 } }
}

function openCreate() {
  editingId.value = null
  form.name = '我的看板'
  form.description = ''
  form.widgets = [newWidget('stat'), newWidget('bar'), newWidget('line')]
  editVisible.value = true
}
function openEdit() {
  if (!activeDashboard.value) return
  editingId.value = activeDashboard.value.id
  form.name = activeDashboard.value.name
  form.description = activeDashboard.value.description
  form.widgets = JSON.parse(JSON.stringify(activeDashboard.value.widgets))
  editVisible.value = true
}
function addWidget(type: DashboardWidget['type']) {
  if (form.widgets.length >= 24) { ElMessage.warning('最多 24 个组件'); return }
  form.widgets.push(newWidget(type))
}
function removeWidget(index: number) { form.widgets.splice(index, 1) }
function moveWidget(index: number, dir: -1 | 1) {
  const target = index + dir
  if (target < 0 || target >= form.widgets.length) return
  const list = form.widgets
  ;[list[index], list[target]] = [list[target]!, list[index]!]
}

async function saveDashboard() {
  if (!form.name.trim()) { ElMessage.warning('请填写看板名称'); return }
  saving.value = true
  try {
    const payload = { name: form.name.trim(), description: form.description, widgets: form.widgets }
    const res = editingId.value
      ? await updateMediaDashboard(editingId.value, payload)
      : await createMediaDashboard(payload)
    activeId.value = res.data.id
    ElMessage.success(editingId.value ? '看板已更新' : '看板已创建')
    editVisible.value = false
    await refresh(true)
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    saving.value = false
  }
}

async function handleDuplicate() {
  if (!activeDashboard.value) return
  try {
    const { value } = await ElMessageBox.prompt('副本名称', '复制看板', {
      inputValue: `${activeDashboard.value.name} 副本`,
      confirmButtonText: '复制',
      cancelButtonText: '取消',
      inputValidator: v => Boolean(v?.trim()) || '请输入名称',
    })
    const res = await duplicateMediaDashboard(activeDashboard.value.id, value.trim())
    ElMessage.success('已复制看板')
    await refresh(true)
    activeId.value = res.data.id
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(apiError(e))
  }
}
async function handleSetDefault(row: MediaDashboard) {
  if (row.is_default) return
  try {
    await setDefaultMediaDashboard(row.id)
    ElMessage.success(`已设为默认看板：${row.name}`)
    await refresh(true)
  } catch (e) { ElMessage.error(apiError(e)) }
}
async function handleDelete(row: MediaDashboard) {
  if (row.is_default) { ElMessage.warning('默认看板不可删除，请先将其他看板设为默认'); return }
  try {
    await ElMessageBox.confirm(`确定删除看板「${row.name}」吗？`, '删除看板', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
    await deleteMediaDashboard(row.id)
    ElMessage.success('看板已删除')
    if (activeId.value === row.id) activeId.value = null
    await refresh(true)
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(apiError(e))
  }
}

function openWorks(workId: number) { router.push({ path: '/media/works', query: { keyword: workId } }) }

onMounted(() => refresh())
</script>

<template>
  <div class="wb-page">
    <div class="wb-page-header">
      <div class="wb-page-header__main">
        <span class="wb-page-icon"><el-icon><DataAnalysis /></el-icon></span>
        <div>
          <h2 class="wb-page-title">数据看板 <span class="media-count">{{ dashboards.length }}</span></h2>
          <p class="wb-page-subtitle">默认看板开箱即用，也支持自定义看板与组件布局；数据来自媒体账号与已入库作品。</p>
        </div>
      </div>
      <div class="wb-page-actions">
        <el-button :icon="Refresh" :loading="loading" @click="refresh()">刷新</el-button>
        <el-button :icon="Plus" @click="openCreate">新建看板</el-button>
        <el-button type="primary" :icon="EditPen" :disabled="!activeDashboard" @click="openEdit">编辑当前看板</el-button>
      </div>
    </div>

    <div class="dashboard-tabs">
      <button
        v-for="d in dashboards"
        :key="d.id"
        type="button"
        class="dashboard-tab"
        :class="{ 'is-active': d.id === activeId }"
        @click="activeId = d.id"
      >
        <el-icon><StarFilled v-if="d.is_default" /><Star v-else /></el-icon>
        <span class="wb-ellipsis">{{ d.name }}</span>
        <span v-if="d.is_default" class="wb-chip is-primary">默认</span>
      </button>
    </div>

    <div class="wb-panel">
      <div class="wb-toolbar">
        <div class="wb-filters">
          <el-select :model-value="activeDashboard?.id" class="wb-filter--wide" placeholder="切换看板" @update:model-value="activeId = $event">
            <el-option v-for="d in dashboards" :key="d.id" :label="d.name" :value="d.id" />
          </el-select>
          <el-select v-model="platformFilter" class="wb-filter" clearable placeholder="全部平台">
            <el-option v-for="p in platforms" :key="p.value" :label="p.label" :value="p.value" />
          </el-select>
          <el-select v-model="accountFilter" class="wb-filter--wide" clearable placeholder="全部账号">
            <el-option v-for="a in accounts" :key="a.id" :label="a.account_name || a.account_id || `账号 #${a.id}`" :value="a.id" />
          </el-select>
          <el-select v-model="days" class="wb-filter" placeholder="趋势周期">
            <el-option :value="7" label="近 7 天" />
            <el-option :value="30" label="近 30 天" />
            <el-option :value="90" label="近 90 天" />
          </el-select>
        </div>
        <div class="wb-toolbar__actions" v-if="activeDashboard">
          <span v-if="activeDashboard.description" class="wb-result-count wb-ellipsis dashboard-desc">{{ activeDashboard.description }}</span>
          <el-button size="small" :icon="CopyDocument" @click="handleDuplicate">复制</el-button>
          <el-button v-if="!activeDashboard.is_default" size="small" :icon="Star" @click="handleSetDefault(activeDashboard)">设为默认</el-button>
          <el-button v-if="!activeDashboard.is_default" size="small" plain type="danger" :icon="Delete" @click="handleDelete(activeDashboard)">删除</el-button>
        </div>
      </div>

      <div class="wb-panel__body">
        <div v-if="!orderedWidgets.length" class="dashboard-empty">
          <el-empty description="当前看板还没有组件，点击「编辑当前看板」添加统计卡片或图表。">
            <el-button type="primary" @click="openEdit">编辑看板</el-button>
          </el-empty>
        </div>
        <div v-else v-loading="loading" class="dashboard-grid">
          <template v-for="w in orderedWidgets" :key="w.id">
            <!-- 统计卡片 -->
            <div v-if="w.type === 'stat'" class="dash-card dash-stat" :style="{ gridColumn: `span ${w.span}` }">
              <div class="dash-stat__head">
                <span class="dash-stat__label">{{ widgetTitle(w) }}</span>
                <span class="dash-stat__icon"><el-icon><TrendCharts /></el-icon></span>
              </div>
              <strong class="dash-stat__value">{{ formatCount(metricValue(w.config?.metric || 'works')) }}</strong>
              <span class="dash-stat__sub">{{ statSubtitle(w.config?.metric || 'works') }}</span>
            </div>

            <!-- 横向条形图 -->
            <div v-else-if="w.type === 'bar'" class="dash-card" :style="{ gridColumn: `span ${w.span}` }">
              <div class="dash-card__head">
                <h3>{{ widgetTitle(w) }}</h3>
              </div>
              <MediaBarList
                v-if="w.config?.dataset === 'platforms'"
                :items="(analytics?.platforms ?? []).map(p => ({ label: p.platform_name, value: Number((p as any)[w.config?.value || 'play_count'] ?? 0), hint: `${p.works} 作品` }))"
                :value-formatter="formatCount"
                empty-text="暂无平台数据"
              />
              <MediaBarList
                v-else-if="w.config?.dataset === 'media_types'"
                :items="(analytics?.media_types ?? []).map(t => ({ label: t.media_type || '未知', value: Number((t as any)[w.config?.value || 'works'] ?? 0), hint: `${formatCount(t.play_count)} 播放` }))"
                :value-formatter="formatCount"
                empty-text="暂无作品类型数据"
              />
              <MediaBarList
                v-else
                :items="(analytics?.accounts ?? []).slice(0, Number(w.config?.limit ?? 8)).map(a => ({ label: a.account_name, value: Number((a as any)[w.config?.value || 'play_count'] ?? 0), hint: `${a.works} 作品` }))"
                :value-formatter="formatCount"
                empty-text="暂无账号数据"
              />
            </div>

            <!-- 折线趋势 -->
            <div v-else-if="w.type === 'line'" class="dash-card" :style="{ gridColumn: `span ${w.span}` }">
              <div class="dash-card__head">
                <h3>{{ widgetTitle(w) }}</h3>
                <span class="wb-panel__hint">按发布时间聚合 · 近 {{ analytics?.filters.days ?? days }} 天</span>
              </div>
              <MediaTrendChart
                :points="analytics?.trend ?? []"
                :metric="(w.config?.metric as any) || 'works'"
              />
            </div>

            <!-- 作品排行 -->
            <div v-else-if="w.type === 'ranking'" class="dash-card" :style="{ gridColumn: `span ${w.span}` }">
              <div class="dash-card__head">
                <h3>{{ widgetTitle(w) }}</h3>
                <el-button link type="primary" size="small" @click="router.push('/media/works')">全部作品</el-button>
              </div>
              <div v-if="!analytics?.top_works?.length" class="dash-empty">暂无作品数据</div>
              <div v-else class="dash-rank">
                <button
                  v-for="(item, idx) in (analytics?.top_works ?? []).slice(0, Number(w.config?.limit ?? 8))"
                  :key="item.id"
                  type="button"
                  class="dash-rank__row"
                  @click="openWorks(item.id)"
                >
                  <span class="dash-rank__no" :class="{ 'is-top': idx < 3 }">{{ idx + 1 }}</span>
                  <div class="wb-stack dash-rank__body">
                    <strong class="wb-ellipsis">{{ item.title || item.work_id }}</strong>
                    <span class="wb-faint wb-small wb-ellipsis">{{ item.platform_name }} · {{ item.account_name || '—' }} · {{ item.media_type || '作品' }}</span>
                  </div>
                  <span class="dash-rank__value">{{ formatCount(Number((item as any)[w.config?.metric || 'play_count'] ?? item.play_count)) }}</span>
                </button>
              </div>
            </div>

            <!-- 账号对比 -->
            <div v-else-if="w.type === 'accounts'" class="dash-card" :style="{ gridColumn: `span ${w.span}` }">
              <div class="dash-card__head">
                <h3>{{ widgetTitle(w) }}</h3>
                <el-button link type="primary" size="small" @click="router.push('/media/accounts')">账号管理</el-button>
              </div>
              <div v-if="!analytics?.accounts?.length" class="dash-empty">暂无账号数据</div>
              <div v-else class="dash-table-wrap">
                <el-table :data="(analytics?.accounts ?? []).slice(0, Number(w.config?.limit ?? 8))" row-key="id">
                  <el-table-column label="账号" min-width="170">
                    <template #default="{ row }">
                      <div class="wb-stack">
                        <strong class="dash-account-name">{{ row.account_name }}</strong>
                        <span class="wb-faint wb-small">{{ row.platform_name }}</span>
                      </div>
                    </template>
                  </el-table-column>
                  <el-table-column prop="works" label="作品" width="80" align="right" />
                  <el-table-column label="播放" width="100" align="right">
                    <template #default="{ row }">{{ formatCount(row.play_count) }}</template>
                  </el-table-column>
                  <el-table-column label="互动" width="100" align="right">
                    <template #default="{ row }">{{ formatCount(row.engagement) }}</template>
                  </el-table-column>
                  <el-table-column label="均播" width="100" align="right">
                    <template #default="{ row }">{{ formatCount(row.avg_play_count) }}</template>
                  </el-table-column>
                </el-table>
              </div>
            </div>

            <!-- 最近作品 -->
            <div v-else-if="w.type === 'recent'" class="dash-card" :style="{ gridColumn: `span ${w.span}` }">
              <div class="dash-card__head">
                <h3>{{ widgetTitle(w) }}</h3>
                <el-button link type="primary" size="small" @click="router.push('/media/works')">作品数据</el-button>
              </div>
              <div v-if="!analytics?.recent_works?.length" class="dash-empty">暂无作品数据</div>
              <div v-else class="dash-recent">
                <button
                  v-for="item in (analytics?.recent_works ?? []).slice(0, Number(w.config?.limit ?? 8))"
                  :key="item.id"
                  type="button"
                  class="dash-recent__row"
                  @click="openWorks(item.id)"
                >
                  <span class="wb-chip" :class="item.media_type === '视频' ? 'is-primary' : 'is-info'">{{ item.media_type || '作品' }}</span>
                  <div class="wb-stack dash-recent__body">
                    <strong class="wb-ellipsis">{{ item.title || item.work_id }}</strong>
                    <span class="wb-faint wb-small wb-ellipsis">{{ item.account_name || '—' }} · {{ formatDateTime(item.publish_at) }}</span>
                  </div>
                  <span class="dash-recent__value">{{ formatCount(item.play_count) }} 播放</span>
                </button>
              </div>
            </div>
          </template>
        </div>
      </div>
      <div class="wb-panel__foot dashboard-foot">
        <span class="wb-panel__hint">
          <el-icon><Clock /></el-icon>
          定时采集：{{ analytics?.schedule.total ?? 0 }} 个任务，{{ analytics?.schedule.enabled ?? 0 }} 个启用
          <template v-if="analytics?.schedule.failed"> · <span class="dash-warn">{{ analytics.schedule.failed }} 个最近失败</span></template>
          <template v-if="analytics?.schedule.next_run_at"> · 下次运行 {{ formatDateTime(analytics.schedule.next_run_at) }}</template>
        </span>
        <el-button link type="primary" @click="router.push('/media/schedules')">配置定时采集</el-button>
      </div>
    </div>

    <!-- 看板编辑 -->
    <el-dialog v-model="editVisible" :title="editingId ? '编辑看板' : '新建看板'" width="min(760px, 94vw)" top="6vh">
      <el-form label-width="80px">
        <el-form-item label="看板名称"><el-input v-model="form.name" maxlength="255" /></el-form-item>
        <el-form-item label="看板说明"><el-input v-model="form.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="组件">
          <div class="dash-editor">
            <div class="dash-editor__add">
              <span class="wb-muted wb-small">添加组件：</span>
              <el-button v-for="t in widgetTypes" :key="t.value" size="small" @click="addWidget(t.value as any)">{{ t.label }}</el-button>
            </div>
            <div v-if="!form.widgets.length" class="dash-empty">还没有组件，点击上方按钮添加。</div>
            <div v-for="(w, index) in form.widgets" :key="w.id" class="dash-widget-row">
              <div class="dash-widget-row__top">
                <span class="wb-chip is-primary">{{ widgetTypes.find(t => t.value === w.type)?.label }}</span>
                <el-input v-model="w.title" size="small" placeholder="组件标题（留空自动生成）" class="dash-widget-title" />
                <el-input-number v-model="w.span" :min="3" :max="12" :step="1" size="small" controls-position="right" class="dash-widget-span" />
                <span class="wb-faint wb-small">列宽</span>
                <div class="dash-widget-actions">
                  <el-button size="small" :disabled="index === 0" @click="moveWidget(index, -1)">上移</el-button>
                  <el-button size="small" :disabled="index === form.widgets.length - 1" @click="moveWidget(index, 1)">下移</el-button>
                  <el-button size="small" plain type="danger" :icon="Delete" @click="removeWidget(index)" />
                </div>
              </div>
              <div class="dash-widget-row__config">
                <template v-if="w.type === 'stat'">
                  <span class="wb-muted wb-small">统计指标</span>
                  <el-select v-model="w.config.metric" size="small" class="wb-filter">
                    <el-option v-for="m in metricOptions" :key="m.value" :label="m.label" :value="m.value" />
                  </el-select>
                </template>
                <template v-else-if="w.type === 'bar'">
                  <span class="wb-muted wb-small">数据源</span>
                  <el-select v-model="w.config.dataset" size="small" class="wb-filter">
                    <el-option label="平台分布" value="platforms" />
                    <el-option label="作品类型分布" value="media_types" />
                    <el-option label="账号对比" value="accounts" />
                  </el-select>
                  <span class="wb-muted wb-small">取值</span>
                  <el-select v-model="w.config.value" size="small" class="wb-filter">
                    <el-option v-for="m in metricOptions.filter(x => !['accounts', 'follower_count'].includes(x.value))" :key="m.value" :label="m.label" :value="m.value" />
                  </el-select>
                </template>
                <template v-else-if="w.type === 'line'">
                  <span class="wb-muted wb-small">趋势指标</span>
                  <el-select v-model="w.config.metric" size="small" class="wb-filter">
                    <el-option label="发布作品数" value="works" />
                    <el-option label="播放量" value="play_count" />
                    <el-option label="互动量" value="engagement" />
                  </el-select>
                </template>
                <template v-else-if="w.type === 'ranking'">
                  <span class="wb-muted wb-small">排序指标</span>
                  <el-select v-model="w.config.metric" size="small" class="wb-filter">
                    <el-option v-for="m in metricOptions.filter(x => ['play_count', 'digg_count', 'comment_count', 'share_count', 'collect_count'].includes(x.value))" :key="m.value" :label="m.label" :value="m.value" />
                  </el-select>
                  <span class="wb-muted wb-small">显示条数</span>
                  <el-input-number v-model="w.config.limit" :min="3" :max="20" size="small" controls-position="right" />
                </template>
                <template v-else-if="w.type === 'accounts' || w.type === 'recent'">
                  <span class="wb-muted wb-small">显示条数</span>
                  <el-input-number v-model="w.config.limit" :min="3" :max="20" size="small" controls-position="right" />
                </template>
              </div>
            </div>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveDashboard">保存看板</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.media-count { display:inline-flex; margin-left:6px; padding:1px 8px; border-radius:999px; background:#e7f3f1; color:#138575; font-size:11px; vertical-align:middle; }
.dashboard-tabs { display:flex; gap:8px; flex-wrap:wrap; }
.dashboard-tab { display:inline-flex; align-items:center; gap:6px; max-width:230px; padding:7px 12px; border:1px solid #e3eeeb; border-radius:10px; background:#fff; color:#547069; font-size:12px; cursor:pointer; box-shadow:0 2px 10px rgba(23,58,50,.03); }
.dashboard-tab.is-active { border-color:#138575; color:#0f6a5e; background:#eef8f6; font-weight:600; }
.dashboard-tab .el-icon { color:#8ca09a; flex-shrink:0; }
.dashboard-tab.is-active .el-icon { color:#138575; }
.dashboard-grid { display:grid; grid-template-columns:repeat(12,minmax(0,1fr)); gap:14px; }
.dash-card { min-width:0; border:1px solid #e3eeeb; border-radius:14px; background:#fff; padding:15px 16px; box-shadow:0 2px 10px rgba(23,58,50,.04); display:flex; flex-direction:column; gap:12px; }
.dash-card__head { display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; }
.dash-card__head h3 { margin:0; font-size:13px; color:#173f36; font-weight:600; }
.dash-stat { gap:6px; }
.dash-stat__head { display:flex; align-items:center; justify-content:space-between; gap:8px; }
.dash-stat__label { font-size:12px; color:#70867f; }
.dash-stat__icon { width:26px; height:26px; border-radius:8px; display:inline-flex; align-items:center; justify-content:center; background:#e7f3f1; color:#138575; font-size:14px; }
.dash-stat__value { font-size:24px; font-weight:700; color:#173f36; line-height:1.2; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.dash-stat__sub { font-size:11px; color:#8ca09a; }
.dash-empty { color:#a3b3ae; font-size:12px; text-align:center; padding:22px 0; }
.dash-rank, .dash-recent { display:flex; flex-direction:column; gap:2px; }
.dash-rank__row, .dash-recent__row { display:flex; align-items:center; gap:10px; width:100%; padding:7px 6px; border:0; border-radius:9px; background:transparent; text-align:left; cursor:pointer; }
.dash-rank__row:hover, .dash-recent__row:hover { background:#f6faf9; }
.dash-rank__no { width:20px; height:20px; border-radius:6px; display:inline-flex; align-items:center; justify-content:center; font-size:11px; font-weight:600; color:#70867f; background:#f1f5f4; flex-shrink:0; }
.dash-rank__no.is-top { background:#138575; color:#fff; }
.dash-rank__body, .dash-recent__body { flex:1; min-width:0; }
.dash-rank__body strong, .dash-recent__body strong { font-size:12px; color:#173f36; font-weight:600; }
.dash-rank__value, .dash-recent__value { font-family:var(--wb-font-mono); font-size:11px; color:#138575; white-space:nowrap; }
.dash-table-wrap { overflow-x:auto; }
.dash-account-name { font-size:12px; color:#173f36; font-weight:600; }
.dashboard-empty { padding:26px 0; }
.dashboard-foot { display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; }
.dashboard-foot .wb-panel__hint { display:inline-flex; align-items:center; gap:5px; }
.dash-warn { color:#b47a17; }
.dashboard-desc { max-width:260px; }
.dash-editor { display:flex; flex-direction:column; gap:10px; width:100%; }
.dash-editor__add { display:flex; align-items:center; gap:6px; flex-wrap:wrap; }
.dash-widget-row { border:1px solid #e3eeeb; border-radius:10px; padding:10px 12px; display:flex; flex-direction:column; gap:8px; background:#fbfdfc; }
.dash-widget-row__top { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
.dash-widget-title { flex:1; min-width:140px; }
.dash-widget-span { width:86px; }
.dash-widget-actions { display:flex; gap:4px; margin-left:auto; }
.dash-widget-row__config { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
@media(max-width:900px) { .dashboard-grid { gap:10px; } }
@media(max-width:720px) { .dashboard-grid { grid-template-columns:repeat(2,minmax(0,1fr)); } .dash-card, .dash-stat { grid-column:span 2 !important; } }
</style>
