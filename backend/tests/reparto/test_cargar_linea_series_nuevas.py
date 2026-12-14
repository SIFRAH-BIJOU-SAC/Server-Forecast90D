"""#108 «todo lo que el modelo pronostica entra»: jobs/cargar_pronostico_linea.py agrega las series que el dashboard no tiene.
Mundo de test_cargar_linea.py (mundo.py + 10|L2|F1 = 4.0 u/día, PPU 5). Días del archivo cubiertos = 15..19-12 y 01..03-01
(8 días; el 04-01 no). Sin factor. Esperados calculados a mano (R9):

A · nodo inexistente con catálogo nuevo (línea L1): 10|L1|F1 = 3.0; 10|L1|F9|S2|P = 1.5 (familia F9 y subfamilia S2 nuevas);
    N01|L1|F9|S2|P = 0.4 (proyectada). PPU aprobado del nodo nuevo = 6.0.
    · catálogo: familia = F1, F2, COLLAR, F9 (código 3); subfamilia = S, S2 (código 1); los códigos anteriores no cambian.
    · base: fila 8.ª = [tienda 0, línea 0, F9 = 3, S2 = 1, P = 0], p = 15 en los 8 días, 0 en los demás; PPU 6; real 0.
    · agregadas: 1 serie en la base + 1 de proyectada; tiendas 10 y N01; u = (1.5 + 0.4) × 8 = 15.2; S/ = 15.2 × 6 = 91.2.
    · versión: N01|F9|S2 = 4 en los 8 días con PPU 6; total L1 de la tienda 10 en los 8 días = (3 + 1.5) × 8 = 36 u
      = total del archivo de la tienda 10; L2 = 40 todos los días.
B · nodo existente en una tienda del modelo sin la serie (línea L2): 10|L2|F1 = 2.0; 20|L2|F1 = 1.0 (20 no tiene L2).
    · base: fila 8.ª = [tienda 1, línea 1, F1, S, P], p = 10 en los 8 días; PPU 5 (PPU del nodo L2·F1 en la cadena);
      10|L2|F1 = 20 en los 8 días y 40 en los demás; L1 sin cambio; catálogo sin cambio.
C · tarea diaria: tras A con 10|L1|F9|S|P = 1.5 (familia nueva, PPU 6), venta del DWH del 13-12: tienda 10, L1·F9·S·P, 2 u,
    S/ 30 → va a esa serie (r = 2, rs = 30), sin venta fuera y sin filas nuevas.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.datos import formato
from app.reparto import config as cfgdb
from app.reparto.base import cargar_base
from tests.reparto import mundo
from tests.reparto.test_cargar_linea import DIAS_ARCH, FP, datos  # noqa: F401  (fixture)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'jobs'))
import cargar_pronostico_linea as job  # noqa: E402
import actualizar_venta as venta_job  # noqa: E402
from tests.reparto.test_tarea_diaria import Falso  # noqa: E402

CUB = FP.isin(DIAS_ARCH) & (FP >= '2026-12-15')


def archivo(ruta: Path, series: dict):
    filas = [(s, d, v) for d in DIAS_ARCH for s, v in series.items()]
    pd.DataFrame({'nivel': 'bottom', 'serie': [f[0] for f in filas], 'fecha': [f[1] for f in filas],
                  'base': [f[2] for f in filas]}).to_parquet(ruta, index=False)
    return ruta


SERIES_A = {'10|L1|F1|S|P': 3.0, '10|L1|F9|S2|P': 1.5, 'N01|L1|F9|S2|P': 0.4}
PPU_A = {('L1', 'F9', 'S2', 'P'): 6.0}


def fila(arr, meta, tienda, linea, fam, sub, per):
    T, cat = meta['cat']['T'], meta['cat']
    for i, c in enumerate(np.asarray(arr['codes'])):
        if (T[c[0]].split(' · ')[0], cat['linea'][c[1]], cat['familia'][c[2]], cat['subfamilia'][c[3]],
                cat['personalidad'][c[4]]) == (tienda, linea, fam, sub, per):
            return i
    raise KeyError((tienda, linea, fam, sub, per))


def test_nodo_inexistente_crea_catalogo_y_serie(datos, tmp_path):
    b0 = cargar_base(datos / 'base')
    r = job.cargar(datos, 'L1', archivo(tmp_path / 'a.parquet', SERIES_A), '2026-12-15', ppu_nuevos=PPU_A)
    b = cargar_base(datos / 'base')
    assert b.meta['cat']['familia'] == ['F1', 'F2', 'COLLAR', 'F9'] and b.meta['cat']['subfamilia'] == ['S', 'S2']
    assert (b.a['codes'][:7] == b0.a['codes']).all() and list(b.a['codes'][7]) == [0, 0, 3, 1, 0]
    esperado = np.where(CUB, 15, 0)
    assert list(b.a['p'][7]) == list(esperado) and b.a['ppu'][7] == 6.0
    assert not b.a['r'][7].any() and not b.a['rs'][7].any() and not b.a['rw'][7].any() and not b.a['rws'][7].any()
    g = r['agregadas']
    assert (g['series_base'], g['series_proyectadas'], g['tiendas']) == (1, 1, ['10', 'N01'])
    assert g['u'] == pytest.approx(15.2) and g['soles'] == pytest.approx(91.2)
    assert g['categorias_nuevas'] == {'familia': ['F9'], 'subfamilia': ['S2']}
    assert b.meta['reparto']['modelos_linea']['L1']['series_agregadas']['series'] == [['10', 'L1', 'F9', 'S2', 'P']]
    # versión publicada
    arr, meta = formato.leer_version(datos / 'publicado' / r['version'])
    p, ppu = np.asarray(arr['p']), np.asarray(arr['ppu'])
    i_n01 = fila(arr, meta, 'N01', 'L1', 'F9', 'S2', 'P')
    assert list(p[i_n01][CUB]) == [4] * 8 and ppu[i_n01] == 6.0
    assert list(p[fila(arr, meta, '010', 'L1', 'F9', 'S2', 'P')]) == list(esperado)
    assert list(p[fila(arr, meta, '010', 'L2', 'F1', 'S', 'P')]) == [40] * mundo.H
    t10 = [fila(arr, meta, '010', 'L1', f, 'S', 'P') for f in ('F1', 'F2')] + [fila(arr, meta, '010', 'L1', 'F9', 'S2', 'P')]
    assert p[t10][:, CUB].sum() / 10 == pytest.approx(36.0)                          # = total del archivo de la tienda 10


def test_nodo_existente_en_tienda_sin_serie(datos, tmp_path):
    b0 = cargar_base(datos / 'base')
    r = job.cargar(datos, 'L2', archivo(tmp_path / 'b.parquet', {'10|L2|F1|S|P': 2.0, '20|L2|F1|S|P': 1.0}), '2026-12-15')
    b = cargar_base(datos / 'base')
    assert b.meta['cat'] == b0.meta['cat']
    assert list(b.a['codes'][7]) == [1, 1, 0, 0, 0] and b.a['ppu'][7] == 5.0
    assert list(b.a['p'][7]) == list(np.where(CUB, 10, 0))
    assert list(b.a['p'][6]) == list(np.where(CUB, 20, 40))
    assert (b.a['p'][:6] == b0.a['p'][:6]).all()                                      # L1 sin cambio
    assert r['agregadas']['series_base'] == 1 and r['agregadas']['u'] == pytest.approx(8.0)
    assert r['agregadas']['soles'] == pytest.approx(40.0) and r['agregadas']['ppu_nodos_nuevos'] == {}


def test_idempotente_con_series_nuevas(datos, tmp_path):
    ruta = archivo(tmp_path / 'a.parquet', SERIES_A)
    job.cargar(datos, 'L1', ruta, '2026-12-15', ppu_nuevos=PPU_A)
    b1 = cargar_base(datos / 'base')
    m1 = json.loads((datos / 'base' / 'meta.json').read_text(encoding='utf-8'))
    r2 = job.cargar(datos, 'L1', ruta, '2026-12-15')                    # 2.ª corrida: el nodo ya tiene PPU en la base
    b2 = cargar_base(datos / 'base')
    m2 = json.loads((datos / 'base' / 'meta.json').read_text(encoding='utf-8'))
    for k in b1.a:
        assert (b1.a[k] == b2.a[k]).all(), k
    assert m1 == m2
    assert r2['agregadas']['series_base'] == 0 and r2['agregadas']['series_proyectadas'] == 1


def test_tarea_diaria_asigna_venta_a_la_serie_nueva(datos, tmp_path):
    r = job.cargar(datos, 'L1', archivo(tmp_path / 'c.parquet', {'10|L1|F1|S|P': 3.0, '10|L1|F9|S|P': 1.5}), '2026-12-15',
                   ppu_nuevos={('L1', 'F9', 'S', 'P'): 6.0})
    arr0, _ = formato.leer_version(datos / 'publicado' / r['version'])
    venta_job.actualizar(Falso(filas=[('2026-12-13', 10, 'L1', 'F9', 2, 30.0)]), hoy=pd.Timestamp('2026-12-15'),
                         raiz=datos / 'publicado', ruta_db=datos / 'app.sqlite')
    arr, meta = formato.leer_version(datos / 'publicado' / formato.leer_vigente(datos / 'publicado'))
    assert len(arr['codes']) == len(arr0['codes'])
    i = fila(arr, meta, '010', 'L1', 'F9', 'S', 'P')
    k = meta['dr'].index('2026-12-13')
    assert np.asarray(arr['r'])[i, k] == 2 and np.asarray(arr['rs'])[i, k] == pytest.approx(30.0)
    assert np.asarray(arr['r'])[:, k].sum() == 2
    con = cfgdb.conectar(datos / 'app.sqlite')
    try:
        assert cfgdb.leer_venta_fuera(con) == [] or len(cfgdb.leer_venta_fuera(con)) == 0
    finally:
        con.close()
