import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import type { Tono } from '../formato'
import { TXT } from '../textos'

export function Tag({ tono, children }: { tono: Tono | 'mag' | 'az'; children: ReactNode }) {
  return <span className={`tag t-${tono}`}>{children}</span>
}

export function Kpi({ t, v, d, tono, mag }: { t: ReactNode; v: ReactNode; d?: ReactNode; tono?: Tono; mag?: boolean }) {
  return (
    <div className="kpi">
      <div className="kpi-t">{t}</div>
      <div className={`kpi-v${mag ? ' c-mag' : ''}${tono ? ` c-${tono}` : ''}`}>{v}</div>
      {d !== undefined && <div className="kpi-d">{d}</div>}
    </div>
  )
}

/** Botones segmentados (uno activo). */
export function Seg<T extends string>({ valor, opciones, onCambio, etiqueta, mag }: {
  valor: T; opciones: readonly (readonly [T, string])[]; onCambio: (v: T) => void; etiqueta: string; mag?: boolean
}) {
  return (
    <div className={`seg${mag ? ' seg-mag' : ''}`} role="group" aria-label={etiqueta}>
      {opciones.map(([v, t]) => (
        <button key={v} type="button" className={v === valor ? 'on' : ''} aria-pressed={v === valor} onClick={() => onCambio(v)}>{t}</button>
      ))}
    </div>
  )
}

/** Selector con etiqueta visible. */
export function Selector({ etiqueta, valor, opciones, onCambio, vacio, oculta, activo, id: idDado, invalido, describe }: {
  etiqueta: string; valor: string; opciones: { codigo: string; nombre: string }[]; onCambio: (v: string) => void
  vacio?: string; oculta?: boolean; activo?: boolean; id?: string; invalido?: boolean; describe?: string
}) {
  const idAuto = useId()
  const id = idDado ?? idAuto
  return (
    <div className="campo">
      <label htmlFor={id} className={oculta ? 'sr' : ''}>{etiqueta}</label>
      <select id={id} value={valor} onChange={e => onCambio(e.target.value)} className={activo ? 'on' : ''}
        aria-invalid={invalido === undefined ? undefined : invalido} aria-describedby={describe}>
        {vacio !== undefined && <option value="">{vacio}</option>}
        {opciones.map(o => <option key={o.codigo} value={o.codigo}>{o.nombre}</option>)}
      </select>
    </div>
  )
}

export function Bloque({ titulo, ayuda, acciones, children, className }: {
  titulo?: ReactNode; ayuda?: ReactNode; acciones?: ReactNode; children: ReactNode; className?: string
}) {
  return (
    <section className={`bloque${className ? ' ' + className : ''}`}>
      <div className="cab">
        <div>{titulo && <h2>{titulo}</h2>}{ayuda && <div className="ayuda">{ayuda}</div>}</div>
        {acciones && <div className="acciones">{acciones}</div>}
      </div>
      {children}
    </section>
  )
}

/** Contenedor de tabla con desplazamiento, sombra en el borde que tiene más columnas y nombre accesible. */
export function Tabla({ etiqueta, children, alta }: { etiqueta: string; children: ReactNode; alta?: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  const [lados, setLados] = useState({ izq: false, der: false })
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const medir = () => {
      const izq = el.scrollLeft > 1, der = el.scrollLeft + el.clientWidth < el.scrollWidth - 1
      setLados(l => (l.izq === izq && l.der === der ? l : { izq, der }))
    }
    medir()
    el.addEventListener('scroll', medir, { passive: true })
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(medir) : null
    ro?.observe(el)
    if (el.firstElementChild) ro?.observe(el.firstElementChild)
    return () => { el.removeEventListener('scroll', medir); ro?.disconnect() }
  }, [])
  return (
    <div className={`tabla-marco${lados.izq ? ' s-izq' : ''}${lados.der ? ' s-der' : ''}`}>
      <div ref={ref} className={`tabla${alta ? ' alta' : ''}`} role="region" aria-label={etiqueta} tabIndex={0}>
        <table>{children}</table>
      </div>
      {lados.der && <div className="desliza" aria-hidden="true">{TXT.c1.desliza}</div>}
    </div>
  )
}

export function Estado({ cargando, error }: { cargando?: boolean; error?: string | null }) {
  if (error) return <p className="aviso err" role="alert">{error}</p>
  if (cargando) return <p className="aviso" aria-live="polite">{TXT.general.cargando}</p>
  return null
}

/** Barra horizontal mínima (ancho en %). */
export function Mini({ pct, tenue }: { pct: number; tenue?: boolean }) {
  const p = Math.max(2, Math.min(100, Math.round(pct)))
  return <span className={`mini${tenue ? ' tenue' : ''}`} aria-hidden="true"><i style={{ width: `${p}%` }} /></span>
}

// --- UX-1 ---
/** Pestañas con URL propia (#seccion/pestana): se pueden compartir y el botón «atrás» vuelve. */
export function Pestanas<T extends string>({ base, actual, opciones, etiqueta }: {
  base: string; actual: T; opciones: readonly (readonly [T, string])[]; etiqueta: string
}) {
  return (
    <nav className="pestanas" aria-label={etiqueta}>
      <ul>
        {opciones.map(([k, t]) => (
          <li key={k}><a href={`#${base}/${k}`} className={k === actual ? 'on' : ''} aria-current={k === actual ? 'page' : undefined}>{t}</a></li>
        ))}
      </ul>
    </nav>
  )
}

