/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  // A hosted build without its flag would ship the local client (localhost:8101); stop it here.
  if (mode === 'hosted' && loadEnv(mode, process.cwd()).VITE_HOSTED !== '1') {
    throw new Error('build:hosted needs VITE_HOSTED=1 (web/.env.hosted is missing)')
  }
  return {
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
  }
})
