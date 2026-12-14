// Tarjeta «Venta real» del admin (botón «Actualizar ventas»). Esperados escritos a mano; hora fija: 12-12-2026 08:35 de Lima.
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fijarCsrf } from '../api/cliente'
import type { CorridaVenta, EstadoVenta } from '../api/tipos'
import { Contexto, type Ctx } from '../contexto'
import { VentaReal } from '../vistas/admin/VentaReal'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'Content-Type': 'application/json' } })
const corrida = (c: Partial<CorridaVenta>): CorridaVenta => ({
  id: 1, origen: 'automatica', quien: '', turno: '08:30', inicio: '2026-12-12T08:30:00-05:00', fin: '2026-12-12T08:31:00-05:00',
  resultado: 'ok', mensaje: '', detalle: '', venta_hasta: '2026-12-11', ...c,
})
const estado = (e: Partial<EstadoVenta>): EstadoVenta => ({
  en_curso: null, ultima: null, venta_hasta: '2026-12-11', version: 'v1', espera_seg: 0, horas: ['08:30', '09:00', '10:00'],
  horario_activo: true, ...e,
})

function montar(alCambiarDatos = vi.fn()) {
  const ctx = { alCambiarDatos } as unknown as Ctx
  render(<Contexto.Provider value={ctx}><VentaReal /></Contexto.Provider>)
  return alCambiarDatos
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  vi.setSystemTime(new Date('2026-12-12T13:35:00Z'))
})
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

