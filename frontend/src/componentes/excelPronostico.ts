// Contenido del Excel de la vista Pronóstico: lo que se ve con los filtros elegidos, en unidades y en soles
// (mismas cifras de la API: una respuesta por moneda). Función pura: se prueba sin navegador.
import type { Dimension, NodoDetalle, Pronostico } from '../api/tipos'
import { diaSemana, mesTitulo, titulo } from '../formato'
import { TXT } from '../textos'
import type { Celda, Hoja } from './excel'

export interface MesTarjeta {
  mes: string; real: number; pron: number; total: number; aa: number | null; var: number | null; wape: number | null; estado: string
}
export type PronApi = Pronostico & { meses?: MesTarjeta[]; una_tienda?: boolean }

/** Nodo con datos: algo de pronóstico, real, cierre o año anterior. */
export const conDatos = (n: NodoDetalle) => !!(n.pron || n.real || n.total || n.ly)

const v = (x: number | null | undefined): Celda => (x === null || x === undefined || !Number.isFinite(x) ? null : x)

export interface ContextoExcel {
  filtros: [string, string][]       // [etiqueta, valor visible]
  dim: Dimension
  datosAl: string                   // fecha de la venta real, ya formateada
  ultimoPron: string
  moneda: 'u' | 's'
  tiendaDetalle: string
}

export function hojasPronostico(du: PronApi, ds: PronApi, c: ContextoExcel): Hoja[] {
  const C = TXT.c1.excelCols, H = TXT.c1.excelHojas
  const U = TXT.c1.enU, S = TXT.c1.enS
  const sinWape = !!du.una_tienda

  // meses (tarjetas)
  const ms = du.meses ?? []
  const mesesS = new Map((ds.meses ?? []).map(m => [m.mes, m]))
  const meses: Hoja = {
    nombre: H.meses,
    filas: [[C.mes, C.estado, U(C.real), U(C.porVenir), U(C.total), U(C.ly), U(C.variacion), U(C.wape),
      S(C.real), S(C.porVenir), S(C.total), S(C.ly), S(C.variacion)],
    ...ms.map(m => {
      const s = mesesS.get(m.mes)
      return [mesTitulo(m.mes), TXT.c1.estado[m.estado] ?? m.estado, v(m.real), v(m.pron), v(m.total), v(m.aa), v(m.var), sinWape ? null : v(m.wape),
        v(s?.real), v(s?.pron), v(s?.total), v(s?.aa), v(s?.var)]
    })],
    formatos: [null, null, 'u', 'u', 'u', 'u', 'pct', 'pct', 's', 's', 's', 's', 'pct'],
    anchos: [16, 12, 12, 12, 16, 14, 14, 10, 14, 14, 16, 14, 14],
  }

  // día a día del mes elegido
  const diasS = new Map(ds.mes_dias.map(d => [d.fecha, d]))
  const dias: Hoja = {
    nombre: H.dias,
    filas: [[C.fecha, C.dia, U(C.real), U(C.pron), U(C.ly), S(C.real), S(C.pron), S(C.ly), C.evento],
    ...du.mes_dias.map(d => {
      const s = diasS.get(d.fecha)
      const ev = d.cerrado ? [C.cerradas, d.evento].filter(Boolean).join(' · ') : d.evento ?? ''
      return [d.fecha, diaSemana(d.fecha), v(d.real), v(d.pron), v(d.ly), v(s?.real), v(s?.pron), v(s?.ly), ev]
    })],
    formatos: [null, null, 'u', 'u', 'u', 's', 's', 's', null],
    anchos: [12, 11, 11, 13, 13, 13, 15, 15, 30],
  }

  // desglose (la dimensión elegida, solo filas con datos)
  const fu = [...(du.desglose[c.dim] ?? [])].filter(f => f.valor > 0 || (f.ly ?? 0) > 0).sort((a, b) => b.valor - a.valor)
  const fsS = new Map((ds.desglose[c.dim] ?? []).map(f => [f.codigo, f]))
  const totU = fu.reduce((a, f) => a + f.valor, 0)
  const nombre = (f: { codigo: string; nombre: string }) => (c.dim === 'tienda' ? `${f.codigo} · ${titulo(f.nombre)}` : titulo(f.nombre))
  const desglose: Hoja = {
    nombre: H.desglose,
    filas: [[TXT.pron.dims[c.dim], U(C.pron), S(C.pron), U(C.parte), U(C.ly), U(C.variacion)],
    ...fu.map(f => [nombre(f), v(f.valor), v(fsS.get(f.codigo)?.valor), totU ? f.valor / totU : null, v(f.ly), f.ly ? f.valor / f.ly - 1 : null])],
    formatos: [null, 'u', 's', 'pct', 'u', 'pct'],
    anchos: [34, 14, 16, 12, 14, 14],
  }

  // detalle por tienda: todos los niveles, sin filas vacías
  const detalle: Hoja = {
    nombre: H.detalle,
    filas: [[C.nivel, C.nombre, U(TXT.pron.colPronMes), U(TXT.pron.colRealFecha), U(C.cierre), U(C.ly), U(C.variacion), U(C.wape),
      S(TXT.pron.colPronMes), S(TXT.pron.colRealFecha), S(C.cierre), S(C.ly)]],
    formatos: [null, null, 'u', 'u', 'u', 'u', 'pct', 'pct', 's', 's', 's', 's'],
    anchos: [16, 34, 14, 14, 14, 14, 14, 10, 16, 16, 16, 16],
  }
  const NIV = [TXT.general.total, TXT.filtros.linea, TXT.filtros.familia, TXT.filtros.subfamilia, TXT.filtros.personalidad]
  const bajar = (a: NodoDetalle | null, b: NodoDetalle | null | undefined, nivel: number) => {
    if (!a || (nivel > 0 && !conDatos(a))) return
    detalle.filas.push([NIV[Math.min(nivel, 4)], nivel === 0 ? c.tiendaDetalle : titulo(a.nombre), v(a.pron), v(a.real), v(a.total), v(a.ly),
      a.ly ? a.total / a.ly - 1 : null, sinWape ? null : v(a.wape), v(b?.pron), v(b?.real), v(b?.total), v(b?.ly)])
    ;(a.hijos ?? []).forEach(h => bajar(h, b?.hijos?.find(x => x.nombre === h.nombre), nivel + 1))   // el orden puede cambiar con la moneda
  }
  bajar(du.detalle_tienda, ds.detalle_tienda, 0)

  const filtros: Hoja = {
    nombre: H.filtros,
    filas: [[C.filtro, C.valor], ...c.filtros, [TXT.c1.tiendaDetalle, c.tiendaDetalle], [C.datosAl, c.datosAl], [C.ultimoPron, c.ultimoPron],
      [C.vista, c.moneda === 's' ? TXT.moneda.s : TXT.moneda.u]],
    anchos: [24, 50],
  }
  return [meses, dias, desglose, ...(du.detalle_tienda ? [detalle] : []), filtros]
}

/** «pronostico_bisuteria_001-e-commerce_2026-12-11.xlsx». */
export function nombreArchivo(filtros: string[], hoy: Date): string {
  const slug = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
  const f = `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, '0')}-${String(hoy.getDate()).padStart(2, '0')}`
  return `pronostico_${filtros.map(slug).join('_').slice(0, 90) || 'todas-las-tiendas'}_${f}.xlsx`
}
