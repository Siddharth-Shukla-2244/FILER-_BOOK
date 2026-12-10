import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';

export default defineConfig(({ command }) => ({
  plugins: [react()],
  base: command === 'build' ? '/static/frontend/' : '/',
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: process.env.DJANGO_API_URL || 'http://127.0.0.1:8000', changeOrigin: true } },
  },
  build: {
    outDir: fileURLToPath(new URL('../static/frontend', import.meta.url)),
    emptyOutDir: true,
    manifest: 'manifest.json',
  },
}));
