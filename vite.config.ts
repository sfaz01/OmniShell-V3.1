import path from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// `npm run build` writes the dashboard into the Python package, which serves it.
// `npm run build:site` builds the public landing page.
export default defineConfig(({ mode }) => {
  const site = mode === 'site'
  return {
    base: './',
    plugins: [react()],
    resolve: { alias: { '@': path.resolve(__dirname, 'src') } },
    build: {
      outDir: site ? 'dist/site' : 'omnishell/webui',
      emptyOutDir: true,
      rollupOptions: { input: site ? 'site.html' : 'index.html' },
      // The page's security policy allows no inline data other than images.
      assetsInlineLimit: 0,
    },
    server: {
      port: 3000,
      proxy: { '/api': { target: 'http://127.0.0.1:8765', changeOrigin: true } },
    },
    test: { include: ['src/**/*.test.ts'] },
  }
})
