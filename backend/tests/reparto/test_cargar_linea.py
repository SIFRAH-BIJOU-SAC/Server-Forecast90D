"""jobs/cargar_pronostico_linea.py con el mundo sintético (R8) y esperados calculados a mano (R9).

Mundo: mundo.py + una línea L2 en la tienda 10 (4.0 u/día). Línea a reemplazar: L1, desde el 15-12; el archivo cubre del 15-12
al 03-01 (el 04-01 no): días del horizonte cubiertos = 15..19-12 y 01..03-01 (8 días). Factor 2 del 18 al 19-12.
Archivo: 10|L1|F1 = 3.0 u/día; N01|L1|F1 = 0.7 u/día (proyectada); 10|L1|COLLAR = 0.05 u/día (serie que el dashboard no tiene).
Esperado (×10):
  · 10 F1 (tienda del modelo, serie que trae): 10 antes del 15-12; 30 en 15–17-12 y 01–03-01; 60 el 18 y 19-12; 10 el 04-01.
  · 10 F2 (tienda del modelo, serie que no trae): 5 antes del 15-12; 0 del 15-12 al 03-01; 5 el 04-01.
  · 20 F1 = 20 y 20 F2 = 0 (tienda que el modelo no cubre): sin cambio.  · 10 L2 = 40 todos los días.
  · modelo_proyectadas: N01 L1 F1 = 7 (14 el 18 y 19-12) en los 8 días.
  · versión publicada con N01 (apertura 15-12, espejo 10): N01 F1 = 7/14 en los 8 días; N01 F2 = 0 en esos días.
  · 10 COLLAR (#108: serie que el dashboard no tiene, nodo sin PPU en la base → PPU aprobado 8.0): fila nueva (8.ª) al final
    de la base; ×10 = rint(0.5) = 0 en los días cubiertos sin factor y rint(1.0) = 1 el 18 y 19-12; 0 en los demás días.
    Sin el PPU aprobado se detiene sin escribir nada.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.datos import formato
from app.reparto import config as cfgdb
from app.reparto import servicio
from app.reparto.base import cargar_base
from tests.reparto import mundo

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'jobs'))
import cargar_pronostico_linea as job  # noqa: E402
import actualizar_venta as venta_job  # noqa: E402
from tests.reparto.test_tarea_diaria import Falso  # noqa: E402

DIAS_ARCH = list(pd.date_range('2026-12-15', '2026-12-31')) + list(pd.date_range('2027-01-01', '2027-01-03'))
FP = pd.DatetimeIndex(mundo.FP)


def crear_mundo(carpeta: Path):
    mundo.crear(carpeta)
    with np.load(carpeta / 'pronostico_base.npz') as z:
        a = {k: z[k] for k in z.files}
    fila = lambda x, v: np.vstack([x, np.full((1,) + x.shape[1:], v, dtype=x.dtype)])
    a['codes'] = np.vstack([a['codes'], np.array([[0, 1, 0, 0, 0]], dtype=a['codes'].dtype)])
    a['p'] = fila(a['p'], 40)
    a['ppu'] = np.concatenate([a['ppu'], [5.0]])
    for k in ('r', 'rs', 'rw', 'rws'):
        a[k] = fila(a[k], 1)
    np.savez_compressed(carpeta / 'pronostico_base.npz', **a)
    meta = json.loads((carpeta / 'meta.json').read_text(encoding='utf-8'))
    meta['cat']['linea'] = ['L1', 'L2']
    meta['niv']['lineas'].append({'c': 1, 'v': [40] * mundo.H, 'ppu': 5.0, 'txt': 'y'})
    (carpeta / 'meta.json').write_text(json.dumps(meta), encoding='utf-8')


def archivo(ruta: Path, extra=0.05):
    filas = []
    for d in DIAS_ARCH:
        filas += [('10|L1|F1|S|P', d, 3.0), ('N01|L1|F1|S|P', d, 0.7), ('10|L1|COLLAR|S|P', d, extra)]
    pd.DataFrame({'nivel': 'bottom', 'serie': [f[0] for f in filas], 'fecha': [f[1] for f in filas],
                  'base': [f[2] for f in filas]}).to_parquet(ruta, index=False)
    return ruta


@pytest.fixture
def datos(tmp_path, monkeypatch):
    d = tmp_path / 'datos'
    crear_mundo(d / 'base')
    monkeypatch.setenv('APP_DATOS', str(d))
    monkeypatch.setenv('APP_SOLO_BOTTOM_DESDE', '-')
    monkeypatch.delenv('APP_SQLITE', raising=False)
    servicio.reiniciar()
    con = servicio.conexion()
    cfgdb.cargar_si_vacia(con, [mundo.tienda()], [])
    con.close()
    yield d
    servicio.reiniciar()


def esperado_p():
    P = np.zeros((8, mundo.H), dtype=np.int64)
    P[0], P[1], P[2], P[3], P[4], P[5], P[6] = 10, 5, 20, 0, 999, 999, 40
    cub = FP.isin(DIAS_ARCH) & (FP >= '2026-12-15')
    P[0, cub] = 30
    P[0, FP.isin(pd.to_datetime(['2026-12-18', '2026-12-19']))] = 60
    P[1, cub] = 0
    P[7, FP.isin(pd.to_datetime(['2026-12-18', '2026-12-19']))] = 1      # 10 COLLAR: 0.05 × 2 × 10
    return P, cub


PPU_COLLAR = {('L1', 'COLLAR', 'S', 'P'): 8.0}


def correr(d, tmp_path, ppu=PPU_COLLAR, **k):
    return job.cargar(d, 'L1', archivo(tmp_path / 'm.parquet', **k), '2026-12-15', 2.0, ['2026-12-18', '2026-12-19'], ppu)


def test_regla_y_controles(datos, tmp_path):
    r = correr(datos, tmp_path)
    b = cargar_base(datos / 'base')
    P, cub = esperado_p()
    assert (b.a['p'] == P).all()
    assert r['dias_sin_archivo'] == ['2027-01-04']
    assert r['tiendas_modelo_base'] == 1 and r['series_modelo'] == 2 and r['series_en_cero'] == 1
    assert r['tiendas_sin_cambio'] == ['20', 'N01']
    g = r['agregadas']
    assert g['series_base'] == 1 and g['series_proyectadas'] == 0 and g['tiendas'] == ['10']
    assert g['u'] == pytest.approx(0.2) and g['soles'] == pytest.approx(1.6)        # 0.1 u × 2 días × S/ 8
    assert list(b.series[7]) == ['10', 'L1', 'COLLAR', 'S', 'P'] and b.a['ppu'][7] == 8.0
    assert (b.a['r'][7] == 0).all() and (b.a['rw'][7] == 0).all()
    mp = b.modelo_proy
    assert set(mp.tienda) == {'N01'} and len(mp) == 8
    assert mp.set_index('fecha').p10.to_dict() == {d: (14 if d.day in (18, 19) and d.month == 12 else 7) for d in FP[cub]}
    assert b.meta['reparto']['modelos_linea']['L1']['dias'] == [f'{d:%Y-%m-%d}' for d in FP[cub]]
    # versión publicada: N01 con la regla #97 en los días cubiertos
    arr, meta = formato.leer_version(datos / 'publicado' / r['version'])
    T = meta['cat']['T']
    llave = {(T[c[0]].split(' · ')[0], int(c[2]), int(c[1])): i for i, c in enumerate(arr['codes'])}
    p = np.asarray(arr['p'])
    n01_f1, n01_f2 = p[llave[('N01', 0, 0)]], p[llave[('N01', 1, 0)]]
    assert list(n01_f1[cub]) == [7, 7, 7, 14, 14, 7, 7, 7]
    assert not n01_f2[cub].any()
    assert list(p[llave[('010', 0, 0)]]) == list(P[0]) and list(p[llave[('010', 0, 1)]]) == [40] * mundo.H
    # días anteriores al 15-12 y el 04-01 de N01: reparto (el mismo que publica sin el job)
    assert (n01_f1[~cub] >= 0).all()


def test_idempotente(datos, tmp_path):
    correr(datos, tmp_path)
    b1 = cargar_base(datos / 'base')
    m1 = json.loads((datos / 'base' / 'meta.json').read_text(encoding='utf-8'))
    correr(datos, tmp_path)
    b2 = cargar_base(datos / 'base')
    m2 = json.loads((datos / 'base' / 'meta.json').read_text(encoding='utf-8'))
    assert (b1.a['p'] == b2.a['p']).all()
    assert b1.modelo_proy.sort_values(['tienda', 'fecha']).reset_index(drop=True).equals(
        b2.modelo_proy.sort_values(['tienda', 'fecha']).reset_index(drop=True))
    assert m1 == m2


def test_nodo_sin_ppu_detiene(datos, tmp_path):
    antes = (datos / 'base' / 'pronostico_base.npz').read_bytes()
    with pytest.raises(job.Detener, match='sin PPU en el dashboard'):
        correr(datos, tmp_path, ppu=None, extra=1.0)
    assert (datos / 'base' / 'pronostico_base.npz').read_bytes() == antes        # no escribió nada


def test_linea_que_no_esta_detiene(datos, tmp_path):
    with pytest.raises(job.Detener, match='no solo'):
        job.cargar(datos, 'L2', archivo(tmp_path / 'm.parquet'), '2026-12-15')


def test_tarea_diaria_no_lo_pisa(datos, tmp_path):
    r = correr(datos, tmp_path)
    arr0, _ = formato.leer_version(datos / 'publicado' / r['version'])
    venta_job.actualizar(Falso(), hoy=pd.Timestamp('2026-12-15'), raiz=datos / 'publicado', ruta_db=datos / 'app.sqlite')
    v = formato.leer_vigente(datos / 'publicado')
    assert v != r['version']
    arr1, meta1 = formato.leer_version(datos / 'publicado' / v)
    assert (np.asarray(arr1['p'])[:len(arr0['p'])] == np.asarray(arr0['p'])).all()


def test_publicar_con_linea_que_no_esta_falla(datos, tmp_path, monkeypatch):
    monkeypatch.setenv('APP_SOLO_BOTTOM_DESDE', 'CARTERAS Y MOCHILAS=2026-12-11')
    with pytest.raises(ValueError, match='no están en el catálogo'):
        correr(datos, tmp_path)
    assert not (datos / 'publicado' / 'VERSION').exists()


def test_servicio_relee_la_base(datos, tmp_path):
    b0 = servicio.base()
    correr(datos, tmp_path)
    b1 = servicio.base()
    assert b1 is not b0 and (b1.a['p'] == esperado_p()[0]).all()
