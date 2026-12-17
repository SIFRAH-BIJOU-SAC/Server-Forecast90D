"""Arma una versión completa (base + reparto + cierres + real vigente) y la publica de forma atómica con el formato de DATOS
(app/datos/formato.py: escribe en <carpeta>.tmp-<pid>, renombra y actualiza VERSION). Guarda las 3 últimas versiones."""
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from app.datos import formato
from app.datos.almacen import solo_bottom_desde, validar_solo_bottom
from . import motor
from .base import Base, cod_tienda
from .candado import candado
from .rutas import carpeta_publicado

GUARDAR = 3


def nombre_version() -> str:
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:6]


def _llaves(cat_T, codes):
    return [(cat_T[c[0]], *map(int, c[1:])) for c in codes]


def _real_vigente(base: Base, raiz: Path):
    """Real (r, rs, rw, rws, stk) y su meta de la versión vigente; si no hay, los de la base."""
    try:
        arr, meta = formato.leer_version(raiz / formato.leer_vigente(raiz))
        return arr, meta
    except (FileNotFoundError, ValueError):
        m = base.meta
        arr = {'r': base.a['r'], 'rs': base.a['rs'].astype(float), 'rw': base.a['rw'], 'rws': base.a['rws'].astype(float),
               'codes': base.a['codes'], 'stk_v': base.a['stk_v']}
        meta = {'cat': m['cat'], 'dr': m['dr'], 'nwr': m['nwr'], 'corte': m['corte'], 'stk': {**m['stk'], 'i': base.a['stk_i'].tolist()},
                'venta_hasta': m['corte']}
        return arr, meta


def real_mes_inicial(base: Base, arr: dict, meta: dict) -> dict:
    """Real por tienda y mes {cod: {mes: {'u', 's'}}} con la definición del cuaderno (celda 3d L78-91: venta de FACT_VENTAS de
    la tienda, productos del mapa, mismos filtros de documento y promoción; L175, L182 y L224: suma del mes): el que trae D.proy
    de la base, hasta base.hasta (= proy_info.real_hasta). Si la versión ya tiene días reales posteriores (versión publicada
    antes de que existiera real_mes), se suman con las series del tablero (r, rs) de esos días."""
    out = {i['cod']: {m: {'u': float(x.get('real_u') or 0), 's': float(x.get('real_s') or 0)} for m, x in i['meses'].items()}
           for i in base.meta.get('proy', [])}
    dr = pd.DatetimeIndex(meta['dr'])
    extra = dr > base.hasta
    if extra.any():
        T = meta['cat']['T']
        tienda = np.array([cod_tienda(T[c]) for c in np.asarray(arr['codes'])[:, 0]])
        mes = np.asarray(dr.strftime('%Y-%m'))
        r, rs = np.asarray(arr['r']), np.asarray(arr['rs'])
        for cod in out:
            f = tienda == cod
            for m in out[cod]:
                k = extra & (mes == m)
                out[cod][m]['u'] += float(r[f][:, k].sum())
                out[cod][m]['s'] += float(rs[f][:, k].sum())
    return out


def completar_proy(proy, real_mes: dict, objetivo: dict):
    """Campos de D.proy que el motor no arma (celda 3d L179/L182 y L223-224): participacion = presupuesto ÷ objetivo de la cadena
    del mes; real_u, real_s = real de la tienda en el mes (real_mes)."""
    for i in proy:
        r = real_mes.get(i['cod'], {})
        for m, x in i.get('meses', {}).items():
            o = objetivo.get(m)
            x['participacion'] = float(x.get('presupuesto') or 0) / o if o else None
            x['real_u'] = float(r.get(m, {}).get('u', 0.0))
            x['real_s'] = float(r.get(m, {}).get('s', 0.0))
    return proy


def reubicar(filas_destino, filas_origen, a):
    """Copia las filas de `a` (en el orden de origen) al orden de destino; filas sin origen = 0."""
    pos = {k: i for i, k in enumerate(filas_origen)}
    out = np.zeros((len(filas_destino),) + a.shape[1:], dtype=a.dtype)
    for i, k in enumerate(filas_destino):
        j = pos.get(k)
        if j is not None:
            out[i] = a[j]
    return out


def objetivo_vigente(base: Base, objetivos: dict = None) -> dict:
    """Objetivo de la cadena por mes: el del tablero base (proy_info.objetivo) con las correcciones del admin (tabla objetivos)."""
    return {**base.meta.get('proy_info', {}).get('objetivo', {}), **(objetivos or {})}


def _series_solo_con_real(pr, destino, origen, real, mreal):
    """Series que la tarea diaria agregó con venta real y pronóstico 0 (tienda o producto que el pronóstico no tenía): se
    conservan al recalcular, con p = 0, para no perder su venta."""
    en_destino = set(destino)
    extra = [j for j, k in enumerate(origen) if k not in en_destino]
    if not extra:
        return destino
    cat_T = pr['cat_T']
    idx_T = {e: k for k, e in enumerate(cat_T)}
    filas = []
    for j in extra:
        e = origen[j][0]
        if e not in idx_T:
            idx_T[e] = len(cat_T)
            cat_T.append(e)
        filas.append([idx_T[e], *origen[j][1:]])
    pr['codes'] = np.vstack([pr['codes'], np.array(filas, dtype=pr['codes'].dtype)])
    pr['p'] = np.vstack([pr['p'], np.zeros((len(extra), pr['p'].shape[1]), dtype=pr['p'].dtype)])
    ppu_o = np.asarray(real['ppu']) if 'ppu' in real else np.zeros(len(origen))
    pr['ppu'] = np.concatenate([pr['ppu'], ppu_o[extra]])
    return destino + [origen[j] for j in extra]


