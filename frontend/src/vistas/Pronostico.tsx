import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { esCancelado, obtener, url } from '../api/cliente'
import type { Dia, Dimension, NodoDetalle, Opcion } from '../api/tipos'
import { resolverCascada, type Cascada, type Filtro, type Seleccion } from '../cascada'
import { usarDatos } from '../api/usarDatos'
import { Bloque, BuscaTienda, Estado, Kpi, Mini, Pestanas, Seg, Selector, Tabla, Tag } from '../componentes/base'
import { descargar, xlsx } from '../componentes/excel'
import { conDatos, hojasPronostico, nombreArchivo, type MesTarjeta, type PronApi } from '../componentes/excelPronostico'
import { COLORES, Grafico, type Serie } from '../componentes/Grafico'
import { opciones, tiendaOpciones, usarCtx } from '../contexto'
import { diaCorto, diaLargo, fecha, mesTexto, mesTitulo, num, pct, soles, titulo, tonoVar, tonoWape, unid, valor } from '../formato'
import { TXT } from '../textos'
import { InformeAnillo } from './InformeAnillo'
import { Semanas } from './Resumen'

export type PestanaPron = 'mes' | 'desglose' | 'detalle' | 'semanas'
const PESTANAS: PestanaPron[] = ['mes', 'desglose', 'detalle', 'semanas']
const FILTROS: Filtro[] = ['tienda', 'linea', 'familia', 'subfamilia', 'personalidad']
const VACIO: Seleccion = { tienda: '', linea: '', familia: '', subfamilia: '', personalidad: '' }
type Vista = 'semana' | 'dia' | 'acum'
type Ventana = '26' | '52' | '0'
const DIMS: Dimension[] = ['linea', 'familia', 'tienda', 'personalidad', 'subfamilia']

/** Cifra sola: unidades con «u», soles con «S/». */
const solo = (v: number | null | undefined, m: 'u' | 's') => (m === 's' ? soles(v) : unid(v))
/** «dic 2025». */
const mesCorto = (k: string) => `${mesTexto(k).slice(0, 3)} ${k.slice(0, 4)}`
const mesAnterior = (k: string) => { const [y, m] = k.split('-').map(Number); return `${y - 1}-${String(m).padStart(2, '0')}` }

