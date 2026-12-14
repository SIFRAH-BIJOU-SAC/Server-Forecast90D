"""Mundo minúsculo (R8) con esperado calculado a mano desde el negocio (R9).

2 tiendas (T0 dentro del universo del modelo, T1 fuera: tienda nueva), 2 líneas (L0 con modelo de línea, L1 sin modelo),
real del 01 al 03-10 con corte el 02-10, pronóstico del 02 al 04-10, modelos de línea hasta el 03-10 (niv.hasta = 1).

| Serie | Tienda | Línea | Pronóstico u/día | Real u (01, 02, 03) |
|---|---|---|---|---|
| s0 | T0 | L0 | 5 | 4, 6, 0 |
| s1 | T1 | L0 | 3 | 3, 1, 0 |
| s2 | T0 | L1 | 2 | 1, 1, 0 |
Modelo de la línea L0: 10 u/día. PPU 2 en todo; real en soles = u × 2.

Esperado a mano (vista cadena, unidades):
- 02-10 y 03-10: modelo L0 (10, cubre s0 de T0) + s1 (3, T1 fuera del universo) + s2 (2, L1 sin modelo) = 15.
- 04-10 (después de hasta): todas las tiendas suman su serie: 5 + 3 + 2 = 10.
- Real: 01-10 = 8, 02-10 = 8; el 03-10 es posterior al corte: no cuenta como real.
- Octubre: real 16, por venir 15 + 10 = 25, total 41, pronóstico del mes 40.
- WAPE = |8 − 15| ÷ 8 = 0.875 (solo el 02-10 tiene real y pronóstico); sesgo = 15 ÷ 8 − 1 = 0.875.
- Solo T1: 3 vs 1 → WAPE 2.0. Soles: todo × 2 → mismos WAPE; total 82.
"""
import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture()
def mundo(tmp_path, monkeypatch):
    from app.datos import almacen, formato
    r = np.array([[4, 6, 0], [3, 1, 0], [1, 1, 0]])
    arrays = {'p': np.array([[50] * 3, [30] * 3, [20] * 3]), 'r': r, 'rs': r * 2.0, 'rw': r.sum(1, keepdims=True),
              'rws': r.sum(1, keepdims=True) * 2.0, 'codes': np.array([[0, 0, 0, 0, 0], [1, 0, 0, 0, 0], [0, 1, 1, 0, 0]]),
              'ppu': np.full(3, 2.0), 'niv_lineas_v': np.array([[100, 100, 100]]), 'niv_nodos_v': np.zeros((0, 3)),
              'stk_v': np.zeros((0, 0))}
    meta = {'corte': '2026-10-02', 'fp': ['2026-10-02', '2026-10-03', '2026-10-04'],
            'dr': ['2026-10-01', '2026-10-02', '2026-10-03'], 'wk': ['28-sep-26', '05-oct-26'], 'nwr': 1, 'fpw': [1, 1, 1],
            'cd0': '2026-10-01', 'meses': [{'k': '2026-10', 't': 'oct-2026'}],
            'cat': {'T': ['010 · TIENDA UNO', '020 · TIENDA NUEVA'], 'linea': ['LINEA CERO', 'LINEA UNO'],
                    'familia': ['FAM A', 'FAM B'], 'subfamilia': ['DAMAS'], 'personalidad': ['MODA']},
            'ev': {}, 'proy': [], 'proy_info': {}, 'cierres_tienda': [], 'ocultas': [], 'fam_ocultas': [], 'tiendas': [],
            'entrena_hasta': '2026-09-30', 'stk': {'d': [], 'i': [], 't': {}, 'por_tienda': True},
            'niv': {'universo': [0], 'hasta': 1, 'solo_suma': [], 'con_bottom': [],
                    'lineas': [{'c': 0, 'ppu': 2.0, 'txt': 'XGBoost'}], 'nodos': []}}
    raiz = tmp_path / 'publicado'
    formato.escribir_version(raiz / 'v1', arrays, meta)
    formato.fijar_vigente(raiz, 'v1')
    monkeypatch.setenv('APP_DATOS', str(tmp_path))
    almacen.reiniciar()
    yield almacen.obtener()
    almacen.reiniciar()


