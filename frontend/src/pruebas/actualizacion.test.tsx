import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from '../App'
import { limpiarCache, obtener } from '../api/cliente'

vi.mock('../componentes/Grafico', () => ({ COLORES: {}, Grafico: () => null }))

const json = (datos: unknown) => new Response(JSON.stringify(datos))
let version: 'A' | 'B'
let oculta: boolean
let meses: string[] | undefined
let ventaHasta: string | undefined
const servidor = vi.fn(async (ruta: string, _init?: RequestInit) => {
  const nueva = version === 'B'
  if (ruta === '/api/yo') return json({ nombre: 'Prueba', rol: 'usuario', csrf: 'token' })
  if (ruta === '/api/estado') return json({
    version, ultimo_pronostico: '2026-12-10', venta_hasta: ventaHasta ?? (nueva ? '2026-12-16' : '2026-12-15'),
  })
  if (ruta === '/api/catalogo') return json({ meses: meses ?? (nueva ? ['2026-12', '2027-01'] : ['2026-12']) })
  if (ruta.startsWith('/api/tiendas?')) return json({
    pronosticadas: [{ codigo: '001', nombre: 'Centro', pron: { '2026-12': 100 }, pct: 1, venta_30d: nueva ? 222 : 111 }],
    no_entran: [],
  })
  throw new Error(ruta)
})
const pedidos = (ruta: string) => servidor.mock.calls.filter(([u]) => u.startsWith(ruta)).length
const avanzar = async (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })
const volver = async () => act(async () => { window.dispatchEvent(new Event('focus')) })

beforeEach(() => {
  vi.useFakeTimers()
  history.replaceState(null, '', '#tiendas')
  version = 'A'
  meses = undefined
  ventaHasta = undefined
  oculta = false
  vi.spyOn(document, 'hidden', 'get').mockImplementation(() => oculta)
  vi.stubGlobal('fetch', servidor.mockClear())
})

afterEach(() => {
  limpiarCache()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
  history.replaceState(null, '', '/')
})

async function abrir() {
  await act(async () => { render(<App />) })
  expect(screen.getByText('111')).toBeInTheDocument()
}

it('al abrir pide el catálogo una sola vez y conserva la caché', async () => {
  await obtener('/api/tiendas?previa')
  await abrir()
  await obtener('/api/tiendas?previa')
  expect(pedidos('/api/catalogo')).toBe(1)
  expect(pedidos('/api/tiendas?previa')).toBe(1)
})

const seleccionado = (name: RegExp) => screen.getByRole('button', { name, pressed: true })
async function elegirEnero() {
  meses = ['2027-01', '2026-12']
  await abrir()
  expect(seleccionado(/diciembre/i)).toBeInTheDocument()
  await act(async () => { screen.getByRole('button', { name: /enero/i }).click() })
  expect(seleccionado(/enero/i)).toBeInTheDocument()
}

it('conserva enero al cambiar la versión con la misma venta_hasta', async () => {
  await elegirEnero()
  version = 'B'
  ventaHasta = '2026-12-15'
  await avanzar(30000)
  expect(pedidos('/api/catalogo')).toBe(2)
  expect(seleccionado(/enero/i)).toBeInTheDocument()
})

it('al cambiar venta_hasta vuelve al mes de la venta si existe', async () => {
  // El original compara la fecha completa. Del 15 al 16 de diciembre vuelve a diciembre.
  await elegirEnero()
  version = 'B'
  await avanzar(30000)
  expect(seleccionado(/diciembre/i)).toBeInTheDocument()
})

it('si desaparece enero usa el primer mes disponible sin mes_inicial', async () => {
  await elegirEnero()
  version = 'B'
  ventaHasta = '2026-12-15'
  meses = ['2026-11', '2026-12']
  await avanzar(30000)
  expect(seleccionado(/noviembre/i)).toBeInTheDocument()
})

