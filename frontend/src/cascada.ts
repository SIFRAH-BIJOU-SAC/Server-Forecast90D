import { obtener, url } from './api/cliente'
import type { Catalogo, Opcion } from './api/tipos'

export type Filtro = 'tienda' | 'linea' | 'familia' | 'subfamilia' | 'personalidad'
export type Seleccion = Record<Filtro, string>
export interface Cascada { sel: Seleccion; cat: Record<Filtro, (string | Opcion)[]> }

const tiene = (lista: (string | Opcion)[] | undefined, v: string) =>
  (lista ?? []).some(o => (typeof o === 'string' ? o : o.codigo) === v)

/** Filtros en cascada, en el orden de la pantalla: línea → familia → subfamilia → personalidad; la tienda, según todos ellos.
 * Las opciones de cada filtro salen de /api/catalogo con los filtros de arriba (combinaciones con series visibles; la API ya
 * quita familias y tiendas ocultas). Un valor elegido que deja de existir con los de arriba se limpia. Devuelve la selección
 * corregida y las listas de cada filtro. */
export async function resolverCascada(s: Seleccion, base: Catalogo, pedir = (r: string) => obtener<Catalogo>(r)): Promise<Cascada> {
  const sel = { ...s }
  const cat = (p: Partial<Seleccion>) => (Object.values(p).some(Boolean) ? pedir(url('/api/catalogo', p)) : Promise.resolve(base))
  const c1 = await cat({ linea: sel.linea })
  if (sel.familia && !tiene(c1.familias, sel.familia)) sel.familia = ''
  const c2 = await cat({ linea: sel.linea, familia: sel.familia })
  if (sel.subfamilia && !tiene(c2.subfamilias, sel.subfamilia)) sel.subfamilia = ''
  const c3 = await cat({ linea: sel.linea, familia: sel.familia, subfamilia: sel.subfamilia })
  if (sel.personalidad && !tiene(c3.personalidades, sel.personalidad)) sel.personalidad = ''
  const c4 = await cat({ linea: sel.linea, familia: sel.familia, subfamilia: sel.subfamilia, personalidad: sel.personalidad })
  if (sel.tienda && !tiene(c4.tiendas, sel.tienda)) sel.tienda = ''
  return { sel, cat: { linea: base.lineas, familia: c1.familias, subfamilia: c2.subfamilias, personalidad: c3.personalidades, tienda: c4.tiendas } }
}
