import { createContext, useContext } from 'react'
import type { Catalogo, Estado, Moneda, Opcion, Yo } from './api/tipos'
import { titulo } from './formato'

export interface Ctx {
  yo: Yo
  estado: Estado | null
  catalogo: Catalogo
  meses: string[]
  moneda: Moneda
  mes: string
  setMes: (m: string) => void
  recarga: number
  alCambiarDatos: () => void
}

export const Contexto = createContext<Ctx | null>(null)
export function usarCtx(): Ctx {
  const c = useContext(Contexto)
  if (!c) throw new Error('Contexto sin proveedor')
  return c
}

/** Las listas del catálogo pueden llegar como texto o como {codigo, nombre}. */
export const opciones = (lista: (string | Opcion)[] | undefined): Opcion[] =>
  (lista ?? []).map(x => (typeof x === 'string' ? { codigo: x, nombre: titulo(x) } : { codigo: x.codigo, nombre: titulo(x.nombre) }))

export const tiendaOpciones = (lista: Opcion[] | undefined): Opcion[] =>
  (lista ?? []).map(t => ({ codigo: t.codigo, nombre: `${t.codigo} · ${titulo(t.nombre)}` }))
    .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'))

export const mesesDe = (c: Catalogo): string[] => (c.meses ?? []).map(m => (typeof m === 'string' ? m : m.k))
