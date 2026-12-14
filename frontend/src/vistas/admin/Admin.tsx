import { Fragment, useId, useState, type FormEvent, type ReactNode } from 'react'
import { enviar, url } from '../../api/cliente'
import type { AdminTiendas, CambioAdmin, CambioCampo, CierreAdmin, ConfigTienda, CuerpoTienda, RespVersion, VistaPrevia } from '../../api/tipos'
import { usarDatos } from '../../api/usarDatos'
import { Bloque, Estado, Seg, Selector, Tabla } from '../../componentes/base'
import { tiendaOpciones, usarCtx } from '../../contexto'
import { cod3, fecha, fechaHora, mesTexto, soles, tiendaTxt, titulo, unid } from '../../formato'
import { TXT } from '../../textos'
import { validarTienda, type Errores } from './validacion'
import { SubidaDwh } from './SubidaDwh'
import { VentaReal } from './VentaReal'

const A = TXT.admin
type Pestana = keyof typeof A.pestanas

const clave = (c: string) => (/^\d+$/.test(c) ? String(Number(c)) : c)
const provisional = (c: string) => !/^\d+$/.test(c)

/** Nombre de cada tienda por código: primero el catálogo de tiendas (una sola fuente), luego las listas de administración. */
function usarNombres(extra: { codigo: string; nombre: string }[] = []) {
  const { catalogo } = usarCtx()
  const m = new Map<string, string>()
  for (const t of extra) m.set(clave(t.codigo), t.nombre)
  for (const t of catalogo?.tiendas ?? []) m.set(clave(t.codigo), t.nombre)
  const solo = (codigo: string, defecto?: string | null) => titulo(m.get(clave(codigo)) ?? defecto ?? '')
  return Object.assign((codigo: string | null | undefined, defecto?: string | null) =>
    !codigo ? '' : tiendaTxt(codigo, solo(codigo, defecto) || null), { solo })
}

/** Valor de un cambio según su tipo: fecha, monto (S/), tienda (código · nombre) o texto. */
function valorCambio(c: CambioCampo, v: string | number | null, nombre: ReturnType<typeof usarNombres>): string {
  if (v === null || v === '') return '–'
  if (c.tipo === 'fecha') return fecha(String(v))
  if (c.tipo === 'monto') return soles(Number(v))
  if (c.tipo === 'tienda') return v === 'propia' ? TXT.resumen.propia : nombre(String(v))
  return c.campo === 'Nombre' ? titulo(String(v)) : String(v)
}

function FilasCambios({ cambios, nombre }: { cambios: CambioCampo[]; nombre: ReturnType<typeof usarNombres> }) {
  return (
    <>
      {cambios.map((c, i) => (
        <tr key={i}>
          <td>{c.tienda_codigo ? nombre(c.tienda_codigo, c.tienda_nombre) : ''}</td>
          <td className="izq">{c.campo}</td><td>{valorCambio(c, c.antes, nombre)}</td><td><b>{valorCambio(c, c.despues, nombre)}</b></td>
        </tr>
      ))}
    </>
  )
}

export function Admin() {
  const [p, setP] = useState<Pestana>('tiendas')
  const [aviso, setAviso] = useState<string | null>(null)
  const { recarga, alCambiarDatos } = usarCtx()
  const datos = usarDatos<AdminTiendas>('/api/admin/tiendas', 'admin', recarga)
  const listo = (r: RespVersion) => { setAviso(r.mensaje || A.guardado); alCambiarDatos() }
  return (
    <>
      <VentaReal />
      <SubidaDwh />
      <div className="seg-fila">
        <Seg etiqueta={A.titulo} valor={p} onCambio={x => { setP(x); setAviso(null) }}
          opciones={(Object.keys(A.pestanas) as Pestana[]).map(k => [k, A.pestanas[k]] as const)} />
      </div>
      {aviso && <p className="aviso ok" role="status">{aviso}</p>}
      {p === 'tiendas' && <TiendasProyectadas carga={datos} onListo={listo} />}
      {p === 'nuevas' && <Nuevas carga={datos} onListo={listo} />}
      {p === 'cierres' && <Cierres carga={datos} onListo={listo} />}
      {p === 'plantilla' && <Plantilla onListo={listo} />}
      {p === 'historial' && <Historial />}
    </>
  )
}

