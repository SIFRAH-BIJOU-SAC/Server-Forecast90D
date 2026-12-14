// Formato de cifras y fechas (montos llegan sin redondear; aquí se redondean).
import type { Moneda } from './api/tipos'

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'setiembre', 'octubre', 'noviembre', 'diciembre']
const DIAS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado']

const vacio = (v: number | null | undefined): v is null | undefined => v === null || v === undefined || !Number.isFinite(v)

/** 12345.6 → «12,346» (miles con coma, como el tablero actual). */
export function num(v: number | null | undefined): string {
  if (vacio(v)) return '–'
  const r = Math.round(v)
  const s = Math.abs(r).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return (r < 0 ? '-' : '') + s
}

/** Soles: «S/ 12,346». */
export const soles = (v: number | null | undefined) => (vacio(v) ? '–' : 'S/ ' + num(v))

/** Cifra en la moneda elegida. */
export const valor = (v: number | null | undefined, m: Moneda) => (m === 's' ? soles(v) : num(v))

/** Unidades: «5,730 u». */
export const unid = (v: number | null | undefined) => (vacio(v) ? '–' : num(v) + ' u')

/** 0.1234 → «+12.3%»; lo que redondea a cero, «0.0%» (sin signo). */
export function pct(v: number | null | undefined, signo = true): string {
  if (vacio(v)) return '–'
  const s = (v * 100).toFixed(1)
  if (Number(s) === 0) return '0.0%'
  return (signo && v > 0 ? '+' : '') + s + '%'
}

/** Código de tienda: los numéricos con 3 dígitos («1» → «001»); «N09» queda igual. */
export const cod3 = (c: string | null | undefined) => (!c ? '' : /^\d+$/.test(c) ? c.padStart(3, '0') : c)

/** «001 · E-commerce». */
export const tiendaTxt = (codigo: string, nombre?: string | null) => (nombre ? `${cod3(codigo)} · ${titulo(nombre)}` : cod3(codigo))

/** Fecha y hora en Lima: «10-12-2026 15:51». */
export function fechaHora(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
    timeZone: 'America/Lima', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  }).formatToParts(d).map(x => [x.type, x.value]))
  return `${p.day}-${p.month}-${p.year} ${p.hour}:${p.minute}`
}

/** Eje del gráfico: 1.2 M, 35 mil. */
export function corto(v: number): string {
  const a = Math.abs(v)
  if (a >= 1e6) return (v / 1e6).toFixed(1) + ' M'
  if (a >= 1e4) return Math.round(v / 1e3) + ' mil'
  return num(v)
}

const partes = (iso: string) => iso.slice(0, 10).split('-').map(Number) as [number, number, number]

/** «2026-12-10» → «10-12-2026». */
export function fecha(iso: string | null | undefined): string {
  if (!iso) return '–'
  const [y, m, d] = partes(iso)
  return `${String(d).padStart(2, '0')}-${String(m).padStart(2, '0')}-${y}`
}

/** «2026-12» → «diciembre 2026». */
export function mesTexto(k: string): string {
  const [y, m] = k.split('-').map(Number)
  return `${MESES[m - 1]} ${y}`
}
export const mesTitulo = (k: string) => { const t = mesTexto(k); return t.charAt(0).toUpperCase() + t.slice(1) }

export function diaSemana(iso: string): string {
  const [y, m, d] = partes(iso)
  return DIAS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]
}
export const diaCorto = (iso: string) => diaSemana(iso).slice(0, 3)

/** «2026-12-12» → «sábado 12 de diciembre». */
export function diaLargo(iso: string): string {
  const [, m, d] = partes(iso)
  return `${diaSemana(iso)} ${d} de ${MESES[m - 1]}`
}

/** «ACCESORIO DE CABELLO» → «Accesorio de Cabello» (como el tablero actual). */
const MENORES = new Set(['de', 'del', 'la', 'las', 'los', 'y', 'e', 'o', 'en', 'a'])
export function titulo(s: string): string {
  return s.toLowerCase().split(' ')
    .map((w, i) => (i > 0 && MENORES.has(w) ? w : w.replace(/^([(/-]?)([a-záéíóúñ])/, (_m, a: string, b: string) => a + b.toUpperCase())))
    .join(' ')
}

// ── semáforos ──
export type Tono = 'ok' | 'neu' | 'bad' | 'gris'
export const tonoVar = (v: number | null | undefined): Tono => (vacio(v) ? 'gris' : v <= -0.05 ? 'bad' : v >= 0.05 ? 'ok' : 'neu')
export const tonoWape = (w: number | null | undefined, diario = false): Tono => {
  if (vacio(w)) return 'gris'
  const [a, b] = diario ? [0.1, 0.2] : [0.25, 0.35]
  return w <= a ? 'ok' : w <= b ? 'neu' : 'bad'
}
