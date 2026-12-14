// Servidor simulado SOLO para desarrollo (vite dev / vite preview). No entra al build de producción:
// es un plugin de Vite que agrega un middleware en Node; el código del navegador no lo importa.
// Datos: mock/fixture.json (cifras reales de 6 tiendas, agregadas a tienda × línea, del HTML vigente).
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Plugin } from 'vite'

interface Serie { t: string; l: string; p: number[]; ps: number[]; r: number[]; rs: number[]; rw: number[]; rws: number[] }
interface Proy {
  cod: string; nombre: string; apertura: string; espejo: string; espejo_nombre: string
  meses: Record<string, { presupuesto: number; participacion: number; real_s: number; real_u: number; proyectado_s: number; proyectado_u: number }>
}
interface Fixture {
  corte: string; fp: string[]; fpw: number[]; dr: string[]; wk: string[]; nwr: number; ev: Record<string, string>; meses: string[]
  lineas: string[]; tiendas: { codigo: string; nombre: string }[]; no_entran: { codigo: string; nombre: string; motivo: string }[]
  primera_venta: Record<string, string | null>; series: Serie[]; proy: Proy[]
  cierres: { cod: string; nombre: string; ultimo: string; meses: Record<string, { u: number; s: number }> }[]
}

const CSRF = 'csrf-demo'
const ULTIMO_PRONOSTICO = '2026-12-10'

