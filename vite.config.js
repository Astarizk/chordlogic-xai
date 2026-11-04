import path from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(process.cwd(), './src') },
  },
  server: {
    host: '0.0.0.0',
    port: Number(process.env.PORT || 3000),
    strictPort: false,
    // development: /api goes to the back end (server/README.md)
    proxy: {
      '/api': { target: process.env.CHORDLOGIC_API_URL || 'http://localhost:8000', changeOrigin: true },
    },
  },
})
