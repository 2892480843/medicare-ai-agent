import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    host: true,              // 监听 0.0.0.0，便于远程/隧道访问
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        ws: true,            // 代理 WebSocket (/api/v1/ws/alerts)
      },
    },
  },
})
