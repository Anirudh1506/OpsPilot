/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = process.env.BACKEND_URL ?? 'http://localhost:8080'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // The browser only ever talks to Spring Boot; the AI service stays internal.
  server: { proxy: { '/api': backend, '/actuator': backend } },
  test: { environment: 'jsdom', setupFiles: ['./src/test-setup.ts'] },
})
