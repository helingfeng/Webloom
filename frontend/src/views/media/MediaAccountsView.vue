<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { addPublicDouyinAccount, listMediaAccounts, updateMediaAccount, importMediaWorks } from '@/api/media'
import { apiError } from '@/utils/apiError'
import { listAccountBindings } from '@/api/accountBindings'
import type { AccountBinding } from '@/types/accountBinding'
import type { MediaAccount } from '@/types/media'
import { formatDateTime } from '@/utils/format'
import MediaOverview from '@/components/media/MediaOverview.vue'
import { DataAnalysis, EditPen, Plus, Refresh, Search, Star, Upload, UserFilled, VideoCamera } from '@element-plus/icons-vue'

const router = useRouter()
const route = useRoute()
const accounts = ref<MediaAccount[]>([])
const loading = ref(false)
const importing = ref(false)
const keyword = ref('')
const platformFilter = ref('')

const platforms = computed(() => {
  const map = new Map<string, string>()
  for (const a of accounts.value) map.set(a.platform, a.platform_name || a.platform)
  return [...map.entries()].map(([value, label]) => ({ value, label }))
})

const filtered = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return accounts.value.filter(a => {
    if (platformFilter.value && a.platform !== platformFilter.value) return false
    if (!kw) return true
    return [a.account_name, a.account_id, a.platform_name, a.bio].join(' ').toLowerCase().includes(kw)
  })
})

const summary = computed(() => ({
  accounts: accounts.value.length,
  works: accounts.value.reduce((sum, a) => sum + a.works_count, 0),
  play: accounts.value.reduce((sum, a) => sum + a.total_play_count, 0),
  followers: accounts.value.reduce((sum, a) => sum + (a.follower_count ?? 0), 0),
  reliableFollowers: accounts.value.some(a => a.follower_count !== null),
}))

function formatCount(value: number | null | undefined) {
  if (value === null || value === undefined) return '—'
  if (value >= 100_000_000) return `${(value / 100_000_000).toFixed(2)} 亿`
  if (value >= 10_000) return `${(value / 10_000).toFixed(1)} 万`
  return value.toLocaleString()
}

const overviewMetrics = computed(() => [
  { label: '媒体账号', value: summary.value.accounts, icon: UserFilled },
  { label: '已入库作品', value: summary.value.works, icon: VideoCamera, tone: 'blue' as const },
  { label: '累计播放', value: formatCount(summary.value.play), icon: DataAnalysis, tone: 'amber' as const },
  { label: '已维护粉丝数', value: summary.value.reliableFollowers ? formatCount(summary.value.followers) : '未维护', icon: Star, tone: 'violet' as const },
])

async function refresh() {
  loading.value = true
  try {
    accounts.value = (await listMediaAccounts()).data
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    loading.value = false
  }
}

async function handleImport() {
  importing.value = true
  try {
    const r = (await importMediaWorks()).data
    ElMessage.success(`已导入 ${r.executions} 次执行：新增 ${r.works_created} 条作品，更新 ${r.works_updated} 条`)
    await refresh()
  } catch (e) {
    ElMessage.error(apiError(e))
  } finally {
    importing.value = false
  }
}

const publicDialogVisible = ref(route.query.add_public === 'douyin')
const publicProfileUrl = ref('')
const viewerOptions = ref<AccountBinding[]>([])
const viewerId = ref<number | undefined>()
const loadingViewers = ref(false)

async function loadViewerOptions() {
  loadingViewers.value = true
  viewerId.value = undefined
  try {
    const { data } = await listAccountBindings()
    viewerOptions.value = data.filter(account => account.platform === 'douyin' &&
      account.enabled && account.cookie_count > 0 && account.last_probe_status !== 'invalid')
    viewerId.value = viewerOptions.value.length === 1 ? viewerOptions.value[0]?.id : undefined
  } catch (error) {
    viewerOptions.value = []
    ElMessage.error(apiError(error))
  } finally {
    loadingViewers.value = false
  }
}