export function servidorSimulado(): Plugin {
  const F: Fixture = JSON.parse(readFileSync(new URL('./fixture.json', import.meta.url), 'utf-8'))
  const iFP = new Map(F.fp.map((f, i) => [f, i]))
  const iDR = new Map(F.dr.map((f, i) => [f, i]))
  const iso = (d: Date) => d.toISOString().slice(0, 10)
  const fechaAA = (k: string) => {
    const d = new Date(k + 'T00:00:00Z'), m = d.getUTCMonth()
    if (m === 11 || m === 0) return iso(new Date(Date.UTC(d.getUTCFullYear() - 1, m, d.getUTCDate())))
    return iso(new Date(d.getTime() - 364 * 864e5))
  }
  const diasDe = (mes: string) => {
    const [y, m] = mes.split('-').map(Number), nd = new Date(Date.UTC(y, m, 0)).getUTCDate()
    return Array.from({ length: nd }, (_, i) => {
      const key = `${mes}-${String(i + 1).padStart(2, '0')}`
      return { key, cerr: key.endsWith('-12-25') || key.endsWith('-01-01'), ir: key <= F.corte ? iDR.get(key) ?? -1 : -1, ip: iFP.get(key) ?? -1, ia: iDR.get(fechaAA(key)) ?? -1 }
    })
  }

  // ── estado editable de la administración ──
  let n = 1
  const version = () => `2026-12-10.${n}`
  const cambios: { fecha: string; usuario: string; accion: string; detalle: string; version: string }[] = []
  const espejos = new Map<string, string>(F.tiendas.map(t => [t.codigo, t.nombre]))
  F.proy.forEach(p => espejos.set(p.espejo.padStart(3, '0'), p.espejo_nombre))
  const config = F.proy.slice(0, 2).map(p => ({
    codigo: p.cod, nombre: p.nombre, espejo: p.espejo.padStart(3, '0'), apertura: p.apertura, cierre: null as string | null,
    montos: Object.fromEntries(Object.entries(p.meses).map(([k, v]) => [k, v.presupuesto])),
  }))
  let nuevas = F.proy.slice(2).map(p => ({ codigo: p.cod, nombre: p.nombre, primera_venta: p.apertura }))
  const cierres = F.cierres.map(c => ({ codigo: c.cod, nombre: c.nombre, ultimo_dia: c.ultimo, meses: c.meses }))
  const publicar = (accion: string, detalle: string) => {
    n++
    cambios.unshift({ fecha: new Date().toISOString().slice(0, 19), usuario: 'admin@sifrah.com', accion, detalle, version: version() })
    return { version: version() }
  }

  // ── cálculos (mismas reglas que el tablero actual) ──
  function sumar(fs: Serie[], s: boolean) {
    const p = new Float64Array(F.fp.length), r = new Float64Array(F.dr.length), rw = new Float64Array(F.nwr)
    for (const x of fs) {
      const xp = s ? x.ps : x.p, xr = s ? x.rs : x.r, xw = s ? x.rws : x.rw
      xp.forEach((v, i) => { p[i] += v }); xr.forEach((v, i) => { r[i] += v }); xw.forEach((v, i) => { rw[i] += v })
    }
    return { p, r, rw }
  }
  function resumir(fs: Serie[], mes: string, s: boolean) {
    const { p, r } = sumar(fs, s)
    let real = 0, pron = 0, pronMes = 0, ly = 0, rc = 0, abs = 0, dias = 0
    let max: { fecha: string; valor: number; real: boolean } | null = null
    const semR: Record<string, number> = {}, semP: Record<string, number> = {}   // WAPE semanal (lunes a domingo)
    const diario = diasDe(mes).map(x => {
      const re = x.ir >= 0 ? r[x.ir] : null, pr = x.ip >= 0 ? p[x.ip] : null, a = x.ia >= 0 ? r[x.ia] : null
      if (!x.cerr) {
        if (re !== null) { real += re; dias++ } else if (pr !== null) pron += pr
        if (pr !== null) pronMes += pr
        if (a !== null) ly += a
        if (re !== null && pr !== null) { rc += re; abs += Math.abs(re - pr)
          const dt = new Date(x.key + 'T00:00:00Z'), lunes = new Date(dt.getTime() - ((dt.getUTCDay() + 6) % 7) * 86400000).toISOString().slice(0, 10)
          semR[lunes] = (semR[lunes] ?? 0) + re; semP[lunes] = (semP[lunes] ?? 0) + pr }
        const es = re ?? pr
        if (es !== null && (!max || es > max.valor)) max = { fecha: x.key, valor: es, real: re !== null }
      }
      return { fecha: x.key, real: re, pron: pr, ly: a, wape: re && pr !== null ? Math.abs(re - pr) / re : null, evento: F.ev[x.key], cerrado: x.cerr || undefined }
    })
    const total = real + pron
    return {
      diario, real, pronMes, total, ly, wape: rc ? abs / rc : null, sesgo: rc ? (pronMes - pron - rc) / rc : null,
      kpis: { total, real, pron, ly: ly || null, variacion: ly ? total / ly - 1 : null, avance: rc ? rc / (pronMes - pron) - 1 : null, wape: rc ? abs / rc : null,
        wape_semanal: rc ? Object.keys(semR).reduce((t, w) => t + Math.abs(semR[w] - semP[w]), 0) / rc : null, dias_real: dias, dia_max: max },
    }
  }
  const filtrar = (q: URLSearchParams) => F.series.filter(x => (!q.get('tienda') || x.t === q.get('tienda')) && (!q.get('linea') || x.l === q.get('linea')))

  function pronostico(q: URLSearchParams) {
    const mes = q.get('mes') || F.meses[0], s = q.get('moneda') === 's', fs = filtrar(q)
    const R = resumir(fs, mes, s)
    const { p, rw } = sumar(fs, s)
    const pw = new Float64Array(F.wk.length)
    F.fpw.forEach((j, h) => { if (j >= F.nwr) pw[j] += p[h] })
    const semanal = F.wk.map((semana, j) => ({
      semana, real: j < F.nwr ? rw[j] : null, pron: j >= F.nwr ? pw[j] : null, ly: j >= 52 && j - 52 < F.nwr ? rw[j - 52] : null,
    }))
    const grupo = (clave: (x: Serie) => string, nombre: (k: string) => string) => {
      const g = new Map<string, Serie[]>()
      fs.forEach(x => g.set(clave(x), [...(g.get(clave(x)) ?? []), x]))
      return [...g.entries()].map(([k, l]) => { const r = resumir(l, mes, s); return { codigo: k, nombre: nombre(k), valor: r.total, ly: r.ly || null, r } })
    }
    const lineas = grupo(x => x.l, k => k)
    const tiendas = grupo(x => x.t, k => F.tiendas.find(t => t.codigo === k)?.nombre ?? k)
    const nodo = (nombre: string, r: ReturnType<typeof resumir>) => ({ nombre, pron: r.pronMes, real: r.real, total: r.total, ly: r.ly || null, wape: r.wape })
    return {
      kpis: R.kpis, semanal, diario: R.diario,
      desglose: { linea: lineas.map(({ r: _r, ...x }) => x), tienda: tiendas.map(({ r: _r, ...x }) => x) },
      detalle_tienda: { ...nodo('Total', R), hijos: lineas.sort((a, b) => b.valor - a.valor).map(x => nodo(x.nombre, x.r)) },
    }
  }
  function metricas(q: URLSearchParams) {
    const mes = q.get('mes') || F.meses[0], s = q.get('moneda') === 's'
    const c = resumir(F.series, mes, s)
    return {
      cadena: { wape: c.wape, sesgo: c.sesgo },
      lineas: F.lineas.map(l => ({ linea: l, ...(() => { const r = resumir(F.series.filter(x => x.l === l), mes, false); return { wape: r.wape, sesgo: r.sesgo } })() }))
        .filter(x => x.wape !== null),
    }
  }
  const motivo = (m: string) => (m.includes('e-commerce') ? 'Venta online' : m.includes('cierre') ? 'Cerrada' : 'Histórico insuficiente')
  function tiendas() {
    const iCorte = iDR.get(F.corte) ?? F.dr.length - 1
    return {
      pronosticadas: F.tiendas.map(t => {
        const fs = F.series.filter(x => x.t === t.codigo)
        const pron: Record<string, number> = {}
        F.fp.forEach((f, h) => { const k = f.slice(0, 7); pron[k] = (pron[k] ?? 0) + fs.reduce((a, x) => a + x.p[h], 0) })
        let u30 = 0
        for (let i = iCorte - 29; i <= iCorte; i++) u30 += fs.reduce((a, x) => a + x.r[i], 0)
        const pv = F.primera_venta[t.codigo] ?? null
        return {
          codigo: t.codigo, nombre: t.nombre, vende_desde: pv, venta_30d: u30, pron,
          estado: F.proy.some(p => p.cod === t.codigo) ? 'proyectada' : pv && pv > '2025-12-09' ? 'nueva' : 'historia',
          cierre: cierres.find(c => c.codigo === t.codigo)?.ultimo_dia ?? null,
        }
      }),
      no_entran: F.no_entran.map(t => ({ tienda: t.codigo, nombre: t.nombre, motivo: motivo(t.motivo) })),
      proyectadas: [], cierres,
    }
  }
  function resumen(q: URLSearchParams) {
    const mes = q.get('mes') || F.meses[0]
    const dias = diasDe(mes), sem: number[][] = []
    dias.forEach((x, d) => { if (!sem.length || new Date(x.key + 'T00:00:00Z').getUTCDay() === 1) sem.push([]); sem[sem.length - 1].push(d) })
    const mesCorto = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'set', 'oct', 'nov', 'dic'][Number(mes.slice(5)) - 1]
    const semanas = sem.map((w, j) => { const a = w[0] + 1, b = w[w.length - 1] + 1; return `Semana ${j + 1} (${a === b ? a : `${a}–${b}`} ${mesCorto})` })
    const filas = F.lineas.map(l => {
      const fs = F.series.filter(x => x.l === l)
      const v = (s: boolean, real: boolean) => {
        const { p, r } = sumar(fs, s)
        return sem.map(w => w.reduce((a, d) => { const x = dias[d]; if (x.cerr) return a; return a + (real ? (x.ir >= 0 ? r[x.ir] : 0) : (x.ip >= 0 ? p[x.ip] : 0)) }, 0))
      }
      return { linea: l, familia: '–', subfamilia: '–', personalidad: '–', pron: v(false, false), real: v(false, true), pron_s: v(true, false), real_s: v(true, true) }
    }).filter(f => f.pron.some(x => x) || f.real.some(x => x))
    return {
      proyectadas: F.proy.map(p => {
        const m = p.meses[mes] ?? { presupuesto: 0, participacion: 0, real_s: 0, real_u: 0, proyectado_s: 0, proyectado_u: 0 }
        return { codigo: p.cod, nombre: p.nombre, apertura: p.apertura, espejo: p.espejo.padStart(3, '0'), espejo_nombre: p.espejo_nombre, participacion: m.participacion, presupuesto: m.presupuesto, proyectado_u: m.proyectado_u, proyectado_s: m.proyectado_s, real_u: m.real_u, real_s: m.real_s }
      }),
      semanal: { semanas, filas },
    }
  }

  // ── HTTP ──
  const cookie = (req: IncomingMessage, k: string) => (req.headers.cookie ?? '').split(';').map(x => x.trim().split('=')).find(([a]) => a === k)?.[1]
  const json = (req: IncomingMessage, res: ServerResponse, cuerpo: unknown, estado = 200) => {
    const texto = JSON.stringify(cuerpo)
    if (estado === 200 && req.method === 'GET') {
      const etag = `"${version()}-${createHash('sha1').update(req.url ?? '').digest('hex').slice(0, 12)}"`
      res.setHeader('ETag', etag)
      res.setHeader('Cache-Control', 'private, max-age=300, must-revalidate')
      if (req.headers['if-none-match'] === etag) { res.statusCode = 304; res.end(); return }
    }
    res.statusCode = estado
    res.setHeader('Content-Type', 'application/json; charset=utf-8')
    res.end(texto)
  }
  const leer = (req: IncomingMessage) => new Promise<string>(ok => { let b = ''; req.on('data', c => { b += c }); req.on('end', () => ok(b)) })

  async function manejar(req: IncomingMessage, res: ServerResponse, sig: () => void) {
    const u = new URL(req.url ?? '/', 'http://local')
    if (!u.pathname.startsWith('/api/')) return sig()
    const ruta = u.pathname.slice(4), q = u.searchParams, metodo = req.method ?? 'GET'
    if (ruta === '/auth/login') {
      res.statusCode = 302
      res.setHeader('Set-Cookie', 'mock_sesion=1; Path=/; HttpOnly; SameSite=Lax')
      res.setHeader('Location', '/')
      return res.end()
    }
    if (!cookie(req, 'mock_sesion')) return json(req, res, { detalle: 'Inicia sesión para continuar.' }, 401)
    if (metodo !== 'GET' && req.headers['x-csrf-token'] !== CSRF) return json(req, res, { detalle: 'Solicitud no válida. Recarga la página.' }, 403)
    const admin = (process.env.MOCK_ROL ?? cookie(req, 'mock_rol') ?? 'admin') === 'admin'
    if (ruta.startsWith('/admin') && !admin) return json(req, res, { detalle: 'Sin permiso.' }, 403)
    if (ruta === '/auth/logout' && metodo === 'POST') { res.setHeader('Set-Cookie', 'mock_sesion=; Path=/; Max-Age=0'); return json(req, res, {}) }
    if (ruta === '/yo') return json(req, res, { correo: 'demo@sifrah.com', nombre: 'Cuenta de prueba', rol: admin ? 'admin' : 'usuario', csrf: CSRF })
    if (ruta === '/estado') return json(req, res, { ultimo_pronostico: ULTIMO_PRONOSTICO, venta_hasta: F.corte, actualizado_en: '2026-12-10T08:31:00', version: version() })
    if (ruta === '/catalogo') return json(req, res, { tiendas: F.tiendas, lineas: F.lineas, familias: [], subfamilias: [], personalidades: [], meses: F.meses })
    if (ruta === '/pronostico') return json(req, res, pronostico(q))
    if (ruta === '/metricas') return json(req, res, metricas(q))
    if (ruta === '/tiendas') return json(req, res, tiendas())
    if (ruta === '/resumen') return json(req, res, resumen(q))
    if (ruta === '/admin/tiendas' && metodo === 'GET')
      return json(req, res, { proyectadas: config, nuevas_detectadas: nuevas, elegibles_espejo: [...espejos].map(([codigo, nombre]) => ({ codigo, nombre })) })
    const mPut = ruta.match(/^\/admin\/tiendas\/(\w+)$/)
    if ((mPut && metodo === 'PUT') || (ruta === '/admin/tiendas' && metodo === 'POST')) {
      const b = JSON.parse(await leer(req) || '{}')
      if (b.apertura && b.cierre && b.cierre < b.apertura) return json(req, res, { detalle: 'El cierre no puede ser anterior a la apertura.' }, 422)
      const codigo = mPut ? mPut[1] : b.codigo
      let t = config.find(x => x.codigo === codigo)
      if (!t) {
        if (mPut) return json(req, res, { detalle: 'Tienda no encontrada.' }, 404)
        t = { codigo, nombre: b.nombre ?? codigo, espejo: null as unknown as string, apertura: '', cierre: null, montos: {} }
        config.push(t); nuevas = nuevas.filter(x => x.codigo !== codigo)
      }
      Object.assign(t, { espejo: b.espejo, montos: b.montos, apertura: b.apertura, cierre: b.cierre })
      return json(req, res, publicar(mPut ? 'Tienda proyectada' : 'Tienda nueva', `${codigo} · ${t.nombre}`))
    }
    if (ruta === '/admin/cierres' && metodo === 'POST') {
      const b = JSON.parse(await leer(req) || '{}')
      const nom = F.tiendas.find(t => t.codigo === b.codigo)?.nombre ?? b.codigo
      cierres.push({ codigo: b.codigo, nombre: nom, ultimo_dia: b.ultimo_dia, meses: {} })
      return json(req, res, publicar('Cierre', `${b.codigo} · último día ${b.ultimo_dia}`))
    }
    if (ruta === '/admin/plantilla' && metodo === 'GET') {
      res.setHeader('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
      res.setHeader('Content-Disposition', 'attachment; filename="plantilla_tiendas.xlsx"')
      return res.end('archivo de ejemplo del servidor simulado')
    }
    if (ruta === '/admin/plantilla' && metodo === 'POST') {
      await leer(req)
      if (q.get('confirmar') === '1') return json(req, res, publicar('Plantilla', '1 cambio'))
      const t = config[0]
      return json(req, res, { cambios: [{ codigo: t.codigo, nombre: t.nombre, campo: 'Monto enero 2027', antes: t.montos['2027-01'] ?? null, despues: 65000 }], errores: [] })
    }
    if (ruta === '/admin/cambios') return json(req, res, cambios)
    return json(req, res, { detalle: 'No encontrado.' }, 404)
  }

  const usar = (srv: { middlewares: { use: (f: (a: IncomingMessage, b: ServerResponse, c: () => void) => void) => void } }) =>
    { srv.middlewares.use((a, b, c) => { manejar(a, b, c).catch(e => { b.statusCode = 500; b.end(String(e)) }) }) }
  return { name: 'servidor-simulado', configureServer: usar, configurePreviewServer: usar }
}
