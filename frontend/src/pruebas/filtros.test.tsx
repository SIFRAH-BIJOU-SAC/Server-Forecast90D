// Selector de tienda (cambiar sin borrar, teclado, volver a «Todas») y filtros en cascada. Esperados escritos a mano.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { limpiarCache } from '../api/cliente'
import type { Catalogo } from '../api/tipos'
import { resolverCascada } from '../cascada'
import { BuscaTienda } from '../componentes/base'

vi.mock('../componentes/Grafico', () => ({ COLORES: {}, Grafico: () => null }))

const TIENDAS = [{ codigo: '7', nombre: '7 · Jockey Plaza' }, { codigo: '15', nombre: '15 · Mega Plaza' }, { codigo: '22', nombre: '22 · Plaza Norte' }]

function Prueba({ inicial, alCambiar }: { inicial: string; alCambiar: (v: string) => void }) {
  const [v, setV] = useState(inicial)
  return <BuscaTienda etiqueta="Tienda" valor={v} opciones={TIENDAS} vacio="Todas las tiendas" onCambio={x => { setV(x); alCambiar(x) }} />
}

describe('selector de tienda', () => {
  it('con una tienda elegida, al abrirlo muestra todas y se cambia a otra con un clic (sin borrar)', () => {
    const cambio = vi.fn()
    render(<Prueba inicial="7" alCambiar={cambio} />)
    const caja = screen.getByRole('combobox', { name: 'Tienda' })
    expect(caja).toHaveValue('7 · Jockey Plaza')
    fireEvent.click(caja)
    const lista = screen.getByRole('listbox', { name: 'Tienda' })
    expect(within(lista).getAllByRole('option').map(o => o.textContent))
      .toEqual(['Todas las tiendas', '7 · Jockey Plaza', '15 · Mega Plaza', '22 · Plaza Norte'])
    expect(within(lista).getByRole('option', { name: '7 · Jockey Plaza' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.mouseDown(within(lista).getByRole('option', { name: '15 · Mega Plaza' }))
    expect(cambio).toHaveBeenLastCalledWith('15')
    expect(caja).toHaveValue('15 · Mega Plaza')
    expect(screen.queryByRole('listbox')).toBeNull()
  })
  it('teclado: flecha abre en la tienda elegida, flechas mueven, Enter elige, Escape cierra sin cambiar', () => {
    const cambio = vi.fn()
    render(<Prueba inicial="15" alCambiar={cambio} />)
    const caja = screen.getByRole('combobox', { name: 'Tienda' })
    caja.focus()
    fireEvent.keyDown(caja, { key: 'ArrowDown' })
    expect(caja).toHaveAttribute('aria-expanded', 'true')
    const activa = () => document.getElementById(caja.getAttribute('aria-activedescendant')!)!.textContent
    expect(activa()).toBe('15 · Mega Plaza')
    fireEvent.keyDown(caja, { key: 'ArrowDown' })
    expect(activa()).toBe('22 · Plaza Norte')
    fireEvent.keyDown(caja, { key: 'Enter' })
    expect(cambio).toHaveBeenLastCalledWith('22')
    expect(caja).toHaveAttribute('aria-expanded', 'false')
    fireEvent.keyDown(caja, { key: 'ArrowDown' })
    fireEvent.keyDown(caja, { key: 'ArrowUp' })
    fireEvent.keyDown(caja, { key: 'Escape' })
    expect(caja).toHaveAttribute('aria-expanded', 'false')
    expect(cambio).toHaveBeenCalledTimes(1)
    expect(caja).toHaveValue('22 · Plaza Norte')
  })
  it('Enter con el código o el nombre exacto elige esa tienda, aunque otra aparezca antes en la lista', () => {
    const OPS = [{ codigo: '115', nombre: '115 · Arequipa Centro' }, { codigo: '15', nombre: '15 · Mega Plaza' },
      { codigo: '150', nombre: '150 · Ica' }]
    const cambio = vi.fn()
    function P() {
      const [v, setV] = useState('')
      return <BuscaTienda etiqueta="Tienda" valor={v} opciones={OPS} vacio="Todas las tiendas" onCambio={x => { setV(x); cambio(x) }} />
    }
    render(<P />)
    const caja = screen.getByRole('combobox', { name: 'Tienda' })
    fireEvent.change(caja, { target: { value: '15' } })
    expect(within(screen.getByRole('listbox')).getAllByRole('option').map(o => o.textContent))
      .toEqual(['Todas las tiendas', '115 · Arequipa Centro', '15 · Mega Plaza', '150 · Ica'])
    fireEvent.keyDown(caja, { key: 'Enter' })
    expect(cambio).toHaveBeenLastCalledWith('15')
    expect(cambio).not.toHaveBeenCalledWith('115')
    expect(caja).toHaveValue('15 · Mega Plaza')
    // nombre exacto (sin tildes ni mayúsculas)
    fireEvent.change(caja, { target: { value: '150 · ica' } })
    fireEvent.keyDown(caja, { key: 'Enter' })
    expect(cambio).toHaveBeenLastCalledWith('150')
    // sin coincidencia exacta: Enter elige la primera visible (como antes)
    fireEvent.change(caja, { target: { value: 'a' } })
    fireEvent.keyDown(caja, { key: 'Enter' })
    expect(cambio).toHaveBeenLastCalledWith('115')
  })
  it('escribir filtra; «Todas las tiendas» vuelve al total', () => {
    const cambio = vi.fn()
    render(<Prueba inicial="7" alCambiar={cambio} />)
    const caja = screen.getByRole('combobox', { name: 'Tienda' })
    fireEvent.change(caja, { target: { value: 'plaza n' } })
    expect(cambio).toHaveBeenLastCalledWith('22')                    // queda una sola: se elige
    expect(within(screen.getByRole('listbox')).getAllByRole('option').map(o => o.textContent)).toEqual(['Todas las tiendas', '22 · Plaza Norte'])
    fireEvent.keyDown(caja, { key: 'Escape' })
    fireEvent.click(caja)
    fireEvent.mouseDown(screen.getByRole('option', { name: 'Todas las tiendas' }))
    expect(cambio).toHaveBeenLastCalledWith('')
    expect(caja).toHaveValue('')
  })
})

// ---- cascada: servidor falso con 3 series (tienda, línea, familia) ----
// T1·X·f1, T1·X·f2, T2·Y·f3. Opciones de cada filtro = valores de las series que cumplen los DEMÁS filtros, más el elegido
// aunque no tenga series), como hace la API.
const SERIES = [{ tienda: 'T1', linea: 'X', familia: 'f1' }, { tienda: 'T1', linea: 'X', familia: 'f2' }, { tienda: 'T2', linea: 'Y', familia: 'f3' }]
type Dim = 'tienda' | 'linea' | 'familia'
function catalogo(q: URLSearchParams) {
  const ops = (dim: Dim) => {
    const disp = new Set(SERIES.filter(s => (['tienda', 'linea', 'familia'] as Dim[]).every(d => d === dim || !q.get(d) || s[d] === q.get(d))).map(s => s[dim]))
    const elegido = q.get(dim)
    const lista = [...disp].map(v => ({ codigo: v, nombre: v.toUpperCase() }))
    if (elegido && !disp.has(elegido)) lista.push({ codigo: elegido, nombre: elegido.toUpperCase() })
    return lista.sort((a, b) => a.codigo.localeCompare(b.codigo))
  }
  return { tiendas: ops('tienda'), lineas: ops('linea'), familias: ops('familia'), subfamilias: [], personalidades: [], meses: [{ k: '2026-12' }] }
}
const json = (cuerpo: unknown) => new Response(JSON.stringify(cuerpo), { status: 200, headers: { 'Content-Type': 'application/json' } })
const PRON = {
  una_tienda: false, kpis: { real: 1, pron: 1, pron_mes: 1, total: 1, aa: 1, var: 0, wape: 0, avance: 0, sesgo: 0, dias_real: 1, ly: 1, variacion: 0,
    dia_max: { fecha: '2026-12-02', valor: 1, real: false } },
  meses: [{ mes: '2026-12', real: 1, pron: 1, pron_mes: 1, total: 1, aa: 1, var: 0, wape: 0, estado: 'en curso' }],
  semanal: [], diario: [], acumulado: [], mes_dias: [], mes_semanas: [], desglose: { linea: [] },
  detalle_tienda: { nombre: 'TOTAL', pron: 1, real: 1, total: 1, ly: 1, wape: 0, hijos: [] },
}
let pedidos: string[] = []
function servidor() {
  pedidos = []
  return vi.fn(async (u: RequestInfo | URL) => {
    const ruta = String(u)
    pedidos.push(ruta)
    if (ruta.startsWith('/api/yo')) return json({ correo: 'x@sifrah.com', nombre: 'Prueba', rol: 'usuario', csrf: 't' })
    if (ruta.startsWith('/api/estado')) return json({ ultimo_pronostico: '2026-12-10', venta_hasta: '2026-12-09', actualizado_en: '', version: 'v1' })
    if (ruta.startsWith('/api/catalogo')) return json(catalogo(new URL(ruta, 'http://x').searchParams))
    if (ruta.startsWith('/api/pronostico')) return json(PRON)
    return json({})
  })
}
const textos = (sel: HTMLElement) => [...sel.querySelectorAll('option')].map(o => o.textContent)

beforeEach(() => { limpiarCache(); vi.restoreAllMocks(); window.location.hash = '' })

describe('resolverCascada', () => {
  it('tienda elegida que no tiene la línea nueva se limpia; listas según los filtros de arriba', async () => {
    const base = catalogo(new URLSearchParams()) as unknown as Catalogo
    const pedir = async (r: string) => catalogo(new URL(r, 'http://x').searchParams) as unknown as Catalogo
    const r = await resolverCascada({ tienda: 'T1', linea: 'Y', familia: 'f1', subfamilia: '', personalidad: '' }, base, pedir)
    expect(r.sel).toEqual({ tienda: '', linea: 'Y', familia: '', subfamilia: '', personalidad: '' })
    expect((r.cat.linea as { codigo: string }[]).map(o => o.codigo)).toEqual(['X', 'Y'])     // la línea no se recorta
    expect((r.cat.familia as { codigo: string }[]).map(o => o.codigo)).toEqual(['f3'])
    expect((r.cat.tienda as { codigo: string }[]).map(o => o.codigo)).toEqual(['T2'])
    const ok = await resolverCascada({ tienda: 'T1', linea: 'X', familia: 'f2', subfamilia: '', personalidad: '' }, base, pedir)
    expect(ok.sel).toEqual({ tienda: 'T1', linea: 'X', familia: 'f2', subfamilia: '', personalidad: '' })
  })
})

describe('filtros en cascada', () => {
  it('línea X → familias f1, f2; al pasar a Y solo f3, la familia previa se limpia y no se pide la combinación vacía', async () => {
    vi.stubGlobal('fetch', servidor())
    render(<App />)
    const linea = await screen.findByLabelText('Línea')
    const familia = screen.getByLabelText('Familia')
    expect(textos(familia)).toEqual(['Todas', 'F1', 'F2', 'F3'])
    fireEvent.change(linea, { target: { value: 'X' } })
    await waitFor(() => expect(textos(familia)).toEqual(['Todas', 'F1', 'F2']))
    fireEvent.change(familia, { target: { value: 'f1' } })
    await waitFor(() => expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('familia=f1') && p.includes('linea=X'))).toBe(true))
    fireEvent.change(linea, { target: { value: 'Y' } })
    await waitFor(() => expect(familia).toHaveValue(''))
    await waitFor(() => expect(textos(familia)).toEqual(['Todas', 'F3']))
    expect(linea).toHaveValue('Y')
    await waitFor(() => expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('linea=Y') && !p.includes('familia='))).toBe(true))
    expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('linea=Y') && p.includes('familia=f1'))).toBe(false)
    // la tienda también se ajusta: con la línea Y solo T2
    fireEvent.click(screen.getByRole('combobox', { name: 'Tienda' }))
    expect(within(screen.getByRole('listbox', { name: 'Tienda' })).getAllByRole('option').map(o => o.textContent))
      .toEqual(['Todas las tiendas', 'T2 · T2'])
  })
})

