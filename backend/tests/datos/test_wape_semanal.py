"""WAPE semanal del mes (etiqueta «WAPE sem.» del total, tablero anterior l. 682-701 resumenMes y l. 774-777 etiquetaTotal).

Mundo minúsculo (R8), esperado a mano (R9). Sin modelos de nivel: el pronóstico de la vista es la suma de sus series.
Octubre 2026, corte 14-10 (miércoles). Semana A = lun 05 a dom 11 (cerrada); semana B = lun 12 a dom 18 (parcial: real
solo 12, 13 y 14). El 07-10 no tiene real (no está en la venta) → no entra en el WAPE. Del 15 al 18 solo pronóstico.

| Serie | Tienda | Línea | Pron u/día | Real 05 06 07 08 09 10 11 | Real 12 13 14 |
|---|---|---|---|---|---|
| s0 | 010 | L0 | 10 | 8 12 – 10 6 14 10   (Σ 60) | 9 11 4  (Σ 24) |
| s1 | 020 | L1 | 4  | 5 3  – 4  4 2  6    (Σ 24) | 4 4 7   (Σ 15) |

Esperado a mano (días con real y pronóstico: 6 en A, 3 en B):
- Cadena: A real 84 vs pron 6 × 14 = 84 → |0|; B real 39 vs pron 3 × 14 = 42 → |3|. WAPE sem. = 3 ÷ 123.
  (Los errores de s0 y s1 en B se compensan: el WAPE se toma sobre la suma de la vista, no serie por serie.)
- Línea L0 (= tienda 010): A 60 vs 60 → 0; B 24 vs 30 → 6. WAPE sem. = 6 ÷ 84.
  WAPE diario = (2+2+0+4+4+0 + 1+1+6) ÷ 84 = 20 ÷ 84.
- Línea L1 (= tienda 020): A 24 vs 24 → 0; B 15 vs 12 → 3. WAPE sem. = 3 ÷ 39. WAPE diario = (1+1+0+0+2+2 + 0+0+3) ÷ 39 = 9 ÷ 39.
- Soles (PPU 2): mismos cocientes.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

DR = ['2026-10-05', '2026-10-06', '2026-10-08', '2026-10-09', '2026-10-10', '2026-10-11', '2026-10-12', '2026-10-13', '2026-10-14']
FP = [f'2026-10-{d:02d}' for d in range(5, 19)]


@pytest.fixture()
def mundo(tmp_path, monkeypatch):
    from app.datos import almacen, formato
    r = np.array([[8, 12, 10, 6, 14, 10, 9, 11, 4], [5, 3, 4, 4, 2, 6, 4, 4, 7]])
    rw = np.array([[60], [24]])                                  # nwr = 1: solo la semana A es real cerrada
    arrays = {'p': np.array([[100] * 14, [40] * 14]), 'r': r, 'rs': r * 2.0, 'rw': rw, 'rws': rw * 2.0,
              'codes': np.array([[0, 0, 0, 0, 0], [1, 1, 1, 0, 0]]), 'ppu': np.full(2, 2.0),
              'niv_lineas_v': np.zeros((0, 14)), 'niv_nodos_v': np.zeros((0, 14)), 'stk_v': np.zeros((0, 0))}
    meta = {'corte': '2026-10-14', 'fp': FP, 'dr': DR, 'wk': ['05-oct-26', '12-oct-26'], 'nwr': 1, 'fpw': [0] * 7 + [1] * 7,
            'cd0': '2026-10-05', 'meses': [{'k': '2026-10', 't': 'oct-2026'}],
            'cat': {'T': ['010 · TIENDA UNO', '020 · TIENDA DOS'], 'linea': ['LINEA CERO', 'LINEA UNO'],
                    'familia': ['FAM A', 'FAM B'], 'subfamilia': ['DAMAS'], 'personalidad': ['MODA']},
            'ev': {}, 'proy': [], 'proy_info': {}, 'cierres_tienda': [], 'ocultas': [], 'fam_ocultas': [], 'tiendas': [],
            'entrena_hasta': '2026-09-30', 'stk': {'d': [], 'i': [], 't': {}, 'por_tienda': True},
            'niv': {'universo': [0, 1], 'hasta': None, 'solo_suma': [], 'con_bottom': [], 'lineas': [], 'nodos': []}}
    raiz = tmp_path / 'publicado'
    formato.escribir_version(raiz / 'v1', arrays, meta)
    formato.fijar_vigente(raiz, 'v1')
    monkeypatch.setenv('APP_DATOS', str(tmp_path))
    almacen.reiniciar()
    yield almacen.obtener()
    almacen.reiniciar()


def _kpis(a, F, moneda='u'):
    from app.datos import calculos as c
    return c.pronostico(a, F, '2026-10', moneda)['kpis']


def test_cadena_sobre_la_suma_de_la_vista(mundo):
    k = _kpis(mundo, {})
    assert k['real'] == pytest.approx(84 + 39) and k['dias_real'] == 9          # el 07-10 sin real no cuenta
    assert k['wape_semanal'] == pytest.approx(3 / 123)
    assert _kpis(mundo, {}, 's')['wape_semanal'] == pytest.approx(3 / 123)


def test_filtro_por_linea(mundo):
    k0, k1 = _kpis(mundo, {'linea': 0}), _kpis(mundo, {'linea': 1})
    assert k0['wape_semanal'] == pytest.approx(6 / 84) and k0['wape'] == pytest.approx(20 / 84)
    assert k1['wape_semanal'] == pytest.approx(3 / 39) and k1['wape'] == pytest.approx(9 / 39)


def test_filtro_por_tienda(mundo):
    assert _kpis(mundo, {'T': 0})['wape_semanal'] == pytest.approx(6 / 84)
    assert _kpis(mundo, {'T': 1})['wape_semanal'] == pytest.approx(3 / 39)