export function Pronostico({ pestana }: { pestana: PestanaPron }) {
  const { catalogo, moneda, mes, meses, setMes, estado, recarga } = usarCtx()
  const [sel, setSel] = useState<Seleccion>(VACIO)       // lo que muestran los selectores
  const [selOk, setSelOk] = useState<Seleccion>(VACIO)   // la última combinación con datos (la que se pide)
  const [cas, setCas] = useState<Cascada['cat'] | null>(null)   // opciones en cascada según los filtros elegidos
  const [errCat, setErrCat] = useState(false)                     // /api/catalogo falló: la selección no se pudo validar
  const [vista, setVista] = useState<Vista>('semana')
  const [ventana, setVentana] = useState<Ventana>('52')
  const [dim, setDim] = useState<Dimension>('linea')
  const [panel, setPanel] = useState(false)   // celular: panel de filtros abierto
  // el detalle usa la tienda del filtro (un solo control de tienda)
  const params = { mes, ...selOk, desglose: dim, detalle_tienda: selOk.tienda }
  const ruta = url('/api/pronostico', { ...params, moneda })
  const { datos, error, cargando } = usarDatos<PronApi>(mes && pestana !== 'semanas' ? ruta : null, 'pronostico', recarga)

  // Cascada (línea → familia → subfamilia → personalidad → tienda): si un valor elegido deja de existir con los de arriba
  // (p. ej. la familia al cambiar la línea) se limpia antes de pedir la vista, que siempre usa la última combinación válida.
  const nFiltros = FILTROS.filter(f => sel[f]).length
  const rutaCat = url('/api/catalogo', sel)
  useEffect(() => {
    let vigente = true
    resolverCascada(sel, catalogo).then(r => {
      if (!vigente) return
      if (FILTROS.some(f => r.sel[f] !== sel[f])) { setSel(r.sel); return }
      setCas(r.cat); setSelOk(sel); setErrCat(false)
    }).catch(e => { if (vigente && !esCancelado(e)) setErrCat(true) })   // sin validar no se pide: queda la última válida
    return () => { vigente = false }
  }, [rutaCat, catalogo, recarga]) // eslint-disable-line react-hooks/exhaustive-deps

  const listas: Record<Filtro, { codigo: string; nombre: string }[]> = useMemo(() => ({
    tienda: tiendaOpciones((cas?.tienda ?? catalogo.tiendas) as Opcion[]),
    linea: opciones(cas?.linea ?? catalogo.lineas),
    familia: opciones(cas?.familia ?? catalogo.familias),
    subfamilia: opciones(cas?.subfamilia ?? catalogo.subfamilias),
    personalidad: opciones(cas?.personalidad ?? catalogo.personalidades),
  }), [catalogo, cas])

  const fijar = useCallback((f: Filtro, v: string) => setSel(s => ({ ...s, [f]: v })), [])
  const fmt = useCallback((v: number) => solo(v, moneda), [moneda])
  const nombreTienda = listas.tienda.find(t => t.codigo === selOk.tienda)?.nombre

  // «Descargar Excel»: lo que se ve, en unidades y en soles (la otra moneda se pide a la API con los mismos filtros)
  const [preparando, setPreparando] = useState(false)
  const [errExcel, setErrExcel] = useState<string | null>(null)
  const bajarExcel = async () => {
    if (!datos) return
    setPreparando(true); setErrExcel(null)
    try {
      const otra = await obtener<PronApi>(url('/api/pronostico', { ...params, moneda: moneda === 'u' ? 's' : 'u' }))
      const [du, ds] = moneda === 'u' ? [datos, otra] : [otra, datos]
      const elegidos = FILTROS.filter(f => selOk[f])
      const hojas = hojasPronostico(du, ds, {
        filtros: FILTROS.map(f => [TXT.filtros[f], listas[f].find(o => o.codigo === selOk[f])?.nombre ?? (f === 'tienda' ? TXT.general.todasTiendas : TXT.general.todas)]),
        dim, moneda, datosAl: fecha(estado?.venta_hasta), ultimoPron: fecha(estado?.ultimo_pronostico),
        tiendaDetalle: nombreTienda ?? TXT.general.todasTiendas,
      })
      descargar(nombreArchivo(elegidos.map(f => listas[f].find(o => o.codigo === selOk[f])?.nombre ?? selOk[f]), new Date()), xlsx(hojas))
    } catch {
      setErrExcel(TXT.c1.excelError)
    } finally {
      setPreparando(false)
    }
  }

  const selectorMes = <Seg etiqueta={TXT.general.mes} valor={mes} onCambio={setMes} opciones={meses.map(m => [m, mesTitulo(m)] as const)} />

  return (
    <>
      <button type="button" className="boton sec btn-filtros" aria-expanded={panel} aria-controls="panel-filtros" onClick={() => setPanel(!panel)}>
        {TXT.ux.filtros(nFiltros)}</button>
      <div id="panel-filtros" className={`filtros${panel ? ' abierto' : ''}`}>
        {FILTROS.map(f => f === 'tienda'
          ? <BuscaTienda key={f} etiqueta={TXT.filtros.tienda} valor={sel.tienda} opciones={listas.tienda} vacio={TXT.general.todasTiendas}
              onCambio={v => fijar('tienda', v)} />
          : <Selector key={f} etiqueta={TXT.filtros[f]} valor={sel[f]} opciones={listas[f]} activo={!!sel[f]}
              vacio={TXT.general.todas} onCambio={v => fijar(f, v)} />)}
        <div className="filtros-acc">
          <button type="button" className="limpiar" disabled={!nFiltros} onClick={() => setSel(VACIO)}>{TXT.general.limpiar}</button>
          {pestana !== 'semanas' && <button type="button" className="boton sec" disabled={!datos || preparando} onClick={bajarExcel}>
            <span aria-hidden="true">⬇ </span>{preparando ? TXT.c1.excelPreparando : TXT.c1.excel}</button>}
          <button type="button" className="boton btn-listo" onClick={() => setPanel(false)}>{TXT.ux.cerrarFiltros}</button>
        </div>
      </div>
      {errCat && <p className="aviso err" role="alert">{TXT.ux.errorCatalogo}</p>}
      {errExcel && <p className="aviso err" role="alert">{errExcel}</p>}

      <Pestanas base="pronostico" actual={pestana} etiqueta={`${TXT.ux.pestanas} · ${TXT.menu.pronostico}`}
        opciones={PESTANAS.map(p => [p, TXT.ux.pron[p]] as const)} />

      {selOk.familia === 'ANILLO' &&
        (!selOk.linea || selOk.linea === 'BISUTERIA') && <InformeAnillo key={selOk.personalidad} personalidad={selOk.personalidad} />}
      {pestana === 'semanas' && <>{selectorMes}<Semanas filtros={selOk} /></>}
      {pestana !== 'semanas' && <Estado cargando={cargando && !datos} error={error} />}
      {pestana !== 'semanas' && datos && (
        <div className={cargando ? 'atenuado' : ''} aria-busy={cargando}>
          {pestana === 'mes' && (
            <>
              <Tarjetas meses={datos.meses ?? []} mes={mes} setMes={setMes} unaTienda={!!datos.una_tienda} />
              <Kpis d={datos} mes={mes} />
              <div className="grid2">
                <Bloque ayuda={vista === 'dia' ? TXT.c1.grafAyuda.dia : undefined}
                  acciones={<>
                    <Seg etiqueta={TXT.c1.vistaGrafico} valor={vista} onCambio={setVista}
                      opciones={[['acum', TXT.pron.vistas.acum], ['dia', TXT.pron.vistas.dia], ['semana', TXT.pron.vistas.semana]] as const} />
                    {vista === 'semana' && <Seg etiqueta={TXT.c1.rango} valor={ventana} onCambio={setVentana}
                      opciones={[['26', TXT.c1.rangos.r26], ['52', TXT.c1.rangos.r52], ['0', TXT.c1.rangos.todo]] as const} />}
                  </>}>
                  <GraficoMes d={datos} vista={vista} ventana={Number(ventana)} hoy={estado?.venta_hasta ?? ''} fmt={fmt}
                    etiqueta={vista === 'acum' ? TXT.pron.grafTitulo[moneda].acum(mesTexto(mes).split(' ')[0]) : TXT.pron.grafTitulo[moneda][vista]} />
                </Bloque>
                <Bloque titulo={TXT.pron.diario}>
                  <TablaDiaria d={datos} hoy={estado?.venta_hasta ?? ''} />
                </Bloque>
              </div>
            </>
          )}
          {pestana === 'desglose' && <>{selectorMes}<Desglose d={datos} sel={selOk} dim={dim} setDim={setDim} onFiltrar={fijar} /></>}
          {pestana === 'detalle' && <>{selectorMes}<Detalle raiz={datos.detalle_tienda} tienda={selOk.tienda} /></>}
        </div>
      )}
    </>
  )
}

