"""Carga el pronóstico nuevo del bottom de UNA línea en la base del dashboard y publica una versión (CONTRATO § 4.1).

Uso: python -I -X utf8 cargar_pronostico_linea.py --linea "CARTERAS Y MOCHILAS" --parquet RUTA --desde 2026-12-11
        [--factor 1.25 --ventana-factor 2026-12-18 2026-12-24] [--ppu-nodo "LINEA|FAMILIA|SUBFAMILIA|PERSONALIDAD=valor"]
        [--sin-publicar]

Entra: el archivo «para el tablero» del cuaderno por línea (sección 28): una fila por serie y día, `nivel` = bottom,
`serie` = tienda|línea|familia|subfamilia|personalidad, `fecha`, `base` = pronóstico en unidades.

Regla (decisión #97, la misma de Bisutería en extraer_base.py), desde --desde y solo en los días que el archivo cubre:
  · tienda que el modelo pronostica: sus series de la línea = valor del modelo (× factor en la ventana, × 10, redondeo);
    las series de la línea que el modelo no trae en esa tienda = 0 (sin las familias ocultas);
  · tienda que el modelo no cubre: sin cambio (la proyectada sigue con su reparto);
  · tiendas proyectadas (fuera del modelo bottom del tablero): las filas van a modelo_proyectadas.parquet y el motor aplica
    la misma regla al recalcular (motor._regla_97, con la fecha de meta.reparto.modelos_linea);
  · cierres que ya vienen en la base: 0 desde el día siguiente al último día, como el resto de la base.
#108 (todo lo que el modelo pronostica entra): la serie del archivo que el dashboard no tiene se agrega (agregar_series): en una
tienda del modelo, fila nueva en la base (p del modelo, real 0, PPU del nodo en la cadena; categoría nueva al final del
catálogo); en una proyectada, la agrega el motor. Nodo sin PPU en la base: solo con --ppu-nodo (valor aprobado); si no, se detiene.
Dónde: en datos/base (pronostico_base.npz, modelo_proyectadas.parquet, meta.json). Cada publicación (admin o este job) arma
la versión desde la base; la tarea diaria copia el pronóstico de la versión vigente y solo cambia el real: no lo pisa.
Idempotente: correrlo dos veces con el mismo archivo deja la misma base.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datos import formato                                   # noqa: E402
from app.reparto import config as cfgdb                         # noqa: E402
from app.reparto.base import LLAVE, NODO, Base, cargar_base, cod_tienda, norm_codigo   # noqa: E402
from app.reparto.candado import candado                         # noqa: E402
from app.reparto.publicar import armar_version, publicar_version, ruta_candado   # noqa: E402

class Detener(RuntimeError):
    pass


def md5(ruta):
    h = hashlib.md5()
    with open(ruta, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def leer_parquet(ruta: Path, linea: str) -> pd.DataFrame:
    q = pd.read_parquet(ruta)
    faltan = {'nivel', 'serie', 'fecha', 'base'} - set(q.columns)
    if faltan:
        raise Detener(f'{ruta.name}: faltan columnas {sorted(faltan)}')
    q = q[q.nivel == 'bottom']
    if q.empty:
        raise Detener(f'{ruta.name}: sin filas de nivel bottom')
    partes = q.serie.str.split('|', expand=True)
    if partes.shape[1] != 5:
        raise Detener(f'{ruta.name}: la serie debe ser tienda|línea|familia|subfamilia|personalidad')
    out = pd.DataFrame({'tienda': partes[0].map(norm_codigo), 'linea': partes[1], 'familia': partes[2], 'subfamilia': partes[3],
                        'personalidad': partes[4], 'fecha': pd.to_datetime(q.fecha).dt.normalize(),
                        'valor': q.base.astype(float)}).reset_index(drop=True)
    if set(out.linea) != {linea}:
        raise Detener(f'{ruta.name}: trae las líneas {sorted(set(out.linea))}, no solo {linea}')
    if out.valor.isna().any() or (out.valor < 0).any():
        raise Detener(f'{ruta.name}: pronóstico vacío o negativo')
    if out.duplicated([*LLAVE, 'fecha']).any():
        raise Detener(f'{ruta.name}: serie y día repetidos')
    return out


def ppu_de_nodos(base, nodos: list, ppu_nuevos: dict) -> dict:
    """PPU de las series nuevas = PPU del nodo de la cadena que ya tiene la base (D.ppu es el mismo en todas las tiendas; la
    misma regla de motor.armar_pronostico y actualizar_venta.py para una serie nueva). Nodo sin PPU en la base: solo con un
    valor aprobado (--ppu-nodo); si no lo hay, se detiene (parámetro de negocio, regla 8)."""
    out, faltan = {}, []
    for n in nodos:
        if n in base.ppu_nodo.index:
            out[n] = (float(base.ppu_nodo.loc[n]), 'PPU del nodo en la cadena')
        elif n in ppu_nuevos:
            out[n] = (float(ppu_nuevos[n]), 'valor aprobado (--ppu-nodo)')
        else:
            faltan.append(n)
    if faltan:
        raise Detener(f'nodos del archivo sin PPU en el dashboard: {[" · ".join(n) for n in faltan]}. Sin regla aprobada para su '
                      f'precio: indicar --ppu-nodo "LINEA|FAMILIA|SUBFAMILIA|PERSONALIDAD=valor" con el valor aprobado')
    return out


def agregar_series(base, q: pd.DataFrame, ppu_nuevos: dict = None):
    """#108: agrega a la base (codes, p = 0, ppu, r/rs/rw/rws = 0) las series del archivo de las tiendas del modelo que no
    existen, y las categorías (familia, subfamilia, personalidad) que el catálogo no tiene (al final: los códigos existentes no
    cambian). Las proyectadas no se agregan aquí: el motor agrega la serie al recalcular (motor._regla_97 y armar_pronostico)
    con el PPU del nodo de la base, que ya lo tiene (o lo recibe aquí). Sale: (base nueva, resumen de lo agregado)."""
    ppu_nuevos = ppu_nuevos or {}
    cat = {k: list(v) for k, v in base.meta['cat'].items()}
    de_cm = q.tienda.isin(base.con_modelo).to_numpy()
    llaves = q[LLAVE].drop_duplicates()
    nuevas = llaves[base.series.get_indexer(pd.MultiIndex.from_frame(llaves)) < 0]
    nodos_nuevos = sorted({tuple(x) for x in nuevas[NODO].itertuples(index=False)} - set(base.ppu_nodo.index))
    # proyectada con un nodo que ninguna tienda del modelo trae ni la base tiene: el motor no tendría su PPU ni su fila
    nodos_cm = {tuple(x) for x in q.loc[de_cm, NODO].drop_duplicates().itertuples(index=False)}
    solo_proy = [n for n in nodos_nuevos if n not in nodos_cm]
    if solo_proy:
        raise Detener(f'nodos nuevos que solo traen tiendas proyectadas (el motor no tendría su fila base): {solo_proy}')
    ppu = ppu_de_nodos(base, nodos_nuevos, ppu_nuevos)
    cat_nuevas = {}
    for a in NODO[1:]:
        nuevos = [v for v in dict.fromkeys(nuevas[a]) if v not in cat[a]]
        cat[a] += nuevos
        if nuevos:
            cat_nuevas[a] = nuevos
    agregar = nuevas[nuevas.tienda.isin(base.con_modelo)].sort_values(LLAVE).reset_index(drop=True)
    indice_T = {cod_tienda(t): k for k, t in enumerate(cat['T'])}
    sin_T = sorted(set(agregar.tienda) - set(indice_T))
    if sin_T:
        raise Detener(f'tiendas del modelo que el catálogo del dashboard no tiene: {sin_T}')
    ppu_nodo = {n: v for n, (v, _) in ppu.items()}
    ppu_nodo.update({n: float(base.ppu_nodo.loc[n]) for n in base.ppu_nodo.index})
    a = dict(base.a)
    n = len(agregar)
    if n:
        idx = {k: {v: i for i, v in enumerate(cat[k])} for k in NODO}
        filas = np.array([[indice_T[s.tienda], *[idx[k][getattr(s, k)] for k in NODO]] for s in agregar.itertuples(index=False)],
                         dtype=a['codes'].dtype)
        cero = lambda x: np.zeros((n,) + x.shape[1:], dtype=x.dtype)
        a['codes'] = np.vstack([a['codes'], filas])
        for k in ('p', 'r', 'rs', 'rw', 'rws'):
            a[k] = np.vstack([a[k], cero(a[k])])
        a['ppu'] = np.concatenate([a['ppu'], [ppu_nodo[tuple(s)] for s in agregar[NODO].itertuples(index=False)]]).astype(a['ppu'].dtype)
    meta = dict(base.meta, cat=cat)
    nueva = Base(meta, a, base.modelo_proy, base.propia_extra)
    # resumen: series nuevas del archivo (tiendas del modelo: filas en la base; proyectadas: las agrega el motor)
    sub = q.merge(nuevas, on=LLAVE)
    sub = sub.assign(ppu=[ppu_nodo[tuple(x)] for x in sub[NODO].itertuples(index=False)],
                     tipo=np.where(sub.tienda.isin(base.con_modelo), 'modelo', 'proyectada'))
    sub['soles'] = sub.p10 / 10 * sub.ppu
    sub['u'] = sub.p10 / 10
    por_nodo = (sub.groupby([*NODO, 'tipo']).agg(series=('tienda', 'nunique'), u=('u', 'sum'), soles=('soles', 'sum'),
                                                 ppu=('ppu', 'first')).reset_index())
    resumen = {'series_base': n, 'series_proyectadas': int(sub.loc[sub.tipo == 'proyectada', LLAVE].drop_duplicates().shape[0]),
               'tiendas': sorted(set(sub.tienda)), 'u': round(float(sub.u.sum()), 1), 'soles': round(float(sub.soles.sum()), 2),
               'categorias_nuevas': cat_nuevas, 'llaves': [list(s) for s in agregar[LLAVE].itertuples(index=False)],
               'ppu_nodos_nuevos': {' · '.join(k): {'ppu': v, 'regla': r} for k, (v, r) in ppu.items()},
               'por_nodo': por_nodo.assign(u=por_nodo.u.round(1), soles=por_nodo.soles.round(2)).to_dict('records')}
    return nueva, resumen


def aplicar(base, q: pd.DataFrame, linea: str, desde: str, factor: float = 1.0, ventana=None, ppu_nuevos: dict = None):
    """Sale: (p nuevo, modelo_proy nuevo, días aplicados, resumen, base con las series agregadas). No escribe nada."""
    meta = base.meta
    cat = meta['cat']
    if linea not in cat['linea']:
        raise Detener(f'la línea {linea} no está en el catálogo del dashboard')
    fp = base.fp
    d0 = pd.Timestamp(desde)
    if d0 not in fp:
        raise Detener(f'--desde {desde} fuera del horizonte del dashboard ({fp[0]:%d-%m-%Y} a {fp[-1]:%d-%m-%Y})')
    objetivo = fp[fp >= d0]
    dias = objetivo[objetivo.isin(pd.DatetimeIndex(q.fecha.unique()))]
    sin_archivo = [f'{d:%Y-%m-%d}' for d in objetivo if d not in set(dias)]
    if len(dias) == 0:
        raise Detener('el archivo no cubre ningún día del horizonte desde --desde')
    q = q[q.fecha.isin(dias)].copy()
    f = np.ones(len(q))
    if ventana:
        v0, v1 = pd.Timestamp(ventana[0]), pd.Timestamp(ventana[1])
        f = np.where((q.fecha >= v0) & (q.fecha <= v1), factor, 1.0)
    elif factor != 1.0:
        f = np.full(len(q), factor)
    q['p10'] = np.rint(q.valor.to_numpy() * f * 10).astype(np.int32)
    cols = np.flatnonzero(fp.isin(dias))

    # #108: todo lo que el modelo pronostica entra. Series del archivo que el dashboard no tiene: se agregan a la base
    base, agregadas = agregar_series(base, q, ppu_nuevos)
    meta, cat = base.meta, base.meta['cat']
    con_modelo = base.con_modelo
    de_cm = q.tienda.isin(con_modelo).to_numpy()
    total_u = float(q.valor.sum())

    # tiendas del modelo bottom del tablero: en la base
    P0 = base.a['p']
    P = P0.copy()
    L = cat['linea'].index(linea)
    es_linea = base.a['codes'][:, 1] == L
    fam_oc = list(meta.get('fam_ocultas', []))
    visible = ~np.isin(base.a['codes'][:, 2], fam_oc)
    tiendas_m = set(q.tienda[de_cm])
    filas = np.flatnonzero(es_linea & visible & np.isin(base.tienda_serie, list(tiendas_m)))
    P[np.ix_(filas, cols)] = 0
    qm = q[de_cm]
    piv = qm.pivot_table(index=LLAVE, columns='fecha', values='p10', aggfunc='sum').reindex(columns=dias).fillna(0)
    pos = base.series.get_indexer(piv.index)
    P[np.ix_(pos, cols)] = piv.to_numpy().astype(P.dtype)
    quitado_cierre = 0
    fpn = fp.to_numpy()
    for cie in meta.get('cierres_tienda') or []:
        t = norm_codigo(cie['cod'])
        k = np.flatnonzero(fpn > np.datetime64(pd.Timestamp(cie['ultimo'])))
        r = np.flatnonzero(es_linea & (base.tienda_serie == t))
        quitado_cierre += int(P[np.ix_(r, k)].sum() - P0[np.ix_(r, k)].sum())
        P[np.ix_(r, k)] = P0[np.ix_(r, k)]           # la base ya trae esos días en 0
    # controles
    assert (P >= 0).all(), 'pronóstico negativo'
    assert (P[~es_linea] == P0[~es_linea]).all(), 'cambió otra línea'
    otros_dias = np.setdiff1d(np.arange(len(fp)), cols)
    assert (P[:, otros_dias] == P0[:, otros_dias]).all(), 'cambió un día antes de --desde o que el archivo no cubre'
    no_cubiertas = es_linea & ~np.isin(base.tienda_serie, list(tiendas_m))
    assert (P[no_cubiertas] == P0[no_cubiertas]).all(), 'cambió una tienda que el modelo no cubre'
    pos_set = set(pos.tolist())
    en_cero = np.array([i for i in filas if i not in pos_set], dtype=np.int64)
    assert not P[np.ix_(en_cero, cols)].any(), 'serie de una tienda del modelo que el modelo no trae y no quedó en 0'

    # tiendas proyectadas (fuera del modelo bottom): modelo_proyectadas.parquet; las filas anteriores de la línea se reemplazan
    qo = q[~de_cm]
    mp_viejo = base.modelo_proy
    mp = pd.concat([mp_viejo[mp_viejo.linea != linea],
                    qo[[*LLAVE, 'fecha', 'p10']].astype({'p10': np.int32})], ignore_index=True)
    mp['fecha'] = pd.to_datetime(mp.fecha)

    sum_dia = lambda X: (X[es_linea] / 10).sum(axis=0)
    soles_dia = lambda X: ((X[es_linea] / 10) * base.a['ppu'][es_linea, None]).sum(axis=0)
    filas_cambian = np.flatnonzero(es_linea)
    series_dist = (P[filas_cambian][:, cols] != P0[filas_cambian][:, cols]).any(axis=1)
    resumen = {
        'linea': linea, 'desde': desde, 'dias_aplicados': [f'{d:%Y-%m-%d}' for d in dias], 'dias_sin_archivo': sin_archivo,
        'factor': factor, 'ventana_factor': list(ventana) if ventana else None,
        'tiendas_modelo_base': len(tiendas_m), 'series_modelo': int(len(pos)), 'series_en_cero': len(en_cero),
        'series_linea_sin_cambio_tienda': int(no_cubiertas.sum()),
        'tiendas_sin_cambio': sorted({t for t in base.tienda_serie[no_cubiertas]}),
        'series_con_valor_distinto': int(series_dist.sum()),
        'tiendas_proyectadas_archivo': sorted(set(qo.tienda)), 'filas_modelo_proyectadas': int(len(qo)),
        'agregadas': agregadas, 'total_archivo_u': round(total_u, 1),
        'cierre_base_u': quitado_cierre / 10,
        'base_dia': pd.DataFrame({'fecha': fp.strftime('%Y-%m-%d'), 'antes_u': sum_dia(P0), 'despues_u': sum_dia(P),
                                  'antes_s': soles_dia(P0), 'despues_s': soles_dia(P)}),
    }
    return P, mp, dias, resumen, base


def escribir_base(carpeta: Path, base, P, mp, linea, desde, factor, ventana, dias, parquet: Path, agregadas=None):
    a = dict(base.a, p=P)
    tmp = carpeta / 'pronostico_base.tmp.npz'
    np.savez_compressed(tmp, **a)
    tmp.replace(carpeta / 'pronostico_base.npz')
    tmp = carpeta / 'modelo_proyectadas.tmp.parquet'
    mp.to_parquet(tmp, index=False)
    tmp.replace(carpeta / 'modelo_proyectadas.parquet')
    meta = json.loads((carpeta / 'meta.json').read_text(encoding='utf-8'))
    meta['cat'] = base.meta['cat']                     # con las categorías nuevas (#108), al final de cada lista
    ml = meta['reparto'].setdefault('modelos_linea', {})
    # series que el job agregó a la base (#108), acumuladas entre corridas: una segunda corrida no agrega nada y deja lo mismo
    previas = (ml.get(linea) or {}).get('series_agregadas') or {'series': [], 'ppu_nodos_nuevos': {}}
    ag = agregadas or {}
    series_ag = sorted({tuple(s) for s in previas['series']} | {tuple(s) for s in ag.get('llaves', [])})
    ml[linea] = {'desde': desde, 'factor': factor, 'ventana_factor': list(ventana) if ventana else None,
                 'dias': [f'{d:%Y-%m-%d}' for d in dias], 'parquet': parquet.name, 'md5': md5(parquet),
                 'series_agregadas': {'series': [list(s) for s in series_ag],
                                      'ppu_nodos_nuevos': {**previas['ppu_nodos_nuevos'], **ag.get('ppu_nodos_nuevos', {})}}}
    meta.setdefault('origen', {})[f'modelo_linea {linea}'] = {'ruta': str(parquet), 'md5': md5(parquet)}
    tmp = carpeta / 'meta.tmp.json'
    tmp.write_text(json.dumps(meta, ensure_ascii=False, default=str), encoding='utf-8')
    tmp.replace(carpeta / 'meta.json')


def totales_version(raiz: Path, version: str, linea: str) -> pd.DataFrame:
    arr, meta = formato.leer_version(raiz / version)
    L = meta['cat']['linea'].index(linea)
    T = meta['cat']['T']
    ocultas = set(meta.get('ocultas') or [])
    f = (np.asarray(arr['codes'])[:, 1] == L) & ~np.isin(np.asarray(arr['codes'])[:, 0], list(ocultas)) & \
        ~np.isin(np.asarray(arr['codes'])[:, 2], meta.get('fam_ocultas', []))
    p = np.asarray(arr['p'])[f] / 10
    return pd.DataFrame({'fecha': meta['fp'], 'u': p.sum(axis=0), 's': (p * np.asarray(arr['ppu'])[f, None]).sum(axis=0)})


def cargar(datos: Path, linea: str, parquet: Path, desde: str, factor=1.0, ventana=None, ppu_nuevos=None, publicar=True):
    datos = Path(datos)
    carpeta, raiz = datos / 'base', datos / 'publicado'
    q = leer_parquet(Path(parquet), linea)
    with candado(ruta_candado(raiz)):
        base = cargar_base(carpeta)
        P, mp, dias, res, base = aplicar(base, q, linea, desde, factor, ventana, ppu_nuevos)
        antes = None
        try:
            antes = totales_version(raiz, formato.leer_vigente(raiz), linea)
        except (FileNotFoundError, ValueError):
            pass
        escribir_base(carpeta, base, P, mp, linea, desde, factor, ventana, dias, Path(parquet), res['agregadas'])
        res['version'] = None
        if publicar:
            con = cfgdb.conectar(Path(os.environ.get('APP_SQLITE') or (datos / 'app.sqlite')))
            try:
                tiendas, cierres, objetivos = cfgdb.leer_tiendas(con), cfgdb.leer_cierres(con), cfgdb.leer_objetivos(con)
            finally:
                con.close()
            if not tiendas:
                raise Detener('app.sqlite sin configuración de tiendas: correr antes jobs/inicializar_config.py (la base ya quedó cargada)')
            nueva = cargar_base(carpeta)
            arrays, meta, _ = armar_version(nueva, tiendas, cierres, raiz, os.environ.get('APP_ULTIMO_PRONOSTICO'), objetivos)
            res['version'] = publicar_version(arrays, meta, raiz)
            despues = totales_version(raiz, res['version'], linea)
            res['version_dia'] = despues.rename(columns={'u': 'despues_u', 's': 'despues_s'})
            if antes is not None:
                res['version_dia'] = res['version_dia'].assign(antes_u=antes.u.to_numpy(), antes_s=antes.s.to_numpy())
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--linea', required=True)
    ap.add_argument('--parquet', required=True, type=Path)
    ap.add_argument('--desde', required=True)
    ap.add_argument('--factor', type=float, default=1.0)
    ap.add_argument('--ventana-factor', nargs=2, default=None, metavar=('INICIO', 'FIN'))
    ap.add_argument('--ppu-nodo', action='append', default=[], metavar='LINEA|FAMILIA|SUBFAMILIA|PERSONALIDAD=valor',
                    help='PPU aprobado de un nodo nuevo que la base no tiene (se repite por nodo)')
    ap.add_argument('--datos', type=Path, default=None)
    ap.add_argument('--sin-publicar', action='store_true')
    a = ap.parse_args()
    if a.factor != 1.0 and not a.ventana_factor:
        ap.error('--factor sin --ventana-factor: indique los días en que aplica')
    ppu_nuevos = {}
    for x in a.ppu_nodo:
        nodo, _, v = x.rpartition('=')
        partes = tuple(p.strip() for p in nodo.split('|'))
        if len(partes) != 4 or not v:
            ap.error(f'--ppu-nodo {x}: use LINEA|FAMILIA|SUBFAMILIA|PERSONALIDAD=valor')
        ppu_nuevos[partes] = float(v)
    from app.reparto.rutas import carpeta_datos
    try:
        r = cargar(a.datos or carpeta_datos(), a.linea.upper(), a.parquet, a.desde, a.factor, a.ventana_factor, ppu_nuevos,
                   not a.sin_publicar)
    except Detener as e:
        print('DETENIDO:', e)
        sys.exit(2)
    b = r['base_dia']
    print(f"{r['linea']} desde {r['desde']}: {len(r['dias_aplicados'])} días aplicados; sin archivo: {r['dias_sin_archivo'] or 'ninguno'}")
    print(f"Tiendas del modelo en la base: {r['tiendas_modelo_base']} · series con el modelo {r['series_modelo']} · en 0 {r['series_en_cero']} · "
          f"series de tiendas sin cambio {r['series_linea_sin_cambio_tienda']} ({len(r['tiendas_sin_cambio'])} tiendas)")
    print(f"Proyectadas en el archivo: {r['tiendas_proyectadas_archivo']} ({r['filas_modelo_proyectadas']} filas)")
    g = r['agregadas']
    print(f"Series agregadas (#108): {g['series_base']} en la base (tiendas del modelo) + {g['series_proyectadas']} de proyectadas "
          f"(las agrega el motor) · {len(g['tiendas'])} tiendas · {g['u']:,.1f} u · S/ {g['soles']:,.2f} en los días aplicados "
          f"(archivo: {r['total_archivo_u']:,.1f} u) · categorías nuevas: {g['categorias_nuevas'] or 'ninguna'}")
    for k, v in g['ppu_nodos_nuevos'].items():
        print(f'    nodo nuevo {k}: PPU {v["ppu"]:.2f} ({v["regla"]})')
    for x in g['por_nodo']:
        print('   ', x)
    print(f"Base (tiendas del modelo): antes {b.antes_u.sum():,.1f} u / S/ {b.antes_s.sum():,.0f} → después {b.despues_u.sum():,.1f} u / "
          f"S/ {b.despues_s.sum():,.0f}")
    if r['version']:
        print('Versión publicada:', r['version'])
        v = r['version_dia']
        with pd.option_context('display.max_rows', 200, 'display.width', 160):
            print(v.round(1).to_string(index=False))


if __name__ == '__main__':
    main()
