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
      // changeOrigin=false preserves the dashboard origin (localhost/127.0.0.1:5173)
      // instead of rewriting Host/Origin to the backend target (127.0.0.1:8000),
      // which would be rejected by backend ALLOWED_ORIGINS and return HTTP 403.
      changeOrigin: false,
      configure(proxy) {
        proxy.on('error', (_err, _req, res) => {
          if (res && !res.headersSent && typeof res.writeHead === 'function') {
            res.writeHead(503, { 'Content-Type': 'application/json; charset=utf-8' });
            res.end(
              JSON.stringify({
                detail:
                  'Không kết nối được backend tại http://127.0.0.1:8000. Hãy kiểm tra uvicorn đang chạy.',
              })
            );
          }
        });
      },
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
