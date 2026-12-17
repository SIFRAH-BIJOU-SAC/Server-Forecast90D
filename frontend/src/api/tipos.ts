// Formas de las respuestas de la API (CONTRATO.md § 5).
// Lo que el contrato no detalla (kpis, desglose, detalle_tienda, filas de tiendas y resumen)
// queda propuesto aquí y se lee con tolerancia: los campos opcionales pueden faltar.

export type Moneda = 'u' | 's'
export type Rol = 'admin' | 'usuario'

export interface Yo { correo: string; nombre: string; rol: Rol; csrf: string }

export interface Estado { ultimo_pronostico: string; venta_hasta: string; actualizado_en: string; version: string }

export interface Opcion { codigo: string; nombre: string }

export interface Catalogo {
  tiendas: Opcion[]
  lineas: (string | Opcion)[]
  familias: (string | Opcion)[]
  subfamilias: (string | Opcion)[]
  personalidades: (string | Opcion)[]
  meses: (string | { k: string })[]
  mes_inicial?: string
}

export interface Kpis {
  total: number
  real: number
  real_factura?: number | null
  pron: number
  ly: number | null
  variacion: number | null
  avance: number | null
  wape: number | null
  wape_semanal?: number | null   // WAPE del mes sobre la suma por semana (lunes a domingo) de la vista
  dias_real: number
  dia_max: { fecha: string; valor: number; real: boolean } | null
}

export interface Semana { semana: string; real: number | null; pron: number | null; ly: number | null }

export interface Dia {
  fecha: string
  real: number | null
  pron: number | null
  ly: number | null
  stock_dia?: boolean          // hay foto de stock posible ese día (si no: celda vacía)
  stock?: number | null        // stock de la vista en tienda (u); null = sin foto («–»)
  wape?: number | null
  evento?: string | null
  cerrado?: boolean
  hoy?: boolean
}

/** Gráfico «Mes acumulado». */
export interface PuntoAcum { fecha: string; pron_mes: number | null; ly: number | null; real: number | null; proyeccion: number | null }

export type Dimension = 'linea' | 'familia' | 'tienda' | 'subfamilia' | 'personalidad'

export interface FilaDesglose { codigo: string; nombre: string; valor: number; ly: number | null }

export interface NodoDetalle {
  nombre: string
  pron: number
  real: number | null
  total: number
  ly: number | null
  wape: number | null          // semanal
  wape_diario?: number | null
  hijos?: NodoDetalle[]
}

export interface Pronostico {
  kpis: Kpis
  semanal: Semana[]
  diario: Dia[]                // todo el rango del gráfico por día
  mes_dias: Dia[]              // días del mes elegido (tabla día a día)
  acumulado: PuntoAcum[]
  desglose: Partial<Record<Dimension, FilaDesglose[]>>
  detalle_tienda: NodoDetalle | null
}

export interface Metrica { wape: number | null; sesgo: number | null }
export interface Metricas { cadena: Metrica; lineas: (Metrica & { linea: string; nombre?: string })[] }

export interface TiendaPronosticada {
  codigo: string
  nombre: string
  vende_desde: string | null
  desde_inicio?: boolean       // vende desde el inicio de la historia (no es su apertura)
  venta_30d: number           // en la moneda pedida
  pron: Record<string, number> // en la moneda pedida
  pct: number | null           // parte del mes, en unidades
  estado: 'proyectada' | 'nueva' | 'historia'
  cierre?: string | null
}

export interface TiendaFuera { tienda: string; nombre?: string; motivo: string }

export interface CierreTienda {
  codigo: string
  nombre: string
  ultimo_dia: string
  meses?: Record<string, { u: number; s: number }>
}

export interface ProyectadaResumen {
  codigo: string
  nombre: string
  apertura: string | null
  espejo: string | null
  espejo_nombre?: string | null
  fuente?: string
  participacion?: number | null
  presupuesto: number | null
  proyectado: number | null    // en la moneda pedida
  vs_presupuesto: number | null
  real: number | null          // en la moneda pedida
  proyectado_u: number | null
  proyectado_s: number | null
  real_u: number | null
  real_s: number | null
}

