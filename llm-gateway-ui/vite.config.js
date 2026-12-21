import { defineConfig } from 'vite'
import react, { reactCompilerPreset } from '@vitejs/plugin-react'
import babel from '@rolldown/plugin-babel'
import tailwindcss from '@tailwindcss/vite'

const gatewayTarget = { target: 'http://127.0.0.1:8000', changeOrigin: false }
const proxy = {
  '^/api/v1/(chat|analytics)(/|$)': gatewayTarget,
  '^/api/v1/auth/(key|session|logout|login|accounts|api-key|google/start|google/callback)([?]|$)': gatewayTarget,
  '/health': gatewayTarget,
}

export default defineConfig({
  server: { proxy },
  preview: { proxy },
  plugins: [
    react(),
    tailwindcss(),
    babel({ presets: [reactCompilerPreset()] })
  ],
})