const addingPublicAccount = ref(false)

async function savePublicAccount() {
  if (!publicProfileUrl.value.trim()) {
    ElMessage.warning('请输入抖音主页链接')
    return
  }
  if (viewerOptions.value.length > 1 && viewerId.value === undefined) {
    ElMessage.warning('请选择访客账号或未登录访问')
    return
  }
  addingPublicAccount.value = true
  try {
    const { data } = await addPublicDouyinAccount(
      publicProfileUrl.value.trim(), viewerId.value === 0 ? null : viewerId.value,
    )
    publicDialogVisible.value = false
    publicProfileUrl.value = ''
    if (data.error) ElMessage.warning(data.error)
    else ElMessage.success('公开账号已添加，首轮采集已提交')
    await refresh()
  } catch (error) {
    ElMessage.error(apiError(error))
  } finally {
    addingPublicAccount.value = false
  }
}

const editVisible = ref(false)
const editing = ref<MediaAccount | null>(null)
const form = reactive({ account_name: '', avatar_url: '', bio: '', follower_count: 0, following_count: 0 })
const editHasFollower = ref(false)

function openEdit(row: MediaAccount) {
  editing.value = row
  form.account_name = row.account_name
  form.avatar_url = row.avatar_url
  form.bio = row.bio
  form.follower_count = row.follower_count ?? 0
  form.following_count = row.following_count ?? 0
  editHasFollower.value = row.follower_count !== null
  editVisible.value = true
}

async function saveEdit() {
  if (!editing.value) return
  try {
    await updateMediaAccount(editing.value.id, {
      account_name: form.account_name,
      avatar_url: form.avatar_url,
      bio: form.bio,
      follower_count: editHasFollower.value ? form.follower_count : undefined,
      following_count: editHasFollower.value ? form.following_count : undefined,
    })
    ElMessage.success('账号资料已更新')
    editVisible.value = false
    await refresh()
  } catch (e) {
    ElMessage.error(apiError(e))
  }
}

function openWorks(row: MediaAccount) {
  router.push({ path: '/media/works', query: { media_account_id: row.id } })
}

onMounted(refresh)
</script>