export interface Tiendas {
  pronosticadas: TiendaPronosticada[]
  no_entran: TiendaFuera[]
  proyectadas: ProyectadaResumen[]
  cierres: CierreTienda[]
}

export interface FilaSemanal {
  linea: string
  familia: string
  subfamilia: string
  personalidad: string
  valores: number[]            // según la vista (pron | real | cierre) y la moneda
  total: number
}

export interface KpisResumen {
  proyectadas: number
  abiertas: number
  proyectado: number | null
  presupuesto: number | null
  vs_presupuesto: number | null
  real: number | null
}

export interface Resumen {
  kpis: KpisResumen
  proyectadas: ProyectadaResumen[]
  semanal: { semanas: string[]; filas: FilaSemanal[]; total: number[]; total_mes: number }
}

// ── administración ──
export interface ConfigTienda {
  codigo: string
  nombre: string
  espejo: string | null
  montos: Record<string, number>
  apertura: string | null
  cierre: string | null
  codigo_dwh?: string | null
}

/** Cierre registrado (CONTRATO § 5.1). */
export interface CierreAdmin {
  codigo: string
  tienda: string
  ultimo_dia: string
  nota?: string
  programado: boolean
  anulable: boolean
  motivo_no_anulable: string | null
}

export interface VentaSinAsignar {
  tienda_codigo: string
  tienda_nombre: string | null
  motivo: string
  unidades: number
  soles: number
  desde: string
  hasta: string
}

export interface AdminTiendas {
  proyectadas: ConfigTienda[]
  nuevas_detectadas: (Opcion & { primera_venta?: string | null; sugerida?: string | null })[]
  asignables_dwh?: Opcion[]
  elegibles_espejo: Opcion[]
  cierres?: CierreAdmin[]
  venta_sin_asignar?: VentaSinAsignar[]
}

export interface CuerpoTienda {
  espejo: string | null; montos: Record<string, number>; apertura: string | null; cierre: string | null; codigo_dwh?: string | null
}

export interface RespVersion { version: string; mensaje?: string }

/** Corrida de la actualización de la venta real (GET /api/admin/venta). */
export interface CorridaVenta {
  id: number; origen: 'automatica' | 'reintento' | 'boton'; quien: string; turno: string; inicio: string; fin: string | null
  resultado: 'en_curso' | 'ok' | 'falla'; mensaje: string; detalle: string; venta_hasta: string | null
}

/** Resultado de una subida del pronóstico al DWH (GET /api/admin/subida-dwh, ultima.resumen). */
export interface ResumenSubida {
  desde: string; hasta: string; tiendas: number; filas: number; unidades: number
  borradas: number | null; insertadas: number | null; coincide: boolean | null
}

export interface CorridaSubida {
  id: number; origen: string; quien: string; inicio: string; fin: string | null
  resultado: 'en_curso' | 'ok' | 'falla'; mensaje: string; detalle: string; resumen?: ResumenSubida | null
}

/** Vista previa de la subida, calculada en el servidor sin tocar la base. */
export interface VistaPreviaSubida {
  version: string | null; error?: string
  desde?: string; hasta?: string; dias?: number; tiendas?: number; filas?: number; unidades?: number
  por_linea?: { linea: string; unidades: number }[]
}

export interface EstadoSubida {
  en_curso: CorridaSubida | null; ultima: CorridaSubida | null; version: string | null; espera_seg: number
  vista_previa: VistaPreviaSubida
}

export interface EstadoVenta {
  en_curso: CorridaVenta | null; ultima: CorridaVenta | null; venta_hasta: string | null; version: string | null
  espera_seg: number; horas: string[]; horario_activo: boolean
}

/** Cambio estructurado de la vista previa y del historial (CONTRATO § 5.1). */
export interface CambioCampo {
  tienda_codigo: string | null
  tienda_nombre: string | null
  campo: string
  tipo: 'fecha' | 'monto' | 'tienda' | 'texto'
  antes: string | number | null
  despues: string | number | null
}
export interface VistaPrevia { cambios: CambioCampo[]; errores?: string[]; mensaje?: string | null }

export interface CambioAdmin { fecha: string; usuario?: string; accion: string; detalle: string; cambios?: CambioCampo[]; version?: string }