function Tarjetas({ meses, mes, setMes, unaTienda }: { meses: MesTarjeta[]; mes: string; setMes: (m: string) => void; unaTienda: boolean }) {
  const { moneda } = usarCtx()
  if (!meses.length) return null
  return (
    <div className="meses" role="group" aria-label={TXT.c1.meses}>
      {meses.map(m => {
        const fr = m.total ? Math.max(0, Math.min(100, 100 * m.real / m.total)) : 0
        const est = m.estado === 'proyectado' ? 'e-proy' : m.estado === 'en curso' ? 'e-curso' : 'e-cerr'
        return (
          <button key={m.mes} type="button" className={`mes${m.mes === mes ? ' on' : ''}`} aria-pressed={m.mes === mes} onClick={() => setMes(m.mes)}>
            <span className="mes-t"><span>{mesTitulo(m.mes)}</span><span className={est}>{TXT.c1.estado[m.estado] ?? m.estado}</span></span>
            <span className="mes-v">{solo(m.total, moneda)}</span>
            <span className="mes-d">
              <Tag tono={tonoVar(m.var)}>{pct(m.var)} {TXT.c1.vsMes(mesCorto(mesAnterior(m.mes)))}</Tag>
              {m.wape !== null && !unaTienda && <Tag tono={tonoWape(m.wape)}>WAPE {pct(m.wape, false)}</Tag>}
            </span>
            <span className="barra" role="img" aria-label={TXT.c1.barra(solo(m.real, moneda), solo(m.pron, moneda))}>
              <i className="b-real" style={{ width: `${fr}%` }} /><i className="b-pron" style={{ width: `${100 - fr}%` }} />
            </span>
          </button>
        )
      })}
    </div>
  )
}

