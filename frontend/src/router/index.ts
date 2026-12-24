import { createRouter, createWebHistory } from 'vue-router'
import HomeView from '../views/HomeView.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      component: HomeView,
    },
    {
      path: '/scripts',
      name: 'scripts',
      component: () => import('../views/ScriptsView.vue'),
    },
    {
      path: '/scripts/new',
      name: 'script-new',
      component: () => import('../views/ScriptDetailView.vue'),
    },
    {
      path: '/scripts/:id',
      name: 'script-detail',
      component: () => import('../views/ScriptDetailView.vue'),
    },
    {
      path: '/executions',
      name: 'executions',
      component: () => import('../views/ExecutionsView.vue'),
    },
    {
      path: '/media/dashboard',
      name: 'media-dashboard',
      component: () => import('../views/media/MediaDashboardView.vue'),
    },
    {
      path: '/media/accounts',
      name: 'media-accounts',
      component: () => import('../views/media/MediaAccountsView.vue'),
    },
    {
      path: '/media/works',
      name: 'media-works',
      component: () => import('../views/media/MediaWorksView.vue'),
    },
    {
      path: '/media/schedules',
      name: 'media-schedules',
      component: () => import('../views/media/MediaSchedulesView.vue'),
    },
    {
      path: '/workspaces',
      name: 'workspaces',
      component: () => import('../views/WorkspacesView.vue'),
    },
    {
      path: '/global-variables',
      name: 'global-variables',
      component: () => import('../views/GlobalVariablesView.vue'),
    },
    {
      path: '/account-bindings',
      name: 'account-bindings',
      component: () => import('../views/AccountBindingsView.vue'),
    },
    {
      path: '/browser-proxies',
      name: 'browser-proxies',
      component: () => import('../views/BrowserProxiesView.vue'),
    },
    {
      path: '/datasources',
      name: 'datasources',
      component: () => import('../views/DatasourcesView.vue'),
    },
    {
      path: '/datasources/:id/workbench',
      name: 'datasource-workbench',
      component: () => import('../views/DatasourceWorkbenchView.vue'),
    },
    {
      path: '/data-views',
      name: 'data-views',
      component: () => import('../views/DataViewsView.vue'),
    },
    {
      path: '/mcp',
      name: 'mcp',
      component: () => import('../views/McpView.vue'),
    },
  ],
})

export default router
