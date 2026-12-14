import { useState } from 'react'
import type { Tiendas as TTiendas } from '../api/tipos'
import { url } from '../api/cliente'
import { usarDatos } from '../api/usarDatos'
import { Estado, Kpi, Mini, Seg, Tabla, Tag } from '../componentes/base'
import { usarCtx } from '../contexto'
import { cod3, fecha, mesTexto, mesTitulo, titulo, valor } from '../formato'
import { TXT } from '../textos'

const T = TXT.tiendas
const mayuscula = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** Tiendas › En el pronóstico: tiendas que suman en el mes; abajo, plegadas, las que quedan fuera. */
export function Tiendas() {
  const { mes, meses, setMes, moneda, recarga } = usarCtx()
  const { datos, error, cargando } = usarDatos<TTiendas>(url('/api/tiendas', { mes, moneda }), 'tiendas', recarga)
  const [q, setQ] = useState('')
  const selector = <Seg etiqueta={TXT.general.mes} valor={mes} onCambio={setMes} opciones={meses.map(m => [m, mesTitulo(m)] as const)} />
  if (!datos) return <>{selector}<Estado cargando={cargando} error={error} /></>
  const buscar = (s: string) => s.toLowerCase().includes(q.trim().toLowerCase())
  const pron = [...datos.pronosticadas].sort((a, b) => (b.pron[mes] ?? 0) - (a.pron[mes] ?? 0))
  const filas = pron.filter(t => buscar(`${t.codigo} ${t.nombre}`))
  const total = pron.reduce((a, t) => a + (t.pron[mes] ?? 0), 0)
  const tope = Math.max(1, ...pron.map(t => t.pron[mes] ?? 0))
  // Los códigos provisionales (N-xx) ya figuran como su tienda real o como proyectadas: no se listan como fuera.
  const fuera = datos.no_entran.filter(t => /^\d+$/.test(t.tienda))
  const motivos = new Set(fuera.map(t => t.motivo ?? ''))
  const unMotivo = motivos.size === 1 ? [...motivos][0] : null   // si todas dicen lo mismo, el motivo va una vez
  return (
    <>
      {selector}
      <div className="kpis k3">
        <Kpi t={T.kpiPron} v={pron.length} mag />
        <Kpi t={T.kpiSuma(mesTexto(mes))} v={valor(total, moneda)} />
      </div>

      <section className="bloque">
        <div className="cab cab-izq">
          <div className="campo"><label htmlFor="buscarT" className="sr">{TXT.general.buscarTienda}</label>
            <input id="buscarT" className="buscar" type="search" placeholder={TXT.general.buscarTienda} value={q} onChange={e => setQ(e.target.value)} /></div>
        </div>
        <Tabla etiqueta={T.pronosticadas} alta>
          <thead><tr>
            <th scope="col">{T.colTienda}</th><th scope="col">{T.colPron(mesTexto(mes))}</th>
            <th scope="col">{TXT.pron.colParte}</th><th scope="col">{T.col30}</th>
          </tr></thead>
          <tbody>
            {filas.map(t => (
              <tr key={t.codigo}>
                <td className="largo"><span className="cod">{cod3(t.codigo)}</span><b>{titulo(t.nombre)}</b>
                  {t.estado === 'proyectada' && <> <Tag tono="mag">{T.proyectada}</Tag></>}
                  {t.estado === 'nueva' && <> <Tag tono="az">{T.nueva(t.vende_desde && !t.desde_inicio ? fecha(t.vende_desde) : undefined)}</Tag></>}
                  {t.cierre && <> <Tag tono="bad">{T.cierra(fecha(t.cierre))}</Tag></>}</td>
                <td className="c-pron"><Mini pct={100 * (t.pron[mes] ?? 0) / tope} />{valor(t.pron[mes], moneda)}</td>
                <td>{t.pct === null ? '' : (100 * t.pct).toFixed(1) + '%'}</td>
                <td>{valor(t.venta_30d, moneda)}</td>
              </tr>
            ))}
          </tbody>
        </Tabla>
      </section>

      {fuera.length > 0 && (
        <details className="plegable">
          <summary>{T.fuera(fuera.length)}</summary>
          {unMotivo && <p className="ayuda">{mayuscula(unMotivo)}</p>}
          <Tabla etiqueta={T.fuera(fuera.length)}>
            <thead><tr><th scope="col">{T.colTienda}</th>{!unMotivo && <th scope="col" className="izq">{TXT.ux.motivo}</th>}</tr></thead>
            <tbody>
              {fuera.map(t => (
                <tr key={t.tienda}>
                  <td>{t.nombre ? <><span className="cod">{cod3(t.tienda)}</span><b>{titulo(t.nombre)}</b></> : <b>{cod3(t.tienda)}</b>}</td>
                  {!unMotivo && <td className="izq largo">{t.motivo ? mayuscula(t.motivo) : '–'}</td>}
                </tr>
              ))}
            </tbody>
          </Tabla>
        </details>
      )}
    </>
  )
}