/** Cuatro cifras del mes; el total, la variación y el WAPE ya están en la tarjeta del mes (no se repiten). */
function Kpis({ d, mes }: { d: PronApi; mes: string }) {
  const { moneda } = usarCtx()
  const f = (v: number | null | undefined) => solo(v, moneda)
  const k = d.kpis
  return (
    <div className="kpis k4">
      <Kpi t={TXT.pron.kpiReal} v={k.real ? <span className="c-real">{f(k.real)}</span> : '–'}
        d={<>
          {!!k.real_factura && <div>{TXT.pron.sinFactura(f(k.real_factura))}</div>}
          {k.pron ? TXT.pron.porVenir(f(k.pron)) : TXT.pron.sinPorVenir}
        </>} />
      <Kpi t={TXT.pron.kpiLy} v={k.ly ? f(k.ly) : '–'} d={mesTexto(mesAnterior(mes))} />
      <Kpi t={TXT.pron.kpiAvance} v={k.wape === null ? '–' : pct(k.avance)} tono={k.wape === null ? undefined : tonoVar(k.avance)}
        d={k.wape === null ? TXT.pron.sinReal : TXT.pron.diasVenta(k.dias_real)} />
      <Kpi t={TXT.pron.kpiMax} v={k.dia_max ? f(k.dia_max.valor) : '–'}
        d={k.dia_max ? `${diaLargo(k.dia_max.fecha)} · ${k.dia_max.real ? TXT.pron.deReal : TXT.pron.dePron}` : undefined} />
    </div>
  )
}

const redondear = (v: number | null) => (v === null ? null : Math.round(v))