const sinTilde = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()

/** Lista de tiendas con búsqueda (un solo control). Al abrirla muestra TODAS las tiendas aunque ya haya una elegida
 * (se cambia de tienda con un clic, sin borrar); escribir filtra y, si queda una tienda, se elige; «Todas las tiendas» vuelve
 * al total. Teclado: flechas, Enter, Escape. */
export function BuscaTienda({ etiqueta, valor, opciones, onCambio, vacio }: {
  etiqueta: string; valor: string; opciones: { codigo: string; nombre: string }[]; onCambio: (v: string) => void; vacio: string
}) {
  const id = useId()
  const nombre = opciones.find(o => o.codigo === valor)?.nombre ?? ''
  const [txt, setTxt] = useState<string | null>(null)   // null = no está escribiendo: muestra la tienda elegida
  const [abierta, setAbierta] = useState(false)
  const [activa, setActiva] = useState(-1)               // 0 = «Todas», i + 1 = tienda i de la lista visible
  const lista = useRef<HTMLUListElement>(null)
  const s = txt === null ? '' : sinTilde(txt)
  const visibles = s ? opciones.filter(o => sinTilde(o.nombre).includes(s)) : opciones
  const items = [{ codigo: '', nombre: vacio }, ...visibles]
  const idOp = (i: number) => `${id}-o-${i}`

  useEffect(() => {
    if (abierta && activa >= 0) lista.current?.querySelector(`[id="${idOp(activa)}"]`)?.scrollIntoView?.({ block: 'nearest' })
  }, [abierta, activa]) // eslint-disable-line react-hooks/exhaustive-deps

  const abrir = () => {
    if (abierta) return
    setAbierta(true)
    setActiva(Math.max(0, opciones.findIndex(o => o.codigo === valor) + 1))
  }
  const cerrar = () => { setAbierta(false); setTxt(null); setActiva(-1) }
  const elegir = (codigo: string) => { if (codigo !== valor) onCambio(codigo); cerrar() }
  // coincidencia exacta con el código o el nombre escrito («15» → la tienda 15, aunque «115» aparezca antes en la lista)
  const exactaDe = (q: string) => {
    const t = sinTilde(q)
    return t ? opciones.find(o => o.codigo === q.trim()) ?? opciones.find(o => sinTilde(o.nombre) === t) : undefined
  }
  const alEscribir = (q: string) => {
    setTxt(q); setAbierta(true)
    const t = sinTilde(q)
    if (!t) { setActiva(0); if (valor) onCambio(''); return }
    const exacta = exactaDe(q)
    const vis = opciones.filter(o => sinTilde(o.nombre).includes(t))
    const l = exacta ? [exacta] : vis
    setActiva(exacta ? (vis.includes(exacta) ? vis.indexOf(exacta) + 1 : -1) : l.length ? 1 : -1)   // activa = la exacta
    if (l.length === 1 && l[0].codigo !== valor) onCambio(l[0].codigo)
  }
  const tecla = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!abierta) { abrir(); return }
      const d = e.key === 'ArrowDown' ? 1 : -1
      setActiva(a => Math.min(items.length - 1, Math.max(0, a + d)))
    } else if (e.key === 'Enter') {
      const exacta = txt === null ? undefined : exactaDe(txt)
      if (abierta && activa === -1 && exacta) { e.preventDefault(); elegir(exacta.codigo) }   // exacta fuera de la lista visible
      else if (abierta && activa >= 0 && activa < items.length) { e.preventDefault(); elegir(items[activa].codigo) }
    } else if (e.key === 'Escape') {
      if (abierta) { e.preventDefault(); cerrar() }
    }
  }
  return (
    <div className="campo combo">
      <label htmlFor={id}>{etiqueta}</label>
      <input id={id} type="text" role="combobox" aria-expanded={abierta} aria-controls={abierta ? `${id}-l` : undefined} aria-autocomplete="list"
        aria-activedescendant={abierta && activa >= 0 && activa < items.length ? idOp(activa) : undefined}
        className={`buscar${valor ? ' on' : ''}`} placeholder={vacio} autoComplete="off"
        value={txt ?? nombre} onChange={e => alEscribir(e.target.value)} onKeyDown={tecla}
        onFocus={e => e.currentTarget.select()} onClick={abrir} onBlur={cerrar} />
      <span className="combo-flecha" aria-hidden="true">▾</span>
      {abierta && (
        <ul id={`${id}-l`} ref={lista} role="listbox" aria-label={etiqueta} className="combo-lista">
          {items.map((o, i) => (
            <li key={o.codigo || '-'} id={idOp(i)} role="option" aria-selected={o.codigo === valor}
              className={`${i === activa ? 'activa' : ''}${o.codigo === valor ? ' elegida' : ''}`}
              onMouseDown={e => { e.preventDefault(); elegir(o.codigo) }} onMouseEnter={() => setActiva(i)}>{o.nombre}</li>
          ))}
          {!visibles.length && <li className="combo-nada" role="presentation">{TXT.general.sinCoincidencias}</li>}
        </ul>
      )}
    </div>
  )
}
