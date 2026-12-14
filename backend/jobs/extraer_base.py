"""Extrae UNA vez el objeto D del tablero vigente y lo guarda en datos/base/ (CONTRATO § 4).

Uso: python -I -X utf8 extraer_base.py [--salida CARPETA]   (por defecto dashboard/datos/base)

Entra (solo lectura):
  - checkpoints/CP-12_aperturas_y_panel_2026-12-10/candidato/pronostico_niveles.html (MD5 10D0B521): D completo.
  - tablero/new/pronostico_niveles_antes_bisuteria_20261210.html: la forma de las tiendas espejo ANTES de reemplazar Bisutería
    desde el 10-12 (la celda 3d del cuaderno repartió con esa forma; reemplazar_bisuteria_v2.py vino después). Se toma solo
    para las series que difieren; se verifica que el resto del pronóstico de las tiendas del modelo sea idéntico.
  - tablero/new/pronostico_tablero_bottom_20261130.parquet: modelo de Bisutería de las tiendas que no son del modelo bottom
    (decisión #97: si el modelo predice para la tienda, no se usa el reparto en esas series). Misma regla que
    reemplazar_bisuteria_v2.py: valor × 1.25 del 18 al 24-12, × 10 y redondeo, desde el 10-12.
  - tablero/new/tiendas_dim_20261210_c744c30c.csv: caché de DIM_TIENDA del día (espejos elegibles y ubicación).
Sale: pronostico_base.npz, modelo_proyectadas.parquet, meta.json.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[3]
HTML = RAIZ / 'checkpoints/CP-12_aperturas_y_panel_2026-12-10/candidato/pronostico_niveles.html'
HTML_MD5 = '10d0b52135496d2771f70cfa4064402a'
ULTIMO_PRONOSTICO = '2026-12-10'             # fecha de control del pronóstico de ese HTML (CONTRATO § 1)
HTML_FORMA = RAIZ / 'tablero/new/pronostico_niveles_antes_bisuteria_20261210.html'
PARQUET_BISU = RAIZ / 'tablero/new/pronostico_tablero_bottom_20261130.parquet'
DIM_CACHE = RAIZ / 'tablero/new/tiendas_dim_20261210_c744c30c.csv'
# parámetros del cuaderno (celdas 1 y 3d) y de reemplazar_bisuteria_v2.py, copiados tal cual
PARAMETROS = {'BASE_PROYECCION': 'presupuesto', 'ESPEJO_MIN_MESES': 12, 'MESES_SIN_REESCALAR': ['2026-11'],
              'INICIO_PRON': '2026-10-01', 'FAMILIAS_OCULTAS': ['COLLAR'],
              'modelo_bisuteria': {'linea': 'BISUTERIA', 'desde': '2026-12-10', 'factor': 1.25,
                                   'ventana_factor': ['2026-12-18', '2026-12-24']}}
NODO = ['linea', 'familia', 'subfamilia', 'personalidad']


def md5(ruta):
    h = hashlib.md5()
    with open(ruta, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def leer_D(ruta):
    with open(ruta, encoding='utf-8') as f:
        for linea in f:
            s = linea.strip()
            if s.startswith('const D = {'):
                return json.loads(s[len('const D = '):].rstrip(';'))
    raise ValueError(f'{ruta.name}: no tiene la línea «const D = {{»')


def cod_tienda(etiqueta):
    """'001 · E-COMMERCE' → '1' · 'N06 · X' → 'N06' (código como texto, igual que D.proy.cod)."""
    c = etiqueta.split(' · ')[0].strip()
    return str(int(c)) if c.isdigit() else c.upper()


def series_de(D):
    NB = D['nb']
    c = np.array(D['codes'], dtype=np.int32).reshape(NB, 5)
    cat = D['cat']
    idx = pd.MultiIndex.from_arrays([[cod_tienda(cat['T'][k]) for k in c[:, 0]],
                                     *[np.array(cat[a], dtype=object)[c[:, k]] for k, a in enumerate(NODO, 1)]],
                                    names=['tienda', *NODO])
    return c, idx


def main(salida: Path):
    assert md5(HTML) == HTML_MD5, f'{HTML.name}: MD5 distinto de {HTML_MD5}'
    D = leer_D(HTML)
    NB, H = D['nb'], len(D['fp'])
    codes, SERIES = series_de(D)
    assert not SERIES.duplicated().any(), 'series repetidas en el tablero'
    P = np.array(D['p'], dtype=np.int32).reshape(NB, H)
    fp = pd.DatetimeIndex(D['fp'])
    proy = {i['cod']: i for i in D['proy']}
    proyectadas = {c for c, i in proy.items() if i['fuente'] == 'proyectada'}
    ocultas_T = {cod_tienda(D['cat']['T'][k]) for k in D['ocultas']}
    tiendas = SERIES.get_level_values('tienda')
    # tiendas del modelo (CON_MODELO de la celda 3d): las que tienen pronóstico del modelo = visibles menos las proyectadas
    con_modelo = sorted({t for t in tiendas if t not in ocultas_T and t not in proyectadas}, key=lambda x: (not x.isdigit(), x.zfill(5)))

    # ── forma de los espejos: pronóstico del modelo antes del reemplazo de Bisutería (lo que usó la celda 3d)
    DA = leer_D(HTML_FORMA)
    assert DA['fp'] == D['fp'], 'el tablero de la forma tiene otros días'
    _, SA = series_de(DA)
    PA = np.array(DA['p'], dtype=np.int32).reshape(DA['nb'], H)
    del_modelo = np.isin(np.asarray(tiendas), con_modelo)
    k = SA.get_indexer(SERIES)
    faltan = del_modelo & (k < 0)
    assert not faltan.any(), f'{int(faltan.sum())} series de tiendas del modelo sin forma'
    bisu = PARAMETROS['modelo_bisuteria']
    d_desde = fp >= pd.Timestamp(bisu['desde'])
    es_linea = np.asarray(SERIES.get_level_values('linea') == bisu['linea'])
    filas_m = np.flatnonzero(del_modelo)
    dif = PA[k[filas_m]] != P[filas_m]
    # control: solo difiere Bisutería desde el 10-12 (lo demás del pronóstico del modelo es el mismo)
    assert not dif[~es_linea[filas_m]].any(), 'la forma difiere fuera de Bisutería'
    assert not dif[:, ~d_desde].any(), 'la forma difiere antes del 10-12'
    assert np.allclose(np.array(DA['ppu'])[k[filas_m]], np.array(D['ppu'])[filas_m]), 'PPU distinto entre los dos tableros'
    forma_fila = filas_m[dif.any(axis=1)]
    forma_p = PA[k[forma_fila]]

    # ── modelo de Bisutería para tiendas que no son del modelo bottom (#97)
    pq = pd.read_parquet(PARQUET_BISU)
    pq = pq[pq.nivel == 'bottom']
    partes = pq.serie.str.split('|', expand=True)
    pq = pd.DataFrame({'tienda': partes[0].astype(int).astype(str), 'linea': partes[1], 'familia': partes[2],
                       'subfamilia': partes[3], 'personalidad': partes[4], 'fecha': pd.to_datetime(pq.fecha), 'valor': pq.base.astype(float)})
    assert set(pq.linea) == {bisu['linea']}
    dias = fp[d_desde]
    pq = pq[pq.fecha.isin(dias) & ~pq.tienda.isin(con_modelo)]
    v0, v1 = pd.Timestamp(bisu['ventana_factor'][0]), pd.Timestamp(bisu['ventana_factor'][1])
    factor = np.where((pq.fecha >= v0) & (pq.fecha <= v1), bisu['factor'], 1.0)
    pq = pq.assign(p10=np.rint(pq.valor.to_numpy() * factor * 10).astype(np.int32)).drop(columns='valor')
    assert not pq.duplicated(['tienda', *NODO, 'fecha']).any()
    # control: en las proyectadas que el tablero ya pasó al modelo, D.p = este valor
    for c, i in proy.items():
        if 'modelo' in i:
            idx = np.array(i['modelo']['series'])
            sub = pq[pq.tienda == c].set_index(['tienda', *NODO, 'fecha']).p10
            for s in idx:
                esperado = sub.loc[SERIES[s]].reindex(dias).fillna(0).to_numpy()
                assert (P[s, d_desde] == esperado).all(), f'{c}: la serie {SERIES[s]} no coincide con el parquet'

    # ── DIM_TIENDA del día (espejos y ubicación)
    dim = pd.read_csv(DIM_CACHE)
    dim_reg = dim.assign(Codigo_Tienda=dim.Codigo_Tienda.astype(int)).astype(object).where(dim.notna(), None).to_dict('records')

    # ── primera venta conocida al corte (D.proy): la usa el motor; las nuevas las trae la tarea diaria
    primera = {c: i['apertura'] for c, i in proy.items() if i.get('apertura_fuente') == 'primera venta real'}

    salida.mkdir(parents=True, exist_ok=True)
    stk = D['stk']
    n_stk = len(stk['d'])
    arreglos = dict(codes=codes, p=P, ppu=np.array(D['ppu'], dtype=np.float64),
                    r=np.array(D['r'], dtype=np.int32).reshape(NB, -1), rs=np.array(D['rs'], dtype=np.int64).reshape(NB, -1),
                    rw=np.array(D['rw'], dtype=np.int32).reshape(NB, -1), rws=np.array(D['rws'], dtype=np.int64).reshape(NB, -1),
                    ici=np.array(D['ici'], dtype=np.int32), ics=np.array(D['ics'], dtype=np.int32),
                    stk_i=np.array(stk['i'], dtype=np.int32), stk_v=np.array(stk['v'], dtype=np.int32).reshape(-1, n_stk),
                    forma_fila=forma_fila.astype(np.int32), forma_p=forma_p)
    tmp = salida / 'pronostico_base.tmp.npz'
    np.savez_compressed(tmp, **arreglos)
    tmp.replace(salida / 'pronostico_base.npz')
    pq.to_parquet(salida / 'modelo_proyectadas.parquet', index=False)
    grandes = {'codes', 'p', 'ppu', 'r', 'rs', 'rw', 'rws', 'ici', 'ics', 'nb', 'stk'}
    meta = {k: v for k, v in D.items() if k not in grandes}
    meta['stk'] = {k: v for k, v in stk.items() if k not in ('i', 'v')}
    meta['ultimo_pronostico'] = ULTIMO_PRONOSTICO
    meta['reparto'] = {**PARAMETROS, 'hasta': D['proy_info']['real_hasta'], 'corte': D['corte'], 'con_modelo': con_modelo,
                       'proyectadas_base': sorted(proyectadas), 'primera_venta': primera, 'dim_tienda': dim_reg}
    meta['origen'] = {'html': {'ruta': str(HTML.relative_to(RAIZ)), 'md5': HTML_MD5},
                      'html_forma': {'ruta': str(HTML_FORMA.relative_to(RAIZ)), 'md5': md5(HTML_FORMA)},
                      'parquet_bisuteria': {'ruta': str(PARQUET_BISU.relative_to(RAIZ)), 'md5': md5(PARQUET_BISU)},
                      'dim_tienda': {'ruta': str(DIM_CACHE.relative_to(RAIZ)), 'md5': md5(DIM_CACHE)}}
    (salida / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, default=str), encoding='utf-8')
    print(f'Base: {NB:,} series × {H} días · {len(forma_fila):,} series con forma previa a Bisutería · '
          f'modelo de Bisutería para {pq.tienda.nunique()} tiendas fuera del modelo ({sorted(pq.tienda.unique())[:12]}) · '
          f'{len(con_modelo)} tiendas del modelo · proyectadas {sorted(proyectadas)} → {salida}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--salida', type=Path, default=None)
    a = ap.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.reparto.rutas import carpeta_base
    main(a.salida or carpeta_base())
