import {defineConfig} from 'vite';

export default defineConfig({
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    // All API requests retain the Python server's same-origin protections.
    proxy: Object.fromEntries(['/session', '/stop', '/config'].map(path => [path, {
      target: 'http://127.0.0.1:8765',
      changeOrigin: true,
      configure(proxy) {
        proxy.on('proxyReq', (forwarded, incoming) => {
          if (incoming.headers.origin === 'http://127.0.0.1:5173') {
            forwarded.setHeader('Origin', 'http://127.0.0.1:8765');
          }
        });
      }
    }]))
  }
});
