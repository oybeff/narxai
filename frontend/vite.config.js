import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// API base: proxied in dev so the UI works on any laptop pointing at the team server.
// VITE_API_TARGET=http://<lead-pc-ip>:8000 npm run dev
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true,
    port: 5173,
    proxy: { '/api': process.env.VITE_API_TARGET || 'http://localhost:8000' },
  },
})
