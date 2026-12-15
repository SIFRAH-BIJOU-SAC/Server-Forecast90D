"""Decisión del 10-12-2026 (CP-10): en Bisutería, desde el 10-12, todas las vistas y todos los niveles = suma de las series
bottom. Mundo minúsculo (R8) con esperado calculado a mano (R9), sin usar el código que se prueba.

Pronóstico del 08 al 11-12-2026 (niv.hasta = 3: los modelos cubren los 4 días). Real solo el 07-12 (corte 07-12).
Líneas: 0 BISUTERIA (regla), 1 CARTERAS (sin cambio). Ambas tiendas en el universo del modelo.

| Serie | Tienda | Línea | Familia | Personalidad | u/día | PPU | Real 07-12 |
|---|---|---|---|---|---|---|---|
| s0 | T0 | BISUTERIA | COLLAR | PREMIUM | 4 | 10 | 1 |
| s1 | T1 | BISUTERIA | COLLAR | PREMIUM | 6 | 20 | 0 |
| s2 | T0 | BISUTERIA | ARETE  | MODA    | 2 | 5  | 0 |
| s3 | T0 | CARTERAS  | MOCHILA | MODA   | 3 | 50 | 2 |
| s4 | T1 | CARTERAS  | MOCHILA | MODA   | 1 | 50 | 0 |
Modelos de línea: BISUTERIA 30 u/día (ppu 8), CARTERAS 7 u/día (ppu 40).
Modelos de nodo: COLLAR·PREMIUM 15 (ppu 12), ARETE·MODA 5 (ppu 6), MOCHILA·MODA 9 (ppu 45).

Esperado a mano (08, 09 | 10, 11):
- Línea Bisutería u: 30, 30 | 4+6+2 = 12, 12. Mes: real 1 + pron 84 = 85. Soles: 240, 240 | 40+120+10 = 170, 170.
- Collar + Premium u: 15, 15 | 4+6 = 10, 10. Soles: 180 | 40+120 = 160.
- Raíz «Todas» u: 30+7 = 37, 37 | 7+12 = 19, 19 (mes: real 3 + pron 112). Soles: 240+280 = 520 | 280+170 = 450.
- Línea Carteras: 7 los 4 días; familia Mochila: 9 los 4 días (sin cambio).
- Tienda T0 + Bisutería: 4+2 = 6 los 4 días (ya era bottom).
- Desglose por línea (raíz): Bisutería 85, Carteras 2 + 28 = 30. Por familia en Bisutería: Collar 1 + 15+15+10+10 = 51, Arete 5+5+2+2 = 14.
- Detalle (todas las tiendas): raíz pron 112; Bisutería 84 con Collar 50 (Premium 50) y Arete 14; Carteras 28 con Mochila 36.
- Semanas (pron, raíz): total 112; filas Collar·Premium 50, Arete·Moda 14, Mochila·Moda 36. Semana 2 de la vista = 112.
- Sin la regla (APP_SOLO_BOTTOM_DESDE=-): línea Bisutería 30 los 4 días (mes 121) y Collar·Premium 15 los 4 días.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

FP = ['2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11']


def _mundo(tmp_path, monkeypatch, env=None, meta_extra=None):
    from app.datos import almacen, formato
    if env is None:
        monkeypatch.delenv('APP_SOLO_BOTTOM_DESDE', raising=False)
    else:
        monkeypatch.setenv('APP_SOLO_BOTTOM_DESDE', env)
    u = [4, 6, 2, 3, 1]
    r = np.array([[1], [0], [0], [2], [0]])
    arrays = {'p': np.array([[x * 10] * 4 for x in u]), 'r': r, 'rs': r * 10.0, 'rw': r, 'rws': r * 10.0,
              'codes': np.array([[0, 0, 0, 0, 0], [1, 0, 0, 0, 0], [0, 0, 1, 0, 1], [0, 1, 2, 0, 1], [1, 1, 2, 0, 1]]),
              'ppu': np.array([10.0, 20.0, 5.0, 50.0, 50.0]),
              'niv_lineas_v': np.array([[300] * 4, [70] * 4]),
              'niv_nodos_v': np.array([[150] * 4, [50] * 4, [90] * 4]), 'stk_v': np.zeros((0, 0))}
    niv = {'universo': [0, 1], 'hasta': 3, 'solo_suma': [], 'con_bottom': [],
           'lineas': [{'c': 0, 'ppu': 8.0, 'txt': 'x'}, {'c': 1, 'ppu': 40.0, 'txt': 'x'}],
           'nodos': [{'c': [0, 0, 0, 0], 'ppu': 12.0, 'txt': 'x'}, {'c': [0, 1, 0, 1], 'ppu': 6.0, 'txt': 'x'},
                     {'c': [1, 2, 0, 1], 'ppu': 45.0, 'txt': 'x'}]}
    niv.update(meta_extra or {})
    meta = {'corte': '2026-12-07', 'fp': FP, 'dr': ['2026-12-07'], 'wk': ['s0', 's1'], 'nwr': 1, 'fpw': [1, 1, 1, 1],
            'cd0': '2026-12-07', 'meses': [{'k': '2026-12', 't': 'dic-2026'}],
            'cat': {'T': ['010 · TIENDA UNO', '020 · TIENDA DOS'], 'linea': ['BISUTERIA', 'CARTERAS'],
                    'familia': ['COLLAR', 'ARETE', 'MOCHILA'], 'subfamilia': ['DAMAS'], 'personalidad': ['PREMIUM', 'MODA']},
            'ev': {}, 'proy': [], 'proy_info': {}, 'cierres_tienda': [], 'ocultas': [], 'fam_ocultas': [], 'tiendas': [],
            'entrena_hasta': '2026-12-01', 'stk': {'d': [], 'i': [], 't': {}, 'por_tienda': True}, 'niv': niv}
    raiz = tmp_path / 'publicado'
    formato.escribir_version(raiz / 'v1', arrays, meta)
    formato.fijar_vigente(raiz, 'v1')
    monkeypatch.setenv('APP_DATOS', str(tmp_path))
    almacen.reiniciar()
    return almacen.obtener()


@pytest.fixture()
def mundo(tmp_path, monkeypatch):
    from app.datos import almacen
    # 12-12-2026: el valor fijo trae también CARTERAS Y MOCHILAS (#106), que este catálogo no tiene: se fija solo Bisutería
    yield _mundo(tmp_path, monkeypatch, env='BISUTERIA=2026-12-10')
    almacen.reiniciar()


def _diario(a, F, mon='u'):
    from app.datos import calculos as c
    R = c.pronostico(a, F, '2026-12', mon)
    d = {x['fecha']: x['pron'] for x in R['mes_dias']}
    return [d[f] for f in FP], R


def test_linea_bisuteria_antes_y_despues(mundo):
    v, R = _diario(mundo, {'linea': 0})
    assert v == [30, 30, 12, 12]
    assert (R['kpis']['real'], R['kpis']['total']) == (1, 85)
    assert [s['pron'] for s in R['mes_semanas'] if s['pron'] is not None] == [84]
    vs, _ = _diario(mundo, {'linea': 0}, 's')
    assert vs == pytest.approx([240, 240, 170, 170])


def test_familia_personalidad_bisuteria(mundo):
    v, _ = _diario(mundo, {'linea': 0, 'familia': 0, 'personalidad': 0})
    assert v == [15, 15, 10, 10]
    vs, _ = _diario(mundo, {'familia': 0, 'personalidad': 0}, 's')
    assert vs == pytest.approx([180, 180, 160, 160])


def test_raiz_todas_y_otra_linea(mundo):
    v, R = _diario(mundo, {})
    assert v == [37, 37, 19, 19]
    assert (R['kpis']['real'], R['kpis']['total']) == (3, 115)
    vs, _ = _diario(mundo, {}, 's')
    assert vs == pytest.approx([520, 520, 450, 450])
    assert _diario(mundo, {'linea': 1})[0] == [7, 7, 7, 7]
    assert _diario(mundo, {'familia': 2})[0] == [9, 9, 9, 9]
    assert _diario(mundo, {'T': 0, 'linea': 0})[0] == [6, 6, 6, 6]


def test_desglose_detalle_y_semanas(mundo):
    from app.datos import calculos as c
    d = {x['codigo']: x['valor'] for x in c.pronostico(mundo, {}, '2026-12', 'u', 'linea')['desglose']['linea']}
    assert d == {'BISUTERIA': pytest.approx(85), 'CARTERAS': pytest.approx(30)}
    d = {x['codigo']: x['valor'] for x in c.pronostico(mundo, {'linea': 0}, '2026-12', 'u', 'familia')['desglose']['familia']}
    assert d == {'COLLAR': pytest.approx(51), 'ARETE': pytest.approx(14)}
    raiz = c.detalle_tienda(mundo, '2026-12', 'u', -1)
    assert raiz['pron_mes'] == pytest.approx(112)
    lin = {h['clave']: h for h in raiz['hijos']}
    assert lin['0']['pron_mes'] == pytest.approx(84) and lin['1']['pron_mes'] == pytest.approx(28)
    fam = {h['clave']: h['pron_mes'] for h in lin['0']['hijos']}
    assert fam == {'0|0': pytest.approx(50), '0|1': pytest.approx(14)}
    assert lin['1']['hijos'][0]['pron_mes'] == pytest.approx(36)
    s = c.resumen_semanal(mundo, '2026-12', 'u', 'pron')
    assert s['total_mes'] == pytest.approx(112)
    assert {f['clave']: f['total'] for f in s['filas']} == {'0|0|0|0': pytest.approx(50), '0|1|0|1': pytest.approx(14),
                                                            '1|2|0|1': pytest.approx(36)}
    assert c.resumen_semanal(mundo, '2026-12', 'u', 'pron', {'linea': 0})['total_mes'] == pytest.approx(84)


def test_sin_regla_y_desde_meta(tmp_path, monkeypatch):
    from app.datos import almacen
    a = _mundo(tmp_path, monkeypatch, env='-')
    assert _diario(a, {'linea': 0})[0] == [30, 30, 30, 30]
    assert _diario(a, {'familia': 0, 'personalidad': 0})[0] == [15, 15, 15, 15]
    # la versión publicada manda sobre la variable: desde el 11-12
    a = _mundo(tmp_path / 'b', monkeypatch, env='-', meta_extra={'solo_bottom_desde': {'BISUTERIA': '2026-12-11'}})
    assert _diario(a, {'linea': 0})[0] == [30, 30, 30, 12]
    a = _mundo(tmp_path / 'c', monkeypatch, env='BISUTERIA=2026-12-09')
    assert _diario(a, {})[0] == [37, 19, 19, 19]
    almacen.reiniciar()


def test_valor_fijo_y_linea_que_no_esta(tmp_path, monkeypatch):
    """#106: el valor fijo trae Bisutería (10-12) y Carteras y mochilas (11-12). Una línea que no está en el catálogo
    (en la versión o en la variable) detiene la carga; antes se ignoraba en silencio."""
    from app.datos import almacen
    monkeypatch.delenv('APP_SOLO_BOTTOM_DESDE', raising=False)
    assert almacen.solo_bottom_desde() == {'BISUTERIA': '2026-12-10', 'CARTERAS Y MOCHILAS': '2026-12-11',
                                           'COMPLEMENTOS DE VESTIR': '2026-12-11'}
    with pytest.raises(ValueError, match='CARTERAS Y MOCHILAS'):
        _mundo(tmp_path, monkeypatch)                      # catálogo con «CARTERAS», no «CARTERAS Y MOCHILAS»
    with pytest.raises(ValueError, match='BISUTERIAX'):
        _mundo(tmp_path / 'b', monkeypatch, env='-', meta_extra={'solo_bottom_desde': {'BISUTERIAX': '2026-12-11'}})
    almacen.reiniciar()
