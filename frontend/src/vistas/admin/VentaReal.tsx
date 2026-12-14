import { useCallback, useEffect, useRef, useState } from 'react'
import { ErrorApi, enviar } from '../../api/cliente'
import type { CorridaVenta, EstadoVenta } from '../../api/tipos'
import { usarCtx } from '../../contexto'
import { fechaHora } from '../../formato'
import { TXT } from '../../textos'

const V = TXT.admin.venta
const REFRESCO_MS = 5000
const ruta = '/api/admin/venta'

/** «2026-12-11» → «11-12». */
const diaMes = (iso: string | null | undefined) => (iso ? `${iso.slice(8, 10)}-${iso.slice(5, 7)}` : '–')

/** «hoy 08:31» o «el 11-12 08:31» (hora de Lima). */
function cuando(iso: string | null | undefined): string {
  if (!iso) return ''
  const t = fechaHora(iso)
  const hoy = fechaHora(new Date().toISOString()).slice(0, 10)
  return t.slice(0, 10) === hoy ? V.hoy(t.slice(11)) : V.el(t.slice(0, 5), t.slice(11))
}

const hora = (iso: string | null | undefined) => (iso ? fechaHora(iso).slice(11) : '')

function origen(c: CorridaVenta): string {
  if (c.origen === 'boton') return V.por(c.quien)
  return c.origen === 'reintento' ? V.reintento : V.automatica
}

function iniciadaPor(c: CorridaVenta): string {
  if (c.origen === 'boton') return c.quien
  return c.origen === 'reintento' ? V.reintentoDe(c.turno) : V.tarea(c.turno)
}

async function leerEstado(): Promise<EstadoVenta> {
  const r = await fetch(ruta, { credentials: 'same-origin', headers: { Accept: 'application/json' }, cache: 'no-store' })
  if (!r.ok) {
    let detalle = TXT.errores.carga
    try { const j = await r.json(); if (j && typeof j.detalle === 'string') detalle = j.detalle } catch { /* sin JSON */ }
    throw new ErrorApi(r.status, detalle)
  }
  return r.json()
}

/** Tarjeta «Venta real» del admin: estado de la última actualización y botón de respaldo «Actualizar ventas». */
export function VentaReal() {
  const { alCambiarDatos } = usarCtx()
  const [estado, setEstado] = useState<EstadoVenta | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [resultado, setResultado] = useState<{ ok: boolean; texto: string; detalle: string } | null>(null)
  const [enviando, setEnviando] = useState(false)
  const mia = useRef<number | null>(null)          // corrida lanzada desde esta pantalla (para el refresco)
  const [miaId, setMiaId] = useState<number | null>(null)   // la misma, para mostrarla
  const enCursoAntes = useRef<number | null>(null)
  const [errorRefresco, setErrorRefresco] = useState<string | null>(null)   // falla al leer el estado (se reintenta)

  const revisar = useCallback(() => {
    leerEstado().then(e => {
      setErrorRefresco(null)
      setEstado(e)
      const previa = enCursoAntes.current
      enCursoAntes.current = e.en_curso?.id ?? null
      if (previa !== null && e.en_curso === null && e.ultima) {     // terminó una corrida que se estaba mirando
        if (e.ultima.resultado === 'ok') alCambiarDatos()          // la nueva versión publicada llega a todas las vistas
        if (mia.current === e.ultima.id) {
          setResultado(e.ultima.resultado === 'ok'
            ? { ok: true, texto: V.cargada(diaMes(e.ultima.venta_hasta ?? e.venta_hasta), hora(e.ultima.fin)), detalle: '' }
            : { ok: false, texto: V.error(e.ultima.mensaje), detalle: e.ultima.detalle })
          mia.current = null
          setMiaId(null)
        }
      }
    }).catch(err => setErrorRefresco(err instanceof ErrorApi ? err.message : TXT.errores.carga))   // red caída: texto propio
  }, [alCambiarDatos])

  useEffect(() => { revisar() }, [revisar])

  const enCurso = estado?.en_curso ?? null
  const enCursoId = enCurso?.id ?? null
  const sinEstado = estado === null
  useEffect(() => {                                  // refresco cada 5 s mientras haya una en curso o no se haya podido leer
    if (enCursoId === null && !sinEstado) return     // el estado (la primera lectura falló); para al obtenerlo
    const t = window.setInterval(revisar, REFRESCO_MS)
    return () => window.clearInterval(t)
  }, [enCursoId, sinEstado, revisar])

  const actualizar = async () => {
    setEnviando(true); setError(null); setResultado(null)
    try {
      const e = await enviar<EstadoVenta>('POST', ruta)
      mia.current = e.en_curso?.id ?? null
      setMiaId(mia.current)
      enCursoAntes.current = e.en_curso?.id ?? null
      setEstado(e)
    } catch (err) {
      setError(err instanceof Error ? err.message : TXT.errores.generico)
      revisar()
    } finally {
      setEnviando(false)
    }
  }

  const u = estado?.ultima ?? null
  const fallo = u?.resultado === 'falla'
  let linea = estado ? V.al(diaMes(estado.venta_hasta)) : ''
  if (estado && u) linea = fallo ? V.falla(cuando(u.fin ?? u.inicio), u.mensaje) : V.ok(diaMes(estado.venta_hasta), cuando(u.fin), origen(u))
  const propia = enCurso !== null && miaId === enCurso.id

  return (
    <section className="venta-real" aria-labelledby="venta-real-titulo">
      <h2 id="venta-real-titulo">{V.titulo}</h2>
      {estado && !resultado && <p className="estado-venta" role="status">{linea}</p>}
      {estado && fallo && u?.detalle && !resultado && (
        <details><summary>{V.verDetalle}</summary><pre>{u.detalle}</pre></details>
      )}
      <div className="botones">
        <button type="button" className={fallo ? 'boton' : 'boton gris'} onClick={actualizar}
          disabled={!estado || enviando || enCurso !== null}>
          {propia || enviando ? V.actualizando : V.boton}
        </button>
        {enCurso !== null && !propia && <span className="ayuda">{V.enCurso(iniciadaPor(enCurso))}</span>}
      </div>
      {resultado && (
        <div className={`aviso ${resultado.ok ? 'ok' : 'err'}`} role="status">
          {resultado.texto}
          {resultado.detalle && <details><summary>{V.verDetalle}</summary><pre>{resultado.detalle}</pre></details>}
        </div>
      )}
      {error && <p className="aviso err" role="alert">{error}</p>}
      {errorRefresco && !error && <p className="aviso err" role="alert">{errorRefresco}</p>}
      <p className="ayuda">{V.ayuda}</p>
    </section>
  )
}
