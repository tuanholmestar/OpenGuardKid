import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Proxy all real Backend routers defined in docs/API_CONTRACT.md v0.6
const BACKEND_TARGET = 'http://127.0.0.1:8000';
const PROXY_PATHS = [
  '/auth',
  '/children',
  '/devices',
  '/pairing',
  '/events',
  '/commands',
  '/reports',
  '/access-requests',
  '/audit-logs',
  '/health',
  '/api',
];

const proxyConfig = Object.fromEntries(
  PROXY_PATHS.map((prefix) => [
    prefix,
    {
      target: BACKEND_TARGET,
      changeOrigin: true,
    },
  ])
);

// Build static assets with relative paths (./) so FastAPI StaticFiles can serve dist/ directly offline.
export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    port: 5173,
    proxy: proxyConfig,
  },
});
