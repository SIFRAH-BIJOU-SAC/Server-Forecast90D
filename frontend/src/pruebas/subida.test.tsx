// Tarjeta «Subir pronóstico al DWH» del admin. Esperados escritos a mano; hora fija: 14-12-2026 11:00 de Lima.
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fijarCsrf } from '../api/cliente'
import type { CorridaSubida, EstadoSubida } from '../api/tipos'
import { SubidaDwh } from '../vistas/admin/SubidaDwh'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'Content-Type': 'application/json' } })
const previa = {
  version: 'v7', desde: '2026-12-14', hasta: '2027-01-31', dias: 49, tiendas: 101, filas: 452466, unidades: 965617,
  por_linea: [{ linea: 'BISUTERIA', unidades: 500000 }, { linea: 'RELOJES', unidades: 465617 }],
}
const corrida = (c: Partial<CorridaSubida>): CorridaSubida => ({
  id: 1, origen: 'boton', quien: 'jefe@sifrah.com', inicio: '2026-12-14T10:00:00-05:00', fin: '2026-12-14T10:03:00-05:00',
  resultado: 'ok', mensaje: '', detalle: '', resumen: null, ...c,
})
const estado = (e: Partial<EstadoSubida>): EstadoSubida => ({
  en_curso: null, ultima: null, version: 'v7', espera_seg: 0, vista_previa: previa, ...e,
})
const resumen = { desde: '2026-12-14', hasta: '2027-01-31', tiendas: 101, filas: 452466, unidades: 965617 }

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  vi.setSystemTime(new Date('2026-12-14T16:00:00Z'))
})
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

describe('Subir pronóstico al DWH (admin)', () => {
  it('sin subidas previas: texto y botón habilitado; el diálogo no se abre solo', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(estado({}))))
    render(<SubidaDwh />)
    expect(await screen.findByText('Aún no se ha subido el pronóstico desde aquí.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Subir pronóstico al DWH' })).toBeEnabled()
    expect(screen.queryByRole('alertdialog')).toBeNull()
  })

  it('pulsar abre la confirmación con la vista previa; Cancelar no envía nada', async () => {
    const f = vi.fn(async () => json(estado({})))
    vi.stubGlobal('fetch', f)
    render(<SubidaDwh />)
    fireEvent.click(await screen.findByRole('button', { name: 'Subir pronóstico al DWH' }))
    const d = screen.getByRole('alertdialog', { name: '¿Subir el pronóstico al DWH?' })
    expect(d).toHaveTextContent('Fechas: del 14-12-2026 al 31-01-2027 (49 días)')
    expect(d).toHaveTextContent('Tiendas: 101')
    expect(d).toHaveTextContent('Filas: 452,466')
    expect(d).toHaveTextContent('Unidades: 965,617')
    expect(d).toHaveTextContent('BISUTERIA: 500,000')
    expect(d).toHaveTextContent('Reemplaza en el DWH el pronóstico de esas fechas')
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(f.mock.calls.some(c => (c as unknown[])[1] && ((c as unknown[])[1] as RequestInit).method === 'POST')).toBe(false)
  })

  it('Subir: POST con CSRF, estado en curso y resultado con filas borradas e insertadas', async () => {
    fijarCsrf('tok-5')
    let fase = 0
    const enCurso = corrida({ id: 9, resultado: 'en_curso', fin: null })
    const f = vi.fn(async (_u: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') { fase = 1; return json(estado({ en_curso: enCurso })) }
      if (fase <= 1) { if (fase === 1) fase = 2; return json(estado(fase === 0 ? {} : { en_curso: enCurso })) }
      return json(estado({ ultima: { ...enCurso, resultado: 'ok', fin: '2026-12-14T11:04:00-05:00',
        resumen: { ...resumen, borradas: 440000, insertadas: 452466, coincide: true } } }))
    })
    vi.stubGlobal('fetch', f)
    render(<SubidaDwh />)
    fireEvent.click(await screen.findByRole('button', { name: 'Subir pronóstico al DWH' }))
    fireEvent.click(screen.getByRole('button', { name: 'Subir' }))
    const b = await screen.findByRole('button', { name: 'Subiendo… (puede tardar unos minutos)' })
    expect(b).toBeDisabled()
    const post = f.mock.calls.find(c => c[1]?.method === 'POST')!
    expect(String(post[0])).toBe('/api/admin/subida-dwh')
    expect((post[1]!.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok-5')
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(await screen.findByText(
      '✅ Pronóstico subido: 440,000 filas borradas y 452,466 filas escritas. La tabla coincide con lo calculado.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Subir pronóstico al DWH' })).toBeEnabled()
  })

  it('si la tabla no coincide: ❌ con el mensaje y el aviso de que no coincide', async () => {
    let fase = 0
    const enCurso = corrida({ id: 3, resultado: 'en_curso', fin: null })
    vi.stubGlobal('fetch', vi.fn(async (_u: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') { fase = 1; return json(estado({ en_curso: enCurso })) }
      if (fase === 0) return json(estado({}))
      return json(estado({ ultima: { ...enCurso, resultado: 'falla', mensaje: 'Se escribió en el DWH, pero la tabla no quedó igual a lo calculado.',
        resumen: { ...resumen, borradas: 10, insertadas: 6, coincide: false } } }))
    }))
    render(<SubidaDwh />)
    fireEvent.click(await screen.findByRole('button', { name: 'Subir pronóstico al DWH' }))
    fireEvent.click(screen.getByRole('button', { name: 'Subir' }))
    await screen.findByRole('button', { name: 'Subiendo… (puede tardar unos minutos)' })
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    const r = await screen.findByText(/❌ Se escribió en el DWH/)
    expect(r).toHaveTextContent('Se borraron 10 filas y se escribieron 6. La tabla del DWH no coincide con lo calculado.')
  })

  it('en curso por otra persona: botón deshabilitado y quién la inició', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(estado({ en_curso: corrida({ id: 2, resultado: 'en_curso', fin: null, quien: 'otro@sifrah.com' }) }))))
    render(<SubidaDwh />)
    expect(await screen.findByText('Subida en curso, iniciada por otro@sifrah.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Subir pronóstico al DWH' })).toBeDisabled()
  })

  it('409 (corre la venta): muestra el aviso del servidor', async () => {
    vi.stubGlobal('fetch', vi.fn(async (_u: RequestInfo | URL, init?: RequestInit) => init?.method === 'POST'
      ? json({ detalle: 'Hay una actualización de la venta en curso. Intenta cuando termine.' }, 409)
      : json(estado({}))))
    render(<SubidaDwh />)
    fireEvent.click(await screen.findByRole('button', { name: 'Subir pronóstico al DWH' }))
    fireEvent.click(screen.getByRole('button', { name: 'Subir' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Hay una actualización de la venta en curso. Intenta cuando termine.')
  })

  it('última subida fallida y vista previa con error: botón deshabilitado', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(estado({
      ultima: corrida({ resultado: 'falla', mensaje: 'No se pudo conectar con la base de datos.' }),
      vista_previa: { version: 'v7', error: 'El pronóstico no pasó los controles: hay nombres vacíos.' },
    }))))
    render(<SubidaDwh />)
    expect(await screen.findByText('❌ La subida hoy 10:03 no terminó: No se pudo conectar con la base de datos.')).toBeInTheDocument()
    expect(screen.getByText('El pronóstico no pasó los controles: hay nombres vacíos.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Subir pronóstico al DWH' })).toBeDisabled()
  })
})
