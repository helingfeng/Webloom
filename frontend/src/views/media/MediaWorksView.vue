<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getMediaWork, importMediaWorks, listMediaAccounts, listMediaWorks } from '@/api/media'
import { apiError } from '@/utils/apiError'
import type { MediaAccount, MediaWork, MediaWorkDetail, MediaWorkPage } from '@/types/media'
import { formatDateTime } from '@/utils/format'
import MediaOverview from '@/components/media/MediaOverview.vue'
import { ChatDotRound, DataAnalysis, Refresh, Search, Star, TopRight, Upload, VideoCamera } from '@element-plus/icons-vue'

const route = useRoute()
const items = ref<MediaWork[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const importing = ref(false)
const accounts = ref<MediaAccount[]>([])
const platform = ref('')
const accountId = ref<number | undefined>()
const mediaType = ref('')
const keyword = ref('')
const sort = ref('publish_at')
const order = ref<'desc' | 'asc'>('desc')

const platformOptions = computed(() => [...new Map(accounts.value.map(a => [a.platform, a.platform_name || a.platform])).entries()].map(([value, label]) => ({ value, label })))
const accountOptions = computed(() => accounts.value.filter(a => !platform.value || a.platform === platform.value))

function formatCount(value: number | null | undefined) {
  if (value === null || value === undefined) return '—'
  if (value >= 100_000_000) return `${(value / 100_000_000).toFixed(2)} 亿`
  if (value >= 10_000) return `${(value / 10_000).toFixed(1)} 万`
  return value.toLocaleString()
}
const interactionFields = ['digg_count', 'comment_count', 'share_count', 'collect_count'] as const
type WorkMetric = 'play_count' | typeof interactionFields[number]

function formatWorkMetric(row: MediaWork, field: WorkMetric) {
  return row.missing_metrics?.includes(field) ? '—' : formatCount(row[field])
}

function engagement(row: MediaWork) {
  if (interactionFields.some(field => row.missing_metrics?.includes(field))) return null
  return interactionFields.reduce((total, field) => total + row[field], 0)
}
function formatDuration(seconds: number) {
  if (!seconds) return '—'
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

const summary = ref<MediaWorkPage['summary']>({ play_count: 0, digg_count: 0, engagement: 0 })
const overviewMetrics = computed(() => [
  { label: '作品总量', value: total.value.toLocaleString(), icon: VideoCamera },
  { label: '累计播放', value: formatCount(summary.value.play_count), icon: DataAnalysis, tone: 'blue' as const },
  { label: '累计点赞', value: formatCount(summary.value.digg_count), icon: Star, tone: 'amber' as const },
  { label: '累计互动', value: formatCount(summary.value.engagement), icon: ChatDotRound, tone: 'violet' as const },
])

let refreshSequence = 0

async function refresh() {
  const sequence = ++refreshSequence
  loading.value = true
  try {
    const params: Record<string, unknown> = {
      skip: (page.value - 1) * pageSize,
      limit: pageSize,
      sort: sort.value,
      order: order.value,
    }
    if (platform.value) params.platform = platform.value
    if (accountId.value) params.media_account_id = accountId.value
    if (mediaType.value) params.media_type = mediaType.value
    if (keyword.value.trim()) params.keyword = keyword.value.trim()
    const r = await listMediaWorks(params)
    if (sequence !== refreshSequence) return
    items.value = r.data.items
    total.value = r.data.total
    summary.value = r.data.summary
  } catch (e) {
    if (sequence === refreshSequence) ElMessage.error(apiError(e))
  } finally {
    if (sequence === refreshSequence) loading.value = false
  }
}

function filter() { page.value = 1; void refresh() }

function applyRouteQuery() {
  const q = route.query
  platform.value = typeof q.platform === 'string' ? q.platform : ''
  accountId.value = q.media_account_id ? Number(q.media_account_id) : undefined
  mediaType.value = typeof q.media_type === 'string' ? q.media_type : ''
  keyword.value = typeof q.keyword === 'string' ? q.keyword : ''
  page.value = 1
  void refresh()
}
watch(() => route.query, () => { if (route.path === '/media/works') applyRouteQuery() })

async function handleImport() {
  importing.value = true
  try {
    const r = (await importMediaWorks()).data
    ElMessage.success(`已导入 ${r.executions} 次执行：新增 ${r.works_created} 条作品，更新 ${r.works_updated} 条`)
    await refresh()
    accounts.value = (await listMediaAccounts()).data
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    importing.value = false
  }
}

const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<MediaWorkDetail | null>(null)
async function openDetail(row: MediaWork) {
  detailVisible.value = true
  detail.value = null
  detailLoading.value = true
  try {
    detail.value = (await getMediaWork(row.id)).data
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    detailLoading.value = false
  }
}

function sortChange({ prop, order: ord }: { prop: string; order: string | null }) {
  if (!prop) return
  sort.value = prop
  order.value = ord === 'ascending' ? 'asc' : 'desc'
  filter()
}

function resetFilters() {
  platform.value = ''
  accountId.value = undefined
  mediaType.value = ''
  keyword.value = ''
  page.value = 1
  void refresh()
}

onMounted(async () => {
  try {
    accounts.value = (await listMediaAccounts()).data
  } catch { /* 忽略账号加载失败 */ }
  applyRouteQuery()
})
</script>

<template>
  <div class="wb-page media-data-page">
    <header class="wb-hero media-header">
      <div class="wb-hero__main">
        <span class="wb-page-icon is-dark"><el-icon><VideoCamera /></el-icon></span>
        <h2 class="wb-hero__title">作品数据</h2>
      </div>
      <div class="wb-page-actions">
        <el-button class="media-header-secondary" :icon="Upload" :loading="importing" @click="handleImport">导入执行作品</el-button>
        <el-button type="primary" :icon="Refresh" :loading="loading" @click="refresh()">刷新</el-button>
      </div>
    </header>

    <MediaOverview :metrics="overviewMetrics" />

    <section class="wb-panel media-list-panel" aria-label="作品列表">
      <div class="wb-toolbar media-list-toolbar">
        <div class="wb-filters">
          <el-input v-model="keyword" class="wb-search" placeholder="搜索标题、描述、作品 ID 或账号" clearable :prefix-icon="Search" @keyup.enter="filter" @clear="filter" />
          <el-select v-model="platform" class="wb-filter" clearable placeholder="全部平台" @change="accountId = undefined; filter()">
            <el-option v-for="p in platformOptions" :key="p.value" :label="p.label" :value="p.value" />
          </el-select>
          <el-select v-model="accountId" class="wb-filter--wide" clearable placeholder="全部账号" @change="filter">
            <el-option v-for="a in accountOptions" :key="a.id" :label="a.account_name || a.account_id || `账号 #${a.id}`" :value="a.id" />
          </el-select>
          <el-select v-model="mediaType" class="wb-filter" clearable placeholder="作品类型" @change="filter">
            <el-option label="视频" value="视频" />
            <el-option label="图文" value="图文" />
            <el-option label="其他" value="其他" />
          </el-select>
          <el-select v-model="sort" class="wb-filter" placeholder="排序字段" @change="filter">
            <el-option label="发布时间" value="publish_at" />
            <el-option label="播放数" value="play_count" />
            <el-option label="点赞数" value="digg_count" />
            <el-option label="评论数" value="comment_count" />
            <el-option label="分享数" value="share_count" />
            <el-option label="收藏数" value="collect_count" />
            <el-option label="最近采集" value="last_collected_at" />
          </el-select>
          <el-select v-model="order" class="wb-filter" placeholder="排序方向" @change="filter">
            <el-option label="降序" value="desc" />
            <el-option label="升序" value="asc" />
          </el-select>
        </div>
        <div class="media-filter-end">
          <el-button text @click="resetFilters">重置</el-button>
          <span class="media-result" aria-live="polite">共 {{ total }} 条作品</span>
        </div>
      </div>

      <div class="wb-panel__body is-flush">
        <el-empty v-if="!loading && !items.length" class="media-empty" description="暂无作品数据。可先运行采集脚本，或点击「导入执行作品」从历史成功执行中入库。">
          <el-button :icon="Upload" @click="handleImport">导入执行作品</el-button>
        </el-empty>
        <div v-else v-loading="loading" class="media-table-scroll">
          <el-table :data="items" row-key="id" @sort-change="sortChange" @row-dblclick="openDetail">
            <el-table-column label="作品" width="215">
              <template #default="{ row }">
                <div class="work-cell">
                  <button v-if="row.cover_url" class="work-cover-button" type="button"
                    :aria-label="`查看作品 ${row.title || row.work_id}`" @click="openDetail(row)">
                    <el-image class="work-cover" :src="row.cover_url" fit="cover" lazy referrerpolicy="no-referrer" alt="">
                      <template #error><el-icon><VideoCamera /></el-icon></template>
                    </el-image>
                  </button>
                  <span v-else class="work-cover is-placeholder" aria-hidden="true"><el-icon><VideoCamera /></el-icon></span>
                  <div class="wb-stack">
                    <button type="button" class="work-title" :title="row.title || row.work_id" @click="openDetail(row)">{{ row.title || row.work_id }}</button>
                    <span v-if="row.description && row.description !== row.title" class="work-description wb-ellipsis" :title="row.description">{{ row.description }}</span>
                    <div class="work-meta">
                      <span class="work-type" :class="row.media_type === '视频' ? 'is-video' : row.media_type === '图文' ? 'is-image' : ''">{{ row.media_type || '作品' }}</span>
                      <span v-if="row.media_type === '视频' && row.duration_seconds">{{ formatDuration(row.duration_seconds) }}</span>
                    </div>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="账号 / 平台" min-width="138">
              <template #default="{ row }">
                <div class="wb-stack">
                  <strong class="work-account">{{ row.account_name || '—' }}</strong>
                  <span class="wb-faint wb-small">{{ row.platform_name || row.platform }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="publish_at" label="发布时间" min-width="158" sortable="custom">
              <template #default="{ row }"><span class="media-time">{{ formatDateTime(row.publish_at) }}</span></template>
            </el-table-column>
            <el-table-column prop="play_count" label="播放" width="85" align="right" sortable="custom">
              <template #default="{ row }"><span class="wb-mono">{{ formatWorkMetric(row, 'play_count') }}</span></template>
            </el-table-column>
            <el-table-column prop="digg_count" label="点赞" width="78" align="right" sortable="custom">
              <template #default="{ row }"><span class="wb-mono">{{ formatWorkMetric(row, 'digg_count') }}</span></template>
            </el-table-column>
            <el-table-column prop="comment_count" label="评论" width="78" align="right" sortable="custom">
              <template #default="{ row }"><span class="wb-mono">{{ formatWorkMetric(row, 'comment_count') }}</span></template>
            </el-table-column>
            <el-table-column prop="share_count" label="分享" width="78" align="right" sortable="custom">
              <template #default="{ row }"><span class="wb-mono">{{ formatWorkMetric(row, 'share_count') }}</span></template>
            </el-table-column>
            <el-table-column prop="collect_count" label="收藏" width="78" align="right" sortable="custom">
              <template #default="{ row }"><span class="wb-mono">{{ formatWorkMetric(row, 'collect_count') }}</span></template>
            </el-table-column>
            <el-table-column prop="last_collected_at" label="最近采集" min-width="158" sortable="custom">
              <template #default="{ row }"><span class="media-time">{{ formatDateTime(row.last_collected_at) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="148" fixed="right">
              <template #default="{ row }">
                <div class="work-actions">
                  <el-button size="small" text @click="openDetail(row)">详情</el-button>
                  <a v-if="row.url" class="work-open-action" :href="row.url" target="_blank" rel="noopener noreferrer"
                    aria-label="在新标签页打开原作品">
                    打开<el-icon aria-hidden="true"><TopRight /></el-icon>
                  </a>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
      <div v-if="total > pageSize" class="wb-panel__foot media-list-footer">
        <el-pagination
          v-model:current-page="page"
          :total="total"
          :page-size="pageSize"
          layout="total, prev, pager, next"
          background
          small
          @current-change="refresh()"
        />
      </div>
    </section>

    <el-drawer v-model="detailVisible" class="media-work-drawer" title="作品详情" size="min(640px, 94vw)">
      <el-skeleton v-if="detailLoading" animated :rows="8" />
      <div v-else-if="detail" class="work-detail">
        <div class="work-detail__lead">
          <el-image v-if="detail.cover_url" class="work-detail__cover" :src="detail.cover_url" fit="cover" referrerpolicy="no-referrer" alt="作品封面">
            <template #error><span class="wb-faint wb-small">封面暂时无法显示</span></template>
          </el-image>
          <div class="work-detail__intro">
            <div class="work-detail__chips">
              <span class="wb-chip is-primary">{{ detail.platform_name || detail.platform }}</span>
              <span class="wb-chip">{{ detail.media_type || '作品' }}</span>
            </div>
            <h3 class="work-detail__title">{{ detail.title || detail.work_id }}</h3>
            <span class="media-time">{{ detail.account_name || '—' }} · {{ formatDateTime(detail.publish_at) }}</span>
            <p v-if="detail.description && detail.description !== detail.title" class="work-detail__desc">{{ detail.description }}</p>
            <a v-if="detail.url" class="work-open-action" :href="detail.url" target="_blank" rel="noopener noreferrer">
              打开原作品<el-icon aria-hidden="true"><TopRight /></el-icon>
            </a>
          </div>
        </div>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="作品 ID"><span class="wb-mono">{{ detail.work_id }}</span></el-descriptions-item>
          <el-descriptions-item label="发布时间">{{ formatDateTime(detail.publish_at) }}</el-descriptions-item>
          <el-descriptions-item label="播放数">{{ formatWorkMetric(detail, 'play_count') }}</el-descriptions-item>
          <el-descriptions-item label="互动总数">{{ formatCount(engagement(detail)) }}</el-descriptions-item>
          <el-descriptions-item label="点赞">{{ formatWorkMetric(detail, 'digg_count') }}</el-descriptions-item>
          <el-descriptions-item label="评论">{{ formatWorkMetric(detail, 'comment_count') }}</el-descriptions-item>
          <el-descriptions-item label="分享">{{ formatWorkMetric(detail, 'share_count') }}</el-descriptions-item>
          <el-descriptions-item label="收藏">{{ formatWorkMetric(detail, 'collect_count') }}</el-descriptions-item>
          <el-descriptions-item label="时长">{{ detail.media_type === '视频' ? formatDuration(detail.duration_seconds) : '—' }}</el-descriptions-item>
          <el-descriptions-item label="图片数">{{ detail.image_count }}</el-descriptions-item>
          <el-descriptions-item label="首次采集">{{ formatDateTime(detail.first_collected_at) }}</el-descriptions-item>
          <el-descriptions-item label="最近采集">{{ formatDateTime(detail.last_collected_at) }}</el-descriptions-item>
        </el-descriptions>
        <div class="work-detail__raw">
          <span class="wb-muted wb-small">原始数据</span>
          <pre class="wb-code-block">{{ JSON.stringify(detail.raw, null, 2) }}</pre>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<style src="@/assets/media-data.css"></style>

<style scoped>
.work-cell { display:flex; align-items:center; gap:9px; min-width:0; }
.work-cell .wb-stack { flex:1; min-width:0; }
.work-cover-button { padding:0; border:0; border-radius:8px; background:none; flex-shrink:0; cursor:pointer; }
.work-cover { width:48px; aspect-ratio:9 / 16; display:grid; place-items:center; border-radius:8px; flex-shrink:0; background:#eaf3ef; color:#54776c; }
.work-cover :deep(img) { transition:transform var(--media-ease); }
.work-cover-button:hover :deep(img) { transform:scale(1.06); }
.work-meta { display:flex; align-items:center; gap:8px; color:#59736a; font-size:11px; }
.work-type { display:inline-flex; align-items:center; padding:1px 7px; border-radius:5px; background:#eef3f0; color:#49665d; font-weight:600; }
.work-type.is-video { background:#e4f3ec; color:#0c6755; }
.work-type.is-image { background:#f1edfc; color:#60468e; }
.work-description { color:#587168; font-size:12px; }
.work-title { border:0; background:transparent; padding:0; font-size:14px; line-height:1.45; font-weight:650; color:#173f36; text-align:left; cursor:pointer; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:100%; transition:color var(--media-ease); }
.work-title:hover { color:#138575; text-decoration:underline; text-underline-offset:3px; }
.work-title:focus-visible,.work-cover-button:focus-visible { outline:2px solid var(--wb-primary); outline-offset:3px; }
.work-account { font-size:13px; color:#405a53; }
.media-time { color:#536d64; font-size:12px; font-variant-numeric:tabular-nums; }
.work-detail { display:flex; flex-direction:column; gap:16px; animation:media-appear 230ms ease-out both; }
.work-detail__lead { display:flex; align-items:flex-start; gap:18px; padding:16px; border-radius:16px; border:1px solid var(--wb-line); background:#f3f8f5; }
.work-detail__cover { width:clamp(76px, 24%, 144px); aspect-ratio:9 / 16; flex-shrink:0; border-radius:9px; display:grid; place-items:center; background:#e7f0ec; }
.work-detail__intro { display:flex; flex-direction:column; gap:10px; min-width:0; }
.work-detail__title { margin:0; font-size:21px; color:var(--wb-ink); line-height:1.35; overflow-wrap:anywhere; }
.work-detail__desc { margin:0; font-size:13px; color:#47675d; line-height:1.65; white-space:pre-wrap; overflow-wrap:anywhere; }
.work-detail__chips { display:flex; gap:6px; flex-wrap:wrap; }
.work-actions { display:flex; align-items:center; gap:6px; white-space:nowrap; }
.work-actions .el-button { margin:0; padding-inline:7px; }
.work-open-action { display:inline-flex; align-items:center; align-self:flex-start; justify-content:center; gap:4px; min-height:27px; padding:0 8px; border:1px solid #c4dfd6; border-radius:7px; color:#0f6958; background:#edf7f3; font-size:12px; font-weight:600; line-height:1; text-decoration:none; white-space:nowrap; transition:background var(--media-ease), border-color var(--media-ease), color var(--media-ease); }
.work-open-action:hover { background:#dff1e9; border-color:#a4cfbf; color:#0b5043; }
.work-open-action:focus-visible { outline:2px solid var(--wb-primary); outline-offset:2px; }
.work-detail__raw { display:flex; flex-direction:column; gap:6px; }
@media(max-width:560px) { .work-detail__lead { padding:12px; gap:12px; } .work-detail__title { font-size:17px; } }
</style>
