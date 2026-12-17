// Pruebas de componentes. Los esperados se escriben a mano (no se calculan con el código probado).
import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { enviar, fijarCsrf, limpiarCache, obtener } from '../api/cliente'
import { Contexto, type Ctx } from '../contexto'
import { num, pct, soles, fecha } from '../formato'
import { FormTienda } from '../vistas/admin/Admin'

vi.mock('../componentes/Grafico', () => ({ COLORES: {}, Grafico: () => null }))

const json = (cuerpo: unknown, estado = 200) => new Response(JSON.stringify(cuerpo), { status: estado, headers: { 'Content-Type': 'application/json' } })

// Forma de las respuestas copiada de la API real (app/api/vistas.py), recortada a lo mínimo.
const SALIDA = 'https://login.microsoftonline.com/inquilino/oauth2/v2.0/logout?post_logout_redirect_uri=x'
const dia = (fecha: string, real: number | null, pron: number | null, ly: number | null) =>
  ({ fecha, cerrado: false, real, pron, ly, evento: null, stock_dia: false, stock: null, hoy: false })
const PRON = {
  una_tienda: false,
  kpis: { real: 10, pron: 20, pron_mes: 32, total: 30, aa: 25, var: 0.2, wape: 0.1, wape_semanal: 0.1, avance: -0.1, sesgo: 0.1,
    dias_real: 1, ly: 25, variacion: 0.2, dia_max: { fecha: '2026-12-02', valor: 20, real: false } },
  semanal: [{ semana: '01-dic-26', real: 10, pron: 20, ly: 25 }],
  diario: [{ ...dia('2026-12-01', 10, 12, 11), wape: null }, { ...dia('2026-12-02', null, 20, 14), wape: null }],
  acumulado: [{ fecha: '2026-12-01', pron_mes: 12, ly: 11, real: 10, proyeccion: null }, { fecha: '2026-12-02', pron_mes: 32, ly: 25, real: null, proyeccion: 30 }],
  mes_dias: [dia('2026-12-01', 10, 12, 11), dia('2026-12-02', null, 20, 14)],
  mes_semanas: [],
  desglose: { linea: [{ id: 'BISUTERIA', codigo: 'BISUTERIA', nombre: 'Bisuteria', valor: 30, aa: 25, ly: 25, var: 0.2, pct: 1 }] },
  detalle_tienda: null,
}

function servidor(rol: 'admin' | 'usuario', sesion = true) {
  return vi.fn(async (u: RequestInfo | URL, init?: RequestInit) => {
    const ruta = String(u)
    if (!sesion) return json({ detalle: 'Inicia sesión.' }, 401)
    if (ruta.startsWith('/api/yo')) return json({ correo: 'x@sifrah.com', nombre: 'Prueba', rol, csrf: 'tok-123' })
    if (ruta === '/api/auth/logout' && init?.method === 'POST') return json({ salida: SALIDA })
    if (ruta.startsWith('/api/estado')) return json({ ultimo_pronostico: '2026-12-10', venta_hasta: '2026-12-09', actualizado_en: '', version: 'v1' })
    if (ruta.startsWith('/api/catalogo')) return json({ tiendas: [], lineas: [], familias: [], subfamilias: [], personalidades: [], meses: [{ k: '2026-12', mes: '2026-12', etiqueta: 'dic-2026' }] })
    if (ruta.startsWith('/api/pronostico')) return json(PRON)
    return json({ detalle: 'no' }, 404)
  })
}

beforeEach(() => { limpiarCache(); vi.restoreAllMocks(); window.location.hash = '' })

describe('menú según rol', () => {
  it('oculta Administración a un usuario', async () => {
    vi.stubGlobal('fetch', servidor('usuario'))
    render(<App />)
    expect(await screen.findByText('Último pronóstico: 10-12-2026 · Venta al 09-12-2026')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Métricas/ })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Administración/ })).toBeNull()
  })
  it('muestra Administración a un admin', async () => {
    vi.stubGlobal('fetch', servidor('admin'))
    render(<App />)
    expect(await screen.findByRole('link', { name: /Administración/ })).toBeInTheDocument()
  })
  it('sin sesión (401) muestra el ingreso sin mensaje de error', async () => {
    vi.stubGlobal('fetch', servidor('usuario', false))
    render(<App />)
    expect(await screen.findByRole('link', { name: 'Ingresar con Microsoft' })).toHaveAttribute('href', '/api/auth/login')
    expect(screen.queryByRole('alert')).toBeNull()
  })
})

