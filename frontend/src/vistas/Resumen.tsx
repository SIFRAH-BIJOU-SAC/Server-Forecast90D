import { useState } from 'react'
import { url } from '../api/cliente'
import type { Resumen as TResumen } from '../api/tipos'
import { usarDatos } from '../api/usarDatos'
import { Bloque, Estado, Kpi, Seg, Tabla, Tag } from '../componentes/base'
import { descargar, xlsx, type Celda } from '../componentes/excel'
import { usarCtx } from '../contexto'
import { cod3, fecha, mesTexto, mesTitulo, pct, soles, tiendaTxt, titulo, tonoVar, valor } from '../formato'
import { TXT } from '../textos'

const R = TXT.resumen
type VistaSem = 'pron' | 'real' | 'cierre'

/** Tiendas › Nuevas: tiendas proyectadas y tiendas nuevas con pronóstico propio. El presupuesto va siempre en soles (S/). */
export function Nuevas() {
  const { mes, meses, setMes, moneda, recarga } = usarCtx()
  const { datos, error, cargando } = usarDatos<TResumen>(url('/api/resumen', { mes, moneda, vista: 'pron' }), 'resumen', recarga)
  const selector = <Seg etiqueta={TXT.general.mes} valor={mes} onCambio={setMes} opciones={meses.map(m => [m, mesTitulo(m)] as const)} />
  if (!datos) return <>{selector}<Estado cargando={cargando} error={error} /></>
  // Proyectadas por espejo (las que suman en los KPI) y tiendas nuevas que ya pronostica el modelo: estas no tienen
  // proyectado propio aquí, así que no se comparan con su presupuesto.
  const proy = datos.proyectadas.filter(t => (t.fuente ?? 'proyectada') === 'proyectada')
  const modelo = datos.proyectadas.filter(t => (t.fuente ?? 'proyectada') !== 'proyectada')
  const k = datos.kpis

  return (
    <>
      {selector}
      <div className="kpis k4">
        <Kpi t={R.kpiTiendas} v={k.proyectadas} mag d={R.abiertas(k.abiertas, k.proyectadas - k.abiertas)} />
        <Kpi t={R.kpiProyectado(mesTexto(mes))} v={valor(k.proyectado, moneda)} />
        <Kpi t={R.kpiPresupuesto(mesTexto(mes))} v={soles(k.presupuesto)}
          d={k.vs_presupuesto === null ? undefined : <Tag tono={tonoVar(k.vs_presupuesto)}>{R.vsPres(pct(k.vs_presupuesto))}</Tag>} />
        <Kpi t={R.kpiReal} v={valor(k.real, moneda)} />
      </div>

      <Bloque>
        <Tabla etiqueta={R.proyectadas}>
          <thead><tr>
            <th scope="col">{TXT.tiendas.colTienda}</th><th scope="col">{R.colApertura}</th><th scope="col" className="izq">{R.colEspejo}</th>
            <th scope="col">{R.colParticipacion}</th><th scope="col">{R.colPresupuesto}</th><th scope="col">{R.colProyectado}</th>
            <th scope="col">{R.colVsPres}</th><th scope="col">{R.colReal}</th>
          </tr></thead>
          <tbody>
            {proy.length === 0 && <tr><td colSpan={8} className="vacio">{R.sinProyectadas}</td></tr>}
            {proy.map(t => {
              const vs = t.vs_presupuesto
              return (
                <tr key={t.codigo}>
                  <td><span className="cod">{cod3(t.codigo)}</span><b>{titulo(t.nombre)}</b></td>
                  <td>{fecha(t.apertura)}</td>
                  <td className="izq">{t.espejo === 'propia' ? R.propia : t.espejo ? tiendaTxt(t.espejo, t.espejo_nombre) : '–'}</td>
                  <td>{t.participacion ? (100 * t.participacion).toFixed(2) + '%' : '–'}</td>
                  <td>{t.presupuesto ? soles(t.presupuesto) : '–'}</td>
                  <td className="c-pron">{valor(t.proyectado, moneda)}</td>
                  <td>{vs === null ? '–' : <Tag tono={tonoVar(vs)}>{pct(vs)}</Tag>}</td>
                  <td className="c-real">{valor(t.real, moneda)}</td>
                </tr>
              )
            })}
          </tbody>
        </Tabla>
      </Bloque>

      {modelo.length > 0 && (
        <Bloque titulo={R.enModelo} className="esp">
          <Tabla etiqueta={R.enModelo}>
            <thead><tr>
              <th scope="col">{TXT.tiendas.colTienda}</th><th scope="col">{R.colParticipacion}</th>
              <th scope="col">{R.colPresupuesto}</th><th scope="col">{R.colReal}</th>
            </tr></thead>
            <tbody>
              {modelo.map(t => (
                <tr key={t.codigo}>
                  <td><span className="cod">{cod3(t.codigo)}</span><b>{titulo(t.nombre)}</b></td>
                  <td>{t.participacion ? (100 * t.participacion).toFixed(2) + '%' : '–'}</td>
                  <td>{t.presupuesto ? soles(t.presupuesto) : '–'}</td>
                  <td className="c-real">{valor(t.real, moneda)}</td>
                </tr>
              ))}
            </tbody>
          </Tabla>
        </Bloque>
      )}
    </>
  )
}