type Carga = ReturnType<typeof usarDatos<AdminTiendas>>

function TiendasProyectadas({ carga, onListo }: { carga: Carga; onListo: (r: RespVersion) => void }) {
  const { meses } = usarCtx()
  const [editando, setEditando] = useState<string | null>(null)
  const nombre = usarNombres([...(carga.datos?.elegibles_espejo ?? []), ...(carga.datos?.proyectadas ?? [])])
  if (!carga.datos) return <Estado cargando={carga.cargando} error={carga.error} />
  const d = carga.datos
  const espejo = (c: string | null) => (c === 'propia' ? TXT.resumen.propia : c ? nombre(c) : '–')
  // Cierre y código del DWH: columna solo si alguna tienda lo tiene (siempre están en el formulario)
  const conCierre = d.proyectadas.some(t => t.cierre)
  const conDwh = d.proyectadas.some(t => t.codigo_dwh)
  const columnas = 3 + meses.length + Number(conCierre) + Number(conDwh)
  return (
    <Bloque>
      <Tabla etiqueta={A.pestanas.tiendas}>
        <thead><tr>
          <th scope="col">{TXT.tiendas.colTienda}</th><th scope="col" className="izq">{A.colEspejo}</th>
          {meses.map(m => <th key={m} scope="col">{A.colMonto(mesCorto(m))}</th>)}
          <th scope="col">{A.colApertura}</th>
          {conCierre && <th scope="col">{A.colCierre}</th>}{conDwh && <th scope="col">{A.colDwh}</th>}
        </tr></thead>
        <tbody className="tarjetas">
          {d.proyectadas.map(t => (
            <Fragment key={t.codigo}>
              <tr>
                <td className="izq">
                  <span className="cod">{cod3(t.codigo)}</span><b>{nombre.solo(t.codigo, t.nombre)}</b>{' '}
                  <button type="button" className="boton sec" aria-expanded={editando === t.codigo}
                    onClick={() => setEditando(editando === t.codigo ? null : t.codigo)}>{A.editar}</button>
                </td>
                <Celda rotulo={A.colEspejo} izq>{t.espejo ? espejo(t.espejo) : null}</Celda>
                {meses.map(m => <Celda key={m} rotulo={A.colMonto(mesCorto(m))}>{t.montos[m] === undefined ? null : soles(t.montos[m])}</Celda>)}
                <Celda rotulo={A.colApertura}>{t.apertura ? fecha(t.apertura) : null}</Celda>
                {conCierre && <Celda rotulo={A.colCierre}>{t.cierre ? fecha(t.cierre) : null}</Celda>}
                {conDwh && <Celda rotulo={A.colDwh}>{t.codigo_dwh ? cod3(t.codigo_dwh) : null}</Celda>}
              </tr>
              {editando === t.codigo && (
                <tr className="fila-form"><td colSpan={columnas}>
                  <FormTienda inicial={{ ...t, nombre: nombre.solo(t.codigo, t.nombre) }} elegibles={d.elegibles_espejo} nueva={false}
                    onCancelar={() => setEditando(null)} onListo={r => { setEditando(null); onListo(r) }} />
                </td></tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </Tabla>
    </Bloque>
  )
}

/** «oct», «nov», «dic», «ene». */
const mesCorto = (k: string) => mesTexto(k).slice(0, 3)

/** Celda de la tabla de tiendas: sin dato muestra «–» en escritorio y se oculta en las tarjetas del celular. */
function Celda({ rotulo, izq, children }: { rotulo: string; izq?: boolean; children: ReactNode }) {
  const vacia = children === null || children === undefined || children === ''
  return <td className={[izq ? 'izq' : '', vacia ? 'sin-dato' : ''].filter(Boolean).join(' ') || undefined} data-rotulo={rotulo}>{vacia ? '–' : children}</td>
}

function Nuevas({ carga, onListo }: { carga: Carga; onListo: (r: RespVersion) => void }) {
  const { meses } = usarCtx()
  const [cfg, setCfg] = useState<string | null>(null)
  const [asignar, setAsignar] = useState<{ codigo: string; destino: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const nombre = usarNombres([...(carga.datos?.proyectadas ?? []), ...(carga.datos?.nuevas_detectadas ?? [])])
  if (!carga.datos) return <Estado cargando={carga.cargando} error={carga.error} />
  const d = carga.datos
  const t = d.nuevas_detectadas.find(x => x.codigo === cfg)
  const fuera = d.venta_sin_asignar ?? []
  const confirmarAsignar = async () => {
    if (!asignar) return
    try {
      const r = await enviar<RespVersion>('PUT', `/api/admin/tiendas/${encodeURIComponent(asignar.destino)}`, { codigo_dwh: asignar.codigo })
      setAsignar(null); onListo(r)
    } catch (e) { setError(e instanceof Error ? e.message : TXT.errores.generico); setAsignar(null) }
  }
  return (
    <>
      <Bloque>
        <Tabla etiqueta={A.pestanas.nuevas}>
          <thead><tr><th scope="col">{TXT.tiendas.colTienda}</th><th scope="col">{A.colPrimeraVenta}</th><th scope="col"><span className="sr">{A.configurar}</span></th></tr></thead>
          <tbody>
            {d.nuevas_detectadas.length === 0 && <tr><td colSpan={3} className="vacio">{A.sinNuevas}</td></tr>}
            {d.nuevas_detectadas.map(n => (
              <Fragment key={n.codigo}>
                <tr>
                  <td><span className="cod">{cod3(n.codigo)}</span><b>{titulo(n.nombre)}</b></td>
                  <td>{fecha(n.primera_venta)}</td>
                  <td>
                    {n.sugerida && <button type="button" className="boton" onClick={() => setAsignar({ codigo: n.codigo, destino: n.sugerida! })}>{A.asignar(n.sugerida)}</button>}{' '}
                    <button type="button" className="boton sec" aria-expanded={cfg === n.codigo}
                      onClick={() => setCfg(cfg === n.codigo ? null : n.codigo)}>{A.configurar}</button>
                  </td>
                </tr>
                {t && t.codigo === n.codigo && (
                  <tr className="fila-form"><td colSpan={3}>
                    <FormTienda nueva elegibles={d.elegibles_espejo} onCancelar={() => setCfg(null)}
                      inicial={{ codigo: t.codigo, nombre: t.nombre, espejo: null, montos: Object.fromEntries(meses.map(m => [m, 0])), apertura: t.primera_venta ?? null, cierre: null }}
                      onListo={r => { setCfg(null); onListo(r) }} />
                  </td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </Tabla>
        {error && <p className="aviso err" role="alert">{error}</p>}
        {asignar && (
          <div className="confirmar" role="alertdialog" aria-label={A.confirmarAsignar(nombre(asignar.codigo), nombre(asignar.destino))}>
            <p>{A.confirmarAsignar(nombre(asignar.codigo), nombre(asignar.destino))}</p>
            <button type="button" className="boton" onClick={confirmarAsignar}>{TXT.general.confirmar}</button>
            <button type="button" className="boton sec" onClick={() => setAsignar(null)}>{TXT.general.cancelar}</button>
          </div>
        )}
      </Bloque>
      {fuera.length > 0 && (
        <Bloque titulo={A.ventaFuera} className="esp">
          <Tabla etiqueta={A.ventaFuera}>
            <thead><tr>
              <th scope="col">{TXT.tiendas.colTienda}</th><th scope="col" className="izq">{A.colMotivo}</th>
              <th scope="col">{A.colVenta}</th><th scope="col">{A.colDias}</th>
            </tr></thead>
            <tbody>
              {fuera.map((v, i) => (
                <tr key={i}>
                  <td>{nombre(v.tienda_codigo, v.tienda_nombre)}</td><td className="izq">{v.motivo}</td>
                  <td>{unid(v.unidades)} · {soles(v.soles)}</td>
                  <td>{v.desde === v.hasta ? fecha(v.desde) : `${fecha(v.desde)} – ${fecha(v.hasta)}`}</td>
                </tr>
              ))}
            </tbody>
          </Tabla>
        </Bloque>
      )}
    </>
  )
}

/** Formulario de una tienda: espejo, montos por mes, apertura, cierre y (si su código es provisional) código del DWH. */
export function FormTienda({ inicial, elegibles, nueva, onCancelar, onListo }: {
  inicial: ConfigTienda; elegibles: { codigo: string; nombre: string }[]; nueva: boolean
  onCancelar: () => void; onListo: (r: RespVersion) => void
}) {
  const { meses } = usarCtx()
  const id = useId()
  const [espejo, setEspejo] = useState(inicial.espejo ?? '')
  const [montos, setMontos] = useState<Record<string, string>>(Object.fromEntries(meses.map(m => [m, inicial.montos[m] === undefined ? '' : String(inicial.montos[m])])))
  const [apertura, setApertura] = useState(inicial.apertura ?? '')
  const [cierre, setCierre] = useState(inicial.cierre ?? '')
  const [dwh, setDwh] = useState(inicial.codigo_dwh ?? '')
  const [errores, setErrores] = useState<Errores>({})
  const [confirmar, setConfirmar] = useState(false)
  const [errorServidor, setErrorServidor] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)
  const nombre = tiendaTxt(inicial.codigo, inicial.nombre)
  const conDwh = !nueva && provisional(inicial.codigo)

  const cuerpo = (): CuerpoTienda => ({
    espejo: espejo || null,
    montos: Object.fromEntries(meses.filter(m => montos[m] !== '').map(m => [m, Number(montos[m])])),
    apertura: apertura || null,
    cierre: cierre || null,
    ...(conDwh ? { codigo_dwh: dwh.trim() || null } : {}),
  })
  const montoMal = (m: string) => montos[m] !== '' && !(Number.isFinite(Number(montos[m])) && Number(montos[m]) >= 0)
  const revisar = (e: FormEvent) => {
    e.preventDefault()
    const err = validarTienda(cuerpo(), nueva)
    setErrores(err)
    setErrorServidor(null)
    setConfirmar(Object.keys(err).length === 0)
  }
  const guardar = async () => {
    setEnviando(true)
    try {
      const r = nueva
        ? await enviar<RespVersion>('POST', '/api/admin/tiendas', { codigo: inicial.codigo, nombre: inicial.nombre, ...cuerpo() })
        : await enviar<RespVersion>('PUT', `/api/admin/tiendas/${encodeURIComponent(inicial.codigo)}`, cuerpo())
      onListo(r)
    } catch (e) {
      setErrorServidor(e instanceof Error ? e.message : TXT.errores.generico)
      setConfirmar(false)
    } finally { setEnviando(false) }
  }
  const opcionesEspejo = [...(inicial.espejo === 'propia' ? [{ codigo: 'propia', nombre: TXT.resumen.propia }] : []),
    ...elegibles.filter(x => x.codigo !== inicial.codigo).map(x => ({ codigo: x.codigo, nombre: tiendaTxt(x.codigo, x.nombre) }))]
  const err = (k: keyof Errores) => errores[k] && <span className="error" id={`${id}-${k}`} role="alert">{errores[k]}</span>
  const primerMal = errores.montos ? meses.find(montoMal) : undefined

  return (
    <form className="panel" onSubmit={revisar} noValidate aria-label={nombre}>
      <h3>{nombre}</h3>
      <div className="form-grid">
        <div>
          <Selector id={`${id}-espejo-sel`} etiqueta={A.colEspejo} valor={espejo} onCambio={setEspejo} opciones={opcionesEspejo} vacio={A.elegir}
            invalido={!!errores.espejo} describe={errores.espejo ? `${id}-espejo` : undefined} />
          {err('espejo')}
        </div>
        {meses.map(m => (
          <div className="campo" key={m}>
            <label htmlFor={`${id}-m-${m}`}>{A.campoMonto(mesTexto(m))}</label>
            <input id={`${id}-m-${m}`} type="number" min={0} step="any" inputMode="decimal" value={montos[m]}
              onChange={e => setMontos(s => ({ ...s, [m]: e.target.value }))} aria-invalid={!!errores.montos && montoMal(m)}
              aria-describedby={m === primerMal ? `${id}-montos` : undefined} />
            {m === primerMal && err('montos')}
          </div>
        ))}
        <div className="campo">
          <label htmlFor={`${id}-ap`}>{A.colApertura}</label>
          <input id={`${id}-ap`} type="date" value={apertura} onChange={e => setApertura(e.target.value)} aria-invalid={!!errores.apertura} />
          {err('apertura')}
        </div>
        <div className="campo">
          <label htmlFor={`${id}-ci`}>{A.colCierre}</label>
          <input id={`${id}-ci`} type="date" value={cierre} min={apertura || undefined} onChange={e => setCierre(e.target.value)}
            aria-invalid={!!errores.cierre} aria-describedby={errores.cierre ? `${id}-cierre` : undefined} />
          {err('cierre')}
        </div>
        {conDwh && (
          <div className="campo">
            <label htmlFor={`${id}-dwh`}>{A.colDwh}</label>
            <input id={`${id}-dwh`} type="text" inputMode="numeric" value={dwh} onChange={e => setDwh(e.target.value)} />
          </div>
        )}
      </div>
      {errores.montos && !primerMal && err('montos')}
      {errorServidor && <p className="aviso err" role="alert">{errorServidor}</p>}
      {confirmar ? (
        <div className="confirmar" role="alertdialog" aria-label={A.confirmarGuardar(nombre)}>
          <p>{A.confirmarGuardar(nombre)}</p>
          <button type="button" className="boton" onClick={guardar} disabled={enviando}>{TXT.general.confirmar}</button>
          <button type="button" className="boton sec" onClick={() => setConfirmar(false)}>{TXT.general.cancelar}</button>
        </div>
      ) : (
        <div className="botones">
          <button type="submit" className="boton">{TXT.general.guardar}</button>
          <button type="button" className="boton sec" onClick={onCancelar}>{TXT.general.cancelar}</button>
        </div>
      )}
    </form>
  )
}

function Cierres({ carga, onListo }: { carga: Carga; onListo: (r: RespVersion) => void }) {
  const { catalogo } = usarCtx()
  const [tienda, setTienda] = useState('')
  const [dia, setDia] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [confirmar, setConfirmar] = useState(false)
  const [anular, setAnular] = useState<CierreAdmin | null>(null)
  const nombreDe = usarNombres(carga.datos?.proyectadas ?? [])
  const ops = tiendaOpciones(catalogo.tiendas)
  const nombre = ops.find(o => o.codigo === tienda)?.nombre ?? ''
  const lista = carga.datos?.cierres ?? []
  const revisar = (e: FormEvent) => {
    e.preventDefault()
    const err = !tienda ? A.errTienda : !dia ? A.errFecha : null
    setError(err)
    setConfirmar(!err)
  }
  const guardar = async () => {
    try {
      const r = await enviar<RespVersion>('POST', '/api/admin/cierres', { codigo: tienda, ultimo_dia: dia })
      setConfirmar(false); setTienda(''); setDia('')
      onListo(r)
    } catch (e) { setError(e instanceof Error ? e.message : TXT.errores.generico); setConfirmar(false) }
  }
  const confirmarAnular = async () => {
    if (!anular) return
    try {
      const r = await enviar<RespVersion>('DELETE', `/api/admin/cierres/${encodeURIComponent(anular.codigo)}`)
      setAnular(null); onListo(r)
    } catch (e) { setError(e instanceof Error ? e.message : TXT.errores.generico); setAnular(null) }
  }
  return (
    <>
      <Bloque>
        <form className="panel" onSubmit={revisar} noValidate>
          <div className="form-grid">
            <Selector etiqueta={A.cierreTienda} valor={tienda} onCambio={setTienda} opciones={ops} vacio={A.elegir}
              invalido={error === A.errTienda} describe={error === A.errTienda ? 'cierre-error' : undefined} />
            <div className="campo">
              <label htmlFor="cierre-dia">{A.cierreUltimo}</label>
              <input id="cierre-dia" type="date" value={dia} onChange={e => setDia(e.target.value)} aria-invalid={error === A.errFecha}
                aria-describedby={error === A.errFecha ? 'cierre-error' : undefined} />
            </div>
          </div>
          {error && <p className="aviso err" role="alert" id="cierre-error">{error}</p>}
          {confirmar ? (
            <div className="confirmar" role="alertdialog" aria-label={A.confirmarCierre(nombre, fecha(dia))}>
              <p>{A.confirmarCierre(nombre, fecha(dia))}</p>
              <button type="button" className="boton" onClick={guardar}>{TXT.general.confirmar}</button>
              <button type="button" className="boton sec" onClick={() => setConfirmar(false)}>{TXT.general.cancelar}</button>
            </div>
          ) : <div className="botones"><button type="submit" className="boton">{A.cierreBoton}</button></div>}
        </form>
      </Bloque>
      <Bloque titulo={A.cierresProgramados} className="esp">
        <Tabla etiqueta={A.cierresProgramados}>
          <thead><tr><th scope="col">{TXT.tiendas.colTienda}</th><th scope="col">{A.cierreUltimo}</th><th scope="col"><span className="sr">{A.anular}</span></th></tr></thead>
          <tbody>
            {lista.length === 0 && <tr><td colSpan={3} className="vacio">{A.sinCierres}</td></tr>}
            {lista.map(c => (
              <tr key={c.codigo}>
                <td>{nombreDe(c.codigo, c.tienda)}</td><td>{fecha(c.ultimo_dia)}</td>
                <td>{c.anulable && <button type="button" className="boton sec" onClick={() => setAnular(c)}>{A.anular}</button>}</td>
              </tr>
            ))}
          </tbody>
        </Tabla>
        {anular && (
          <div className="confirmar" role="alertdialog" aria-label={A.confirmarAnular(nombreDe(anular.codigo, anular.tienda))}>
            <p>{A.confirmarAnular(nombreDe(anular.codigo, anular.tienda))}</p>
            <button type="button" className="boton" onClick={confirmarAnular}>{TXT.general.confirmar}</button>
            <button type="button" className="boton sec" onClick={() => setAnular(null)}>{TXT.general.cancelar}</button>
          </div>
        )}
      </Bloque>
    </>
  )
}

function Plantilla({ onListo }: { onListo: (r: RespVersion) => void }) {
  const [archivo, setArchivo] = useState<File | null>(null)
  const [previa, setPrevia] = useState<VistaPrevia | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)
  const nombre = usarNombres()
  const form = () => { const f = new FormData(); if (archivo) f.append('archivo', archivo); return f }
  const revisar = async (e: FormEvent) => {
    e.preventDefault()
    if (!archivo) return
    setEnviando(true); setError(null); setPrevia(null)
    try { setPrevia(await enviar<VistaPrevia>('POST', '/api/admin/plantilla', form())) }
    catch (x) { setError(x instanceof Error ? x.message : TXT.errores.generico) }
    finally { setEnviando(false) }
  }
  const aplicar = async () => {
    setEnviando(true); setError(null)
    try { const r = await enviar<RespVersion>('POST', url('/api/admin/plantilla', { confirmar: 1 }), form()); setPrevia(null); setArchivo(null); onListo(r) }
    catch (x) { setError(x instanceof Error ? x.message : TXT.errores.generico) }
    finally { setEnviando(false) }
  }
  const hayErrores = (previa?.errores ?? []).length > 0
  return (
    <Bloque ayuda={A.plantillaAyuda}
      acciones={<a className="boton sec" href="/api/admin/plantilla" download>{A.plantillaDescargar}</a>}>
      <form className="panel" onSubmit={revisar}>
        <div className="campo">
          <label htmlFor="plantilla-archivo">{A.plantillaArchivo}</label>
          <input id="plantilla-archivo" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            onChange={e => { setArchivo(e.target.files?.[0] ?? null); setPrevia(null) }} />
        </div>
        <div className="botones"><button type="submit" className="boton" disabled={!archivo || enviando}>{A.plantillaRevisar}</button></div>
      </form>
      {error && <p className="aviso err" role="alert">{error}</p>}
      {previa && (
        <>
          {hayErrores && <ul className="aviso err" role="alert">{previa.errores!.map((x, i) => <li key={i}>{x}</li>)}</ul>}
          {previa.cambios.length === 0 ? <p className="aviso">{previa.mensaje || A.plantillaSinCambios}</p> : (
            <Tabla etiqueta={A.plantillaRevisar}>
              <thead><tr><th scope="col">{TXT.tiendas.colTienda}</th><th scope="col" className="izq">{A.colCampo}</th><th scope="col">{A.colAntes}</th><th scope="col">{A.colDespues}</th></tr></thead>
              <tbody><FilasCambios cambios={previa.cambios} nombre={nombre} /></tbody>
            </Tabla>
          )}
          {previa.cambios.length > 0 && !hayErrores && (
            <div className="botones"><button type="button" className="boton" onClick={aplicar} disabled={enviando}>{A.plantillaAplicar}</button></div>
          )}
        </>
      )}
    </Bloque>
  )
}

function Historial() {
  const { recarga } = usarCtx()
  const { datos, error, cargando } = usarDatos<CambioAdmin[] | { cambios: CambioAdmin[] }>('/api/admin/cambios', 'historial', recarga)
  const nombre = usarNombres()
  if (!datos) return <Estado cargando={cargando} error={error} />
  const lista = Array.isArray(datos) ? datos : datos.cambios
  return (
    <Bloque>
      <Tabla etiqueta={A.pestanas.historial} alta>
        <thead><tr>
          <th scope="col">{A.colFecha}</th><th scope="col" className="izq">{A.colUsuario}</th><th scope="col" className="izq">{A.colAccion}</th>
          <th scope="col" className="izq">{A.colDetalle}</th>
        </tr></thead>
        <tbody>
          {lista.length === 0 && <tr><td colSpan={4} className="vacio">{A.sinCambios}</td></tr>}
          {lista.map((c, i) => (
            <tr key={i}>
              <td>{fechaHora(c.fecha)}</td>
              <td className="izq">{c.usuario ?? '–'}</td><td className="izq">{c.accion}</td>
              <td className="izq largo">
                {c.cambios && c.cambios.length > 0
                  ? c.cambios.map((x, j) => (
                    <div key={j}>
                      {x.tienda_codigo ? `${nombre(x.tienda_codigo, x.tienda_nombre)} · ` : ''}{x.campo}: {valorCambio(x, x.antes, nombre)} → <b>{valorCambio(x, x.despues, nombre)}</b>
                    </div>))
                  : c.detalle}
              </td>
            </tr>
          ))}
        </tbody>
      </Tabla>
    </Bloque>
  )
}
