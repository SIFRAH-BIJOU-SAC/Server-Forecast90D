import type { CuerpoTienda } from '../../api/tipos'
import { TXT } from '../../textos'

export type Errores = Partial<Record<'espejo' | 'montos' | 'apertura' | 'cierre', string>>

/** Validación en el cliente (el servidor valida de nuevo). Solo reglas de forma, ninguna de negocio nueva. */
// Sin fecha de apertura el servidor usa la primera venta real (como el tablero): solo se exige en una tienda nueva.
export function validarTienda(c: CuerpoTienda, nueva = false): Errores {
  const e: Errores = {}
  if (!c.espejo) e.espejo = TXT.admin.errEspejo
  if (nueva && !c.apertura) e.apertura = TXT.admin.errApertura
  if (Object.values(c.montos).some(v => !Number.isFinite(v) || v < 0)) e.montos = TXT.admin.errMonto
  if (c.apertura && c.cierre && c.cierre < c.apertura) e.cierre = TXT.admin.errCierreAntes
  return e
}
