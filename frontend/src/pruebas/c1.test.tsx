// Pruebas de C1: tarjetas por mes, Excel (contenido = lo visible), Cierres de tienda, contadores del menú y detalle por tienda.
// Los esperados se escriben a mano a partir de los datos de la prueba (no se calculan con el código probado).
import { render, screen, waitFor, fireEvent, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { limpiarCache } from '../api/cliente'
import { crc32, xlsx } from '../componentes/excel'
import { hojasPronostico, nombreArchivo, type PronApi } from '../componentes/excelPronostico'

vi.mock('../componentes/Grafico', () => ({ COLORES: {}, Grafico: () => null }))

const json = (cuerpo: unknown, estado = 200) => new Response(JSON.stringify(cuerpo), { status: estado, headers: { 'Content-Type': 'application/json' } })
const dia = (fecha: string, real: number | null, pron: number | null, ly: number | null, evento: string | null = null, cerrado = false) =>
  ({ fecha, cerrado, real, pron, ly, evento, stock_dia: false, stock: null, hoy: false })
const mesR = (mes: string, real: number, pron: number, total: number, aa: number | null, v: number | null, wape: number | null, estado: string) =>
  ({ mes, real, pron, pron_mes: pron, total, aa, var: v, wape, wape_semanal: wape, avance: null, sesgo: null, dias_real: 0, max: 0, max_fecha: null, max_es_real: null, estado })

// Forma de la API real (calculos.pronostico); cifras inventadas para la prueba.
function pron(moneda: 'u' | 's', unaTienda = false) {
  const f = moneda === 's' ? 10 : 1
  return {
    una_tienda: unaTienda,
    kpis: { real: 100 * f, pron: 50 * f, pron_mes: 160 * f, total: 150 * f, aa: 120 * f, var: 0.25, wape: 0.12, wape_semanal: 0.1, avance: -0.05,
      sesgo: 0, dias_real: 9, ly: 120 * f, variacion: 0.25, dia_max: { fecha: '2026-12-24', valor: 40 * f, real: false } },
    meses: [
      mesR('2026-11', 900 * f, 0, 900 * f, 1000 * f, -0.1, 0.2, 'cerrado'),
      mesR('2026-12', 100 * f, 50 * f, 150 * f, 120 * f, 0.25, 0.12, 'en curso'),
      mesR('2027-01', 0, 80 * f, 80 * f, 80 * f, -0.0001, null, 'proyectado'),
    ],
    semanal: [], diario: [], acumulado: [],
    mes_dias: [dia('2026-12-24', 30 * f, 32 * f, 25 * f, 'Campaña Navidad'), dia('2026-12-25', null, null, null, null, true)],
    mes_semanas: [],
    desglose: { linea: [
      { codigo: 'BIS', nombre: 'BISUTERIA', valor: 120 * f, ly: 100 * f },
      { codigo: 'CAR', nombre: 'CARTERAS', valor: 30 * f, ly: 20 * f },
      { codigo: 'CAL', nombre: 'CALZADO', valor: 0, ly: 0 },          // sin datos: no se muestra
    ] },
    detalle_tienda: {
      nombre: 'TOTAL', pron: 50 * f, real: 100 * f, total: 150 * f, ly: 120 * f, wape: 0.1,
      hijos: [
        { nombre: 'BISUTERIA', pron: 40 * f, real: 80 * f, total: 120 * f, ly: 100 * f, wape: 0.1,
          hijos: [{ nombre: 'ARETES', pron: 40 * f, real: 80 * f, total: 120 * f, ly: 100 * f, wape: 0.1,
            hijos: [{ nombre: 'ARETES LARGOS', pron: 40 * f, real: 80 * f, total: 120 * f, ly: 100 * f, wape: 0.1 }] }] },
        { nombre: 'CALZADO', pron: 0, real: null, total: 0, ly: null, wape: null, hijos: [] },   // vacía: se oculta
        { nombre: 'CARTERAS', pron: 10 * f, real: 20 * f, total: 30 * f, ly: 20 * f, wape: 0.3 },
      ],
    },
  }
}

const TIENDAS = {
  pronosticadas: [{ codigo: '1' }, { codigo: '2' }, { codigo: '3' }], no_entran: [], proyectadas: [{ codigo: 'N09' }],
  cierres: [
    { codigo: '7', nombre: 'JOCKEY PLAZA', ultimo_dia: '2026-12-31', desde: '2027-01-01', nota: null,
      meses: { '2026-12': { u: 0, s: 0 }, '2027-01': { u: 1200, s: 30000.4 } } },
    { codigo: '15', nombre: 'MEGA PLAZA', ultimo_dia: '2026-12-15', desde: '2026-12-16', nota: 'Remodelación',
      meses: { '2026-12': { u: 300, s: 7000 }, '2027-01': { u: 800, s: 20000 } } },
  ],
}

let pedidos: string[] = []
function servidor(opts: { unaTienda?: boolean } = {}) {
  pedidos = []
  return vi.fn(async (u: RequestInfo | URL) => {
    const ruta = String(u)
    pedidos.push(ruta)
    if (ruta.startsWith('/api/yo')) return json({ correo: 'x@sifrah.com', nombre: 'Prueba', rol: 'usuario', csrf: 't' })
    if (ruta.startsWith('/api/estado')) return json({ ultimo_pronostico: '2026-12-10', venta_hasta: '2026-12-09', actualizado_en: '', version: 'v1' })
    if (ruta.startsWith('/api/catalogo')) return json({
      tiendas: [{ codigo: '7', nombre: 'JOCKEY PLAZA' }, { codigo: '15', nombre: 'MEGA PLAZA' }, { codigo: '22', nombre: 'PLAZA NORTE' }],
      lineas: [], familias: [], subfamilias: [], personalidades: [],
      meses: [{ k: '2026-11' }, { k: '2026-12' }, { k: '2027-01' }],
    })
    if (ruta.startsWith('/api/pronostico')) return json(pron(ruta.includes('moneda=s') ? 's' : 'u', opts.unaTienda))
    if (ruta.startsWith('/api/tiendas')) return json(TIENDAS)
    return json({ detalle: 'no' }, 404)
  })
}

beforeEach(() => { limpiarCache(); vi.restoreAllMocks(); window.location.hash = '' })

describe('tarjetas por mes', () => {
  it('muestran mes, estado, total con «u», variación vs el mismo mes del año anterior y WAPE; clic cambia el mes', async () => {
    vi.stubGlobal('fetch', servidor())
    render(<App />)
    const grupo = await screen.findByRole('group', { name: 'Meses' })
    await waitFor(() => expect(within(grupo).getAllByRole('button')[1]).toHaveAttribute('aria-pressed', 'true'))   // mes de la venta más reciente
    const tarjetas = within(screen.getByRole('group', { name: 'Meses' })).getAllByRole('button')
    expect(tarjetas).toHaveLength(3)
    expect(tarjetas[1].textContent).toContain('Diciembre 2026')
    expect(tarjetas[1].textContent).toContain('en curso')
    expect(tarjetas[1].textContent).toContain('150 u')
    expect(tarjetas[1].textContent).toContain('+25.0% vs dic 2025')
    expect(tarjetas[1].textContent).toContain('WAPE 12.0%')
    expect(tarjetas[0].textContent).toContain('cerrado')
    expect(tarjetas[0].textContent).toContain('-10.0% vs nov 2025')
    expect(tarjetas[2].textContent).toContain('proyectado')
    expect(tarjetas[2].textContent).toContain('0.0% vs ene 2026')       // -0.01 % se muestra «0.0%», sin signo
    expect(tarjetas[2].textContent).not.toContain('WAPE')
    fireEvent.click(tarjetas[2])
    await waitFor(() => expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('mes=2027-01'))).toBe(true))
  })
  it('con una sola tienda (stock por tienda) no muestran WAPE', async () => {
    vi.stubGlobal('fetch', servidor({ unaTienda: true }))
    render(<App />)
    const grupo = await screen.findByRole('group', { name: 'Meses' })
    expect(grupo.textContent).not.toContain('WAPE')
  })
})