it('no cambia enero si el catálogo incorpora después el mes de una venta sin cambios', async () => {
  meses = ['2026-11', '2027-01']
  ventaHasta = '2026-12-15'
  await abrir()
  await act(async () => { screen.getByRole('button', { name: /enero/i }).click() })
  version = 'B'
  meses = ['2026-12', '2027-01']
  await avanzar(30000)
  expect(seleccionado(/enero/i)).toBeInTheDocument()
})

it('un 401 de estado vuelve al ingreso y detiene las consultas', async () => {
  await abrir()
  servidor.mockResolvedValueOnce(new Response(null, { status: 401 }))
  await avanzar(30000)
  expect(screen.getByRole('link', { name: /Ingresar con Microsoft/i })).toBeInTheDocument()
  await avanzar(60000)
  await volver()
  expect(pedidos('/api/estado')).toBe(2)
})

it('agrupa visibilitychange y focus durante menos de dos segundos', async () => {
  await abrir()
  await avanzar(3000)
  await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
  await volver()
  await avanzar(1999)
  await volver()
  expect(pedidos('/api/estado')).toBe(2)
  await avanzar(1)
  await volver()
  expect(pedidos('/api/estado')).toBe(3)
})

it('actualiza cabecera, catálogo y ventas a los 30 s sin navegar', async () => {
  await abrir()
  version = 'B'
  await avanzar(29999)
  expect(screen.getByText('111')).toBeInTheDocument()
  expect(screen.queryByText(/enero/i)).toBeNull()
  await avanzar(1)
  expect(screen.getByText(/Venta al 16-12-2026/)).toBeInTheDocument()
  expect(screen.getByText(/enero/i)).toBeInTheDocument()
  expect(screen.getByText('222')).toBeInTheDocument()
  for (const [, init] of servidor.mock.calls) expect(init?.cache).toBe('no-cache')
})

it('sin cambio solo repite estado', async () => {
  await abrir()
  const inicial = servidor.mock.calls.length
  await avanzar(90000)
  expect(pedidos('/api/estado')).toBe(4)
  expect(servidor).toHaveBeenCalledTimes(inicial + 3)
})

it('ignora A aunque termine después de guardar B en la misma URL', async () => {
  await abrir()
  limpiarCache()
  let resolver!: (r: Response) => void
  servidor.mockImplementationOnce(() => new Promise(r => { resolver = r }))
  const anterior = obtener('/api/tiendas?mes=2026-12&moneda=u')
  const cancelada = expect(anterior).rejects.toMatchObject({ name: 'AbortError' })
  version = 'B'
  await avanzar(30000)
  expect(screen.getByText('222')).toBeInTheDocument()
  resolver(json({ venta_30d: 111 }))
  await cancelada
  expect(await obtener('/api/tiendas?mes=2026-12&moneda=u')).toMatchObject({ pronosticadas: [{ venta_30d: 222 }] })
  expect(pedidos('/api/tiendas')).toBe(3)
})

it('omite ciclos y foco mientras está oculta y consulta al volver', async () => {
  await abrir()
  version = 'B'
  oculta = true
  document.dispatchEvent(new Event('visibilitychange'))
  await avanzar(60000)
  await volver()
  expect(pedidos('/api/estado')).toBe(1)
  oculta = false
  await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
  expect(screen.getByText('222')).toBeInTheDocument()
  expect(pedidos('/api/estado')).toBe(2)
})

it('al recuperar el foco descarta un estado anterior que llega tarde', async () => {
  await abrir()
  let resolver!: (r: Response) => void
  servidor.mockImplementationOnce(() => new Promise(r => { resolver = r }))
  await avanzar(30000)
  version = 'B'
  await avanzar(2000)
  await volver()
  expect(screen.getByText('222')).toBeInTheDocument()
  const inicial = servidor.mock.calls.length
  await act(async () => { resolver(json({ version: 'A', venta_hasta: '2026-12-15', ultimo_pronostico: '2026-12-10' })) })
  expect(screen.getByText(/Venta al 16-12-2026/)).toBeInTheDocument()
  expect(servidor).toHaveBeenCalledTimes(inicial)
})
