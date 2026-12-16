import { useRef } from 'react'
import { TXT } from '../textos'
import '../../../backend/app/datos/informe_anillo.css'

type Informe = typeof TXT.informe[number]

function TablaInforme({ tabla }: { tabla: Informe['tiendas'] }) {
  return <>
    <h3>{tabla.titulo}</h3>
    <div className="tabla-informe">
      <table>
        <thead><tr>{tabla.columnas.map(c => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{tabla.filas.map(fila => <tr key={fila[0]}>
          {fila.map((valor, j) => <td key={tabla.columnas[j]}>{valor}</td>)}
        </tr>)}</tbody>
      </table>
    </div>
  </>
}

export function InformeAnillo({ personalidad }: { personalidad: string }) {
  const modal = useRef<HTMLDialogElement>(null)
  const i = TXT.informe.find(item => item.personalidad === personalidad)
  if (!i) return null
  return <>
    <aside className="aviso-informe" role="note" aria-label={i.titulo}>
      <span><strong>{i.aviso}</strong> {i.detalle}</span>
      <button type="button" onClick={() => modal.current?.showModal()}>{i.abrir}</button>
    </aside>
    <dialog ref={modal} className="informe" role="dialog" aria-modal="true" aria-labelledby="titulo-informe"
      onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close() }}
      onKeyDown={e => { if (e.key === 'Escape') e.currentTarget.close() }}>
      <article>
        <div className="cab-informe">
          <h2 id="titulo-informe">{i.titulo}</h2>
          <button type="button" className="limpiar" onClick={() => modal.current?.close()}>{i.cerrar}</button>
        </div>
        <p>{i.bajada}</p>
        <div className="causa"><strong>{i.principal}</strong> <b>{i.clave}</b> {i.causa}</div>
        <h3>{i.resumen.titulo}</h3>
        <div className="indicadores">
          {i.resumen.filas.map(([nombre, anterior, actual, cambio]) =>
            <div key={nombre}>
              <span>{nombre}</span><b>{actual}</b>
              <span>{i.resumen.columnas[1]}: {anterior}</span>
              <strong className={cambio.startsWith('−') ? 'caida' : ''}>{cambio}</strong>
            </div>)}
        </div>
        <h3>{i.quePaso}</h3>
        <ul>{i.hechos.map(t => <li key={t.titulo}><strong>{t.titulo}</strong> {t.texto}</li>)}</ul>
        <section><TablaInforme tabla={i.tiendas} />{i.notaTiendas && <small>{i.notaTiendas}</small>}</section>
        <h3>{i.recomendaciones}</h3>
        <ol>{i.acciones.map(t => <li key={t.titulo}><strong>{t.titulo}</strong> {t.texto}</li>)}</ol>
        <small>{i.nota}</small>
      </article>
    </dialog>
  </>
}