describe('vista Pronóstico', () => {
  it('pestaña Mes: «Día a día» sin repetir el mes; gráfico sin título que repita el botón; Calzado sin datos no aparece en el desglose', async () => {
    vi.stubGlobal('fetch', servidor())
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Día a día' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Unidades por semana' })).toBeNull()
    expect(screen.getAllByText('Por semana')).toHaveLength(1)            // solo el botón
    expect(screen.getByRole('group', { name: 'Rango del gráfico' }).textContent).toBe('6 meses12 mesesTodo')
    window.location.hash = '#pronostico/desglose'
    fireEvent(window, new HashChangeEvent('hashchange'))
    const des = await screen.findByRole('region', { name: 'Desglose' })
    expect(des.textContent).toContain('Bisuteria')
    expect(des.textContent).not.toContain('Calzado')
    expect(screen.getByLabelText('Agrupar por')).toBeVisible()
    expect(screen.getByText('Toca una fila para filtrar')).toBeInTheDocument()
  })
  it('detalle: oculta la fila vacía, «Abrir todo» abre línea, familia y subfamilia; un solo control de tienda (con búsqueda) elige la tienda', async () => {
    vi.stubGlobal('fetch', servidor())
    window.location.hash = '#pronostico/detalle'
    render(<App />)
    const det = await screen.findByRole('region', { name: 'Detalle' })
    expect(det.textContent).toContain('Total de todas las tiendas')
    expect(det.textContent).not.toContain('Calzado')
    expect(det.textContent).not.toContain('Aretes Largos')
    expect([...det.querySelectorAll('thead th')].map(th => th.textContent)).toEqual(['Línea / familia / subfamilia / personalidad',
      'Real + pronóstico', 'Vs año anterior', 'Real a la fecha', 'Pronóstico del mes', 'Año anterior', 'WAPE'])
    expect(document.body.textContent).not.toContain('Cierre estimado')
    expect(document.body.textContent).not.toContain('Diciembre 2026 · Todas las tiendas')
    fireEvent.click(screen.getByRole('button', { name: 'Abrir todo' }))
    expect(det.textContent).toContain('Aretes Largos')
    fireEvent.click(screen.getByRole('button', { name: 'Cerrar todo' }))
    expect(det.textContent).not.toContain('Aretes')
    expect(screen.getAllByLabelText('Tienda')).toHaveLength(1)
    fireEvent.change(screen.getByLabelText('Tienda'), { target: { value: 'megá' } })
    await waitFor(() => expect(pedidos.some(p => p.includes('tienda=15') && p.includes('detalle_tienda=15'))).toBe(true))
  })
})

