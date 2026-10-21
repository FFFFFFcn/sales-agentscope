import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({ plugins: [react()], base: './', server: { host:'0.0.0.0', port:5178, strictPort:true, proxy:{'/api': {
    target: 'http://127.0.0.1:8098',
    configure(proxy) {
      proxy.on('proxyReq', (proxyReq, req) => {
        // Preserve the backend origin guard while accepting same-origin LAN requests.
        if (req.headers.origin === `http://${req.headers.host}`) {
          proxyReq.setHeader('Origin', 'http://127.0.0.1:5178');
        }
      });
    },
  }} }, build:{outDir:'dist',emptyOutDir:true,rollupOptions:{onwarn(warning,warn){if(warning.code==='MODULE_LEVEL_DIRECTIVE'&&warning.message.includes('use client'))return;warn(warning);}}} });
