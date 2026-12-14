// Capturas de punta a punta contra el servidor real (uvicorn --workers 2, build real del frontend) con Entra simulado.
// SOLO PRUEBAS. Servidor: tests/integracion/servidor_integracion.py (ver su encabezado).
// Uso: node tests/integracion/capturas.mjs <carpeta de salida>   (BASE=http://127.0.0.1:8765 por defecto)
import { pathToFileURL } from 'node:url'
import path from 'node:path'

const FRONT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '../../../frontend')
const { chromium } = await import(pathToFileURL(path.join(FRONT, 'node_modules/@playwright/test/index.mjs')).href)

const BASE = process.env.BASE ?? 'http://127.0.0.1:8765'
const OUT = process.argv[2]
const INQUILINO = 'inquilino-prueba-sifrah'
const problemas = []
const textos = []

const EQUIPOS = {
  escritorio: { viewport: { width: 1440, height: 900 } },
  celular: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 },
}

async function nuevo(navegador, equipo, extra = {}) {
  const ctx = await navegador.newContext({ ...EQUIPOS[equipo], locale: 'es-PE', timezoneId: 'America/Lima', ...extra })
  const page = await ctx.newPage()
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') problemas.push(`[${equipo}] ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`[${equipo}] ${e.message}`))
  page.on('requestfailed', q => problemas.push(`[${equipo}] falló ${q.url()} ${q.failure()?.errorText}`))
  return { ctx, page }
}

async function regreso(ctx, page, correo, nombre) {
  // el clic en «Ingresar» navega a /api/auth/login (302 a Microsoft); aquí se pide igual, con la cookie del contexto
  const ida = await ctx.request.get(BASE + '/api/auth/login', { maxRedirects: 0 })
  if (ida.status() !== 302) return ida
  const state = new URL(ida.headers()['location']).searchParams.get('state')
  const claims = { tid: INQUILINO, preferred_username: correo, name: nombre, oid: 'oid-' + correo }
  return ctx.request.post(BASE + '/api/auth/callback', { form: { state, code: JSON.stringify(claims) }, maxRedirects: 0 })
}

const foto = async (page, nombre, completa = true) => {
  await page.waitForTimeout(600)
  textos.push(`## ${nombre}\n` + (await page.locator('body').innerText()))
  await page.screenshot({ path: path.join(OUT, nombre + '.png'), fullPage: completa })
}

// espera = selector de Playwright (p. ej. 'role=region[name="Desglose"]' o 'text=WAPE de la cadena')
async function ir(page, hash, espera) {
  await page.goto(`${BASE}/#${hash}`)
  await page.locator(espera).first().waitFor({ timeout: 30000 })
}

