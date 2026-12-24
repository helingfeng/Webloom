<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useScriptStore } from '@/stores/scriptStore'
import { useExecutionStore } from '@/stores/executionStore'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import BrandIdentity from '@/components/BrandIdentity.vue'
import { formatDateTime } from '@/utils/format'

const router = useRouter()
const scriptStore = useScriptStore()
const executionStore = useExecutionStore()
const wsStore = useWorkspaceStore()

const recentExecutions = computed(() => executionStore.executions.slice(0, 5))
const activeScripts = computed(() => scriptStore.scripts.slice().sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at))).slice(0, 5))

watch(
  () => wsStore.currentWorkspaceId,
  (id) => {
    scriptStore.fetchScripts(id ?? undefined)
    executionStore.fetchExecutions(1, id ?? undefined)
  },
  { immediate: true }
)

function navigateTo(path: string) { router.push(path) }

function statusType(status: string) {
  return ({
    success: 'is-success',
    failed: 'is-danger',
    running: 'is-primary',
    pending: 'is-info',
  } as Record<string, string>)[status] ?? 'is-info'
}
function statusText(status: string) {
  return ({ success: '成功', failed: '失败', running: '运行中', pending: '排队中' } as Record<string, string>)[status] ?? status
}
</script>

<template>
  <div class="wb-page home-page">
    <section class="wb-hero home-hero">
      <div class="wb-hero__main">
        <div class="wb-page-icon is-dark">
          <img src="/brand-mark.svg" alt="" width="26" height="26" />
        </div>
        <div>
          <BrandIdentity :size="26" inverse />
          <h1 class="wb-hero__title home-title">让网页信息，织成可用数据。</h1>
          <p class="wb-hero__desc">
            通过 MCP 创作采集脚本，查看执行记录与媒体作品。
            <span v-if="wsStore.currentWorkspace" class="home-workspace">{{ wsStore.currentWorkspace.name }}</span>
          </p>
        </div>
      </div>
      <div class="wb-hero__aside">
        <button class="wb-stat" type="button" @click="navigateTo('/scripts')">
          <span class="wb-stat__value">{{ scriptStore.scripts.length }}</span>
          <span class="wb-stat__label">当前空间脚本</span>
        </button>
        <button class="wb-stat" type="button" @click="navigateTo('/executions')">
          <span class="wb-stat__value">{{ executionStore.total }}</span>
          <span class="wb-stat__label">执行记录</span>
        </button>
      </div>
    </section>

    <div class="home-grid">
      <section class="wb-panel home-main">
        <div class="wb-panel__head">
          <h2 class="wb-panel__title"><el-icon><Document /></el-icon>当前空间脚本</h2>
          <div class="wb-inline">
            <span class="wb-panel__hint">最近维护的采集脚本</span>
            <el-button size="small" @click="navigateTo('/scripts/new')">新建脚本</el-button>
            <el-button size="small" type="primary" plain @click="navigateTo('/scripts')">全部脚本</el-button>
          </div>
        </div>
        <div class="wb-panel__body is-flush">
          <el-empty v-if="!scriptStore.loading && !activeScripts.length" description="当前空间还没有脚本，从新建采集脚本开始。" :image-size="66">
            <el-button type="primary" @click="navigateTo('/scripts/new')">新建脚本</el-button>
          </el-empty>
          <div v-else v-loading="scriptStore.loading" class="home-script-list">
            <button
              v-for="script in activeScripts"
              :key="script.id"
              class="home-script"
              type="button"
              @click="navigateTo(`/scripts/${script.id}`)"
            >
              <span class="home-script-icon"><el-icon><Document /></el-icon></span>
              <span class="home-script-copy">
                <strong class="wb-ellipsis">{{ script.name }}</strong>
                <span class="wb-ellipsis wb-faint">{{ script.description || script.start_url || '暂无说明' }}</span>
              </span>
              <span class="wb-chip is-primary">{{ script.inputs?.length || 0 }} 个输入</span>
              <span class="home-script-arrow"><el-icon><ArrowRight /></el-icon></span>
            </button>
          </div>
        </div>
        <div class="wb-panel__foot">
          <span class="wb-panel__hint">脚本可继承全站的 Header、Cookie、localStorage 和变量配置。</span>
          <el-button size="small" @click="navigateTo('/global-variables')">全局变量</el-button>
        </div>
      </section>

      <section class="wb-panel home-main">
        <div class="wb-panel__head">
          <h2 class="wb-panel__title"><el-icon><List /></el-icon>最近执行</h2>
          <el-button size="small" @click="navigateTo('/executions')">全部记录</el-button>
        </div>
        <div class="wb-panel__body is-flush">
          <el-empty v-if="!executionStore.loading && !recentExecutions.length" description="还没有执行记录。" :image-size="66" />
          <div v-else v-loading="executionStore.loading" class="home-exec-list">
            <button
              v-for="row in recentExecutions"
              :key="row.id"
              class="home-exec"
              type="button"
              @click="navigateTo('/executions')"
            >
              <span class="wb-chip" :class="statusType(row.status)"><i class="wb-dot" />{{ statusText(row.status) }}</span>
              <span class="home-exec-copy">
                <strong>#{{ row.id }} · {{ row.target_type }}</strong>
                <span class="wb-faint">{{ formatDateTime(row.started_at) }}</span>
              </span>
              <span class="wb-inline wb-faint">{{ row.mode }}</span>
            </button>
          </div>
        </div>
      </section>

      <section class="wb-panel home-side">
        <div class="wb-panel__head">
          <h2 class="wb-panel__title"><el-icon><MagicStick /></el-icon>快速入口</h2>
          <span class="wb-panel__hint">推荐路径</span>
        </div>
        <div class="wb-panel__body home-entry-grid">
          <button class="home-entry is-main" type="button" @click="navigateTo('/mcp')">
            <span class="home-entry-icon"><el-icon><Connection /></el-icon></span>
            <span><strong>MCP 创作接入</strong><small>让 AgentHarness 探索、编写并验证采集脚本</small></span>
            <el-icon class="home-entry-arrow"><ArrowRight /></el-icon>
          </button>
          <button class="home-entry" type="button" @click="navigateTo('/data-views')">
            <span class="home-entry-icon"><el-icon><DataAnalysis /></el-icon></span>
            <span><strong>数据视图</strong><small>用只读 SQL 对外提供 JSON 数据</small></span>
            <el-icon class="home-entry-arrow"><ArrowRight /></el-icon>
          </button>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.home-hero { padding: 24px 28px; }
