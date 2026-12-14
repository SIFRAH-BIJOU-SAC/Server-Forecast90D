// Botón «Descargar tablero (HTML)» (decisión #107). Esperados escritos a mano.
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DescargaTablero, nombreArchivo } from '../componentes/DescargaTablero'

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

describe('descarga del tablero', () => {
  it('nombre desde Content-Disposition', () => {
    expect(nombreArchivo('attachment; filename="tablero_pronostico_2026-12-11.html"')).toBe('tablero_pronostico_2026-12-11.html')
    expect(nombreArchivo(null)).toBe('tablero_pronostico.html')
  })

  it('muestra «Preparando…» mientras baja y luego descarga con el nombre del servidor', async () => {
    let soltar: (r: Response) => void = () => {}
    const fetchM = vi.fn(() => new Promise<Response>(res => { soltar = res }))
    vi.stubGlobal('fetch', fetchM)
    const crear = vi.fn(() => 'blob:x')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: crear, revokeObjectURL: vi.fn() }))
    const clic = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      expect(this.download).toBe('tablero_pronostico_2026-12-11.html')
      expect(this.href).toBe('blob:x')
    })
    render(<DescargaTablero />)
    const b = screen.getByRole('button', { name: 'Descargar tablero (HTML)' })
    expect(b).toHaveAttribute('title', 'Baja el tablero completo en un solo archivo HTML; se abre sin conexión.')
    fireEvent.click(b)
    expect(screen.getByRole('button', { name: 'Preparando…' })).toBeDisabled()
    expect(fetchM).toHaveBeenCalledWith('/api/descarga/tablero', { credentials: 'same-origin' })
    await act(async () => {
      soltar(new Response('<!DOCTYPE html><html></html>', { status: 200,
        headers: { 'Content-Disposition': 'attachment; filename="tablero_pronostico_2026-12-11.html"' } }))
    })
    expect(await screen.findByRole('button', { name: 'Descargar tablero (HTML)' })).toBeEnabled()
    expect(clic).toHaveBeenCalledTimes(1)
    expect(crear).toHaveBeenCalledTimes(1)
  })

  it('si falla, avisa y el botón vuelve a quedar disponible', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detalle":"x"}', { status: 401 })))
    render(<DescargaTablero />)
    fireEvent.click(screen.getByRole('button', { name: 'Descargar tablero (HTML)' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo descargar el tablero. Intenta de nuevo.')
    expect(screen.getByRole('button', { name: 'Descargar tablero (HTML)' })).toBeEnabled()
  })
})