describe('catálogo caído', () => {
  it('si /api/catalogo falla, no se pide la selección sin validar: queda la última válida y se avisa', async () => {
    const base = servidor()
    let caido = false
    vi.stubGlobal('fetch', vi.fn(async (u: RequestInfo | URL) => {
      if (caido && String(u).startsWith('/api/catalogo')) { pedidos.push(String(u)); return new Response('{"detalle":"x"}', { status: 500 }) }
      return base(u)
    }))
    render(<App />)
    const linea = await screen.findByLabelText('Línea')
    fireEvent.change(linea, { target: { value: 'X' } })
    await waitFor(() => expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('linea=X'))).toBe(true))
    caido = true
    fireEvent.change(linea, { target: { value: 'Y' } })
    expect(await screen.findByText('No se pudieron revisar los filtros elegidos; se muestra la última combinación válida. Intenta de nuevo.')).toHaveAttribute('role', 'alert')
    expect(pedidos.some(p => p.startsWith('/api/catalogo') && p.includes('linea=Y'))).toBe(true)
    expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('linea=Y'))).toBe(false)
    // vuelve el catálogo: al elegir de nuevo se valida, se pide y el aviso se va
    caido = false
    fireEvent.change(linea, { target: { value: '' } })
    await waitFor(() => expect(screen.queryByText(/No se pudieron revisar los filtros/)).toBeNull())
    fireEvent.change(linea, { target: { value: 'Y' } })
    await waitFor(() => expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('linea=Y'))).toBe(true))
  })
})

