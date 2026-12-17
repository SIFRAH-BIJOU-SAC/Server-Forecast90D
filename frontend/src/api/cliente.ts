// Cliente HTTP: misma sesión (cookie), CSRF en POST/PUT/DELETE, caché en memoria por URL,
// un solo pedido a la vez por URL y cancelación del pedido anterior de una misma clave (filtros).
// El ETag lo respeta el navegador (caché HTTP): aquí no se toca.
import { TXT } from '../textos'

export class ErrorApi extends Error {
  estado: number
  constructor(estado: number, detalle: string) {
    super(detalle)
    this.estado = estado
  }
}

let csrf = ''
export const fijarCsrf = (t: string) => { csrf = t }

let alPerderSesion: () => void = () => {}
export const siPierdeSesion = (f: () => void) => { alPerderSesion = f }
export const notificarSesionPerdida = () => alPerderSesion()

const cache = new Map<string, unknown>()
const enCurso = new Map<string, { promesa: Promise<unknown>; ctrl: AbortController }>()
const ultimoDeClave = new Map<string, string>()   // clave → URL del último pedido

export function limpiarCache() {
  for (const { ctrl } of enCurso.values()) ctrl.abort()
  enCurso.clear()
  ultimoDeClave.clear()
  cache.clear()
}
export const enCache = (url: string) => cache.has(url)

async function leerError(r: Response): Promise<ErrorApi> {
  let detalle = TXT.errores.generico
  try {
    const j = await r.json()
    if (j && typeof j.detalle === 'string' && j.detalle) detalle = j.detalle
  } catch { /* sin cuerpo JSON */ }
  if (r.status === 401) notificarSesionPerdida()
  return new ErrorApi(r.status, detalle)
}

export const esCancelado = (e: unknown) => e instanceof DOMException && e.name === 'AbortError'

/** GET con caché. `clave` agrupa pedidos que se reemplazan entre sí (p. ej. los filtros de una vista). */
export function obtener<T>(url: string, clave?: string): Promise<T> {
  if (cache.has(url)) return Promise.resolve(cache.get(url) as T)
  if (clave) {
    const previo = ultimoDeClave.get(clave)
    if (previo && previo !== url) enCurso.get(previo)?.ctrl.abort()
    ultimoDeClave.set(clave, url)
  }
  const ya = enCurso.get(url)
  if (ya) return ya.promesa as Promise<T>
  const ctrl = new AbortController()
  const promesa = (async () => {
    try {
      const r = await fetch(url, { cache: 'no-cache', credentials: 'same-origin', signal: ctrl.signal, headers: { Accept: 'application/json' } })
      if (!r.ok) throw await leerError(r)
      const datos = await r.json()
      ctrl.signal.throwIfAborted()
      cache.set(url, datos)
      return datos
    } finally {
      if (enCurso.get(url)?.ctrl === ctrl) enCurso.delete(url)
    }
  })()
  enCurso.set(url, { promesa, ctrl })
  return promesa as Promise<T>
}

/** POST, PUT o DELETE con la cabecera X-CSRF-Token. */
export async function enviar<T>(metodo: 'POST' | 'PUT' | 'DELETE', url: string, cuerpo?: unknown): Promise<T> {
  const headers: Record<string, string> = { 'X-CSRF-Token': csrf, Accept: 'application/json' }
  let body: BodyInit | undefined
  if (cuerpo instanceof FormData) body = cuerpo
  else if (cuerpo !== undefined) { body = JSON.stringify(cuerpo); headers['Content-Type'] = 'application/json' }
  const r = await fetch(url, { method: metodo, credentials: 'same-origin', headers, body })
  if (!r.ok) throw await leerError(r)
  const texto = await r.text()
  return (texto ? JSON.parse(texto) : {}) as T
}

/** Arma una URL con parámetros, sin los vacíos y en orden fijo (misma clave de caché). */
export function url(ruta: string, params: Record<string, string | number | null | undefined> = {}): string {
  const q = Object.keys(params).sort()
    .filter(k => params[k] !== null && params[k] !== undefined && params[k] !== '')
    .map(k => `${encodeURIComponent(k)}=${encodeURIComponent(String(params[k]))}`)
  return q.length ? `${ruta}?${q.join('&')}` : ruta
}
