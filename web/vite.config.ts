/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // The showcase build bundles the committed eval reports from ../api/reports.
  server: { port: 5181, strictPort: true, fs: { allow: ['.', '../api/reports'] } },
  preview: { port: 5181, strictPort: true },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
})
