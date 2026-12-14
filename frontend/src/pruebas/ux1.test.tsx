// Pruebas de UX-1: menú de 3 opciones, pestañas con URL propia, cifras sin repetir y textos. Esperados escritos a mano.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App, { Ingreso } from '../App'
import { limpiarCache } from '../api/cliente'

vi.mock('../componentes/Grafico', () => ({ COLORES: {}, Grafico: () => null }))

const json = (cuerpo: unknown, estado = 200) => new Response(JSON.stringify(cuerpo), { status: estado, headers: { 'Content-Type': 'application/json' } })
const dia = (fecha: string, real: number | null, pron: number | null, ly: number | null) =>
  ({ fecha, cerrado: false, real, pron, ly, evento: null, stock_dia: false, stock: null, hoy: false })

// Forma de la API real; cifras inventadas y elegidas para que cada una sea distinta de las demás.
const PRON = {
  una_tienda: false,
  kpis: { real: 1111, pron: 2222, pron_mes: 3400, total: 3333, aa: 2777, var: 0.2002, wape: 0.1234, wape_semanal: 0.0987, avance: -0.0456, sesgo: 0,
    dias_real: 9, ly: 2777, variacion: 0.2002, dia_max: { fecha: '2026-12-24', valor: 444, real: false } },
  meses: [{ mes: '2026-12', real: 1111, pron: 2222, pron_mes: 3400, total: 3333, aa: 2777, var: 0.2002, wape: 0.1234, estado: 'en curso' }],
  semanal: [], diario: [], acumulado: [],
  mes_dias: [dia('2026-12-01', 1111, 1200, 900), dia('2026-12-24', null, 444, 500)],
  mes_semanas: [],
  desglose: { linea: [{ codigo: 'BIS', nombre: 'BISUTERIA', valor: 3333, ly: 2777 }] },
  detalle_tienda: { nombre: 'TOTAL', pron: 3400, real: 1111, total: 3333, ly: 2777, wape: 0.1234, hijos: [] },
}
const RESUMEN = {
  kpis: { proyectadas: 2, abiertas: 1, proyectado: 500, presupuesto: 90000, vs_presupuesto: -0.022, real: 120 },
  proyectadas: [{ codigo: 'N09', nombre: 'REAL PLAZA SULLANA', apertura: '2026-12-20', espejo: '22', espejo_nombre: 'PLAZA NORTE', fuente: 'proyectada',
    participacion: 0.01, presupuesto: 90000, proyectado: 500, vs_presupuesto: -0.022, real: 120, proyectado_u: 500, proyectado_s: 88000, real_u: 120, real_s: 3000 }],
  semanal: { semanas: ['30-nov', '07-dic'], total: [70, 30], total_mes: 100,
    filas: [{ linea: 'BISUTERIA', familia: 'ARETES', subfamilia: 'ARETES LARGOS', personalidad: 'MODA', valores: [70, 30], total: 100 }] },
}
const TIENDAS = {
  pronosticadas: [
    { codigo: '1', nombre: 'JOCKEY PLAZA', vende_desde: '2019-01-01', desde_inicio: true, venta_30d: 50, pron: { '2026-12': 300 }, pct: 0.6, estado: 'historia' },
    { codigo: '40', nombre: 'MALL AVENTURA', vende_desde: '2026-08-01', venta_30d: 20, pron: { '2026-12': 150 }, pct: 0.3, estado: 'nueva' },
    { codigo: 'N09', nombre: 'REAL PLAZA SULLANA', vende_desde: null, venta_30d: 0, pron: { '2026-12': 50 }, pct: 0.1, estado: 'proyectada' },
  ],
  no_entran: [{ tienda: '90', nombre: 'ALMACEN', motivo: 'sin venta en los últimos 90 días' }, { tienda: '91', nombre: 'OFICINA', motivo: 'sin venta en los últimos 90 días' }],
  proyectadas: [], cierres: [],
}

let pedidos: string[] = []
function servidor(rol: 'usuario' | 'admin' = 'usuario') {
  pedidos = []
  return vi.fn(async (u: RequestInfo | URL) => {
    const ruta = String(u)
    pedidos.push(ruta)
    if (ruta.startsWith('/api/yo')) return json({ correo: 'x@sifrah.com', nombre: 'Prueba', rol, csrf: 't' })
    if (ruta.startsWith('/api/estado')) return json({ ultimo_pronostico: '2026-12-10', venta_hasta: '2026-12-09', actualizado_en: '', version: 'v1' })
    if (ruta.startsWith('/api/catalogo')) return json({ tiendas: [{ codigo: '1', nombre: 'JOCKEY PLAZA' }], lineas: [{ codigo: 'BIS', nombre: 'BISUTERIA' }],
      familias: [], subfamilias: [], personalidades: [], meses: [{ k: '2026-12' }] })
    if (ruta.startsWith('/api/pronostico')) return json(PRON)
    if (ruta.startsWith('/api/resumen')) return json(RESUMEN)
    if (ruta.startsWith('/api/tiendas')) return json(TIENDAS)
    if (ruta.startsWith('/api/metricas')) return json({ cadena: { wape: 0.2, sesgo: 0.01 }, lineas: [] })
    return json({ detalle: 'no' }, 404)
  })
}
const ir = (hash: string) => { window.location.hash = hash; fireEvent(window, new HashChangeEvent('hashchange')) }
const veces = (txt: string) => document.body.textContent!.split(txt).length - 1

