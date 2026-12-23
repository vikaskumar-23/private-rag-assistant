/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      // Committed eval reports, bundled into the showcase build.
      '@reports': fileURLToPath(new URL('../api/reports', import.meta.url)),
    },
  },
  server: { port: 5181, strictPort: true },
  preview: { port: 5181, strictPort: true },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
})