describe('Excel', () => {
  const du = pron('u') as unknown as PronApi, ds = pron('s') as unknown as PronApi
  const ctx = { filtros: [['Tienda', 'Todas las tiendas'], ['Línea', 'Todas']] as [string, string][], dim: 'linea' as const,
    datosAl: '09-12-2026', ultimoPron: '10-12-2026', moneda: 'u' as const, tiendaDetalle: 'Todas las tiendas' }
  const hojas = hojasPronostico(du, ds, ctx)

  it('hojas y filas = lo que muestra la vista, en unidades y soles', () => {
    expect(hojas.map(h => h.nombre)).toEqual(['Meses', 'Día a día', 'Desglose', 'Detalle', 'Filtros'])
    expect(hojas[0].filas[2]).toEqual(['Diciembre 2026', 'en curso', 100, 50, 150, 120, 0.25, 0.12, 1000, 500, 1500, 1200, 0.25])
    expect(hojas[1].filas.slice(1)).toEqual([
      ['2026-12-24', 'jueves', 30, 32, 25, 300, 320, 250, 'Campaña Navidad'],
      ['2026-12-25', 'viernes', null, null, null, null, null, null, 'Tiendas cerradas'],
    ])
    expect(hojas[2].filas.slice(1)).toEqual([
      ['Bisuteria', 120, 1200, 0.8, 100, expect.closeTo(0.2, 12)],
      ['Carteras', 30, 300, 0.2, 20, expect.closeTo(0.5, 12)],
    ])
    expect(hojas[3].filas.map(f => f[1])).toEqual(['Nombre', 'Todas las tiendas', 'Bisuteria', 'Aretes', 'Aretes Largos', 'Carteras'])
    expect(hojas[4].filas).toContainEqual(['Datos reales al', '09-12-2026'])
  })
  it('una sola tienda: sin WAPE en el Excel (como en pantalla)', () => {
    const h = hojasPronostico(pron('u', true) as unknown as PronApi, ds, ctx)
    expect(h[0].filas[2][7]).toBeNull()
  })
  it('xlsx: zip válido con las hojas y los textos', () => {
    expect(crc32(new TextEncoder().encode('123456789'))).toBe(0xCBF43926)
    const b = xlsx(hojas)
    expect([b[0], b[1], b[2], b[3]]).toEqual([0x50, 0x4b, 0x03, 0x04])
    const txt = new TextDecoder().decode(b)
    expect(txt).toContain('xl/worksheets/sheet5.xml')
    expect(txt).toContain('<sheet name="Día a día"')
    expect(txt).toContain('Campaña Navidad')
    expect(txt).toContain('<v>0.25</v>')
  })
  it('nombre del archivo con los filtros elegidos', () => {
    expect(nombreArchivo(['001 · Jockey Plaza', 'Bisutería'], new Date(2026, 11, 11))).toBe('pronostico_001-jockey-plaza_bisuteria_2026-12-11.xlsx')
    expect(nombreArchivo([], new Date(2026, 0, 5))).toBe('pronostico_todas-las-tiendas_2026-01-05.xlsx')
  })
  it('el botón pide la otra moneda y descarga un .xlsx', async () => {
    vi.stubGlobal('fetch', servidor())
    const crear = vi.fn(() => 'blob:x')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: crear, revokeObjectURL: vi.fn() }))
    render(<App />)
    const boton = await screen.findByRole('button', { name: /Descargar Excel/ })
    await waitFor(() => expect(boton).toBeEnabled())
    fireEvent.click(boton)
    await waitFor(() => expect(crear).toHaveBeenCalledTimes(1))
    expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('moneda=s'))).toBe(true)
  })
})

