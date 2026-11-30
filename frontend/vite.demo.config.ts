import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Isolated local demo pair: the site uses a same-origin proxy to the fresh API
// process, avoiding browser cross-origin restrictions on localhost.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5179,
    strictPort: true,
    watch: { usePolling: true, interval: 500 },
    proxy: {
      '/api': 'http://127.0.0.1:8004',
      '/health': 'http://127.0.0.1:8004',
    },
  },
});