async function recorrido(navegador, equipo) {
  // ── usuario ──
  let { ctx, page } = await nuevo(navegador, equipo)
  await page.goto(BASE + '/')
  await page.getByRole('link', { name: 'Ingresar con Microsoft' }).waitFor()
  await foto(page, `ingreso_${equipo}`, false)
  const r = await regreso(ctx, page, 'usuario.prueba@sifrah.com', 'Usuario de prueba')
  if (r.status() !== 303) throw new Error('ingreso de usuario: ' + r.status())
  await page.goto(BASE + '/#pronostico/mes'); await page.reload()          // la página de ingreso ya estaba cargada: recargar
  await page.locator('.meses').first().waitFor({ timeout: 30000 }); await foto(page, `pronostico_mes_${equipo}`)
  // filtro de tienda: buscador con lista (se escribe la opción «011 · …» de su datalist)
  if (equipo === 'celular') await page.getByRole('button', { name: /^Filtros/ }).click()
  const tienda = page.getByLabel('Tienda', { exact: true }).first()
  const opcion = await page.locator(`datalist#${await tienda.getAttribute('list')} option`).evaluateAll(
    os => os.map(o => o.value).find(v => v.startsWith('011 ')))
  const respTienda = page.waitForResponse(x => x.url().includes('/api/pronostico') && x.url().includes('tienda=011'))
  await tienda.fill(opcion)
  await respTienda
  if (equipo === 'celular') await page.getByRole('button', { name: 'Listo' }).click()
  await page.waitForTimeout(1500)
  await foto(page, `pronostico_tienda_${equipo}`)
  if (equipo === 'celular') {
    await page.getByRole('button', { name: 'Abrir menú' }).click()
    await foto(page, `menu_${equipo}`, false)
  }
  await ir(page, 'pronostico/desglose', 'role=region[name="Desglose"]'); await foto(page, `pronostico_desglose_${equipo}`)
  await ir(page, 'pronostico/detalle', 'role=region[name="Detalle"]'); await foto(page, `pronostico_detalle_${equipo}`)
  await ir(page, 'pronostico/semanas', 'role=region[name="Resumen por semana"]'); await foto(page, `pronostico_semanas_${equipo}`)
  await ir(page, 'tiendas/pronostico', 'role=region[name="Tiendas en el pronóstico"]'); await foto(page, `tiendas_pronostico_${equipo}`)
  await ir(page, 'tiendas/nuevas', '.kpis'); await foto(page, `tiendas_nuevas_${equipo}`)
  await ir(page, 'tiendas/cierres', 'role=region[name="Cierres"]'); await foto(page, `tiendas_cierres_${equipo}`)
  await ir(page, 'metricas', 'text=WAPE de la cadena'); await foto(page, `metricas_${equipo}`)
  const admin = await page.getByRole('link', { name: /Administración/ }).count()
  if (admin) problemas.push(`[${equipo}] el usuario ve Administración`)
  await ctx.close()

  // ── administrador ──
  ;({ ctx, page } = await nuevo(navegador, equipo))
  const ra = await regreso(ctx, page, 'admin@sifrah.com', 'Administrador de prueba')
  if (ra.status() !== 303) throw new Error('ingreso de admin: ' + ra.status())
  await ir(page, 'admin', 'role=button[name="Editar"]')
  await foto(page, `admin_tiendas_${equipo}`)
  // el formulario se abre bajo la fila de su tienda
  await page.getByRole('row', { name: /N08/ }).getByRole('button', { name: 'Editar' }).click()
  await page.locator('tr.fila-form form').waitFor()
  await foto(page, `admin_editar_${equipo}`)
  if (equipo === 'escritorio') {        // un cambio real de apertura: recalcula y publica una versión nueva
    await page.locator('tr.fila-form').getByLabel('Apertura').fill('2027-01-16')
    await page.getByRole('button', { name: 'Guardar' }).click()
    await page.getByRole('button', { name: 'Confirmar' }).click()
    await page.getByText(/Cambios guardados/).waitFor({ timeout: 120000 })
    await foto(page, `admin_guardado_${equipo}`)
  } else {
    await page.locator('tr.fila-form').getByRole('button', { name: 'Cancelar' }).click()
  }
  await page.getByRole('button', { name: 'Nuevas detectadas' }).click(); await foto(page, `admin_nuevas_${equipo}`)
  await page.getByRole('button', { name: 'Cierres' }).click(); await foto(page, `admin_cierres_${equipo}`)
  await page.getByRole('button', { name: 'Plantilla' }).click(); await foto(page, `admin_plantilla_${equipo}`)
  await page.getByRole('button', { name: 'Historial' }).click()
  await page.getByText('carga inicial').first().waitFor()
  await foto(page, `admin_historial_${equipo}`)
  await page.getByRole('button', { name: 'Salir' }).click({ trial: equipo === 'celular' }).catch(() => {})
  await ctx.close()
}

async function bloqueo(navegador, equipo, ip) {
  const { ctx, page } = await nuevo(navegador, equipo, { extraHTTPHeaders: { 'X-Forwarded-For': ip } })
  const codigos = []
  for (let i = 0; i < 5; i++) codigos.push((await regreso(ctx, page, `externo${i}@gmail.com`, 'Externo')).status())
  if (codigos.join() !== '403,403,403,403,429') problemas.push(`[${equipo}] bloqueo: ${codigos.join()}`)
  else {                                 // sin bloqueo, /api/auth/login redirige al Entra simulado (no resuelve): sin foto
    await page.goto(BASE + '/api/auth/login')
    await foto(page, `bloqueo_${equipo}`, false)
  }
  await ctx.close()
}

const navegador = await chromium.launch()
try {
  for (const equipo of ['escritorio', 'celular']) await recorrido(navegador, equipo)
  await bloqueo(navegador, 'escritorio', '10.9.9.1')
  await bloqueo(navegador, 'celular', '10.9.9.2')
} catch (e) {
  console.log('FALLA:', e.message.split('\n')[0], '\n', problemas.join('\n'))
  throw e
} finally {
  await navegador.close()
}
const fs = await import('node:fs')
fs.writeFileSync(path.join(OUT, 'textos_visibles.txt'), textos.join('\n\n'), 'utf-8')
console.log(problemas.length ? 'PROBLEMAS:\n' + problemas.join('\n') : 'Sin errores de consola')