def test_cadena_unidades(mundo):
    from app.datos import calculos as c
    R = c.pronostico(mundo, {}, '2026-10', 'u')
    pron = {x['fecha']: x['pron'] for x in R['diario']}
    assert (pron['2026-10-02'], pron['2026-10-03'], pron['2026-10-04']) == (15, 15, 10)
    k = R['kpis']
    assert (k['real'], k['pron'], k['total'], k['pron_mes'], k['dias_real']) == (16, 25, 41, 40, 2)
    assert k['wape'] == pytest.approx(0.875) and k['sesgo'] == pytest.approx(0.875) and k['var'] is None
    m = c.metricas(mundo, '2026-10', 'u')
    assert m['cadena']['wape'] == pytest.approx(0.875)


def test_tienda_fuera_del_universo_y_soles(mundo):
    from app.datos import calculos as c
    k = c.pronostico(mundo, {'T': 1}, '2026-10', 'u')['kpis']
    assert k['wape'] == pytest.approx(2.0) and k['total'] == pytest.approx(3 + 1 + 3 + 3)   # real 01 y 02 + pronóstico 03 y 04
    ks = c.pronostico(mundo, {}, '2026-10', 's')['kpis']
    assert ks['total'] == pytest.approx(82) and ks['wape'] == pytest.approx(0.875)


def test_desglose_y_detalle(mundo):
    from app.datos import calculos as c
    d = {x['id']: x['valor'] for x in c.pronostico(mundo, {}, '2026-10', 'u', 'T')['desglose']['tienda']}
    # por tienda (vista bottom): real 01 y 02 + pronóstico de 03 y 04 de su propia serie
    assert d == {'010': pytest.approx(4 + 6 + 1 + 1 + (5 + 2) * 2), '020': pytest.approx(3 + 1 + 3 * 2)}
    raiz = c.detalle_tienda(mundo, '2026-10', 'u', -1)
    assert raiz['pron_mes'] == pytest.approx(40) and raiz['total'] == pytest.approx(41)


