"""Motor de reparto de las tiendas proyectadas (CONTRATO § 3): puerto de la celda 3d del cuaderno
tablero/new/actualizar_tablero_niveles.ipynb (índice 20; MD5 del cuaderno 621C88E6), de las celdas 5a y 6d (cierres) y de la
regla #97 (reemplazar_bisuteria_v2.py, CP-12). No agrega reglas: cada paso cita su origen («3d Lnn» = línea de la celda 20).

calcular(config_tiendas, base, cierres) → Resultado: series proyectadas (serie × día, unidades) y su resumen por mes.
armar_pronostico(base, resultado, cierres) → pronóstico completo ×10 (como D.p) con cierres y el ajuste de «Todas las tiendas».
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

import copy

from .base import LLAVE, NODO, Base, cod_tienda, norm_codigo

DIA = pd.Timedelta(days=1)


# ── tienda espejo (3d L117-155)
def _norm(s):
    import unicodedata
    return '' if s is None or (isinstance(s, float) and np.isnan(s)) else \
        unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().strip().upper()


def dim_normalizada(base: Base) -> pd.DataFrame:
    """3d L70-75: códigos enteros, textos normalizados, formato sin 'NO REGISTRADO', coordenadas dentro del Perú."""
    dim = base.dim.copy()
    dim['cod'] = dim.Codigo_Tienda.astype(int).astype(str)
    for c in ['Grupo_Tienda', 'Region_Prov', 'Departamento', 'Provincia']:
        dim[c] = dim[c].map(_norm)
    dim['formato'] = dim.Grupo_Tienda.replace({'NO REGISTRADO': ''})
    lat, lon = pd.to_numeric(dim.Latitud, errors='coerce'), pd.to_numeric(dim.Longitud, errors='coerce')
    dim['Latitud'], dim['Longitud'] = lat, lon
    dim['coord_ok'] = lat.between(-18.5, -0.01) & lon.between(-81.5, -68.5)
    return dim.set_index('cod')


def elegibles_espejo(base: Base) -> pd.DataFrame:
    """3d L117-118: tiendas con pronóstico del modelo, sin Fecha_Cierre en DIM_TIENDA, que no son e-commerce y abiertas hace
    ≥ ESPEJO_MIN_MESES meses al corte."""
    dim = dim_normalizada(base)
    meses = base.meta['reparto']['ESPEJO_MIN_MESES']
    ap = pd.to_datetime(dim.Fecha_Apertura, errors='coerce')
    return dim[dim.index.isin(base.con_modelo) & dim.Fecha_Cierre.isna() & (dim.formato != 'E-COMMERCE')
               & (ap <= base.corte - pd.DateOffset(months=meses))]


def _km(lat1, lon1, lat2, lon2):
    p = np.pi / 180
    a = np.sin((lat2 - lat1) * p / 2) ** 2 + np.cos(lat1 * p) * np.cos(lat2 * p) * np.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * np.arcsin(np.sqrt(a))


def soles_por_tienda_mes(base: Base) -> pd.Series:
    """Tamaño de cada candidata: S/ del pronóstico por tienda y mes (forma × PPU). DIFERENCIA con 3d L113-114: el cuaderno usa
    el pronóstico SIN la calibración por familia (pron_sin_calibrar), que no está en el HTML; aquí se usa la forma calibrada."""
    mes = np.asarray(base.fp.strftime('%Y-%m'))
    s = (base.forma / 10.0) * base.a['ppu'][:, None]
    df = pd.DataFrame(s, columns=mes).T.groupby(level=0).sum().T
    df['tienda'] = base.tienda_serie
    return df.groupby('tienda').sum().stack()


def elegir_espejo(t: dict, base: Base, cand: pd.DataFrame = None, soles=None):
    """3d L127-155 tal cual. t: dep, prov, region, formato, lat, lon, coord_ok, tam, mes_tam."""
    cand = elegibles_espejo(base) if cand is None else cand
    soles = soles_por_tienda_mes(base) if soles is None else soles
    niveles = [('misma provincia y formato', lambda c: (c.Departamento == t['dep']) & (c.Provincia == t['prov']) & (c.formato == t['formato'])),
               ('misma provincia', lambda c: (c.Departamento == t['dep']) & (c.Provincia == t['prov'])),
               ('mismo departamento y formato', lambda c: (c.Departamento == t['dep']) & (c.formato == t['formato'])),
               ('mismo departamento', lambda c: c.Departamento == t['dep']),
               ('misma región y formato', lambda c: (c.Region_Prov == t['region']) & (c.formato == t['formato'])),
               ('mismo formato', lambda c: c.formato == t['formato']),
               ('cualquier tienda', lambda c: c.formato == c.formato)]
    for criterio, f in niveles:
        if ('provincia' in criterio or 'departamento' in criterio) and not t['dep']:
            continue
        if 'formato' in criterio and not t['formato']:
            continue
        if 'región' in criterio and not t['region']:
            continue
        c = cand[f(cand)].copy()
        if c.empty:
            continue
        c['dist'] = _km(t['lat'], t['lon'], c.Latitud, c.Longitud) if t['coord_ok'] else np.nan
        c.loc[~c.coord_ok, 'dist'] = np.nan
        creible = c.dist.notna().any() and c.dist.min() < 60
        c['tam'] = [abs(np.log(max(soles.get((k, t['mes_tam']), 0), 1) / max(t['tam'], 1))) for k in c.index]
        c = c.sort_values(['dist', 'tam'] if creible else ['tam'])
        return str(c.index[0]), criterio + (' · la más cercana' if creible else ' · venta más parecida al presupuesto')
    raise ValueError(f'sin tienda espejo para {t}')


# ── forma diaria del espejo (3d L202-208)
def forma_espejo(base: Base, espejo: str, cod: str) -> pd.DataFrame:
    """Filas (fecha, nodo, u, soles) del pronóstico diario del espejo. 'propia' (e-commerce): su venta 364 días antes."""
    if espejo == 'propia':
        dr = pd.DatetimeIndex(base.meta['dr'])
        filas = np.flatnonzero(base.tienda_serie == cod)
        idx = dr.get_indexer(base.fp - 364 * DIA)
        r = base.a['r'][filas].astype(float)
        u = np.where(idx >= 0, r[:, np.clip(idx, 0, None)], 0.0)
        # día que D.dr no trae: su venta de propia_extra.json (jobs/extraer_propia_extra.py); si tampoco está, sin forma
        extra = base.propia_extra.get(cod, {})
        if extra:
            pos = {k: n for n, k in enumerate(base.series[filas].droplevel('tienda'))}
            for j in np.flatnonzero(idx < 0):
                for x in extra.get(f'{base.fp[j] - 364 * DIA:%Y-%m-%d}', []):
                    n = pos.get(tuple(x[k] for k in NODO))
                    if n is not None:
                        u[n, j] = float(x['u'])
    else:
        filas = np.flatnonzero(base.tienda_serie == espejo)
        u = base.forma[filas] / 10.0
    nodos = base.series[filas].droplevel('tienda')
    df = pd.DataFrame(u, index=nodos, columns=base.fp).stack().rename('u').reset_index()
    df.columns = [*NODO, 'fecha', 'u']
    df['soles'] = df.u * base.a['ppu'][np.repeat(filas, len(base.fp))]
    df['mes'] = df.fecha.dt.strftime('%Y-%m')
    return df


def _apertura(cfg: dict, base: Base):
    """3d L164-172: primera venta real (conocida al corte) > atrasada (plan ≤ hasta sin venta → hasta + 1) > plan > aperturada."""
    plan = pd.Timestamp(cfg['apertura']) if cfg.get('apertura') else pd.NaT
    primera = base.meta['reparto']['primera_venta'].get(cfg['codigo']) or cfg.get('primera_venta')
    primera = pd.Timestamp(primera) if primera else pd.NaT
    if pd.notna(primera) and primera <= base.hasta:          # pronóstico fijo: solo la venta conocida al corte (hasta)
        return primera, 'primera venta real', plan
    if pd.notna(plan) and plan <= base.hasta:
        return base.hasta + DIA, f'atrasada: planificada al {plan:%d-%m-%Y} y sin venta al {base.hasta:%d-%m-%Y}', plan
    if pd.notna(plan):
        return plan, 'planificada', plan
    return pd.Timestamp(base.meta['reparto']['INICIO_PRON']), 'aperturada (sin venta en la base)', plan


def ultimo_dia_por_tienda(cierres) -> dict:
    return {norm_codigo(c['codigo']): pd.Timestamp(c['ultimo_dia']) for c in (cierres or [])}


@dataclass
class Resultado:
    series: pd.DataFrame          # índice LLAVE, columnas = días del tablero, unidades (= p10 ÷ 10)
    p10: pd.DataFrame             # lo mismo ×10, entero (como D.p)
    resumen: list                 # una entrada por tienda de la configuración (como D.proy)
    avisos: list


def calcular(config_tiendas, base: Base, cierres=()) -> Resultado:
    rep = base.meta['reparto']
    assert rep['BASE_PROYECCION'] == 'presupuesto', rep['BASE_PROYECCION']     # 3d L238-239: hoy 'presupuesto' (monto tal cual)
    meses = base.meses
    sin_reescalar = set(rep['MESES_SIN_REESCALAR'])
    ultimo = ultimo_dia_por_tienda(cierres)
    dim = dim_normalizada(base)
    cand, soles_tam = None, None
    filas, resumen, avisos = [], [], []
    mes_fp = np.asarray(base.fp.strftime('%Y-%m'))
    for cfg in config_tiendas:
        if cfg.get('estado', 'configurada') != 'configurada':
            continue                                    # tienda nueva sin configurar: no entra al pronóstico
        cod = norm_codigo(cfg['codigo'])
        montos = {m: float(cfg.get('montos', {}).get(m, 0) or 0) for m in meses}
        info = {'cod': cod, 'nombre': cfg.get('nombre', cod), 'meses': {}}
        if cod in base.con_modelo:                      # 3d L176-184: el modelo ya la pronostica, no se proyecta
            info.update(fuente='modelo', espejo='', criterio='pronóstico del modelo')
            for m in meses:
                info['meses'][m] = {'presupuesto': montos[m]}
            resumen.append(info)
            continue
        apertura, fuente_ap, plan = _apertura({**cfg, 'codigo': cod}, base)
        info.update(apertura=f'{apertura:%Y-%m-%d}', apertura_fuente=fuente_ap, plan=f'{plan:%Y-%m-%d}' if pd.notna(plan) else '')
        d = dim.loc[cod] if cod in dim.index else None
        ecommerce = cod == '1' or (d is not None and d.formato == 'E-COMMERCE')                    # 3d L186
        mes_tam = next((m for m in reversed(meses) if montos[m] > 0), meses[-1])                    # 3d L187
        espejo = str(cfg.get('espejo') or '').strip()
        if espejo:                                                                                  # 3d L188-191
            espejo = norm_codigo(espejo) if espejo.lower() != 'propia' else 'propia'
            if espejo != 'propia' and espejo not in base.con_modelo:
                raise ValueError(f'el espejo {espejo} de {info["nombre"]} no tiene pronóstico del modelo')
            criterio = cfg.get('espejo_criterio') or 'elegida a mano'
        elif ecommerce:                                                                             # 3d L192-193
            espejo, criterio = 'propia', 'su propia venta del año anterior (364 días)'
        else:                                                                                       # 3d L194-199
            if cand is None:
                cand, soles_tam = elegibles_espejo(base), soles_por_tienda_mes(base)
            t = dict(dep=d.Departamento if d is not None else _norm(cfg.get('departamento')),
                     prov=d.Provincia if d is not None else _norm(cfg.get('provincia')),
                     region=d.Region_Prov if d is not None else '',
                     formato=d.formato if d is not None else _norm(cfg.get('formato')),
                     lat=d.Latitud if d is not None else np.nan, lon=d.Longitud if d is not None else np.nan,
                     coord_ok=bool(d.coord_ok) if d is not None else False, tam=montos[mes_tam], mes_tam=mes_tam)
            espejo, criterio = elegir_espejo(t, base, cand, soles_tam)
        info.update(fuente='proyectada', espejo=espejo, criterio=criterio)
        f_ = forma_espejo(base, espejo, cod)
        for m in meses:
            monto = montos[m]
            inicio_m = pd.Timestamp(m + '-01')
            dm = f_[(f_.mes == m) & (f_.fecha >= apertura)]
            peso_real = dm.soles.sum()
            # 3d L215-222: en el mes de apertura y siguientes, si la apertura real ≠ la planificada, reescala con los pesos del
            # espejo (días desde la real ÷ días desde la planificada); en MESES_SIN_REESCALAR no
            if pd.notna(plan) and plan <= inicio_m + pd.offsets.MonthEnd(0) and apertura != plan and m not in sin_reescalar:
                peso_plan = f_[(f_.mes == m) & (f_.fecha >= max(plan, inicio_m))].soles.sum()
                ajuste = peso_real / peso_plan if peso_plan > 0 else 1.0
            else:
                ajuste = 1.0
            info['meses'][m] = {'presupuesto': monto, 'ajuste_apertura': ajuste}
            if monto > 0 and peso_real <= 0:                                                        # 3d L225-227
                info['meses'][m]['sin_dias'] = True
                avisos.append(f'{info["nombre"]}: presupuesto de {m} sin días abiertos (apertura {apertura:%d-%m-%Y})')
            if monto <= 0 or peso_real <= 0:
                continue
            # 3d L238-242 con BASE_PROYECCION='presupuesto': S/ del día y nodo = monto × ajuste × soles ÷ peso_real;
            # unidades = u del espejo × S/ ÷ soles del espejo (0 si el espejo no tiene soles ese día y nodo)
            soles_fila = monto * ajuste * dm.soles / peso_real
            u = (dm.u * soles_fila / dm.soles.where(dm.soles > 0)).fillna(0)
            filas.append(dm[[*NODO, 'fecha']].assign(tienda=cod, u=u.to_numpy()))
        resumen.append(info)
    if filas:
        largo = pd.concat(filas, ignore_index=True)
        tabla = largo.pivot_table(index=LLAVE, columns='fecha', values='u', aggfunc='sum').reindex(columns=base.fp).fillna(0.0)
    else:
        tabla = pd.DataFrame(columns=base.fp, index=pd.MultiIndex.from_tuples([], names=LLAVE), dtype=float)
    p10 = pd.DataFrame(np.rint(tabla.clip(lower=0).to_numpy() * 10), index=tabla.index, columns=tabla.columns)   # celda 5 L17
    # proyectadas que no producen ninguna fila: quedan fuera (celda 6: tienda sin pronóstico = oculta)
    p10 = _regla_97(base, p10, {i['cod'] for i in resumen if i['fuente'] == 'proyectada'})
    p10 = _cerrar(p10, ultimo)
    # resumen = suma de las series del gráfico (#97 «Resumen y tarjetas = suma de lo que muestra el gráfico»), sin familias ocultas
    fam_oc = {base.meta['cat']['familia'][k] for k in base.meta.get('fam_ocultas', [])}
    vis = ~p10.index.get_level_values('familia').isin(fam_oc)
    ppu = base.ppu_nodo.reindex(p10.index.droplevel('tienda')).fillna(0).to_numpy()
    for info in resumen:
        if info['fuente'] != 'proyectada':
            continue
        de_t = vis & (p10.index.get_level_values('tienda') == info['cod'])
        for m in meses:
            k = mes_fp == m
            u = p10.to_numpy()[de_t][:, k].sum(axis=1) / 10
            info['meses'][m].update(proyectado_u=float(u.sum()), proyectado_s=float((u * ppu[de_t]).sum()))
        info['visible'] = bool(de_t.any())
    return Resultado(p10 / 10.0, p10.astype(np.int64), resumen, avisos)


def _regla_97(base: Base, p10: pd.DataFrame, proyectadas: set) -> pd.DataFrame:
    """#97 (opción a): en una proyectada que el modelo pronostica en una línea, desde la fecha del modelo: las series del modelo
    tal cual; las demás series de esa línea en 0 (sin las familias ocultas, como reemplazar_bisuteria_v2.py L56-57); el resto,
    con el reparto, sin reescalar. Serie del modelo que el espejo no tiene: se agrega."""
    mp = base.modelo_proy[base.modelo_proy.tienda.isin(proyectadas)]
    if mp.empty:
        return p10
    fam_oc = {base.meta['cat']['familia'][k] for k in base.meta.get('fam_ocultas', [])}
    for linea, mp_l in mp.groupby('linea', sort=True):
        # fecha del modelo de cada línea: modelos_linea (jobs/cargar_pronostico_linea.py) o modelo_bisuteria (extraer_base.py)
        desde = pd.Timestamp(desde_modelo_linea(base.meta, linea))
        nuevo = mp_l.pivot_table(index=LLAVE, columns='fecha', values='p10', aggfunc='sum')
        dias = base.fp[base.fp >= desde]
        # días que el archivo de la línea cubre (modelos_linea.dias); sin dato = todos desde la fecha
        cubiertos = (base.meta['reparto'].get('modelos_linea') or {}).get(linea, {}).get('dias')
        if cubiertos is not None:
            dias = dias[dias.isin(pd.DatetimeIndex(cubiertos))]
        nuevo = nuevo.reindex(columns=dias).fillna(0)
        p10 = p10.reindex(p10.index.union(nuevo.index)).fillna(0.0)
        i = p10.index
        de_linea = i.get_level_values('tienda').isin(set(mp_l.tienda)) & (i.get_level_values('linea') == linea) & \
            ~i.get_level_values('familia').isin(fam_oc)
        p10.loc[de_linea, dias] = 0.0
        p10.loc[nuevo.index, dias] = nuevo.to_numpy()
    return p10


def desde_modelo_linea(meta: dict, linea: str) -> str:
    """Primer día del modelo de la línea: meta.reparto.modelos_linea[linea].desde; si no está, modelo_bisuteria (su línea)."""
    rep = meta['reparto']
    m = (rep.get('modelos_linea') or {}).get(linea)
    if m:
        return m['desde']
    if rep.get('modelo_bisuteria', {}).get('linea') == linea:
        return rep['modelo_bisuteria']['desde']
    raise ValueError(f'modelo_proyectadas trae la línea {linea} sin fecha del modelo (meta.reparto.modelos_linea)')


def _cerrar(p10: pd.DataFrame, ultimo: dict) -> pd.DataFrame:
    """Celda 5a: 0 desde el día siguiente al último día de operación (la fila se queda)."""
    if not ultimo or p10.empty:
        return p10
    t = p10.index.get_level_values('tienda')
    lim = pd.to_datetime(pd.Series(t).map(ultimo)).to_numpy()
    fechas = p10.columns.to_numpy()
    cerrado = ~pd.isna(lim)[:, None] & (fechas[None, :] > lim[:, None])
    return p10.mask(cerrado, 0.0)


# ── pronóstico completo (base + reparto + cierres)
def armar_pronostico(base: Base, res: Resultado, cierres=()) -> dict:
    """Sale: codes, p (×10), ppu, cat_T, ocultas, niv (con 6d), cierres_tienda, proy, filas_nuevas.
    · Las filas de las proyectadas de la base se rehacen con el reparto (una tienda que ya no produce filas queda oculta).
    · Cierres (5a) sobre las tiendas del modelo; 6d: se resta de los modelos de línea y medium lo quitado hasta niv.hasta.
    · Un cierre que ya venía en la base (D.cierres_tienda) no se puede quitar ni postergar: la base ya trae esos días en 0."""
    meta = base.meta
    cat_T = list(meta['cat']['T'])
    codes = base.a['codes'].copy()
    P = base.a['p'].astype(np.int64).copy()
    ppu = base.a['ppu'].copy()
    proy_base = set(meta['reparto']['proyectadas_base'])
    P[np.isin(base.tienda_serie, list(proy_base))] = 0
    # series nuevas (tienda nueva o nodo que la base no tenía en esa tienda)
    pos = base.series.get_indexer(res.p10.index)
    nuevas = res.p10.index[pos < 0]
    indice_T = {cod_tienda(t): k for k, t in enumerate(cat_T)}
    nombres = {i['cod']: i.get('nombre', i['cod']) for i in res.resumen}
    indice = {a: {v: k for k, v in enumerate(meta['cat'][a])} for a in NODO}
    filas_nuevas = []
    for s in nuevas:
        t = s[0]
        if t not in indice_T:
            indice_T[t] = len(cat_T)
            cat_T.append(f"{int(t):03d} · {nombres.get(t, t)}" if t.isdigit() else f"{t} · {nombres.get(t, t)}")
        faltan = [a for a, v in zip(NODO, s[1:]) if v not in indice[a]]
        if faltan:
            raise ValueError(f'categoría que la base no tiene: {faltan} en {s}')
        filas_nuevas.append([indice_T[t], *[indice[a][v] for a, v in zip(NODO, s[1:])]])
    if filas_nuevas:
        codes = np.vstack([codes, np.array(filas_nuevas, dtype=codes.dtype)])
        P = np.vstack([P, np.zeros((len(filas_nuevas), P.shape[1]), dtype=np.int64)])
        ppu = np.concatenate([ppu, base.ppu_nodo.reindex(nuevas.droplevel('tienda')).fillna(0).to_numpy()])
    pos_all = np.concatenate([pos[pos >= 0], base.a['codes'].shape[0] + np.arange(len(filas_nuevas))])
    orden = np.concatenate([np.flatnonzero(pos >= 0), np.flatnonzero(pos < 0)])
    P[pos_all] = res.p10.to_numpy()[orden].astype(np.int64)
    # cierres sobre las tiendas del modelo (las proyectadas ya vienen cerradas del motor)
    ultimo = ultimo_dia_por_tienda(cierres)
    previos = {norm_codigo(c['cod']): pd.Timestamp(c['ultimo']) for c in meta.get('cierres_tienda', [])}
    for t, u in previos.items():
        if t not in ultimo or ultimo[t] > u:
            raise ValueError(f'el cierre de la tienda {t} ({u:%d-%m-%Y}) viene en el pronóstico base: no se puede quitar ni postergar')
    tienda_fila = np.array([cod_tienda(cat_T[k]) for k in codes[:, 0]])
    fp = base.fp.to_numpy()
    quitado = np.zeros_like(P)
    for t, u in ultimo.items():
        if t in proy_base or t not in base.con_modelo:
            continue
        f = np.flatnonzero(tienda_fila == t)
        k = fp > np.datetime64(u)
        quitado[np.ix_(f, k)] = P[np.ix_(f, k)]
        P[np.ix_(f, k)] = 0
    # Último paso sobre p: la base y los pesos de los espejos quedan intactos.
    ajustes = meta['reparto'].get('ajustes_manuales', [])
    q = quitado.copy()  # el informe de cierres solo cuenta cierres
    ceros = np.zeros((len(meta['cat']['linea']), len(fp)), dtype=bool)
    for a in ajustes:
        dias = (base.fp >= a['desde']) & (base.fp <= a['hasta'])
        lineas = [meta['cat']['linea'].index(l) for l in (a['lineas'] or meta['cat']['linea'])]
        filas = np.isin(codes[:, 1], lineas)
        if a['tiendas']:
            filas &= np.isin(tienda_fila, a['tiendas'])
        if a.get('familias'):
            familias = [meta['cat']['familia'].index(f) for f in a['familias']]
            filas &= np.isin(codes[:, 2], familias)
        elif not a['tiendas'] and a['factor'] == 0:
            # Los modelos independientes pueden tener saldo aun restando todo el bottom.
            ceros[np.ix_(lineas, dias)] = True
        ix = np.ix_(filas, dias)
        antes = P[ix]
        nuevo = np.rint(antes * a['factor'])
        if not np.isfinite(nuevo).all() or (nuevo >= 2**63).any():
            raise ValueError('factor fuera de rango')
        P[ix] = nuevo
        q[ix] += antes - P[ix]
    # 6d: «Todas las tiendas» hasta niv.hasta, series del universo: restar lo quitado de cada modelo de línea y medium (mín. 0)
    niv = copy.deepcopy(meta['niv'])
    fin = niv.get('hasta', P.shape[1] - 1)
    en_univ = np.isin(codes[:, 0], niv['universo'])
    ceros[:, fin + 1:] = False
    q[~en_univ] = 0
    q[:, fin + 1:] = 0
    if q.any() or ceros.any():
        for tipo, unidades in (('línea', niv['lineas']), ('nodo', niv['nodos'])):
            for u in unidades:
                cols, c = ([1], [u['c']]) if tipo == 'línea' else ([1, 2, 3, 4], list(u['c']))
                resta = q[np.all(codes[:, cols] == c, axis=1)].sum(axis=0)
                cero = ceros[c[0]]
                if resta.any() or cero.any():
                    v = np.asarray(u['v'], dtype=np.int64)
                    v = np.maximum(v - resta[:len(v)], 0)
                    v[cero[:len(v)]] = 0
                    u['v'] = v.tolist()
    # ocultas (celda 6): tiendas sin pronóstico = las ocultas de la base, más proyectadas sin filas; menos las proyectadas con filas
    con_filas = {i['cod'] for i in res.resumen if i.get('visible')}
    ocultas = {cat_T[k] for k in meta['ocultas']}
    ocultas = {e for e in ocultas if cod_tienda(e) not in con_filas}
    ocultas |= {e for e in cat_T if cod_tienda(e) in proy_base - con_filas}
    # lo que deja de sumar por cierre y mes (5a L35-49): base (tal cual) + cierres nuevos (sin familias ocultas)
    cierres_tienda = [c for c in meta.get('cierres_tienda', [])]
    mes_fp = np.asarray(base.fp.strftime('%Y-%m'))
    vis = ~np.isin(codes[:, 2], meta.get('fam_ocultas', []))
    proy = res.resumen
    if ajustes:
        proy = copy.deepcopy(proy)
        for info in proy:
            if info['fuente'] != 'proyectada':
                continue
            filas = vis & (tienda_fila == info['cod'])
            for mes, detalle in info['meses'].items():
                u = P[np.ix_(filas, mes_fp == mes)].sum(axis=1) / 10
                detalle.update(proyectado_u=float(u.sum()), proyectado_s=float((u * ppu[filas]).sum()))
    for t, u in ultimo.items():
        if t in previos:
            continue
        f = np.flatnonzero((tienda_fila == t) & vis)
        etiqueta = next((e for e in cat_T if cod_tienda(e) == t), t)
        q_t = quitado[f] / 10
        cierres_tienda.append({'cod': etiqueta.split(' · ')[0], 'etiqueta': etiqueta, 'nombre': etiqueta.split(' · ', 1)[-1],
                               'ultimo': f'{u:%Y-%m-%d}', 'desde': f'{u + DIA:%Y-%m-%d}',
                               'nota': next((c.get('nota', '') for c in cierres if norm_codigo(c['codigo']) == t), ''),
                               'meses': {m: {'u': round(float(q_t[:, mes_fp == m].sum()), 1),
                                             's': round(float((q_t[:, mes_fp == m].sum(axis=1) * ppu[f]).sum()), 2)}
                                         for m in base.meses}})
    return {'codes': codes, 'p': P, 'ppu': ppu, 'cat_T': cat_T, 'niv': niv,
            'ocultas': sorted(k for k, e in enumerate(cat_T) if e in ocultas),
            'cierres_tienda': sorted(cierres_tienda, key=lambda c: c['ultimo']), 'proy': proy,
            'n_nuevas': len(filas_nuevas)}
