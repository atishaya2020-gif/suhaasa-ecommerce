import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import { validateProductionApiUrl } from './config-validation.mjs'

function validateProductionApiUrlPlugin() {
  return {
    name: 'validate-production-api-url',
    config(_, { mode }) {
      if (mode !== 'production') return

      const env = loadEnv(mode, process.cwd(), '')
      validateProductionApiUrl(env.VITE_API_BASE_URL)
      if (env.VITE_SVAASA_DEMO_MODE === 'true' && !env.VITE_API_BASE_URL) {
        throw new Error('VITE_API_BASE_URL is required when VITE_SVAASA_DEMO_MODE is enabled.')
      }
    },
  }
}

export default defineConfig({
  plugins: [validateProductionApiUrlPlugin(), react()],
  server: {
    // Allow ngrok's rotating public preview hostnames during local approval.
    allowedHosts: ['.ngrok-free.dev', '.ngrok-free.app'],
    // Keep admin requests same-origin in the browser while forwarding them to Django.
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