function GraficoMes({ d, vista, ventana, hoy, fmt, etiqueta }: {
  d: PronApi; vista: Vista; ventana: number; hoy: string; fmt: (v: number) => string; etiqueta: string
}) {
  const g = useMemo(() => {
    const S = TXT.pron.series
    if (vista === 'semana') {
      const cats = d.semanal.map(s => s.semana)
      const i0 = d.semanal.findIndex(s => s.real === null && s.pron !== null)
      const series: Serie[] = [
        { nombre: S.ly, datos: d.semanal.map(s => redondear(s.ly)), color: COLORES.ly, punteada: 'dashed', sinPuntos: true, ancho: 2 },
        { nombre: S.real, datos: d.semanal.map(s => redondear(s.real)), color: COLORES.real },
        { nombre: S.pron, datos: d.semanal.map(s => redondear(s.pron)), color: COLORES.pron },
      ]
      return { cats, series, iHoy: i0 >= 0 ? i0 : null, sombra: i0 >= 0 ? i0 : null, zoom: ventana ? Math.max(0, cats.length - ventana) : 0 }
    }
    const dias = d.diario
    const etiquetaDia = (f: string) => `${diaCorto(f)} ${Number(f.slice(8))}`
    const cats = dias.map(x => etiquetaDia(x.fecha))
    const iH = dias.findIndex(x => x.fecha === hoy)
    if (vista === 'dia') {
      const nulo = (x: Dia, v: number | null) => (x.cerrado ? null : redondear(v))
      const iFp = dias.findIndex(x => x.pron !== null)
      return {
        cats, iHoy: iH >= 0 ? iH : null, sombra: iH >= 0 ? iH : iFp >= 0 ? iFp : 0, zoom: Math.max(0, (iFp >= 0 ? iFp : 0) - 30),
        series: [
          { nombre: S.ly, datos: dias.map(x => nulo(x, x.ly)), color: COLORES.ly, punteada: 'dashed', sinPuntos: true, ancho: 1.5 },
          { nombre: S.real, datos: dias.map(x => nulo(x, x.real)), color: COLORES.real },
          { nombre: S.pron, datos: dias.map(x => nulo(x, x.pron)), color: COLORES.pron },
        ] as Serie[],
      }
    }
    // acumulado del mes: lo calcula el servidor (real, pronóstico del mes, real + pronóstico y año anterior)
    const ac = d.acumulado
    const ultReal = ac.reduce((u, x, i) => (x.real !== null ? i : u), -1)
    return {
      cats: ac.map(x => etiquetaDia(x.fecha)), iHoy: ultReal >= 0 ? ultReal : null,
      sombra: ultReal >= 0 && ultReal < ac.length - 1 ? ultReal : null, zoom: null,
      series: [
        { nombre: S.ly, datos: ac.map(x => redondear(x.ly)), color: COLORES.ly, punteada: 'dashed', sinPuntos: true, ancho: 2 },
        { nombre: S.pron, datos: ac.map(x => redondear(x.pron_mes)), color: COLORES.pron, punteada: 'dotted', sinPuntos: true, ancho: 2 },
        { nombre: S.real, datos: ac.map(x => redondear(x.real)), color: COLORES.real },
        { nombre: S.proy, datos: ac.map(x => redondear(x.proyeccion)), color: COLORES.proy, ancho: 3 },
      ] as Serie[],
    }
  }, [d, vista, ventana, hoy])
  return <Grafico categorias={g.cats} series={g.series} iHoy={g.iHoy} sombraDesde={g.sombra} zoomDesde={g.zoom} fmt={fmt} etiqueta={etiqueta} />
}

function TablaDiaria({ d, hoy }: { d: PronApi; hoy: string }) {
  const filas = d.mes_dias
  const tope = Math.max(1, ...filas.map(x => Math.max(x.real ?? 0, x.pron ?? 0)))
  const k = d.kpis
  const pronMes = filas.reduce((a, x) => a + (x.cerrado ? 0 : x.pron ?? 0), 0)
  const conWape = filas.some(x => typeof x.wape === 'number')   // sin WAPE por día: no hay columna
  return (
    <Tabla etiqueta={TXT.pron.diario}>
      <thead><tr>
        <th scope="col">{TXT.pron.colDia}</th><th scope="col">{TXT.pron.colReal}</th><th scope="col">{TXT.pron.colPron}</th>
        <th scope="col">{TXT.pron.colStock}</th>{conWape && <th scope="col">{TXT.pron.colWape}</th>}<th scope="col" className="izq">{TXT.pron.colEvento}</th>
      </tr></thead>
      <tbody>
        {filas.map(x => {
          const dia = <td><b>{x.fecha.slice(8)}</b> <small className="c-gr">{diaCorto(x.fecha)}</small></td>
          const ev = <td className="izq evt">{x.evento && <span className="evtag">{x.evento}</span>}</td>
          // stock en tienda, como el tablero anterior: '' = día sin foto posible · '–' = sin foto · el stock
          const stk = <td className="c-gr">{!x.stock_dia ? '' : x.stock == null ? '–' : num(x.stock)}</td>
          if (x.cerrado) return <tr key={x.fecha} className="ev">{dia}<td colSpan={2} className="cerr">{TXT.pron.cerradas}</td>{stk}{conWape && <td />}{ev}</tr>
          return (
            <tr key={x.fecha} className={`${x.evento ? 'ev' : ''}${x.fecha === hoy ? ' hoy' : ''}`}>
              {dia}
              <td className="c-real">{x.real === null ? '' : num(x.real)}</td>
              <td className="c-pron">{x.pron !== null && <><Mini pct={100 * Math.max(x.real ?? 0, x.pron) / tope} tenue={x.real !== null} />{num(x.pron)}</>}</td>
              {stk}
              {conWape && <td>{typeof x.wape === 'number' && <Tag tono={tonoWape(x.wape, true)}>{pct(x.wape, false)}</Tag>}</td>}
              {ev}
            </tr>
          )
        })}
      </tbody>
      <tfoot><tr className="tot">
        {/* «Total del mes» + WAPE semanal con semáforo, como la etiqueta del total del tablero anterior (etiquetaTotal);
            el WAPE diario ya está en la tarjeta del mes y no se repite */}
        <td>{TXT.pron.totalMes}{typeof k.wape_semanal === 'number' && <>{' '}<span className="wape-sem" title={TXT.pron.wapeSemAyuda}>
          <Tag tono={tonoWape(k.wape_semanal)}>{TXT.pron.wapeSem} {pct(k.wape_semanal, false)}</Tag></span></>}</td><td className="c-real">{k.real ? num(k.real) : ''}</td><td className="c-pron">{num(pronMes)}</td>
        <td />
        {conWape && <td />}
        <td className="izq evt" />
      </tr></tfoot>
    </Tabla>
  )
}

