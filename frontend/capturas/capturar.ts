// Capturas de pantalla del build (vite preview con CSP y servidor simulado).
// Uso: npm run build && npx vite preview --port 4173  (en otra terminal)  →  node capturas/capturar.ts
import { chromium, type Page } from '@playwright/test'

const BASE = process.env.BASE ?? 'http://localhost:4173'
const DIR = new URL('.', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')
const problemas: string[] = []

async function vistas(page: Page, sufijo: string) {
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') problemas.push(`[${sufijo}] ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`[${sufijo}] ${e.message}`))
  await page.goto(BASE + '/')
  await page.screenshot({ path: `${DIR}ingreso_${sufijo}.png` })
  await page.getByRole('link', { name: 'Ingresar con Microsoft' }).click()
  await page.getByText('Real vs pronóstico a la fecha').waitFor()
  await page.waitForTimeout(800)
  await page.screenshot({ path: `${DIR}pronostico_${sufijo}.png`, fullPage: true })
  const ir = async (hash: string, espera: string) => {
    await page.goto(`${BASE}/#${hash}`)
    await page.getByText(espera).first().waitFor()
    await page.waitForTimeout(300)
    await page.screenshot({ path: `${DIR}${hash}_${sufijo}.png`, fullPage: true })
  }
  await ir('tiendas', 'Tiendas que no entran')
  await ir('resumen', 'Resumen por semana')
  await ir('metricas', 'Sesgo')
  await ir('admin', 'Tiendas proyectadas')
  await page.getByRole('button', { name: 'Editar' }).first().click()
  await page.getByLabel('Cierre').fill('2026-01-01')
  await page.getByRole('button', { name: 'Guardar' }).click()
  await page.getByText('El cierre no puede ser anterior a la apertura.').waitFor()
  await page.screenshot({ path: `${DIR}admin_validacion_${sufijo}.png`, fullPage: true })
  await page.getByLabel('Cierre').fill('2027-01-31')
  await page.getByRole('button', { name: 'Guardar' }).click()
  await page.getByRole('button', { name: 'Confirmar' }).click()
  await page.getByText(/Guardado\. Versión/).waitFor()
  await page.getByRole('button', { name: 'Historial' }).click()
  await page.getByText('Tienda proyectada').first().waitFor()
  await page.screenshot({ path: `${DIR}admin_historial_${sufijo}.png`, fullPage: true })
}

const nav = await chromium.launch()
const esc = await nav.newContext({ viewport: { width: 1440, height: 900 } })
await vistas(await esc.newPage(), 'escritorio')
const cel = await nav.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 })
const p = await cel.newPage()
await vistas(p, 'celular')
await p.goto(BASE + '/#pronostico')
await p.getByRole('button', { name: 'Abrir menú' }).click()
await p.screenshot({ path: `${DIR}menu_celular.png` })
await nav.close()
console.log(problemas.length ? 'PROBLEMAS EN CONSOLA:\n' + problemas.join('\n') : 'Consola sin errores ni advertencias (incluye CSP).')