describe('pronóstico con la forma real de la API', () => {
  it.each([1234, 0, null])('muestra solo la factura distinta de cero debajo del real (%s)', async factura => {
    const base = servidor('usuario')
    vi.stubGlobal('fetch', vi.fn(async (u: RequestInfo | URL, i?: RequestInit) =>
      String(u).startsWith('/api/pronostico')
        ? json({ ...PRON, kpis: { ...PRON.kpis, real_factura: factura } }) : base(u, i)))
    render(<App />)
    const kpi = (await screen.findByText('Real a la fecha')).parentElement!
    expect(kpi).toHaveTextContent('10 u')
    expect(kpi).toHaveTextContent('20 u por venir')
    if (!factura) {
      expect(kpi).not.toHaveTextContent('sin considerar factura')
      return
    }
    expect(kpi).toHaveTextContent('(sin considerar factura +1,234 u)')
    fireEvent.click(screen.getByText('Soles (S/)'))
    expect(await screen.findByText('(sin considerar factura +S/ 1,234)')).toBeInTheDocument()
  })
  it('tabla día a día con los días del mes; sin WAPE por día no hay columna ni «null» ni «NaN»', async () => {
    vi.stubGlobal('fetch', servidor('usuario'))
    render(<App />)
    const tabla = await screen.findByRole('region', { name: 'Día a día' })
    const cabeceras = [...tabla.querySelectorAll('thead th')].map(th => th.textContent)
    expect(cabeceras).toEqual(['Día', 'Real', 'Pronóstico', 'Stock (u)', 'Evento'])
    expect(tabla.querySelectorAll('tbody tr')).toHaveLength(2)
    expect(tabla.querySelector('tbody tr')?.textContent).toContain('10')
    expect(document.body.textContent).not.toMatch(/null|NaN|undefined/)
  })
  it('columna Stock (u) como el tablero anterior: stock del día, «–» sin foto, vacío sin foto posible; no muestra año anterior', async () => {
    const mes_dias = [
      { ...dia('2026-12-01', 10, 12, 777), stock_dia: true, stock: 1234 },
      { ...dia('2026-12-02', null, 20, 888), stock_dia: true, stock: null },
      { ...dia('2026-12-03', null, 21, 999), stock_dia: false, stock: null },
      { ...dia('2026-12-25', null, null, null), cerrado: true, stock_dia: true, stock: 55 },
    ]
    const base = servidor('usuario')
    vi.stubGlobal('fetch', vi.fn(async (u: RequestInfo | URL, i?: RequestInit) =>
      String(u).startsWith('/api/pronostico') ? json({ ...PRON, mes_dias }) : base(u, i)))
    render(<App />)
    const tabla = await screen.findByRole('region', { name: 'Día a día' })
    const filas = [...tabla.querySelectorAll('tbody tr')]
    const celdaStock = (tr: Element) => [...tr.children].map(td => td.textContent)
    expect(celdaStock(filas[0])[3]).toBe('1,234')
    expect(celdaStock(filas[1])[3]).toBe('–')
    expect(celdaStock(filas[2])[3]).toBe('')
    expect(celdaStock(filas[3])).toEqual(['25 vie', 'Tiendas cerradas', '55', ''])
    for (const v of ['777', '888', '999']) expect(tabla.textContent).not.toContain(v)
    expect(tabla.querySelector('tfoot')?.textContent).not.toContain('25')   // total del año anterior (kpis.ly = 25) ya no va
  })
})

