// WAPE semanal en la fila «Total del mes» de la tabla Día a día (como la etiqueta del total del tablero anterior).
// Esperados escritos a mano: 0.3 → «30.0%» ámbar (≤ 35%); 0.0987 → «9.9%» verde (≤ 25%); 0.4 → rojo; null → sin etiqueta.
import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { limpiarCache } from '../api/cliente'

vi.mock('../componentes/Grafico', () => ({ COLORES: {}, Grafico: () => null }))

const json = (cuerpo: unknown) => new Response(JSON.stringify(cuerpo), { status: 200, headers: { 'Content-Type': 'application/json' } })
const dia = (fecha: string, real: number | null, pron: number | null, ly: number | null) =>
  ({ fecha, cerrado: false, real, pron, ly, evento: null, stock_dia: false, stock: null, hoy: false })
const pron = (wapeSem: number | null, unaTienda = false) => ({
  una_tienda: unaTienda,
  kpis: { real: 10, pron: 20, pron_mes: 32, total: 30, aa: 25, var: 0.2, wape: 0.1, wape_semanal: wapeSem, avance: -0.1, sesgo: 0.1,
    dias_real: 1, ly: 25, variacion: 0.2, dia_max: null },
  meses: [{ mes: '2026-12', real: 10, pron: 20, pron_mes: 32, total: 30, aa: 25, var: 0.2, wape: 0.1, estado: 'en curso' }],
  semanal: [], diario: [], acumulado: [],
  mes_dias: [dia('2026-12-01', 10, 12, 11), dia('2026-12-02', null, 20, 14)],
  mes_semanas: [], desglose: { linea: [] }, detalle_tienda: null,
})

function servidor(cuerpo: unknown) {
  return vi.fn(async (u: RequestInfo | URL) => {
    const ruta = String(u)
    if (ruta.startsWith('/api/yo')) return json({ correo: 'x@sifrah.com', nombre: 'Prueba', rol: 'usuario', csrf: 't' })
    if (ruta.startsWith('/api/estado')) return json({ ultimo_pronostico: '2026-12-10', venta_hasta: '2026-12-09', actualizado_en: '', version: 'v1' })
    if (ruta.startsWith('/api/catalogo')) return json({ tiendas: [], lineas: [], familias: [], subfamilias: [], personalidades: [], meses: [{ k: '2026-12', mes: '2026-12', etiqueta: 'dic-2026' }] })
    if (ruta.startsWith('/api/pronostico')) return json(cuerpo)
    return new Response('{}', { status: 404 })
  })
}

const pie = async () => {
  const tabla = await screen.findByRole('region', { name: 'Día a día' })
  return tabla.querySelector('tfoot td') as HTMLElement
}

beforeEach(() => { limpiarCache(); vi.restoreAllMocks(); window.location.hash = '' })

describe('WAPE semanal del mes en el total de la tabla Día a día', () => {
  it('muestra «Total del mes» y «WAPE sem. 30.0%» en ámbar, con la ayuda de qué mide', async () => {
    vi.stubGlobal('fetch', servidor(pron(0.3)))
    render(<App />)
    const td = await pie()
    expect(td.textContent).toBe('Total del mes WAPE sem. 30.0%')
    expect(td.querySelector('.tag')?.className).toBe('tag t-neu')
    expect(td.querySelector('.wape-sem')?.getAttribute('title')).toBe(
      'WAPE del mes sobre la venta sumada por semana (lunes a domingo), en los días con venta real')
  })
  it('semáforo: 9.9% verde y 40.0% rojo', async () => {
    vi.stubGlobal('fetch', servidor(pron(0.0987)))
    const { unmount } = render(<App />)
    expect((await pie()).querySelector('.tag')?.className).toBe('tag t-ok')
    expect((await pie()).textContent).toContain('WAPE sem. 9.9%')
    unmount(); limpiarCache()
    vi.stubGlobal('fetch', servidor(pron(0.4)))
    render(<App />)
    expect((await pie()).querySelector('.tag')?.className).toBe('tag t-bad')
  })
  it('sin días con venta real (null): solo «Total del mes», sin «null» ni «NaN»', async () => {
    vi.stubGlobal('fetch', servidor(pron(null)))
    render(<App />)
    const td = await pie()
    expect(td.textContent).toBe('Total del mes')
    expect(document.body.textContent).not.toMatch(/null|NaN|undefined/)
  })
  it('una sola tienda: la tarjeta oculta el WAPE diario, el WAPE semanal del total se mantiene (como el tablero anterior)', async () => {
    vi.stubGlobal('fetch', servidor(pron(0.2, true)))
    render(<App />)
    const td = await pie()
    expect(td.textContent).toContain('WAPE sem. 20.0%')
    expect(screen.getByRole('group', { name: /mes/i }).textContent).not.toContain('WAPE 10.0%')
  })
})
