import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ErrorApi, enviar, fijarCsrf, limpiarCache, notificarSesionPerdida, obtener, siPierdeSesion } from './api/cliente'
import type { Catalogo, Estado, Moneda, Yo } from './api/tipos'
import { Pestanas, Seg } from './componentes/base'
import { DescargaTablero } from './componentes/DescargaTablero'
import { Contexto, mesesDe, type Ctx } from './contexto'
import { fecha } from './formato'
import { TXT } from './textos'
import { Admin } from './vistas/admin/Admin'
import { Metricas } from './vistas/Metricas'
import { Pronostico, type PestanaPron } from './vistas/Pronostico'
import { Nuevas } from './vistas/Resumen'
import { Tiendas } from './vistas/Tiendas'
import { Cierres } from './vistas/Cierres'

// Rutas: #seccion/pestana (cada pestaña tiene su URL para compartir o volver)
type Seccion = 'pronostico' | 'tiendas' | 'metricas' | 'admin'
type PestanaTiendas = 'pronostico' | 'nuevas' | 'cierres'
const SECCIONES: Seccion[] = ['pronostico', 'tiendas', 'metricas', 'admin']
const PEST_PRON: PestanaPron[] = ['mes', 'desglose', 'detalle', 'semanas']
const PEST_TIENDAS: PestanaTiendas[] = ['pronostico', 'nuevas', 'cierres']
// enlaces anteriores (#resumen, #cierres) siguen funcionando
const ANTIGUAS: Record<string, [Seccion, string]> = { resumen: ['tiendas', 'nuevas'], cierres: ['tiendas', 'cierres'] }

function rutaDeHash(): { seccion: Seccion; pestana: string } {
  const [s, p = ''] = window.location.hash.slice(1).split('/')
  if (ANTIGUAS[s]) return { seccion: ANTIGUAS[s][0], pestana: ANTIGUAS[s][1] }
  return { seccion: SECCIONES.includes(s as Seccion) ? (s as Seccion) : 'pronostico', pestana: p }
}

async function pedirJson<T>(ruta: string): Promise<T> {
  const r = await fetch(ruta, { credentials: 'same-origin', headers: { Accept: 'application/json' }, cache: 'no-cache' })
  if (!r.ok) {
    let detalle: string = TXT.errores.carga
    try { const j = await r.json(); if (j?.detalle) detalle = j.detalle } catch { /* sin cuerpo */ }
    throw new ErrorApi(r.status, detalle)
  }
  return r.json()
}

export function Ingreso({ mensaje }: { mensaje?: string | null }) {
  return (
    <main className="ingreso">
      <div className="ingreso-caja">
        <div className="logo">{TXT.marca}</div>
        <h1>{TXT.ingreso.titulo}</h1>
        {mensaje && <p className="aviso err" role="alert">{mensaje}</p>}
        <a className="boton" href="/api/auth/login">{TXT.ingreso.boton}</a>
      </div>
    </main>
  )
}