<template>
  <div class="wb-page media-data-page">
    <header class="wb-hero media-header">
      <div class="wb-hero__main">
        <span class="wb-page-icon is-dark"><el-icon><UserFilled /></el-icon></span>
        <h2 class="wb-hero__title">账号数据</h2>
      </div>
      <div class="wb-page-actions">
        <el-button class="media-header-secondary" :icon="Upload" :loading="importing" @click="handleImport">导入执行作品</el-button>
        <el-button class="media-header-secondary" :icon="Refresh" :loading="loading" @click="refresh">刷新</el-button>
        <el-button class="media-header-secondary" @click="router.push('/account-bindings')">管理授权账号</el-button>
        <el-button type="primary" :icon="Plus" @click="publicDialogVisible = true">添加公开账号</el-button>
      </div>
    </header>

    <MediaOverview :metrics="overviewMetrics" />

    <section class="wb-panel media-list-panel" aria-label="账号列表">
      <div class="wb-toolbar media-list-toolbar">
        <div class="wb-filters">
          <el-input v-model="keyword" class="wb-search" placeholder="搜索账号昵称、账号 ID 或简介" clearable :prefix-icon="Search" />
          <el-select v-model="platformFilter" class="wb-filter" clearable placeholder="全部平台">
            <el-option v-for="p in platforms" :key="p.value" :label="p.label" :value="p.value" />
          </el-select>
        </div>
        <div class="media-filter-end">
          <el-button v-if="keyword || platformFilter" text @click="keyword = ''; platformFilter = ''">清除筛选</el-button>
          <span class="media-result" aria-live="polite">{{ filtered.length }} / {{ accounts.length }} 个账号</span>
        </div>
      </div>
      <div class="wb-panel__body is-flush">
        <el-empty v-if="!loading && !accounts.length" class="media-empty" description="还没有媒体账号，请先在「账号绑定」中扫码绑定平台账号。">
          <el-button type="primary" @click="router.push('/account-bindings')">去账号绑定</el-button>
        </el-empty>
        <el-empty v-else-if="!loading && !filtered.length" class="media-empty" description="没有匹配的媒体账号。">
          <el-button plain @click="keyword = ''; platformFilter = ''">清除筛选</el-button>
        </el-empty>
        <div v-else v-loading="loading" class="media-table-scroll">
          <el-table :data="filtered" row-key="id">
            <el-table-column label="账号" width="194">
              <template #default="{ row }">
                <div class="media-account-cell">
                  <el-image v-if="row.avatar_url" :src="row.avatar_url" class="media-avatar" fit="cover" lazy referrerpolicy="no-referrer" alt="">
                    <template #error><span class="media-avatar is-fallback"><el-icon><UserFilled /></el-icon></span></template>
                  </el-image>
                  <span v-else class="media-avatar is-fallback"><el-icon><UserFilled /></el-icon></span>
                  <div class="wb-stack">
                    <button type="button" class="media-name" :title="row.account_name || row.account_id || undefined" @click="openWorks(row)">{{ row.account_name || row.account_id || `账号 #${row.id}` }}</button>
                    <span class="media-account-id wb-ellipsis" :title="row.account_id || undefined">{{ row.account_id ? `ID ${row.account_id}` : '未识别账号 ID' }}</span>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="平台" min-width="144">
              <template #default="{ row }"><div class="wb-stack">
                  <span class="wb-chip is-primary">{{ row.platform_name || row.platform }}</span>
                  <a v-if="row.extra.public_profile_url" class="public-profile-link"
                    :href="String(row.extra.public_profile_url)" target="_blank" rel="noopener noreferrer">公开主页 ↗</a>
                </div></template>
            </el-table-column>
            <el-table-column label="作品" width="126" align="right">
              <template #default="{ row }">
                <div class="account-work-count">
                  <span><strong>{{ formatCount(row.works_count) }}</strong><span v-if="row.claimed_works_count !== null"> / {{ formatCount(row.claimed_works_count) }}</span></span>
                  <router-link v-if="row.extra.public_profile_url && (row.extra.public_work_list_unavailable || !row.works_count && row.claimed_works_count > 0)"
                    class="account-collection-status" to="/media/schedules" title="主页有作品，但采集未收到作品列表">列表未返回 ↗</router-link>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="播放" min-width="96" align="right">
              <template #default="{ row }"><span class="wb-mono">{{ formatCount(row.total_play_count) }}</span></template>
            </el-table-column>
            <el-table-column label="点赞" width="82" align="right">
              <template #default="{ row }"><span class="wb-mono">{{ formatCount(row.total_digg_count) }}</span></template>
            </el-table-column>
            <el-table-column label="评论" width="82" align="right">
              <template #default="{ row }"><span class="wb-mono">{{ formatCount(row.total_comment_count) }}</span></template>
            </el-table-column>
            <el-table-column label="粉丝" min-width="108" align="right">
              <template #default="{ row }"><span class="wb-mono">{{ formatCount(row.follower_count) }}</span></template>
            </el-table-column>
            <el-table-column label="最近采集" min-width="170">
              <template #default="{ row }"><span class="media-time">{{ formatDateTime(row.latest_collection_at) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="152" fixed="right">
              <template #default="{ row }">
                <div class="media-account-actions">
                  <el-button size="small" type="primary" plain @click="openWorks(row)">作品</el-button>
                  <el-button size="small" :icon="EditPen" @click="openEdit(row)">编辑</el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
    </section>

    <el-dialog v-model="publicDialogVisible" title="添加抖音公开账号" width="min(520px, 94vw)" @open="loadViewerOptions">
      <el-form @submit.prevent="savePublicAccount" label-position="top">
        <el-form-item label="抖音主页链接">
          <el-input v-model="publicProfileUrl" placeholder="https://www.douyin.com/user/…" clearable />
          <p class="wb-hint">保存后先采集近期作品，并添加定时任务。较早的作品可在「定时采集」中选择「立即深扫」。</p>
        </el-form-item>
        <el-form-item label="抖音主站访客账号">
          <el-select v-model="viewerId" :loading="loadingViewers" placeholder="选择访客账号或未登录访问" style="width:100%">
            <el-option v-for="viewer in viewerOptions" :key="viewer.id"
              :label="viewer.account_name || viewer.account_id || `账号 #${viewer.id}`" :value="viewer.id" />
            <el-option label="未登录访问" :value="0" />
          </el-select>
          <p class="wb-hint">访客登录态用于读取公开作品，目标账号无需授权。<router-link v-if="!viewerOptions.length" to="/account-bindings">登录抖音主站</router-link></p>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="publicDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="addingPublicAccount" :disabled="loadingViewers" @click="savePublicAccount">添加并采集</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="editVisible" title="编辑媒体账号资料" width="min(520px, 94vw)">
      <el-form label-width="92px">
        <el-form-item label="账号昵称"><el-input v-model="form.account_name" maxlength="255" /></el-form-item>
        <el-form-item label="头像地址"><el-input v-model="form.avatar_url" maxlength="1024" placeholder="https://..." /></el-form-item>
        <el-form-item label="账号简介"><el-input v-model="form.bio" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="维护粉丝数">
          <el-switch v-model="editHasFollower" />
          <div v-if="editHasFollower" class="media-follower-fields">
            <el-input-number v-model="form.follower_count" :min="0" controls-position="right" placeholder="粉丝数" />
            <el-input-number v-model="form.following_count" :min="0" controls-position="right" placeholder="关注数" />
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style src="@/assets/media-data.css"></style>

