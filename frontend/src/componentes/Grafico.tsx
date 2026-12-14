// Gráfico de líneas con ECharts empaquetado (sin CDN). Tooltip en modo richText: no inyecta HTML con estilos en línea (CSP).
import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkLineComponent, MarkAreaComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { corto } from '../formato'
import { TXT } from '../textos'

echarts.use([LineChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkLineComponent, MarkAreaComponent, CanvasRenderer])

export const COLORES = { real: '#3576df', pron: '#d2247c', ly: '#9a9aa0', proy: '#e28db4' }

export interface Serie { nombre: string; datos: (number | null)[]; color: string; punteada?: 'dashed' | 'dotted'; sinPuntos?: boolean; ancho?: number }

export function Grafico({ categorias, series, iHoy, sombraDesde, zoomDesde, fmt, etiqueta }: {
  categorias: string[]; series: Serie[]; iHoy: number | null; sombraDesde: number | null; zoomDesde: number | null
  fmt: (v: number) => string; etiqueta: string
}) {
  const ref = useRef<HTMLDivElement>(null)
  const chart = useRef<echarts.ECharts | null>(null)

  useEffect(() => {
    if (!ref.current) return
    const c = echarts.init(ref.current)
    chart.current = c
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => c.resize()) : null
    ro?.observe(ref.current)
    return () => { ro?.disconnect(); c.dispose(); chart.current = null }
  }, [])

  useEffect(() => {
    const c = chart.current
    if (!c) return
    const ult = series.length - 1
    const marcas = iHoy !== null ? [{ xAxis: iHoy, label: { formatter: TXT.pron.hoy, color: '#5f5f66', fontWeight: 'bold' as const }, lineStyle: { color: '#000', type: 'solid' as const, width: 1 } }] : []
    c.setOption({
      textStyle: { fontFamily: 'Segoe UI, Arial, sans-serif' },
      tooltip: {
        trigger: 'axis', renderMode: 'richText', backgroundColor: '#fff', borderColor: '#e6e6ea', textStyle: { color: '#000' },
        valueFormatter: (v: unknown) => (typeof v === 'number' ? fmt(v) : '–'),
      },
      legend: { top: 0, right: 0, itemGap: 16, icon: 'roundRect', textStyle: { color: '#3a3a40' } },
      grid: { left: 8, right: 14, top: 40, bottom: zoomDesde === null ? 24 : 64, containLabel: true },
      xAxis: { type: 'category', data: categorias, boundaryGap: false, axisLabel: { fontSize: 11, color: '#5f5f66' }, axisLine: { lineStyle: { color: '#ddd' } }, axisTick: { show: false } },
      yAxis: { type: 'value', axisLabel: { formatter: (v: number) => corto(v), color: '#5f5f66' }, splitLine: { lineStyle: { color: '#efeff2' } } },
      dataZoom: zoomDesde === null ? [] : [
        { type: 'slider', startValue: zoomDesde, endValue: categorias.length - 1, bottom: 8, height: 20, brushSelect: false, borderColor: '#eee', fillerColor: 'rgba(210,36,124,0.10)', handleStyle: { color: '#d2247c' } },
        { type: 'inside', startValue: zoomDesde, endValue: categorias.length - 1 },
      ],
      series: series.map((s, i) => ({
        name: s.nombre, type: 'line', data: s.datos, connectNulls: true,
        symbol: s.sinPuntos ? 'none' : 'circle', symbolSize: 4,
        lineStyle: { width: s.ancho ?? 2.4, color: s.color, type: s.punteada ?? 'solid' }, itemStyle: { color: s.color },
        emphasis: { focus: 'series' },
        ...(i === ult ? {
          markLine: { silent: true, symbol: 'none', data: marcas },
          ...(sombraDesde !== null ? { markArea: { silent: true, itemStyle: { color: 'rgba(210,36,124,0.05)' }, data: [[{ xAxis: sombraDesde }, { xAxis: categorias.length - 1 }]] } } : {}),
        } : {}),
      })),
    }, true)
  }, [categorias, series, iHoy, sombraDesde, zoomDesde, fmt])

  return <div ref={ref} className="graf" role="img" aria-label={etiqueta} />
}
