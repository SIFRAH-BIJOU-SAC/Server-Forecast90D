/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { servidorSimulado } from './mock/servidor.ts'

// La CSP de producción (default-src 'self', sin inline) se aplica también en `vite preview`
// para comprobar que el build no la rompe.
const CSP = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"

export default defineConfig(({ command }) => ({
  // El servidor simulado solo existe en dev/preview y se apaga con MOCK=0 (p. ej. contra el backend real con proxy).
  plugins: [react(), ...(command === 'serve' && process.env.MOCK !== '0' && !process.env.VITEST ? [servidorSimulado()] : [])],
  server: process.env.MOCK === '0' ? { proxy: { '/api': process.env.API_URL ?? 'http://127.0.0.1:8000' } } : {},
  preview: { headers: { 'Content-Security-Policy': CSP } },
  build: { sourcemap: false, chunkSizeWarningLimit: 900 },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/pruebas/preparar.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
  },
}))