describe('Venta real (admin)', () => {
  it('última automática OK: estado con ✅ y botón secundario habilitado', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(estado({ ultima: corrida({}) }))))
    montar()
    expect(await screen.findByText('✅ Venta real al 11-12 · actualizada hoy 08:31 (automática)')).toBeInTheDocument()
    const b = screen.getByRole('button', { name: 'Actualizar ventas' })
    expect(b).toBeEnabled()
    expect(b).toHaveClass('boton', 'gris')
  })

  it('última falló: ❌ con el mensaje, botón principal y detalle plegado', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(estado({
      venta_hasta: '2026-12-10',
      ultima: corrida({ id: 3, origen: 'reintento', turno: '10:00', resultado: 'falla', fin: '2026-12-12T10:01:00-05:00',
        mensaje: 'No se pudo conectar con la base de datos.', detalle: 'OperationalError: Login failed PWD=***', venta_hasta: '2026-12-10' }),
    }))))
    montar()
    expect(await screen.findByText('❌ La actualización hoy 10:01 no terminó: No se pudo conectar con la base de datos.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Actualizar ventas' })).not.toHaveClass('gris')
    expect(screen.getByText('Ver detalle')).toBeInTheDocument()
  })

  it('en curso por la tarea de las 08:30: botón deshabilitado y quién la inició', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(estado({ en_curso: corrida({ id: 2, resultado: 'en_curso', fin: null }) }))))
    montar()
    expect(await screen.findByText('En curso, iniciada por la tarea de las 08:30')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Actualizar ventas' })).toBeDisabled()
  })

  it('al presionar: CSRF, «Actualizando…», refresco cada 5 s y resultado ✅; las vistas recargan la versión nueva', async () => {
    fijarCsrf('tok-9')
    let fase = 0
    const enCurso = corrida({ id: 7, origen: 'boton', quien: 'jefe@sifrah.com', turno: '', resultado: 'en_curso', fin: null })
    const f = vi.fn(async (_u: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') { fase = 1; return json(estado({ en_curso: enCurso, ultima: corrida({}) })) }
      if (fase === 0) return json(estado({ ultima: corrida({}) }))
      if (fase === 1) { fase = 2; return json(estado({ en_curso: enCurso, ultima: corrida({}) })) }
      return json(estado({ venta_hasta: '2026-12-12', version: 'v2',
        ultima: { ...enCurso, resultado: 'ok', fin: '2026-12-12T08:37:00-05:00', venta_hasta: '2026-12-12' } }))
    })
    vi.stubGlobal('fetch', f)
    const recargar = montar()
    fireEvent.click(await screen.findByRole('button', { name: 'Actualizar ventas' }))
    const b = await screen.findByRole('button', { name: 'Actualizando… (~2 min)' })
    expect(b).toBeDisabled()
    const post = f.mock.calls.find(c => c[1]?.method === 'POST')!
    expect(String(post[0])).toBe('/api/admin/venta')
    expect((post[1]!.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok-9')
    expect(screen.queryByText(/En curso, iniciada por/)).toBeNull()      // la lanzó esta pantalla: no se repite
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(await screen.findByText('✅ Venta al 12-12 cargada · 08:37')).toBeInTheDocument()
    expect(recargar).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button', { name: 'Actualizar ventas' })).toBeEnabled()
  })

  it('si el refresco falla por la red, muestra el error y sigue revisando cada 5 s hasta que termina', async () => {
    let n = 0
    const enCurso = corrida({ id: 4, resultado: 'en_curso', fin: null })
    const f = vi.fn(async () => {
      n += 1
      if (n === 1) return json(estado({ en_curso: enCurso }))
      if (n === 2 || n === 3) throw new TypeError('Failed to fetch')           // dos lecturas seguidas sin red
      if (n === 4) return json(estado({ en_curso: enCurso }))
      return json(estado({ venta_hasta: '2026-12-12', ultima: { ...enCurso, resultado: 'ok', fin: '2026-12-12T08:40:00-05:00',
        venta_hasta: '2026-12-12' } }))
    })
    vi.stubGlobal('fetch', f)
    const recargar = montar()
    expect(await screen.findByText('En curso, iniciada por la tarea de las 08:30')).toBeInTheDocument()
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(screen.getByRole('alert')).toHaveTextContent('No se pudieron cargar los datos.')
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(f).toHaveBeenCalledTimes(3)
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(f).toHaveBeenCalledTimes(4)
    expect(screen.queryByRole('alert')).toBeNull()                            // volvió la red: el error se va
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(f).toHaveBeenCalledTimes(5)
    expect(await screen.findByText('✅ Venta real al 12-12 · actualizada hoy 08:40 (automática)')).toBeInTheDocument()
    expect(recargar).toHaveBeenCalledTimes(1)
    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(f).toHaveBeenCalledTimes(5)                                        // terminó: ya no revisa
  })

  it('si la primera lectura falla, muestra el error, reintenta cada 5 s y para al obtener el estado', async () => {
    let n = 0
    const f = vi.fn(async () => {
      n += 1
      if (n <= 2) throw new TypeError('Failed to fetch')                       // dos lecturas iniciales sin red
      return json(estado({ ultima: corrida({}) }))
    })
    vi.stubGlobal('fetch', f)
    montar()
    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudieron cargar los datos.')
    expect(screen.getByRole('button', { name: 'Actualizar ventas' })).toBeDisabled()
    expect(f).toHaveBeenCalledTimes(1)
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(f).toHaveBeenCalledTimes(2)
    expect(screen.getByRole('alert')).toHaveTextContent('No se pudieron cargar los datos.')
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(f).toHaveBeenCalledTimes(3)
    expect(await screen.findByText('✅ Venta real al 11-12 · actualizada hoy 08:31 (automática)')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('button', { name: 'Actualizar ventas' })).toBeEnabled()
    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(f).toHaveBeenCalledTimes(3)                                        // ya tiene el estado: no revisa más
  })

  it('si ya hay una en curso (409), muestra el aviso claro', async () => {
    vi.stubGlobal('fetch', vi.fn(async (_u: RequestInfo | URL, init?: RequestInit) => init?.method === 'POST'
      ? json({ detalle: 'Ya hay una actualización de la venta en curso.' }, 409)
      : json(estado({ ultima: corrida({}) }))))
    montar()
    fireEvent.click(await screen.findByRole('button', { name: 'Actualizar ventas' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Ya hay una actualización de la venta en curso.')
  })
})