# ───────── Decisión #99 (2): el año anterior suma todas las tiendas que vendieron, también las cerradas ─────────
# Mundo: T0 '010' (en el pronóstico) y T1 '020' (cerrada: oculta, sin pronóstico), octubre 2026 con año anterior = 364 días
# antes (01-10-2026 ↔ 02-10-2025). Real del año anterior (02, 03, 04-10-2025) y real actual (01, 02-10-2026; corte 02-10):
# | Serie | Tienda | Línea | Familia | Año anterior | Real actual | Pron u/día |
# | s0 | T0 | L0 | FA | 4, 5, 6       | 7, 8 | 5 |
# | s1 | T1 | L0 | FA | 10, 20, 30    | 0, 0 | 0 |
# | s2 | T0 | L1 | FB | 1, 1, 1       | 2, 2 | 2 |
# | s3 | T1 | L1 | FA | 100, 0, 0     | 0, 0 | 0 |
# | s4 | T1 | L1 | FC | 0, 0, 1000    | 0, 0 | 0 |   (FC no existe en el pronóstico: no se puede filtrar)
# Semanas del año anterior (wk[0], wk[1]): s0 3, 2 · s1 100, 2 · s2 1, 2 · s3 7, 2 · s4 0, 2.
# Esperado a mano:
# - Cadena oct: año anterior = 15 + 60 + 3 + 100 + 1000 = 1178 (antes: 18). Real 7+8+2+2 = 19, pronóstico 03-10 = 5+2 = 7,
#   total 26, variación 26/1178 − 1. Soles = × 2.
# - Solo T0: 18 (su propia venta). Línea L0: 15 + 60 = 75. Línea L1: 3 + 100 + 1000 = 1103.
# - Diario: 01-10 = 4+10+1+100 = 115; 02-10 = 5+20+1 = 26; 03-10 = 6+30+1+1000 = 1037. Acumulado al 31-10: 1178.
# - Semanal: semana 52 = 3+100+1+7 = 111; semana 53 = 10.
# - Desglose por familia con línea L1: FB (valor 6, aa 3) y FA (valor 0, aa 100); FC no se lista (no filtrable).
# - Desglose por tienda: solo 010 (aa 18). Catálogo: solo 010.
# - Detalle de todas las tiendas: raíz 1178; L0 75; L1 1103 con hijos FB 3, FA 100, FC 1000. Detalle de T0: 18.
@pytest.fixture()
def mundo_cerrada(tmp_path, monkeypatch):
    from app.datos import almacen, formato
    ly = np.array([[4, 5, 6], [10, 20, 30], [1, 1, 1], [100, 0, 0], [0, 0, 1000]])
    act = np.array([[7, 8, 0], [0, 0, 0], [2, 2, 0], [0, 0, 0], [0, 0, 0]])
    r = np.hstack([ly, act])
    rw = np.zeros((5, 53), dtype=np.int64)
    rw[:, 0] = [3, 100, 1, 7, 0]
    rw[:, 1] = 2
    arrays = {'p': np.array([[50] * 3, [0] * 3, [20] * 3, [0] * 3, [0] * 3]), 'r': r, 'rs': r * 2.0, 'rw': rw, 'rws': rw * 2.0,
              'codes': np.array([[0, 0, 0, 0, 0], [1, 0, 0, 0, 0], [0, 1, 1, 0, 0], [1, 1, 0, 0, 0], [1, 1, 2, 0, 0]]),
              'ppu': np.full(5, 2.0), 'niv_lineas_v': np.zeros((0, 3)), 'niv_nodos_v': np.zeros((0, 3)), 'stk_v': np.zeros((0, 0))}
    meta = {'corte': '2026-10-02', 'fp': ['2026-10-01', '2026-10-02', '2026-10-03'],
            'dr': ['2025-10-02', '2025-10-03', '2025-10-04', '2026-10-01', '2026-10-02', '2026-10-03'],
            'wk': [f's{j}' for j in range(54)], 'nwr': 53, 'fpw': [53, 53, 53],
            'cd0': '2026-10-01', 'meses': [{'k': '2026-10', 't': 'oct-2026'}],
            'cat': {'T': ['010 · TIENDA UNO', '020 · TIENDA CERRADA'], 'linea': ['LINEA CERO', 'LINEA UNO'],
                    'familia': ['FAM A', 'FAM B', 'FAM C'], 'subfamilia': ['DAMAS'], 'personalidad': ['MODA']},
            'ev': {}, 'proy': [], 'proy_info': {}, 'cierres_tienda': [], 'ocultas': [1], 'fam_ocultas': [], 'tiendas': [],
            'entrena_hasta': '2026-09-30', 'stk': {'d': [], 'i': [], 't': {}, 'por_tienda': True},
            'niv': {'universo': [0], 'hasta': None, 'solo_suma': [], 'con_bottom': [], 'lineas': [], 'nodos': []}}
    raiz = tmp_path / 'publicado'
    formato.escribir_version(raiz / 'v1', arrays, meta)
    formato.fijar_vigente(raiz, 'v1')
    monkeypatch.setenv('APP_DATOS', str(tmp_path))
    almacen.reiniciar()
    yield almacen.obtener()
    almacen.reiniciar()


