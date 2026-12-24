<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useWorkspaceStore } from '@/stores/workspaceStore'
import BrandIdentity from '@/components/BrandIdentity.vue'

const route = useRoute()
const wsStore = useWorkspaceStore()

onMounted(() => {
  wsStore.fetchWorkspaces()
})

interface MenuLeaf {
  path: string
  label: string
  icon: string
}

interface MenuNode extends MenuLeaf {
  children?: MenuLeaf[]
}

const menuGroups: { label: string; items: MenuNode[] }[] = [
  {
    label: '工作台',
    items: [
      { path: '/', label: '首页', icon: 'HomeFilled' },
      { path: '/scripts', label: '脚本管理', icon: 'Document' },
      { path: '/executions', label: '执行记录', icon: 'List' },
      { path: '/workspaces', label: '项目空间', icon: 'Folder' },
    ],
  },
  {
    label: '媒体数据',
    items: [
      { path: '/media/dashboard', label: '数据看板', icon: 'DataAnalysis' },
      { path: '/media/accounts', label: '账号数据', icon: 'UserFilled' },
      { path: '/media/works', label: '作品数据', icon: 'VideoCamera' },
      { path: '/media/schedules', label: '定时采集', icon: 'Timer' },
    ],
  },
  {
    label: '运行配置',
    items: [
      { path: '/global-variables', label: '全局变量', icon: 'Key' },
      { path: '/account-bindings', label: '账号绑定', icon: 'UserFilled' },
      { path: '/browser-proxies', label: '浏览器代理', icon: 'Guide' },
    ],
  },
  {
    label: '数据服务',
    items: [
      { path: '/datasources', label: '数据源', icon: 'Coin' },
      { path: '/data-views', label: '数据视图', icon: 'DataAnalysis' },
      { path: '/mcp', label: 'MCP 服务', icon: 'Connection' },
    ],
  },
]

const defaultGroup = menuGroups[0]!
const defaultItem = menuGroups[0]!.items[0]!
const currentGroup = computed(() => {
  for (const group of menuGroups) {
    if (group.items.some(item => item.path === '/' ? route.path === '/' : route.path === item.path || route.path.startsWith(`${item.path}/`))) {
      return group
    }
  }
  if (route.path.startsWith('/datasources')) return menuGroups.find(g => g.label === '数据服务') ?? defaultGroup
  return defaultGroup
})

const currentItem = computed(() =>
  currentGroup.value.items.find(item => item.path === '/' ? route.path === '/' : route.path === item.path || route.path.startsWith(`${item.path}/`))
    ?? defaultItem,
)

function isActive(path: string) {
  if (path === '/') return route.path === '/'
  return route.path === path || route.path.startsWith(`${path}/`)
}
</script>

