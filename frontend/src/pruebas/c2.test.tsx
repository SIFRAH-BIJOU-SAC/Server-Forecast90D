// Pruebas de la corrección de textos (C2). Esperados escritos a mano.
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { Contexto, type Ctx } from '../contexto'
import { cod3, fechaHora, pct, tiendaTxt, unid } from '../formato'
import { FormTienda } from '../vistas/admin/Admin'

describe('formato (C2)', () => {
  it('cero sin signo, códigos de 3 dígitos, unidades y hora de Lima', () => {
    expect(pct(-0.0004)).toBe('0.0%')
    expect(pct(0.0004)).toBe('0.0%')
    expect(pct(-0.022)).toBe('-2.2%')
    expect(pct(0.003)).toBe('+0.3%')
    expect(cod3('1')).toBe('001')
    expect(cod3('22')).toBe('022')
    expect(cod3('N09')).toBe('N09')
    expect(tiendaTxt('22', 'REAL PLAZA PURUCHUCO')).toBe('022 · Real Plaza Puruchuco')
    expect(unid(5730)).toBe('5,730 u')
    expect(fechaHora('2026-12-10T20:51:37+00:00')).toBe('10-12-2026 15:51')   // UTC−5
  })
})

describe('formulario de tienda (C2)', () => {
  it('solo el presupuesto con error queda marcado', async () => {
    vi.stubGlobal('fetch', vi.fn())
    const ctx = { meses: ['2026-12', '2027-01'], catalogo: { tiendas: [] } } as unknown as Ctx
    const inicial = { codigo: '116', nombre: 'QHATU PLAZA', espejo: '022', montos: { '2026-12': 150000, '2027-01': 60000 }, apertura: '2026-10-27', cierre: null }
    render(<Contexto.Provider value={ctx}>
      <FormTienda inicial={inicial} nueva={false} elegibles={[{ codigo: '022', nombre: 'REAL PLAZA PURUCHUCO' }]} onCancelar={() => {}} onListo={() => {}} />
    </Contexto.Provider>)
    fireEvent.change(screen.getByLabelText('Presupuesto enero 2027 (S/)'), { target: { value: '-5' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    expect(await screen.findByText('El presupuesto debe ser un número mayor o igual a 0.')).toBeInTheDocument()
    expect(screen.getByLabelText('Presupuesto enero 2027 (S/)')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('Presupuesto diciembre 2026 (S/)')).toHaveAttribute('aria-invalid', 'false')
    expect(screen.getByLabelText('Tienda espejo')).toHaveAttribute('aria-invalid', 'false')   // el espejo está bien
    expect(screen.queryByLabelText('Código del DWH')).toBeNull()      // 116 no es código provisional
  })

  it('sin espejo, solo el selector de espejo queda marcado', async () => {
    vi.stubGlobal('fetch', vi.fn())
    const ctx = { meses: ['2026-12'], catalogo: { tiendas: [] } } as unknown as Ctx
    const inicial = { codigo: 'N09', nombre: 'REAL PLAZA SULLANA', espejo: null, montos: { '2026-12': 40000 }, apertura: '2026-12-20', cierre: null }
    render(<Contexto.Provider value={ctx}>
      <FormTienda inicial={inicial} nueva={false} elegibles={[{ codigo: '022', nombre: 'REAL PLAZA PURUCHUCO' }]} onCancelar={() => {}} onListo={() => {}} />
    </Contexto.Provider>)
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    expect(await screen.findByText('Elige una tienda espejo.')).toBeInTheDocument()
    expect(screen.getByLabelText('Tienda espejo')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('Presupuesto diciembre 2026 (S/)')).toHaveAttribute('aria-invalid', 'false')
    expect(screen.getByRole('option', { name: 'Elige una tienda' })).toBeInTheDocument()
  })
})
