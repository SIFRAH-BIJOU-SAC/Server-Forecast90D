// Botón «Descargar tablero (HTML)»: baja el tablero completo de la versión vigente en un solo archivo .html
// (viaja comprimido con gzip y el navegador lo descomprime solo; decisión #107, 13-12).
// Se pide con fetch para mostrar «Preparando…» mientras el servidor lo arma; el nombre viene en Content-Disposition.
import { useState } from 'react'
import { TXT } from '../textos'

export const RUTA_DESCARGA = '/api/descarga/tablero'

export function nombreArchivo(cd: string | null): string {
  const m = /filename="?([^";]+)"?/i.exec(cd ?? '')
  return m ? m[1] : 'tablero_pronostico.html'
}

export function DescargaTablero() {
  const [estado, setEstado] = useState<'listo' | 'preparando' | 'error'>('listo')
  const bajar = async () => {
    setEstado('preparando')
    try {
      const r = await fetch(RUTA_DESCARGA, { credentials: 'same-origin' })
      if (!r.ok) throw new Error(String(r.status))
      const blob = await r.blob()
      const u = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = u
      a.download = nombreArchivo(r.headers.get('Content-Disposition'))
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(u), 30000)
      setEstado('listo')
    } catch {
      setEstado('error')
    }
  }
  const prep = estado === 'preparando'
  return (
    <span className="descarga-tablero">
      <button type="button" className="boton sec" onClick={bajar} disabled={prep} aria-busy={prep} title={TXT.descarga.ayuda}>
        {prep ? TXT.descarga.preparando : TXT.descarga.boton}
      </button>
      {estado === 'error' && <span className="error-chico" role="alert">{TXT.descarga.error}</span>}
    </span>
  )
}
