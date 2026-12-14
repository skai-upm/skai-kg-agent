/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development the API runs on the backend (default http://localhost:8010); Vite proxies /api so
// requests stay same-origin, as they are in production where the backend serves the built SPA.
const backend = process.env.BACKEND_URL ?? 'http://localhost:8010'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': { target: backend, changeOrigin: false } } },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
})
