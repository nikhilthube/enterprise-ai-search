import { defineConfig } from 'vite';
export default defineConfig({
  build: { outDir: '../web/dist', emptyOutDir: true },
  server: { host: '127.0.0.1', proxy: {
    '/search': 'http://127.0.0.1:8000',
    '/answer': 'http://127.0.0.1:8000',
    '/passages': 'http://127.0.0.1:8000',
    '/health': 'http://127.0.0.1:8000',
  } },
});