def armar_version(base: Base, config_tiendas, cierres, raiz: Path = None, ultimo_pronostico=None, objetivos: dict = None):
    raiz = Path(raiz or carpeta_publicado())
    res = motor.calcular(config_tiendas, base, cierres)
    pr = motor.armar_pronostico(base, res, cierres)
    real, mreal = _real_vigente(base, raiz)
    destino = _llaves(pr['cat_T'], pr['codes'])
    origen = _llaves(mreal['cat']['T'], real['codes'])
    destino = _series_solo_con_real(pr, destino, origen, real, mreal)
    meta = {k: base.meta[k] for k in formato.CLAVES_META if k in base.meta}
    meta['cat'] = {**base.meta['cat'], 'T': pr['cat_T']}
    real_mes = mreal.get('real_mes') or real_mes_inicial(base, real, mreal)
    objetivo = objetivo_vigente(base, objetivos)
    completar_proy(pr['proy'], real_mes, objetivo)
    if 'proy_info' in meta:
        meta['proy_info'] = {**meta['proy_info'], 'objetivo': objetivo}
    # fecha de control: la del .env si está; si no, la de la versión vigente; si no, la de la base (extraer_base.py)
    ultimo = ultimo_pronostico or mreal.get('ultimo_pronostico') or base.meta.get('ultimo_pronostico')
    meta.update(dr=mreal['dr'], nwr=mreal['nwr'], corte=mreal['corte'], venta_hasta=mreal.get('venta_hasta', mreal['corte']),
                proy=pr['proy'], ocultas=pr['ocultas'], cierres_tienda=pr['cierres_tienda'], ultimo_pronostico=ultimo,
                real_mes=real_mes)
    # stock: filas por serie (stk.i) → se reubican en las series nuevas
    stk_i_origen = [origen[i] for i in mreal['stk']['i']]
    pos_dest = {k: i for i, k in enumerate(destino)}
    stk_i = [pos_dest[k] for k in stk_i_origen if k in pos_dest]
    stk_v = np.asarray(real['stk_v'])[[n for n, k in enumerate(stk_i_origen) if k in pos_dest]]
    meta['stk'] = {**{k: v for k, v in mreal['stk'].items() if k != 'v'}, 'i': stk_i}
    niv = pr['niv']
    meta['niv'] = {k: v for k, v in niv.items() if k not in ('lineas', 'nodos')}
    meta['niv']['lineas'] = [{k: v for k, v in u.items() if k != 'v'} for u in niv['lineas']]
    meta['niv']['nodos'] = [{k: v for k, v in u.items() if k != 'v'} for u in niv['nodos']]
    # decisión del 10-12: desde qué día cada línea muestra solo la suma bottom (APP_SOLO_BOTTOM_DESDE o el valor fijo)
    meta['niv']['solo_bottom_desde'] = solo_bottom_desde()
    validar_solo_bottom(meta['niv']['solo_bottom_desde'], meta['cat']['linea'])     # no publicar lo que la web no podría leer
    arrays = {'p': pr['p'], 'codes': pr['codes'], 'ppu': pr['ppu'],
              'r': reubicar(destino, origen, np.asarray(real['r'])), 'rs': reubicar(destino, origen, np.asarray(real['rs'])),
              'rw': reubicar(destino, origen, np.asarray(real['rw'])), 'rws': reubicar(destino, origen, np.asarray(real['rws'])),
              'niv_lineas_v': np.array([u['v'] for u in niv['lineas']]).reshape(-1, len(base.fp)),
              'niv_nodos_v': np.array([u['v'] for u in niv['nodos']]).reshape(-1, len(base.fp)),
              'stk_v': stk_v.reshape(len(stk_i), len(meta['stk']['d']))}
    for k in formato.FACTURA:
        if k in real:
            arrays[k] = reubicar(destino, origen, real[k])
    return arrays, meta, res


def publicar_version(arrays, meta, raiz: Path = None, version: str = None) -> str:
    """Escribe la versión, actualiza VERSION y borra las viejas (quedan las GUARDAR últimas). Llamar dentro de `candado`."""
    raiz = Path(raiz or carpeta_publicado())
    raiz.mkdir(parents=True, exist_ok=True)
    version = version or nombre_version()
    meta = dict(meta, actualizado_en=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    formato.escribir_version(raiz / version, arrays, meta)
    formato.fijar_vigente(raiz, version)
    # la vigente siempre queda; de las demás, las más recientes por fecha de escritura (dos versiones del mismo segundo
    # no se ordenan bien por nombre: el sufijo es aleatorio)
    otras = [p for p in raiz.iterdir() if p.is_dir() and p.name != version and (p / 'MANIFIESTO.json').is_file()
             and '.tmp-' not in p.name]
    otras.sort(key=lambda p: ((p / 'MANIFIESTO.json').stat().st_mtime_ns, p.name))
    for viejo in otras[:max(0, len(otras) - (GUARDAR - 1))]:
        shutil.rmtree(viejo, ignore_errors=True)
    return version


def ruta_candado(raiz: Path = None) -> Path:
    return Path(raiz or carpeta_publicado()).parent / 'publicar.lock'


def recalcular_y_publicar(base: Base, config_tiendas, cierres, raiz: Path = None, ultimo_pronostico=None, objetivos=None):
    raiz = Path(raiz or carpeta_publicado())
    with candado(ruta_candado(raiz)):
        arrays, meta, res = armar_version(base, config_tiendas, cierres, raiz, ultimo_pronostico or os.environ.get('APP_ULTIMO_PRONOSTICO'),
                                          objetivos)
        return publicar_version(arrays, meta, raiz), res
