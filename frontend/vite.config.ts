import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Skipped when BROWSER=none
    open: true,
    proxy: {
      // The backend started by npm run dev:api. 127.0.0.1, not
      // localhost: Node may resolve localhost to IPv6 while uvicorn
      // listens on IPv4
      '/api': {
        target: 'http://127.0.0.1:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})