beforeEach(() => { limpiarCache(); vi.restoreAllMocks(); window.location.hash = '' })

describe('menú y pestañas', () => {
  it('usuario: menú Pronóstico, Tiendas, Métricas (sin contadores); admin además Administración', async () => {
    vi.stubGlobal('fetch', servidor())
    const { unmount } = render(<App />)
    const menu = await screen.findByRole('navigation', { name: 'Menú principal' })
    await screen.findByText('Día a día')
    expect(within(menu).getAllByRole('link').map(a => a.textContent?.trim())).toEqual(['✦ Pronóstico', '✦ Tiendas', '✦ Métricas'])
    unmount()
    vi.stubGlobal('fetch', servidor('admin'))
    render(<App />)
    const menuA = await screen.findByRole('navigation', { name: 'Menú principal' })
    await waitFor(() => expect(within(menuA).getAllByRole('link')).toHaveLength(4))
    expect(within(menuA).getAllByRole('link')[3].textContent).toContain('Administración')
  })
  it('Pronóstico: 4 pestañas con URL propia; los filtros quedan sobre las pestañas y siguen elegidos al cambiar de pestaña', async () => {
    vi.stubGlobal('fetch', servidor())
    render(<App />)
    const nav = await screen.findByRole('navigation', { name: 'Secciones · Pronóstico' })
    const pest = within(nav).getAllByRole('link')
    expect(pest.map(a => [a.textContent, a.getAttribute('href')])).toEqual([
      ['Mes', '#pronostico/mes'], ['Desglose', '#pronostico/desglose'], ['Detalle', '#pronostico/detalle'], ['Semanas', '#pronostico/semanas']])
    expect(pest[0]).toHaveAttribute('aria-current', 'page')
    const filtros = document.getElementById('panel-filtros')!
    expect(filtros.compareDocumentPosition(nav) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Línea'), { target: { value: 'BIS' } })
    expect(screen.getByRole('button', { name: 'Filtros (1)' })).toBeInTheDocument()
    ir('#pronostico/detalle')
    await screen.findByRole('region', { name: 'Detalle' })
    expect(within(nav).getByRole('link', { name: 'Detalle' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByLabelText('Línea')).toHaveValue('BIS')
    await waitFor(() => expect(pedidos.some(p => p.includes('linea=BIS'))).toBe(true))
  })
  it('Semanas: «Resumen por semana» con «Descargar Excel» (sin CSV); Línea y Total en las dos primeras columnas en celular', async () => {
    vi.stubGlobal('fetch', servidor())
    const crear = vi.fn(() => 'blob:x')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: crear, revokeObjectURL: vi.fn() }))
    window.location.hash = '#pronostico/semanas'
    render(<App />)
    const tabla = await screen.findByRole('region', { name: 'Resumen por semana' })
    expect(screen.queryByText(/Descargar CSV/)).toBeNull()
    const cab = [...tabla.querySelectorAll('thead th')]
    expect(cab.slice(0, 2).map(th => th.textContent)).toEqual(['Línea', 'Total'])
    expect(cab[1]).toHaveClass('solo-cel')
    const fila = [...tabla.querySelectorAll('tbody tr')][1]
    expect(fila.querySelector('td')!.textContent).toBe('BisuteriaAretes · Aretes Largos · Moda')
    expect(fila.querySelectorAll('td')[1].textContent).toBe('100')
    fireEvent.click(screen.getByRole('button', { name: /Descargar Excel/ }))
    expect(crear).toHaveBeenCalledTimes(1)
    expect(screen.getAllByRole('button', { name: /Descargar Excel/ })).toHaveLength(1)   // el Excel del pronóstico no se muestra aquí
  })
  it('Semanas usa los filtros: /api/resumen lleva la línea elegida y no hay aviso de «toda la cadena» (UX-2)', async () => {
    vi.stubGlobal('fetch', servidor())
    window.location.hash = '#pronostico/semanas'
    render(<App />)
    await screen.findByRole('region', { name: 'Resumen por semana' })
    fireEvent.change(screen.getAllByLabelText('Línea')[0], { target: { value: 'BIS' } })
    await waitFor(() => expect(pedidos.some(p => p.startsWith('/api/resumen') && p.includes('linea=BIS'))).toBe(true))
    expect(screen.queryByText(/no usa los filtros/)).toBeNull()
  })
  it('Tiendas: 3 pestañas; el enlace antiguo #resumen abre «Nuevas»', async () => {
    vi.stubGlobal('fetch', servidor())
    window.location.hash = '#resumen'
    render(<App />)
    const nav = await screen.findByRole('navigation', { name: 'Secciones · Tiendas' })
    expect(within(nav).getAllByRole('link').map(a => a.getAttribute('href'))).toEqual(['#tiendas/pronostico', '#tiendas/nuevas', '#tiendas/cierres'])
    expect(within(nav).getByRole('link', { name: 'Nuevas' })).toHaveAttribute('aria-current', 'page')
    expect(await screen.findByText('Presupuesto de diciembre 2026 (S/)')).toBeInTheDocument()
    expect(screen.getByText('S/ 90,000', { selector: '.kpi-v' })).toBeInTheDocument()
    expect(screen.getByText('Proyectado -2.2% vs presupuesto')).toBeInTheDocument()
    expect(screen.queryByText('Resumen por semana')).toBeNull()
  })
})