describe('Tiendas › Cierres', () => {
  it('menú sin contadores; enlace antiguo #cierres abre la pestaña; tienda, último día y lo que deja de sumar (sin meses en 0)', async () => {
    vi.stubGlobal('fetch', servidor())
    window.location.hash = '#cierres'
    render(<App />)
    const tabla = await screen.findByRole('region', { name: 'Cierres' })
    expect(screen.getByRole('heading', { level: 1, name: 'Tiendas' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Cierres' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: /Tiendas/ }).textContent).not.toMatch(/\d/)
    expect(screen.getByText('Desde el día siguiente, su pronóstico es 0.')).toBeInTheDocument()
    const cab = [...tabla.querySelectorAll('thead th')].map(th => th.textContent)
    expect(cab).toEqual(['Tienda', 'Último día', 'Deja de sumar · Diciembre 2026', 'Deja de sumar · Enero 2027'])   // noviembre: todo 0
    const filas = [...tabla.querySelectorAll('tbody tr')].map(tr => [...tr.querySelectorAll('td')].map(td => td.textContent))
    expect(filas[0]).toEqual(['007Jockey Plaza', '31-12-2026', '0', '1,200'])
    expect(filas[1]).toEqual(['015Mega Plaza', '15-12-2026', '300', '800'])
    const tot = [...tabla.querySelectorAll('tfoot td')].map(td => td.textContent)
    expect(tot).toEqual(['Total', '', '300', '2,000'])
    fireEvent.click(within(screen.getByRole('group', { name: 'Moneda' })).getByRole('button', { name: 'Soles (S/)' }))
    await waitFor(() => expect([...tabla.querySelectorAll('tfoot td')].map(td => td.textContent)).toEqual(['Total', '', 'S/ 7,000', 'S/ 50,000']))
  })
})