function servidorAnillo(fallarCombinacion = false) {
  const base = servidor()
  vi.stubGlobal('fetch', vi.fn(async (u: RequestInfo | URL) => {
    if (!String(u).startsWith('/api/catalogo')) return base(u)
    const q = new URL(String(u), 'http://x').searchParams
    if (fallarCombinacion && q.get('familia') === 'ANILLO' && q.get('personalidad')) {
      return new Response('{}', { status: 500 })
    }
    return json({ ...catalogo(new URLSearchParams()), familias: ['ANILLO', 'COLLAR'], personalidades: ['PREMIUM', 'GLOW', 'MODA'] })
  }))
}

async function elegirAnillo(codigo: string) {
  fireEvent.change(screen.getByLabelText('Familia'), { target: { value: 'ANILLO' } })
  await waitFor(() => expect(pedidos.some(p => p.startsWith('/api/pronostico') && p.includes('familia=ANILLO'))).toBe(true))
  fireEvent.change(screen.getByLabelText('Personalidad'), { target: { value: codigo } })
}

function pedidoAnillo(codigo: string) {
  return pedidos.find(p => p.startsWith('/api/pronostico') && p.includes('familia=ANILLO') && p.includes('personalidad=' + codigo))
}

it.each(['PREMIUM', 'GLOW'])('oculta Ver informe con ANILLO y %s aplicados en una línea distinta de BISUTERIA', async codigo => {
  servidorAnillo()
  render(<App />)
  fireEvent.change(await screen.findByLabelText('Línea'), { target: { value: 'X' } })
  await elegirAnillo(codigo)
  await waitFor(() => expect(pedidoAnillo(codigo)).toContain('linea=X'))
  expect(screen.queryByText('Ver informe')).toBeNull()
  expect(screen.queryByRole('note', { name: codigo === 'GLOW' ? /Anillo Glow/ : /Anillo Premium/ })).toBeNull()
})