/** Pronóstico › Semanas: resumen por semana (línea, familia, subfamilia, personalidad) con los filtros de la vista y descarga
 * en Excel. */
export function Semanas({ filtros = {} }: { filtros?: Record<string, string> }) {
  const { mes, moneda, recarga } = usarCtx()
  const [vista, setVista] = useState<VistaSem>('pron')
  const { datos, error, cargando } = usarDatos<TResumen>(url('/api/resumen', { ...filtros, mes, moneda, vista }), 'resumen', recarga)
  if (!datos) return <Estado cargando={cargando} error={error} />
  const sem = datos.semanal
  const enS = moneda === 's'
  const nombres = (f: { linea: string; familia: string; subfamilia: string; personalidad: string }) =>
    [f.linea, f.familia, f.subfamilia, f.personalidad].map(s => titulo(s))

  const bajar = () => {
    const fmt = enS ? 's' : 'u'
    const filas: Celda[][] = [
      [TXT.filtros.linea, TXT.filtros.familia, TXT.filtros.subfamilia, TXT.filtros.personalidad, ...sem.semanas, TXT.general.total],
      [TXT.general.total, null, null, null, ...sem.total, sem.total_mes],
      ...sem.filas.map(f => [...nombres(f), ...f.valores, f.total]),
    ]
    descargar(TXT.ux.excelSemanas(mes, vista, enS ? 'soles' : 'unidades'), xlsx([{
      nombre: TXT.c1.excelHojas.semanas, filas,
      formatos: [null, null, null, null, ...sem.semanas.map(() => fmt), fmt],
      anchos: [18, 22, 22, 18, ...sem.semanas.map(() => 13), 14],
    }]))
  }

  return (
    <Bloque className="semanas" acciones={<>
      <Seg etiqueta={TXT.ux.semanas} valor={vista} onCambio={setVista} opciones={[['pron', R.vistas.pron], ['real', R.vistas.real], ['cierre', R.vistas.cierre]] as const} />
      <button type="button" className="boton sec" onClick={bajar}><span aria-hidden="true">⬇ </span>{TXT.c1.excel}</button>
    </>}>
      <Tabla etiqueta={TXT.ux.semanas} alta>
        <thead><tr>
          <th scope="col">{TXT.filtros.linea}</th><th scope="col" className="solo-cel">{TXT.general.total}</th>
          <th scope="col" className="izq solo-esc">{TXT.filtros.familia}</th><th scope="col" className="izq solo-esc">{TXT.filtros.subfamilia}</th>
          <th scope="col" className="izq solo-esc">{TXT.filtros.personalidad}</th>
          {sem.semanas.map(s => <th key={s} scope="col">{s}</th>)}<th scope="col" className="solo-esc">{TXT.general.total}</th>
        </tr></thead>
        <tbody>
          <tr className="tot"><td>{TXT.general.total}</td><td className="solo-cel"><b>{valor(sem.total_mes, moneda)}</b></td>
            <td className="solo-esc" colSpan={3} />
            {sem.total.map((x, j) => <td key={j}>{valor(x, moneda)}</td>)}
            <td className="solo-esc"><b>{valor(sem.total_mes, moneda)}</b></td></tr>
          {sem.filas.map((f, i) => {
            const [l, fa, su, pe] = nombres(f)
            return (
              <tr key={i}>
                <td className="sem-nom">{l}<span className="solo-cel sem-sub">{[fa, su, pe].join(' · ')}</span></td>
                <td className="solo-cel"><b>{valor(f.total, moneda)}</b></td>
                <td className="izq solo-esc">{fa}</td><td className="izq solo-esc">{su}</td><td className="izq solo-esc">{pe}</td>
                {f.valores.map((n, j) => <td key={j}>{valor(n, moneda)}</td>)}<td className="solo-esc"><b>{valor(f.total, moneda)}</b></td>
              </tr>
            )
          })}
        </tbody>
      </Tabla>
    </Bloque>
  )
}