<template>
  <el-container class="layout-container">
    <el-aside width="214px" class="sidebar">
      <router-link to="/" class="logo" aria-label="采织 Webloom 首页">
        <BrandIdentity inverse :size="36" />
      </router-link>

      <div class="workspace-switch">
        <span class="sidebar-caption">当前项目空间</span>
        <el-select
          :model-value="wsStore.currentWorkspaceId"
          placeholder="选择项目空间"
          size="small"
          class="workspace-select"
          @change="wsStore.setCurrentWorkspace"
        >
          <el-option
            v-for="ws in wsStore.workspaces"
            :key="ws.id"
            :label="ws.name"
            :value="ws.id"
          />
        </el-select>
      </div>

      <nav class="nav-scroll" aria-label="主导航">
        <div v-for="group in menuGroups" :key="group.label" class="nav-group">
          <div class="nav-group-label">{{ group.label }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ 'is-active': isActive(item.path) }"
            :title="item.label"
            :aria-label="item.label"
          >
            <el-icon><component :is="item.icon" /></el-icon>
            <span class="nav-item-text">{{ item.label }}</span>
            <span v-if="isActive(item.path)" class="nav-item-mark" aria-hidden="true" />
          </router-link>
        </div>
      </nav>

      <div class="sidebar-foot">
        <span class="sidebar-foot-dot" aria-hidden="true" />
        <span>本地单用户运行</span>
      </div>
    </el-aside>

    <el-container class="right-shell">
      <el-header class="topbar" height="52px">
        <div class="topbar-context">
          <span class="topbar-group">{{ currentGroup.label }}</span>
          <el-icon class="topbar-sep"><ArrowRight /></el-icon>
          <span class="topbar-current">{{ currentItem.label }}</span>
        </div>
        <div class="topbar-side">
          <span class="topbar-status"><span class="topbar-status-dot" aria-hidden="true" />服务运行中</span>
        </div>
      </el-header>
      <el-main class="main-content">
        <slot />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.layout-container { height: 100vh; width: 100%; background: #f5f9f8; }

.sidebar {
  background: linear-gradient(180deg, #173a32 0%, #14362e 100%);
  color: #fff;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-right: 1px solid rgba(105, 222, 177, 0.12);
}

.logo {
  min-height: 68px;
  display: flex;
  align-items: center;
  padding: 0 18px;
  text-decoration: none;
  border-bottom: 1px solid rgba(180, 206, 196, 0.14);
}
.logo:hover { background: rgba(255, 255, 255, 0.04); }
.logo:focus-visible { outline: 2px solid #82e2bb; outline-offset: -3px; }

.workspace-switch {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 13px 14px 14px;
  border-bottom: 1px solid rgba(180, 206, 196, 0.12);
}
.sidebar-caption {
  font-size: 10px;
  letter-spacing: 0.08em;
  color: #82a89c;
  text-transform: uppercase;
}
.workspace-select { width: 100%; }
.workspace-select :deep(.el-select__wrapper) {
  background: rgba(255, 255, 255, 0.08);
  box-shadow: 0 0 0 1px rgba(180, 206, 196, 0.18) inset !important;
}
.workspace-select :deep(.el-select__selected-item),
.workspace-select :deep(.el-select__placeholder),
.workspace-select :deep(.el-select__caret) { color: #dff4ec; }

.nav-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 10px 9px 14px;
  scrollbar-width: thin;
  scrollbar-color: rgba(180, 206, 196, 0.25) transparent;
}
.nav-group { display: flex; flex-direction: column; gap: 2px; margin-bottom: 13px; }
.nav-group:last-child { margin-bottom: 0; }
.nav-group-label {
  padding: 5px 10px 4px;
  font-size: 10px;
  letter-spacing: 0.09em;
  color: #6e9589;
  text-transform: uppercase;
}
.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 34px;
  padding: 7px 10px;
  border-radius: 9px;
  color: #a9c7bd;
  font-size: 13px;
  text-decoration: none;
  transition: background-color 0.16s ease, color 0.16s ease;
}
.nav-item .el-icon { font-size: 15px; flex-shrink: 0; }
.nav-item-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nav-item:hover { background: rgba(255, 255, 255, 0.065); color: #e7fbf4; }
.nav-item.is-active { background: rgba(130, 226, 187, 0.14); color: #a8f3d1; font-weight: 600; }
.nav-item-mark {
  position: absolute;
  left: 0;
  top: 8px;
  bottom: 8px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: #82e2bb;
}
.nav-item:focus-visible { outline: 2px solid #82e2bb; outline-offset: -2px; }

.sidebar-foot {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 11px 16px;
  border-top: 1px solid rgba(180, 206, 196, 0.12);
  color: #7fa69a;
  font-size: 11px;
}
.sidebar-foot-dot { width: 6px; height: 6px; border-radius: 50%; background: #52d19d; box-shadow: 0 0 0 3px rgba(82, 209, 157, 0.14); }

.right-shell { min-width: 0; flex-direction: column; }
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 22px;
  background: rgba(255, 255, 255, 0.9);
  border-bottom: 1px solid #e3eeeb;
  backdrop-filter: blur(8px);
}
.topbar-context { display: flex; align-items: center; gap: 6px; min-width: 0; font-size: 12px; }
.topbar-group { color: #8a9f98; }
.topbar-sep { color: #b4c4bf; font-size: 11px; }
.topbar-current { color: #26483f; font-weight: 600; }
.topbar-side { display: flex; align-items: center; gap: 10px; }
.topbar-status { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: #6f8981; }
.topbar-status-dot { width: 6px; height: 6px; border-radius: 50%; background: #2fc38a; box-shadow: 0 0 0 3px rgba(47, 195, 138, 0.12); }

.main-content {
  flex: 1;
  min-width: 0;
  background: #f5f9f8;
  padding: 20px 22px 26px;
  overflow-y: auto;
}

@media (max-width: 820px) {
  .sidebar { width: 64px !important; }
  .logo { justify-content: center; padding: 0; }
  .logo :deep(.brand-copy),
  .workspace-switch,
  .nav-group-label,
  .nav-item-text,
  .sidebar-foot span:last-child { display: none; }
  .nav-scroll { padding: 10px 8px; }
  .nav-group { margin-bottom: 8px; }
  .nav-item { justify-content: center; padding: 8px; }
  .nav-item-mark { display: none; }
  .sidebar-foot { justify-content: center; padding: 11px 0; }
  .topbar { padding: 0 14px; }
  .main-content { padding: 14px; }
}
</style>