it.each(['PREMIUM', 'GLOW'])('muestra Ver informe con ANILLO y %s aplicados en una tienda', async codigo => {
  servidorAnillo()
  render(<App />)
  fireEvent.click(await screen.findByRole('combobox', { name: 'Tienda' }))
  fireEvent.mouseDown(screen.getByRole('option', { name: 'T1 · T1' }))
  await elegirAnillo(codigo)
  await waitFor(() => expect(pedidoAnillo(codigo)).toContain('tienda=T1'))
  expect(screen.getByRole('note', { name: codigo === 'GLOW' ? /Anillo Glow/ : /Anillo Premium/ })).toBeVisible()
  expect(screen.getByRole('button', { name: 'Ver informe' })).toBeVisible()
})

it.each(['PREMIUM', 'GLOW'])('oculta Ver informe si los selectores muestran ANILLO y %s pero el catálogo no valida la combinación', async codigo => {
  servidorAnillo(true)
  render(<App />)
  await screen.findByLabelText('Familia')
  await elegirAnillo(codigo)
  await screen.findByText(/No se pudieron revisar los filtros elegidos/)
  expect(screen.getByLabelText('Familia')).toHaveValue('ANILLO')
  expect(screen.getByLabelText('Personalidad')).toHaveValue(codigo)
  expect(pedidoAnillo(codigo)).toBeUndefined()
  expect(screen.queryByText('Ver informe')).toBeNull()
  expect(screen.queryByRole('note', { name: codigo === 'GLOW' ? /Anillo Glow/ : /Anillo Premium/ })).toBeNull()
})

