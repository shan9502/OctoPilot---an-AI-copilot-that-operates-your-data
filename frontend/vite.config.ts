import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/connections': 'http://localhost:8000',
      '/interactions': 'http://localhost:8000',
      '/executions': 'http://localhost:8000',
      '/schema': 'http://localhost:8000',
      '/conversations': 'http://localhost:8000',
      '/health': 'http://localhost:8000',
    },
  },
})