def test_ly_cadena_con_tienda_cerrada(mundo_cerrada):
    from app.datos import calculos as c
    for mon, f in (('u', 1), ('s', 2)):
        R = c.pronostico(mundo_cerrada, {}, '2026-10', mon)
        k = R['kpis']
        assert (k['aa'], k['ly'], k['real'], k['total']) == (1178 * f, 1178 * f, 19 * f, 26 * f)
        assert k['var'] == pytest.approx(26 / 1178 - 1) and R['meses'][0]['aa'] == 1178 * f
        ly = {x['fecha']: x['ly'] for x in R['diario']}
        assert ly == {'2026-10-01': 115 * f, '2026-10-02': 26 * f, '2026-10-03': 1037 * f}     # el gráfico llega hasta fp[-1]
        assert [x['ly'] for x in R['acumulado']][:3] == [115 * f, 141 * f, 1178 * f] and R['acumulado'][-1]['ly'] == 1178 * f
        assert [x['ly'] for x in R['mes_dias']][:3] == [115 * f, 26 * f, 1037 * f]
        assert [x['ly'] for x in R['semanal']][52:] == [111 * f, 10 * f] and R['semanal'][51]['ly'] is None
        raiz = R['detalle_tienda']
        assert raiz['aa'] == 1178 * f and raiz['real'] == 19 * f
        lin = {h['clave']: h for h in raiz['hijos']}
        assert lin['0']['aa'] == 75 * f and lin['1']['aa'] == 1103 * f
        assert {h['clave']: h['aa'] for h in lin['1']['hijos']} == {'1|1': 3 * f, '1|0': 100 * f, '1|2': 1000 * f}


def test_ly_filtros_con_tienda_cerrada(mundo_cerrada):
    from app.datos import calculos as c
    a = mundo_cerrada
    assert c.pronostico(a, {'T': 0}, '2026-10', 'u')['kpis']['aa'] == 18
    assert c.pronostico(a, {'T': 0}, '2026-10', 'u')['kpis']['var'] == pytest.approx(26 / 18 - 1)
    assert c.pronostico(a, {'linea': 0}, '2026-10', 'u')['kpis']['aa'] == 75
    assert c.pronostico(a, {'linea': 1}, '2026-10', 'u')['kpis']['aa'] == 1103
    d = c.pronostico(a, {'linea': 1}, '2026-10', 'u', 'familia')['desglose']['familia']
    assert [(x['id'], x['valor'], x['aa']) for x in d] == [('FAM B', 6, 3), ('FAM A', 0, 100)]
    d = c.pronostico(a, {}, '2026-10', 'u', 'T')['desglose']['tienda']
    assert [(x['id'], x['aa']) for x in d] == [('010', 18)]
    assert c.detalle_tienda(a, '2026-10', 'u', 0)['aa'] == 18
    assert [x['codigo'] for x in c.catalogo(a)['T']] == ['010']


def test_control_venta_anio_anterior(mundo_cerrada, tmp_path):
    """jobs/venta_anio_anterior.py: cuadra si el DWH trae lo mismo; falla si una tienda vendió y no tiene series, o si las
    unidades de una serie no cuadran. Esperado a mano: octubre 2025 = 15 + 3 en el pronóstico y 60 + 100 + 1000 fuera."""
    import pandas as pd
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'jobs'))
    import venta_anio_anterior as j
    from app.datos import formato
    arrays, meta = formato.leer_version(tmp_path / 'publicado' / 'v1')
    filas = [('010', 'LINEA CERO', 'FAM A', 15), ('020', 'LINEA CERO', 'FAM A', 60), ('010', 'LINEA UNO', 'FAM B', 3),
             ('020', 'LINEA UNO', 'FAM A', 100), ('020', 'LINEA UNO', 'FAM C', 1000)]
    d = pd.DataFrame([{'mes': 202510, 'tienda': t, 'linea': l, 'familia': f, 'subfamilia': 'DAMAS', 'personalidad': 'MODA',
                       'unidades': u, 'soles': 2.0 * u} for t, l, f, u in filas])
    x = j.cuadre(arrays, meta, d, '2025-10-02', '2025-10-04')
    g = x.groupby('grupo').u_version.sum().to_dict()
    assert g == {'en_pronostico': 18, 'fuera_del_pronostico': 1160} and j.evaluar(x) == []
    otra = pd.concat([d, d.iloc[:1].assign(tienda='30')])                    # tienda 030: vendió y no tiene series
    assert 'sin series' in j.evaluar(j.cuadre(arrays, meta, otra, '2025-10-02', '2025-10-04'))[0]
    assert 'unidades distintas' in j.evaluar(j.cuadre(arrays, meta, d.assign(unidades=d.unidades + 1), '2025-10-02',
                                                       '2025-10-04'))[0]