it.each(['PREMIUM', 'GLOW'])('informe de Anillo %s según los filtros aplicados y cierre del diálogo', async codigo => {
  servidorAnillo()
  // jsdom no implementa los métodos del diálogo nativo.
  render(<App />)
  const familia = await screen.findByLabelText('Familia')
  const personalidad = screen.getByLabelText('Personalidad')
  const cambiar = (control: HTMLElement, value: string) => fireEvent.change(control, { target: { value } })
  const ausente = () => {
    expect(screen.queryByText('Ver informe')).toBeNull()
    expect(screen.queryByRole('note', { name: codigo === 'GLOW' ? /Anillo Glow/ : /Anillo Premium/ })).toBeNull()
  }
  ausente()
  cambiar(familia, 'ANILLO')
  await waitFor(() => expect(pedidos.some(p => p.includes('/api/pronostico') && p.includes('familia=ANILLO'))).toBe(true))
  ausente()
  cambiar(familia, '')
  cambiar(personalidad, codigo)
  await waitFor(() => expect(pedidos.some(p => p.includes('/api/pronostico') && p.includes('personalidad=' + codigo) && !p.includes('familia='))).toBe(true))
  ausente()
  cambiar(familia, 'COLLAR')
  await waitFor(() => expect(pedidos.some(p => p.includes('/api/pronostico') && p.includes('familia=COLLAR') && p.includes('personalidad=' + codigo))).toBe(true))
  ausente()
  cambiar(familia, 'ANILLO')
  const abrir = await screen.findByText('Ver informe')
  expect(screen.getByRole('note', { name: codigo === 'GLOW' ? /Anillo Glow/ : /Anillo Premium/ })).toHaveTextContent(
    codigo === 'GLOW' ? 'Este diciembre vendimos 7% menos unidades de Anillo Glow' : 'Este diciembre vendimos 88% menos unidades de Anillo Premium que el año pasado.')
  const modal = document.querySelector('dialog.informe')!
  Object.assign(modal, {
    showModal() { modal.setAttribute('open', '') },
    close() { modal.removeAttribute('open') },
  })
  fireEvent.click(abrir)
  const informe = within(screen.getByRole('dialog', { name: codigo === 'GLOW' ? /Anillo Glow/ : /Anillo Premium/ }))
  expect(informe.getByText(codigo === 'GLOW' ? '6,583' : '112')).toBeVisible()
  expect(informe.getByText(codigo === 'GLOW' ? 'S/ 144,919' : 'S/ 2,643')).toBeVisible()
  expect(modal.querySelectorAll('.indicadores > div')).toHaveLength(5)
  expect(modal.querySelectorAll('ul > li')).toHaveLength(3)
  expect(modal.querySelectorAll('ol > li')).toHaveLength(4)
  expect(within(informe.getByRole('table')).getAllByRole('row').slice(1).map(r => r.children[0].textContent))
    .toEqual(codigo === 'GLOW' ? ['Huancayo Real', 'Gamarra', 'Mall Plaza Trujillo', 'Real Plaza Piura',
      'Plaza Center Lurín', 'Open Plaza Piura', 'Piura', 'Open Plaza Angamos', 'Real Plaza Primavera', 'Real Plaza Centro Cívico'] : ['Mega Plaza Independencia', 'Plaza Center Lurín', 'Chimbote Ladislao Espinar', 'Plaza Norte',
      'Plaza San Miguel', 'Mall Aventura Chiclayo', 'Higuereta', 'Minka', 'Mall del Sur', 'Jockey Plaza 2'])
  fireEvent.keyDown(modal, { key: 'Escape' })
  expect(modal).not.toHaveAttribute('open')
  fireEvent.click(abrir)
  fireEvent.click(informe.getByText('Cerrar'))
  expect(modal).not.toHaveAttribute('open')
  fireEvent.click(abrir)
  fireEvent.click(modal)
  expect(modal).not.toHaveAttribute('open')
  cambiar(familia, '')
  await waitFor(ausente)
})

it('oculta el informe para ANILLO y MODA', async () => {
  servidorAnillo()
  render(<App />)
  await screen.findByLabelText('Familia')
  await elegirAnillo('MODA')
  await waitFor(() => expect(pedidoAnillo('MODA')).toBeDefined())
  expect(screen.queryByText('Ver informe')).toBeNull()
})
