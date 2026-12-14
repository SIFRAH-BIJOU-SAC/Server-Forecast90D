import { useCallback, useEffect, useRef, useState } from 'react'
import { ErrorApi, enviar } from '../../api/cliente'
import type { CorridaSubida, EstadoSubida } from '../../api/tipos'
import { fecha, fechaHora, num } from '../../formato'
import { TXT } from '../../textos'

const S = TXT.admin.subida
const V = TXT.admin.venta
const REFRESCO_MS = 5000
const ruta = '/api/admin/subida-dwh'

/** «hoy 08:31» o «el 11-12 08:31» (hora de Lima). */
function cuando(iso: string | null | undefined): string {
  if (!iso) return ''
  const t = fechaHora(iso)
  const hoy = fechaHora(new Date().toISOString()).slice(0, 10)
  return t.slice(0, 10) === hoy ? V.hoy(t.slice(11)) : V.el(t.slice(0, 5), t.slice(11))
}

async function leerEstado(): Promise<EstadoSubida> {
  const r = await fetch(ruta, { credentials: 'same-origin', headers: { Accept: 'application/json' }, cache: 'no-store' })
  if (!r.ok) {
    let detalle = TXT.errores.carga
    try { const j = await r.json(); if (j && typeof j.detalle === 'string') detalle = j.detalle } catch { /* sin JSON */ }
    throw new ErrorApi(r.status, detalle)
  }
  return r.json()
}

type Resultado = { ok: boolean; texto: string; extra: string; detalle: string }

function resultadoDe(c: CorridaSubida): Resultado {
  const r = c.resumen
  if (c.resultado === 'ok' && r) return { ok: true, texto: S.ok(num(r.borradas), num(r.insertadas)), extra: '', detalle: '' }
  const extra = r && r.insertadas !== null
    ? `${S.escritas(num(r.borradas), num(r.insertadas))}${r.coincide === false ? ' ' + S.coincideNo : ''}` : ''
  return { ok: false, texto: S.error(c.mensaje), extra, detalle: c.detalle }
}

/** Tarjeta «Subir pronóstico al DWH» del admin: vista previa, confirmación, estado en curso y resultado. */
export function SubidaDwh() {
  const [estado, setEstado] = useState<EstadoSubida | null>(null)
  const [confirmar, setConfirmar] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [errorRefresco, setErrorRefresco] = useState<string | null>(null)
  const [resultado, setResultado] = useState<Resultado | null>(null)
  const [enviando, setEnviando] = useState(false)
  const mia = useRef<number | null>(null)
  const [miaId, setMiaId] = useState<number | null>(null)
  const enCursoAntes = useRef<number | null>(null)

  const revisar = useCallback(() => {
    leerEstado().then(e => {
      setErrorRefresco(null)
      setEstado(e)
      const previa = enCursoAntes.current
      enCursoAntes.current = e.en_curso?.id ?? null
      if (previa !== null && e.en_curso === null && e.ultima && mia.current === e.ultima.id) {
        setResultado(resultadoDe(e.ultima))
        mia.current = null
        setMiaId(null)
      }
    }).catch(err => setErrorRefresco(err instanceof ErrorApi ? err.message : TXT.errores.carga))
  }, [])

  useEffect(() => { revisar() }, [revisar])

  const enCurso = estado?.en_curso ?? null
  const enCursoId = enCurso?.id ?? null
  const sinEstado = estado === null
  useEffect(() => {                                  // refresco cada 5 s mientras haya una en curso o falte el estado
    if (enCursoId === null && !sinEstado) return
    const t = window.setInterval(revisar, REFRESCO_MS)
    return () => window.clearInterval(t)
  }, [enCursoId, sinEstado, revisar])

  const subir = async () => {
    setConfirmar(false); setEnviando(true); setError(null); setResultado(null)
    try {
      const e = await enviar<EstadoSubida>('POST', ruta)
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

  const vp = estado?.vista_previa
  const u = estado?.ultima ?? null
  const propia = enCurso !== null && miaId === enCurso.id
  let linea = ''
  if (estado) linea = !u ? S.nunca : u.resultado === 'ok' ? S.ultimaOk(cuando(u.fin), u.quien) : S.ultimaFalla(cuando(u.fin ?? u.inicio), u.mensaje)

  return (
    <section className="venta-real" aria-labelledby="subida-dwh-titulo">
      <h2 id="subida-dwh-titulo">{S.titulo}</h2>
      {estado && !resultado && !enCurso && <p className="estado-venta" role="status">{linea}</p>}
      {vp?.error && <p className="aviso err">{vp.error}</p>}
      {confirmar && vp && !vp.error ? (
        <div className="confirmar" role="alertdialog" aria-label={S.confirmarTitulo}>
          <p>{S.confirmarTitulo}</p>
          <ul className="previa-subida">
            <li>{S.rango(fecha(vp.desde), fecha(vp.hasta), vp.dias ?? 0)}</li>
            <li>{S.tiendas(num(vp.tiendas))}</li>
            <li>{S.filas(num(vp.filas))}</li>
            <li>{S.unidades(num(vp.unidades))}</li>
          </ul>
          {!!vp.por_linea?.length && (
            <details><summary>{S.porLinea}</summary>
              <ul className="previa-subida">{vp.por_linea.map(l => <li key={l.linea}>{l.linea}: {num(l.unidades)}</li>)}</ul>
            </details>
          )}
          <p className="aviso err">{S.aviso}</p>
          <button type="button" className="boton" onClick={subir}>{S.subir}</button>
          <button type="button" className="boton gris" onClick={() => setConfirmar(false)}>{S.cancelar}</button>
        </div>
      ) : (
        <div className="botones">
          <button type="button" className="boton gris" onClick={() => { setResultado(null); setError(null); setConfirmar(true) }}
            disabled={!estado || enviando || enCurso !== null || !!vp?.error}>
            {propia || enviando ? S.subiendo : S.boton}
          </button>
          {enCurso !== null && !propia && <span className="ayuda">{S.enCurso(enCurso.quien)}</span>}
        </div>
      )}
      {resultado && (
        <div className={`aviso ${resultado.ok ? 'ok' : 'err'}`} role="status">
          {resultado.texto}
          {resultado.extra && <> {resultado.extra}</>}
          {resultado.detalle && <details><summary>{V.verDetalle}</summary><pre>{resultado.detalle}</pre></details>}
        </div>
      )}
      {error && <p className="aviso err" role="alert">{error}</p>}
      {errorRefresco && !error && <p className="aviso err" role="alert">{errorRefresco}</p>}
      <p className="ayuda">{S.ayuda}</p>
    </section>
  )
}