<style scoped>
.media-account-cell { display:flex; align-items:center; gap:9px; min-width:0; min-height:42px; }
.media-avatar { width:38px; height:38px; border-radius:13px; object-fit:cover; flex-shrink:0; background:#eaf3ef; }
.media-avatar.is-fallback { display:grid; place-items:center; color:#138575; font-size:18px; }
.media-name { border:0; background:none; padding:0; text-align:left; color:#173f36; font-size:14px; font-weight:650; cursor:pointer; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; transition:color var(--media-ease); }
.media-name:hover { color:#138575; text-decoration:underline; text-underline-offset:3px; }
.media-name:focus-visible { outline:2px solid var(--wb-primary); outline-offset:3px; }
.media-account-cell .wb-stack { flex:1; min-width:0; }
.media-time { white-space:nowrap; }
.account-work-count { display:flex; flex-direction:column; align-items:flex-end; gap:2px; font-variant-numeric:tabular-nums; white-space:nowrap; }
.account-work-count > span { color:#527168; font-size:12px; }
.account-work-count strong { color:var(--wb-ink); font-size:14px; }
.account-collection-status { color:#875a14; font-size:11px; text-decoration:none; }
.account-collection-status:hover { text-decoration:underline; }
.media-table-scroll :deep(.wb-mono) { white-space:nowrap; }
.media-account-id,.media-time { color:#536d64; font-size:12px; font-variant-numeric:tabular-nums; }
.public-profile-link { color:var(--wb-primary); font-size:12px; text-decoration:none; }
.public-profile-link:hover { text-decoration:underline; }
.media-account-actions { display:flex; flex-wrap:nowrap; align-items:center; gap:6px; }
.media-account-actions .el-button { flex-shrink:0; margin:0; padding-inline:8px; }
.media-follower-fields { display:flex; flex-wrap:wrap; gap:8px; margin-top:8px; width:100%; }
</style>
