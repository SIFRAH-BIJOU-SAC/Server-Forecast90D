import { useEffect, useState } from 'react'
import { esCancelado, obtener } from './cliente'

export interface Carga<T> { datos: T | null; error: string | null; cargando: boolean }

/** Pide `ruta` (null = no pedir). Si la ruta cambia, el pedido anterior de la misma clave se cancela. */
export function usarDatos<T>(ruta: string | null, clave?: string, recarga = 0): Carga<T> {
  const [estado, setEstado] = useState<Carga<T>>({ datos: null, error: null, cargando: !!ruta })
  useEffect(() => {
    if (!ruta) return
    let vigente = true
    setEstado(e => ({ ...e, cargando: true, error: null }))
    obtener<T>(ruta, clave)
      .then(d => { if (vigente) setEstado({ datos: d, error: null, cargando: false }) })
      .catch(e => {
        if (!vigente || esCancelado(e)) return
        setEstado(s => ({ ...s, error: e instanceof Error ? e.message : String(e), cargando: false }))
      })
    return () => { vigente = false }
  }, [ruta, clave, recarga])
  return estado
}