describe('Pronóstico › Mes: cada cifra una sola vez', () => {
  it('total, variación y WAPE una vez; 4 cifras; sin textos que repiten colores ni el botón', async () => {
    vi.stubGlobal('fetch', servidor())
    render(<App />)
    await screen.findByText('Día a día')
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Pronóstico')
    expect(veces('3,333 u')).toBe(1)          // total del mes: solo en la tarjeta
    expect(veces('+20.0%')).toBe(1)           // variación vs año anterior
    expect(veces('12.3%')).toBe(1)            // WAPE diario: solo en la tarjeta del mes
    expect(veces('WAPE')).toBe(2)             // WAPE de la tarjeta + WAPE semanal del total (cifras distintas)
    expect(veces('WAPE sem. 9.9%')).toBe(1)
    expect([...document.querySelectorAll('.kpi-t')].map(x => x.textContent)).toEqual(
      ['Real a la fecha', 'Año anterior', 'Real vs pronóstico a la fecha', 'Día más alto del mes'])
    expect(screen.getByText('2,222 u por venir')).toBeInTheDocument()
    for (const t of ['Real + pronóstico de', 'Pronóstico de unidades', 'Real en azul', 'Semanas de lunes a domingo', 'Cierre estimado',
      'verde ≤ 25%', 'Var. vs año anterior', '¿De dónde sale el mes?']) expect(document.body.textContent).not.toContain(t)
  })
})

describe('Tiendas › En el pronóstico', () => {
  it('etiquetas solo Nueva (con fecha) y Proyectada; sin columnas «Vende desde» ni «Estado»; fuera del pronóstico plegado y sin columna Motivo repetida', async () => {
    vi.stubGlobal('fetch', servidor())
    window.location.hash = '#tiendas/pronostico'
    render(<App />)
    const tabla = await screen.findByRole('region', { name: 'Tiendas en el pronóstico' })
    const cab = [...tabla.querySelectorAll('thead th')].map(th => th.textContent)
    expect(cab).not.toContain('Vende desde')
    expect(cab).not.toContain('Estado')
    expect(tabla.textContent).toContain('Nueva · desde 01-08-2026')
    expect(tabla.textContent).toContain('Proyectada')
    expect(tabla.textContent).not.toContain('Con historia')
    const plegado = screen.getByText('Fuera del pronóstico (2)').closest('details')!
    expect(plegado).not.toHaveAttribute('open')
    expect(within(plegado).getByText('Sin venta en los últimos 90 días')).toBeInTheDocument()
    expect([...plegado.querySelectorAll('thead th')].map(th => th.textContent)).toEqual(['Tienda'])
  })
})

describe('cabecera, ingreso y métricas', () => {
  it('cabecera con último pronóstico y venta al; métricas con «WAPE de la cadena» y la escala de colores', async () => {
    vi.stubGlobal('fetch', servidor())
    window.location.hash = '#metricas'
    render(<App />)
    expect(await screen.findByText('Último pronóstico: 10-12-2026 · Venta al 09-12-2026')).toBeInTheDocument()
    expect(await screen.findByText('WAPE de la cadena')).toBeInTheDocument()
    expect(screen.getByText('WAPE: verde ≤ 25%, ámbar ≤ 35%, rojo > 35%.')).toBeInTheDocument()
  })
  it('ingreso sin la nota de acceso', () => {
    render(<Ingreso />)
    expect(screen.getByRole('link', { name: 'Ingresar con Microsoft' })).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('Acceso con la cuenta de Sifrah')
  })
})
