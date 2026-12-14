import { url } from '../api/cliente'
import type { Metricas as TMetricas } from '../api/tipos'
import { usarDatos } from '../api/usarDatos'
import { Bloque, Estado, Kpi, Seg, Tabla, Tag } from '../componentes/base'
import { usarCtx } from '../contexto'
import { mesTitulo, pct, titulo, tonoWape } from '../formato'
import { TXT } from '../textos'

const M = TXT.metricas

export function Metricas() {
  const { mes, meses, setMes, moneda, recarga } = usarCtx()
  const { datos, error, cargando } = usarDatos<TMetricas>(url('/api/metricas', { mes, moneda }), 'metricas', recarga)
  return (
    <>
      <Seg etiqueta={TXT.general.mes} valor={mes} onCambio={setMes} opciones={meses.map(m => [m, mesTitulo(m)] as const)} />
      <Estado cargando={cargando && !datos} error={error} />
      {datos && (
        <>
          <div className="kpis k3">
            <Kpi t={M.wapeCadena} v={pct(datos.cadena.wape, false)} tono={tonoWape(datos.cadena.wape)} />
            <Kpi t={M.sesgoCadena} v={pct(datos.cadena.sesgo)} />
          </div>
          <Bloque titulo={M.porLinea} ayuda={M.ayuda}>
            <Tabla etiqueta={M.titulo}>
              <thead><tr><th scope="col">{M.colLinea}</th><th scope="col">{M.colWape}</th><th scope="col">{M.colSesgo}</th></tr></thead>
              <tbody>
                {datos.lineas.filter(l => l.wape !== null || l.sesgo !== null).map(l => (
                  <tr key={l.linea}>
                    <td>{titulo(l.nombre ?? l.linea)}</td>
                    <td>{l.wape === null ? '–' : <Tag tono={tonoWape(l.wape)}>{pct(l.wape, false)}</Tag>}</td>
                    <td>{pct(l.sesgo)}</td>
                  </tr>
                ))}
              </tbody>
            </Tabla>
            <p className="pie">{M.escala}</p>
          </Bloque>
        </>
      )}
    </>
  )
}