.home-hero .brand-identity { margin-bottom: 8px; }
.home-title { font-size: 23px; letter-spacing: 0.02em; }
.home-workspace {
  display: inline-flex;
  margin-left: 8px;
  padding: 0 8px;
  border-radius: 999px;
  background: rgba(216, 248, 233, 0.16);
  border: 1px solid rgba(216, 248, 233, 0.2);
  color: #d8f8e9;
  font-size: 11px;
}
.home-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(270px, 0.66fr);
  gap: 16px;
  align-items: start;
}
.home-main { min-height: 280px; }
.home-side { align-self: stretch; }
.home-script-list, .home-exec-list { display: flex; flex-direction: column; min-height: 62px; }
.home-script, .home-exec {
  display: flex;
  align-items: center;
  gap: 11px;
  width: 100%;
  padding: 11px 16px;
  border: 0;
  border-bottom: 1px solid #eef5f3;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
  font: inherit;
  transition: background-color 0.16s ease;
}
.home-script:last-child, .home-exec:last-child { border-bottom: 0; }
.home-script:hover, .home-exec:hover { background: #f7fbfa; }
.home-script-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 10px;
  flex-shrink: 0;
  background: #e7f3f1;
  color: #138575;
}
.home-script-copy, .home-exec-copy { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; font-size: 12px; }
.home-script-copy strong, .home-exec-copy strong { color: #173f36; font-weight: 600; font-size: 12px; }
.home-script-copy span, .home-exec-copy span { font-size: 11px; }
.home-script-arrow { color: #a7b9b3; font-size: 14px; }
.home-exec { padding: 10px 16px; }
.home-exec-copy { gap: 1px; }
.home-entry-grid { display: grid; gap: 9px; }
.home-entry {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 11px 12px;
  border: 1px solid #e5efec;
  border-radius: 12px;
  background: #fbfdfc;
  color: inherit;
  text-align: left;
  cursor: pointer;
  font: inherit;
  transition: border-color 0.18s ease, background-color 0.18s ease, transform 0.18s ease;
}
.home-entry:hover { border-color: #bfe0d9; background: #ffffff; transform: translateY(-1px); }
.home-entry > span:nth-child(2) { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1; }
.home-entry strong { color: #25483f; font-size: 12px; font-weight: 600; }
.home-entry small { color: #8a9d96; font-size: 11px; line-height: 1.55; }
.home-entry-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  flex-shrink: 0;
  background: #edf7f5;
  color: #138575;
}
.home-entry-arrow { color: #b1c2bc; flex-shrink: 0; }
.home-entry.is-main { border-color: #c6e3dc; background: linear-gradient(100deg, #edf8f5, #ffffff); }
.home-entry.is-main .home-entry-icon { background: #138575; color: #ffffff; }

@media (max-width: 1180px) {
  .home-grid { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .home-side { grid-column: 1 / -1; }
}
@media (max-width: 760px) {
  .home-grid { grid-template-columns: 1fr; }
  .home-title { font-size: 19px; }
  .home-hero { padding: 20px; }
  .home-script .wb-chip { display: none; }
}
</style>