function Desglose({ d, sel, dim, setDim, onFiltrar }: {
  d: PronApi; sel: Record<Filtro, string>; dim: Dimension; setDim: (x: Dimension) => void; onFiltrar: (f: Filtro, v: string) => void
}) {
  const { moneda } = usarCtx()
  const [todo, setTodo] = useState(false)
  const actual = dim
  const filas = [...(d.desglose[actual] ?? [])].filter(f => f.valor > 0 || (f.ly ?? 0) > 0).sort((a, b) => b.valor - a.valor)
  const total = filas.reduce((a, f) => a + f.valor, 0)
  const tope = filas[0]?.valor || 1
  const ver = todo ? filas : filas.slice(0, 15)
  const nombre = (f: { codigo: string; nombre: string }) => (actual === 'tienda' ? `${f.codigo} · ${titulo(f.nombre)}` : titulo(f.nombre))
  const alternar = (codigo: string) => onFiltrar(actual, sel[actual] === codigo ? '' : codigo)
  return (
    <section className="bloque">
      <div className="cab cab-izq">
        <Selector etiqueta={TXT.pron.dimension} valor={actual} onCambio={v => { setDim(v as Dimension); setTodo(false) }}
          opciones={DIMS.map(x => ({ codigo: x, nombre: TXT.pron.dims[x] }))} />
        <p className="ayuda">{TXT.pron.desgloseAyuda}</p>
      </div>
      <Tabla etiqueta={TXT.pron.desglose}>
        <thead><tr>
          <th scope="col">{TXT.pron.dims[actual]}</th><th scope="col">{moneda === 's' ? 'S/' : TXT.moneda.u}</th>
          <th scope="col">{TXT.pron.colParte}</th><th scope="col">{TXT.pron.colVsLy}</th>
        </tr></thead>
        <tbody>
          {ver.length === 0 && <tr><td colSpan={4} className="vacio">{TXT.general.sinDatos}</td></tr>}
          {ver.map(f => {
            const v = f.ly ? f.valor / f.ly - 1 : null
            return (
              <tr key={f.codigo} className={`clic${sel[actual] === f.codigo ? ' sel' : ''}`} onClick={() => alternar(f.codigo)}>
                <td className="nom"><button type="button" className="enlace" aria-pressed={sel[actual] === f.codigo}
                  onClick={e => { e.stopPropagation(); alternar(f.codigo) }}>{nombre(f)}</button></td>
                <td><Mini pct={100 * f.valor / tope} />{num(f.valor)}</td>
                <td>{total ? pct(f.valor / total, false) : ''}</td>
                <td><Tag tono={tonoVar(v)}>{pct(v)}</Tag></td>
              </tr>
            )
          })}
        </tbody>
      </Tabla>
      {filas.length > 15 && <button type="button" className="vermas" onClick={() => setTodo(!todo)}>{todo ? TXT.pron.verMenos : TXT.pron.verTodos(filas.length)}</button>}
    </section>
  )
}