describe('CSRF y sesión', () => {
  it('POST, PUT y DELETE llevan X-CSRF-Token y credentials same-origin', async () => {
    const f = vi.fn(async () => json({ version: 'v2' }))
    vi.stubGlobal('fetch', f)
    fijarCsrf('tok-abc')
    for (const m of ['POST', 'PUT', 'DELETE'] as const) await enviar(m, '/api/admin/cierres', { codigo: '002' })
    expect(f).toHaveBeenCalledTimes(3)
    for (const [, init] of f.mock.calls as unknown as [string, RequestInit][]) {
      expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok-abc')
      expect(init.credentials).toBe('same-origin')
    }
  })
  it('Salir hace POST /api/auth/logout con el token de /api/yo y navega a la salida de Microsoft', async () => {
    const f = servidor('usuario')
    vi.stubGlobal('fetch', f)
    const ir = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign: ir, hash: '' })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Salir' }))
    await waitFor(() => expect(f.mock.calls.some(c => String(c[0]) === '/api/auth/logout')).toBe(true))
    const [, init] = f.mock.calls.find(c => String(c[0]) === '/api/auth/logout') as unknown as [string, RequestInit]
    expect(init.method).toBe('POST')
    expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok-123')
    expect(await screen.findByRole('link', { name: 'Ingresar con Microsoft' })).toBeInTheDocument()
    expect(ir).toHaveBeenCalledWith(SALIDA)
    vi.unstubAllGlobals()
  })
})

describe('caché del cliente', () => {
  it('un solo pedido por URL y respuesta guardada en memoria', async () => {
    const f = vi.fn(async () => json({ a: 1 }))
    vi.stubGlobal('fetch', f)
    const [a, b] = await Promise.all([obtener('/api/x'), obtener('/api/x')])
    await obtener('/api/x')
    expect(a).toEqual({ a: 1 }); expect(b).toEqual({ a: 1 })
    expect(f).toHaveBeenCalledTimes(1)
  })
  it('cancela el pedido anterior de la misma clave', async () => {
    const señales: AbortSignal[] = []
    vi.stubGlobal('fetch', vi.fn((_u: string, init: RequestInit) => { señales.push(init.signal!); return new Promise(() => {}) }))
    obtener('/api/pronostico?mes=2026-11', 'pron').catch(() => {})
    obtener('/api/pronostico?mes=2026-12', 'pron').catch(() => {})
    expect(señales[0].aborted).toBe(true)
    expect(señales[1].aborted).toBe(false)
  })
})

describe('formulario de tienda', () => {
  const ctx = { meses: ['2026-12', '2027-01'] } as unknown as Ctx
  const inicial = { codigo: '116', nombre: 'QHATU PLAZA', espejo: '022', montos: { '2026-12': 150000, '2027-01': 60000 }, apertura: '2026-10-27', cierre: null }
  const montar = () => render(
    <Contexto.Provider value={ctx}>
      <FormTienda inicial={inicial} nueva={false} elegibles={[{ codigo: '022', nombre: 'REAL PLAZA PURUCHUCO' }]} onCancelar={() => {}} onListo={() => {}} />
    </Contexto.Provider>)

  it('cierre anterior a la apertura → error en pantalla y no se envía nada', async () => {
    const f = vi.fn(); vi.stubGlobal('fetch', f)
    montar()
    fireEvent.change(screen.getByLabelText('Cierre'), { target: { value: '2026-10-01' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    expect(await screen.findByText('El cierre no puede ser anterior a la apertura.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirmar' })).toBeNull()
    expect(f).not.toHaveBeenCalled()
  })
  it('datos válidos → pide confirmación y luego hace PUT con CSRF', async () => {
    const f = vi.fn(async () => json({ version: 'v9' })); vi.stubGlobal('fetch', f)
    fijarCsrf('tok-x')
    montar()
    fireEvent.change(screen.getByLabelText('Cierre'), { target: { value: '2027-01-31' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(f).toHaveBeenCalledTimes(1))
    const [u, init] = f.mock.calls[0] as unknown as [string, RequestInit]
    expect(u).toBe('/api/admin/tiendas/116')
    expect(init.method).toBe('PUT')
    expect(JSON.parse(init.body as string)).toEqual({ espejo: '022', montos: { '2026-12': 150000, '2027-01': 60000 }, apertura: '2026-10-27', cierre: '2027-01-31' })
  })
})

describe('formato de cifras', () => {
  it('miles con coma, soles con S/, porcentajes y fechas', () => {
    expect(num(1234567.4)).toBe('1,234,567')
    expect(num(999.5)).toBe('1,000')
    expect(num(-12345)).toBe('-12,345')
    expect(num(null)).toBe('–')
    expect(soles(19976000)).toBe('S/ 19,976,000')
    expect(pct(0.1234)).toBe('+12.3%')
    expect(pct(-0.05)).toBe('-5.0%')
    expect(fecha('2026-12-09')).toBe('09-12-2026')
  })
})
