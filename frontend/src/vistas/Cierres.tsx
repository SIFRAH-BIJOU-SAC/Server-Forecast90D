// Tiendas › Cierres (solo lectura): tienda, último día y lo que deja de sumar cada cierre, en la moneda elegida.
import { url } from '../api/cliente'
import type { Tiendas as TTiendas } from '../api/tipos'
import { usarDatos } from '../api/usarDatos'
import { Estado, Tabla } from '../componentes/base'
import { usarCtx } from '../contexto'
import { cod3, fecha, mesTitulo, titulo, valor } from '../formato'
import { TXT } from '../textos'

export function Cierres() {
  const { mes, moneda, meses, recarga } = usarCtx()
  // misma URL que la pestaña «En el pronóstico»: se comparte la caché
  const { datos, error, cargando } = usarDatos<TTiendas>(mes ? url('/api/tiendas', { mes, moneda }) : null, 'tiendas', recarga)
  const T = TXT.c1.cierres
  const lista = datos?.cierres ?? []
  const de = (c: (typeof lista)[number], k: string) => c.meses?.[k]?.[moneda] ?? 0
  // solo los meses en que algún cierre deja de sumar
  const cols = meses.filter(k => lista.some(c => de(c, k)))
  const tot = cols.map(k => lista.reduce((a, c) => a + de(c, k), 0))
  return (
    <>
      <Estado cargando={cargando && !datos} error={error} />
      {datos && (
        <section className="bloque">
          <p className="explica">{T.explica}</p>
          <Tabla etiqueta={TXT.ux.tiendas.cierres} alta>
            <thead><tr>
              <th scope="col">{T.colTienda}</th><th scope="col">{T.colUltimo}</th>
              {cols.map(k => <th scope="col" key={k}>{T.colDeja(mesTitulo(k))}</th>)}
            </tr></thead>
            <tbody>
              {lista.length === 0 && <tr><td colSpan={2 + cols.length} className="vacio">{T.vacio}</td></tr>}
              {lista.map(c => (
                <tr key={c.codigo}>
                  <td className="largo"><span className="cod">{cod3(c.codigo)}</span><b>{titulo(c.nombre)}</b></td>
                  <td>{fecha(c.ultimo_dia)}</td>
                  {cols.map(k => <td className="c-pron" key={k}>{valor(de(c, k), moneda)}</td>)}
                </tr>
              ))}
            </tbody>
            {lista.length > 0 && cols.length > 0 && (
              <tfoot><tr className="tot">
                <td>{TXT.general.total}</td><td />
                {tot.map((t, i) => <td className="c-pron" key={cols[i]}>{valor(t, moneda)}</td>)}
              </tr></tfoot>
            )}
          </Tabla>
        </section>
      )}
    </>
  )
}