function Detalle({ raiz, tienda }: { raiz: NodoDetalle | null; tienda: string }) {
  const { moneda } = usarCtx()
  const [abiertos, setAbiertos] = useState<Set<string>>(new Set())
  if (!raiz) return null
  const alternar = (k: string) => setAbiertos(s => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n })
  // claves de los nodos (por posición en el árbol completo) con hijos con datos, hasta subfamilia
  const conHijos: string[] = []
  const recorrer = (n: NodoDetalle, k: string, nivel: number) => {
    const hs = (n.hijos ?? []).map((h, i) => [h, `${k}/${i}`] as const).filter(([h]) => conDatos(h))
    if (nivel >= 1 && nivel <= 3 && hs.length) conHijos.push(k)
    hs.forEach(([h, kh]) => recorrer(h, kh, nivel + 1))
  }
  recorrer(raiz, 'r', 0)
  const filas: { n: NodoDetalle; k: string; nivel: number; hijos: boolean }[] = []
  const bajar = (n: NodoDetalle, k: string, nivel: number) => {
    const hs = (n.hijos ?? []).map((h, i) => [h, `${k}/${i}`] as const).filter(([h]) => conDatos(h))
    filas.push({ n, k, nivel, hijos: nivel > 0 && hs.length > 0 })
    if (nivel === 0 || abiertos.has(k)) hs.forEach(([h, kh]) => bajar(h, kh, nivel + 1))
  }
  bajar(raiz, 'r', 0)
  const vacio = filas.length === 1
  return (
    <Bloque acciones={
      <div className="seg" role="group" aria-label={TXT.c1.detalleAcciones}>
        <button type="button" onClick={() => setAbiertos(new Set(conHijos))}>{TXT.c1.abrirTodo}</button>
        <button type="button" onClick={() => setAbiertos(new Set())}>{TXT.c1.cerrarTodo}</button>
      </div>}>
      <Tabla etiqueta={TXT.pron.detalle} alta>
        <thead><tr>
          <th scope="col">{TXT.pron.detalleCol}</th><th scope="col">{TXT.pron.colCierre}</th><th scope="col">{TXT.pron.colVar}</th>
          <th scope="col">{TXT.pron.colRealFecha}</th><th scope="col">{TXT.pron.colPronMes}</th><th scope="col">{TXT.pron.colLy}</th>
          <th scope="col">{TXT.pron.colWape}</th>
        </tr></thead>
        <tbody>
          {vacio && <tr><td colSpan={7} className="vacio">{TXT.c1.sinFilas}</td></tr>}
          {!vacio && filas.map(({ n, k, nivel, hijos }) => {
            const v = n.ly ? n.total / n.ly - 1 : null
            return (
              <Fragment key={k}>
                <tr className={nivel === 0 ? 'tot' : ''}>
                  <td className={`niv niv${Math.min(nivel, 4)}`}>
                    {hijos ? <button type="button" className="enlace" aria-expanded={abiertos.has(k)} onClick={() => alternar(k)}>
                      <span aria-hidden="true" className="tg">{abiertos.has(k) ? '▾' : '▸'}</span>{titulo(n.nombre)}</button>
                      : nivel === 0 ? (tienda ? TXT.c1.totalTienda : TXT.c1.totalTodas) : <span className="hoja">{titulo(n.nombre)}</span>}
                  </td>
                  <td><b>{valor(n.total, moneda)}</b></td>
                  <td><Tag tono={tonoVar(v)}>{pct(v)}</Tag></td>
                  <td className="c-real">{valor(n.real, moneda)}</td>
                  <td className="c-pron">{valor(n.pron, moneda)}</td>
                  <td className="c-gr">{n.ly ? valor(n.ly, moneda) : '–'}</td>
                  <td>{n.wape === null ? '–' : <Tag tono={tonoWape(n.wape)}>{pct(n.wape, false)}</Tag>}</td>
                </tr>
              </Fragment>
            )
          })}
        </tbody>
      </Tabla>
    </Bloque>
  )
}