export default function App() {
  const [yo, setYo] = useState<Yo | null>(null)
  const [sinSesion, setSinSesion] = useState<string | null | false>(false)   // false = aún no se sabe
  const [estado, setEstado] = useState<Estado | null>(null)
  const [catalogo, setCatalogo] = useState<Catalogo | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [moneda, setMoneda] = useState<Moneda>('u')
  const [mes, setMes] = useState('')
  const [ruta, setRuta] = useState(rutaDeHash)
  const [menuAbierto, setMenuAbierto] = useState(false)
  const [recarga, setRecarga] = useState(0)

  useEffect(() => {
    siPierdeSesion(() => { setYo(null); setSinSesion(null) })
    pedirJson<Yo>('/api/yo')
      .then(y => { fijarCsrf(y.csrf); setYo(y) })
      .catch(e => setSinSesion(e instanceof ErrorApi && e.estado === 401 ? null : e.message))
  }, [])

  // estado de los datos: si cambió la versión publicada, se vacía la caché
  const version = useRef<string | null>(null)
  const consulta = useRef(0)
  const ultimaConsulta = useRef(-Infinity)
  const revisarEstado = useCallback(() => {
    if (document.hidden) return
    ultimaConsulta.current = Date.now()
    const id = ++consulta.current
    pedirJson<Estado>('/api/estado').then(e => {
      if (id !== consulta.current) return
      const anterior = version.current
      version.current = e.version
      if (anterior !== null && anterior !== e.version) {
        limpiarCache()
        setRecarga(r => r + 1)
      }
      setEstado(e)
    }).catch(error => {
      if (id === consulta.current && error instanceof ErrorApi && error.estado === 401) notificarSesionPerdida()
    })
  }, [])

  useEffect(() => {
    if (!yo) return
    revisarEstado()
    const t = window.setInterval(revisarEstado, 30000)
    const alVolver = () => {
      if (Date.now() - ultimaConsulta.current >= 2000) revisarEstado()
    }
    document.addEventListener('visibilitychange', alVolver)
    window.addEventListener('focus', alVolver)
    return () => {
      ++consulta.current
      window.clearInterval(t)
      document.removeEventListener('visibilitychange', alVolver)
      window.removeEventListener('focus', alVolver)
    }
  }, [yo, revisarEstado])

  const recargaCatalogo = useRef(-1)
  useEffect(() => {
    if (!yo) return
    let vigente = true
    obtener<Catalogo>('/api/catalogo').then(c => {
      if (!vigente) return
      setError(null)
      recargaCatalogo.current = recarga
      setCatalogo(c)
      const ms = mesesDe(c)
      const inicial = c.mes_inicial && ms.includes(c.mes_inicial) ? c.mes_inicial : ms[0] ?? ''
      setMes(m => ms.includes(m) ? m : inicial)
    }).catch(e => { if (vigente) setError(e.message) })
    return () => { vigente = false }
  }, [yo, recarga])

  const ventaAplicada = useRef<string | null>(null)
  const ventaHasta = estado?.venta_hasta
  useEffect(() => {
    if (ventaHasta === undefined || !catalogo || ventaAplicada.current === ventaHasta) return
    const k = ventaHasta.slice(0, 7)
    // Si falta el mes, esperar al catálogo de esta recarga antes de dar la fecha por atendida.
    if (mesesDe(catalogo).includes(k)) setMes(k)
    else if (recargaCatalogo.current !== recarga) return
    ventaAplicada.current = ventaHasta
  }, [ventaHasta, catalogo, recarga])

  useEffect(() => {
    const f = () => { setRuta(rutaDeHash()); setMenuAbierto(false); if (yo) revisarEstado() }
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [yo, revisarEstado])

  const alCambiarDatos = useCallback(() => { limpiarCache(); setRecarga(r => r + 1); revisarEstado() }, [revisarEstado])

  const ctx: Ctx | null = useMemo(() => (yo && catalogo ? {
    yo, estado, catalogo, meses: mesesDe(catalogo), moneda, mes, setMes, recarga, alCambiarDatos,
  } : null), [yo, estado, catalogo, moneda, mes, recarga, alCambiarDatos])

  if (sinSesion !== false && !yo) return <Ingreso mensaje={sinSesion} />
  if (!yo || !ctx) return <p className="aviso centro" aria-live="polite">{error ?? TXT.general.cargando}</p>

  const esAdmin = yo.rol === 'admin'
  const visibles = SECCIONES.filter(s => s !== 'admin' || esAdmin)
  const actual: Seccion = visibles.includes(ruta.seccion) ? ruta.seccion : 'pronostico'
  const pPron: PestanaPron = PEST_PRON.includes(ruta.pestana as PestanaPron) ? (ruta.pestana as PestanaPron) : 'mes'
  const pTiendas: PestanaTiendas = PEST_TIENDAS.includes(ruta.pestana as PestanaTiendas) ? (ruta.pestana as PestanaTiendas) : 'pronostico'
  const salir = async () => {
    let salida = ''
    try { salida = (await enviar<{ salida?: string }>('POST', '/api/auth/logout')).salida ?? '' } catch { /* la sesión ya no existe */ }
    limpiarCache(); setYo(null); setSinSesion(null)
    if (salida) window.location.assign(salida)   // cierre de sesión en Microsoft; vuelve al ingreso
  }
  const conMoneda = actual !== 'admin'

  return (
    <Contexto.Provider value={ctx}>
      <div className="app">
        <a className="saltar" href="#principal">{TXT.general.saltar}</a>
        <nav className={`lateral${menuAbierto ? ' abierto' : ''}`} aria-label={TXT.menu.nombre}>
          <div className="lateral-cab">
            <div><div className="logo">{TXT.marca}</div><div className="logo2">{TXT.marcaSub}</div></div>
            <button type="button" className="hamb" aria-expanded={menuAbierto} aria-controls="menu-lista"
              aria-label={menuAbierto ? TXT.menu.cerrar : TXT.menu.abrir} onClick={() => setMenuAbierto(!menuAbierto)}>
              <span aria-hidden="true">{menuAbierto ? '✕' : '☰'}</span>
            </button>
          </div>
          <ul id="menu-lista" className="menu">
            {visibles.map(s => (
              <li key={s}><a href={`#${s}`} className={s === actual ? 'on' : ''} aria-current={s === actual ? 'page' : undefined}>
                <span aria-hidden="true">✦</span> {TXT.menu[s]}</a></li>
            ))}
            <li className="menu-pie">
              <span className="quien">{yo.nombre}</span>
              <button type="button" className="salir" onClick={salir}>{TXT.menu.salir}</button>
            </li>
          </ul>
        </nav>
        <div className="principal">
          <div className="wrap">
            <header className="cabecera">
              <div>
                <h1>{TXT.menu[actual]}</h1>
                {estado && <p className="control">{TXT.control(fecha(estado.ultimo_pronostico), estado.venta_hasta ? fecha(estado.venta_hasta) : undefined)}</p>}
              </div>
              <div className="cab-acciones">
                <DescargaTablero />
                {conMoneda && (
                  <Seg etiqueta={TXT.moneda.grupo} valor={moneda} onCambio={setMoneda} mag
                    opciones={[['u', TXT.moneda.u], ['s', TXT.moneda.s]] as const} />
                )}
              </div>
            </header>
            <main id="principal" tabIndex={-1}>
              {actual === 'pronostico' && <Pronostico pestana={pPron} />}
              {actual === 'tiendas' && (
                <>
                  <Pestanas base="tiendas" actual={pTiendas} etiqueta={`${TXT.ux.pestanas} · ${TXT.menu.tiendas}`}
                    opciones={PEST_TIENDAS.map(p => [p, TXT.ux.tiendas[p]] as const)} />
                  {pTiendas === 'pronostico' && <Tiendas />}
                  {pTiendas === 'nuevas' && <Nuevas />}
                  {pTiendas === 'cierres' && <Cierres />}
                </>
              )}
              {actual === 'metricas' && <Metricas />}
              {actual === 'admin' && esAdmin && <Admin />}
            </main>
          </div>
        </div>
      </div>
    </Contexto.Provider>
  )
}
