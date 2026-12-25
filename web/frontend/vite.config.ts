import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Vite loads this file in Node, outside the browser-only TypeScript project.
import { releaseVersion } from './release-version.mjs'

export default defineConfig({
  base: './',
  plugins: [vue(), {
    name: 'hdm-build-version',
    transformIndexHtml: () => [{ tag: 'meta', attrs: {name: 'hdm-version', content: releaseVersion} }],
  }],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8765', changeOrigin: false, ws: true },
      '/novnc': { target: 'http://127.0.0.1:8765', changeOrigin: false },
    },
  },
  build: { outDir: 'dist', emptyOutDir: true },
})
