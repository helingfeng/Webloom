import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'

// 后端地址默认 8000，可用 VITE_BACKEND_URL 覆盖（如本机 8000 被占用时）
const backendTarget = process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    vue(),
    vueDevTools(),
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: backendTarget,
        changeOrigin: true,
        ws: true,
      },
      '/mcp': {
        target: backendTarget,
        changeOrigin: true,
        // 仅代理 MCP 协议请求；浏览器导航（Accept: text/html）走前端路由
        bypass(req) {
          const accept = req.headers.accept || ''
          if (accept.includes('application/json') || accept.includes('text/event-stream')) {
            return undefined
          }
          return req.url
        },
      },
      '/storage': {
        target: backendTarget,
        changeOrigin: true,
      },
    },
  },
})
