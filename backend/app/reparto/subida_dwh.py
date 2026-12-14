"""Subida del pronóstico bottom (tienda × línea × familia × subfamilia × personalidad, por día) de la versión publicada a
SIFRAH_DWH.dbo.FACT_UNIDADES_PROYECTADAS_DS. Misma regla que la celda 8 de tablero/new/actualizar_tablero_bottom.ipynb:
- tiendas: todas las que tienen código numérico del DWH y no están ocultas (modelo + proyectadas con código; las N-xx sin código
  no van, Codigo_Tienda es int). Decisión del 14-12 («a»). Las familias ocultas del tablero sí van (se informan aparte);
- unidades = p/10 redondeadas (0.5 sube; negativos → 0), con ceros;
- rango: desde `desde` (hoy, fecha local del servidor) hasta el último día del pronóstico (`fp`);
- DELETE del rango + INSERT por lotes en UNA transacción; después se lee la tabla y se compara filas y unidades por día.
Controles que detienen (Detenido, sin escribir): sin días desde `desde`, pronósticos vacíos, nombres vacíos o de más de 150
caracteres, llave repetida, y tiendas que la tabla tiene en el rango y que esta subida no vuelve a subir."""
import datetime as dt

import numpy as np
import pandas as pd
from sqlalchemy import text

TABLA = 'SIFRAH_DWH.dbo.FACT_UNIDADES_PROYECTADAS_DS'
COLS = ['Tiempo_Id', 'Codigo_Tienda', 'Nombre_Linea', 'Nombre_SubFamilia', 'Nombre_Personalidad', 'Nombre_Familia',
        'UND_PROYECTADAS']
LLAVE = COLS[:6]
NOMBRES = COLS[2:6]
LOTE = 5000
MAX_NOMBRE = 150


class Detenido(ValueError):
    """Un control no pasó: no se escribe nada."""


def _iso(tiempo_id: int) -> str:
    s = str(int(tiempo_id))
    return f'{s[:4]}-{s[4:6]}-{s[6:]}'


def armar(arrays: dict, meta: dict, desde: dt.date):
    """Sale: (df con COLS + valor + fam_oculta, resumen). Detenido si un control no pasa."""
    cat, codes, p = meta['cat'], np.asarray(arrays['codes']), np.asarray(arrays['p'])
    fp = [dt.date.fromisoformat(f) for f in meta['fp']]
    cols = [j for j, f in enumerate(fp) if f >= desde]
    if not cols:
        raise Detenido(f'el pronóstico termina el {fp[-1].isoformat() if fp else "–"}: no hay días desde {desde.isoformat()}')
    ocultas = {int(x) for x in (meta.get('ocultas') or [])}
    cod_T = [str(e).split(' · ')[0].strip() for e in cat['T']]
    tiendas = [i for i, c in enumerate(cod_T) if c.isdigit() and i not in ocultas]
    filas = np.isin(codes[:, 0], tiendas)
    sub = codes[filas]
    n = len(cols)
    df = pd.DataFrame({
        'Tiempo_Id': np.tile(np.array([int(fp[j].strftime('%Y%m%d')) for j in cols], dtype=np.int64), len(sub)),
        'Codigo_Tienda': np.repeat(np.array([int(cod_T[t]) for t in sub[:, 0]], dtype=np.int64), n),
        'Nombre_Linea': np.repeat(np.array([cat['linea'][k] for k in sub[:, 1]], dtype=object), n),
        'Nombre_SubFamilia': np.repeat(np.array([cat['subfamilia'][k] for k in sub[:, 3]], dtype=object), n),
        'Nombre_Personalidad': np.repeat(np.array([cat['personalidad'][k] for k in sub[:, 4]], dtype=object), n),
        'Nombre_Familia': np.repeat(np.array([cat['familia'][k] for k in sub[:, 2]], dtype=object), n),
        'valor': (p[filas][:, cols] / 10.0).ravel(),
        'fam_oculta': np.repeat(np.isin(sub[:, 2], list(meta.get('fam_ocultas') or [])), n),
    })
    if df.empty:
        raise Detenido('no hay tiendas con código para subir')
    if not df.valor.notna().all():
        raise Detenido('hay pronósticos vacíos')
    df['UND_PROYECTADAS'] = np.floor(df.valor.clip(lower=0) + 0.5).astype(np.int64)
    nombres = df[NOMBRES].astype(str)
    if not (nombres.apply(lambda s: s.str.strip()) != '').all().all():
        raise Detenido('hay nombres vacíos')
    if nombres.apply(lambda s: s.str.len()).max().max() > MAX_NOMBRE:
        raise Detenido(f'hay nombres de más de {MAX_NOMBRE} caracteres')
    if df.duplicated(LLAVE).any():
        raise Detenido('filas repetidas (día × tienda × producto)')
    df = df.sort_values(LLAVE).reset_index(drop=True)
    return df, resumen(df)


def resumen(df: pd.DataFrame) -> dict:
    a, b = int(df.Tiempo_Id.min()), int(df.Tiempo_Id.max())
    oc = df[df.fam_oculta]
    return {'desde': _iso(a), 'hasta': _iso(b), 'dias': int(df.Tiempo_Id.nunique()), 'tiendas': int(df.Codigo_Tienda.nunique()),
            'filas': int(len(df)), 'unidades': int(df.UND_PROYECTADAS.sum()),
            'por_linea': [{'linea': str(k), 'unidades': int(v)}
                          for k, v in df.groupby('Nombre_Linea').UND_PROYECTADAS.sum().sort_index().items()],
            'familias_ocultas': {'filas': int(len(oc)), 'unidades': int(oc.UND_PROYECTADAS.sum()),
                                 'familias': sorted(str(x) for x in oc.Nombre_Familia.unique())}}


def por_dia(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby('Tiempo_Id').agg(filas=('UND_PROYECTADAS', 'size'), unidades=('UND_PROYECTADAS', 'sum'))


def leer_tabla(motor, a: int, b: int, tabla: str = TABLA):
    """Sale: (DataFrame filas/unidades por Tiempo_Id, conjunto de tiendas) de la tabla en el rango [a, b]."""
    with motor.connect() as con:
        dias = pd.read_sql(text(f'SELECT Tiempo_Id, COUNT(*) AS filas, SUM(UND_PROYECTADAS) AS unidades FROM {tabla} '
                                'WHERE Tiempo_Id BETWEEN :a AND :b GROUP BY Tiempo_Id'), con, params={'a': a, 'b': b})
        tiendas = pd.read_sql(text(f'SELECT DISTINCT Codigo_Tienda FROM {tabla} WHERE Tiempo_Id BETWEEN :a AND :b'),
                              con, params={'a': a, 'b': b})
    dias['Tiempo_Id'] = dias.Tiempo_Id.astype(np.int64)
    return dias.set_index('Tiempo_Id'), {int(x) for x in tiendas.Codigo_Tienda}


def comparar(esperado: pd.DataFrame, tabla: pd.DataFrame) -> pd.DataFrame:
    c = esperado.merge(tabla, left_index=True, right_index=True, how='outer', suffixes=('', '_tabla')).fillna(0).astype(np.int64)
    c['igual'] = (c.filas == c.filas_tabla) & (c.unidades == c.unidades_tabla)
    return c


def subir(motor, df: pd.DataFrame, a: int, b: int, tabla: str = TABLA, lote: int = LOTE):
    """Borra el rango [a, b] e inserta df[COLS] en UNA transacción (si algo falla, no queda nada cambiado).
    Sale: (filas borradas, filas insertadas)."""
    reg = [{c: (int(v) if c in ('Tiempo_Id', 'Codigo_Tienda', 'UND_PROYECTADAS') else str(v)) for c, v in zip(COLS, r)}
           for r in df[COLS].itertuples(index=False, name=None)]
    ins = text(f'INSERT INTO {tabla} ({", ".join(COLS)}) VALUES ({", ".join(":" + c for c in COLS)})')
    with motor.begin() as con:
        borradas = con.execute(text(f'DELETE FROM {tabla} WHERE Tiempo_Id BETWEEN :a AND :b'), {'a': a, 'b': b}).rowcount
        for i in range(0, len(reg), lote):
            con.execute(ins, reg[i:i + lote])
    return int(borradas or 0), len(reg)


def ejecutar(motor, arrays, meta, desde: dt.date, escribir: bool, tabla: str = TABLA, lote: int = LOTE, imprimir=print):
    """Flujo completo (lo usa el job). Sale: resumen con borradas, insertadas y coincide (None en vista previa).
    Detenido si un control no pasa o si la tabla tiene en el rango tiendas que esta subida no vuelve a subir."""
    df, r = armar(arrays, meta, desde)
    a, b = int(df.Tiempo_Id.min()), int(df.Tiempo_Id.max())
    imprimir(f'Rango {r["desde"]} → {r["hasta"]} ({r["dias"]} días) · {r["tiendas"]} tiendas · {r["filas"]:,} filas · '
             f'{r["unidades"]:,} u (sin redondear {df.valor.clip(lower=0).sum():,.0f})')
    fo = r['familias_ocultas']
    imprimir(f'Familias ocultas del tablero dentro de la subida: {fo["filas"]:,} filas, {fo["unidades"]:,} u {fo["familias"]}')
    imprimir('Unidades por línea:')
    for x in r['por_linea']:
        imprimir(f'  {x["linea"]}: {x["unidades"]:,}')
    esperado = por_dia(df)
    antes, t_tabla = leer_tabla(motor, a, b, tabla)
    nuestras = {int(x) for x in df.Codigo_Tienda.unique()}
    r['tiendas_fuera'] = sorted(t_tabla - nuestras)
    r['tiendas_nuevas'] = sorted(nuestras - t_tabla)
    r['tabla_antes'] = {'dias': int(len(antes)), 'filas': int(antes.filas.sum()), 'unidades': int(antes.unidades.sum()),
                        'tiendas': len(t_tabla)}
    imprimir(f'Tabla hoy en ese rango: {len(antes)} días, {int(antes.filas.sum()):,} filas, {int(antes.unidades.sum()):,} u, '
             f'{len(t_tabla)} tiendas')
    imprimir(f'Tiendas en la tabla que NO se vuelven a subir: {r["tiendas_fuera"]}')
    imprimir(f'Tiendas nuevas que la tabla no tenía: {r["tiendas_nuevas"]}')
    imprimir('Comparación por día (calculado vs tabla antes de subir):')
    imprimir(comparar(esperado, antes).to_string())
    r.update(borradas=None, insertadas=None, coincide=None)
    if r['tiendas_fuera']:
        raise Detenido(f'la tabla tiene tiendas que se borrarían sin volver a subirse: {r["tiendas_fuera"]}')
    if not escribir:
        imprimir('VISTA PREVIA: no se escribió nada.')
        return r
    r['borradas'], r['insertadas'] = subir(motor, df, a, b, tabla, lote)
    despues, _ = leer_tabla(motor, a, b, tabla)
    c2 = comparar(esperado, despues)
    r['coincide'] = bool(c2.igual.all())
    imprimir('Comparación por día (calculado vs tabla después de subir):')
    imprimir(c2.to_string())
    imprimir(f'ESCRITO: {r["borradas"]:,} filas borradas, {r["insertadas"]:,} insertadas. '
             f'Tabla = calculado día por día: {r["coincide"]}')
    return r


# ── vista previa local (sin tocar la base) para el admin; una por versión y día en cada proceso ──
_previas = {}


def vista_previa(raiz, desde: dt.date) -> dict:
    """Resumen de lo que se subiría con la versión vigente: {version, desde, hasta, dias, tiendas, filas, unidades,
    por_linea, familias_ocultas} o {version, error} si un control no pasa o no hay versión publicada."""
    from pathlib import Path
    from app.datos import formato
    raiz = Path(raiz)
    try:
        version = formato.leer_vigente(raiz)
    except (FileNotFoundError, OSError):
        return {'version': None, 'error': 'Aún no hay un pronóstico publicado.'}
    clave = (str(raiz), version, desde.isoformat())
    if clave not in _previas:
        try:
            arrays, meta = formato.leer_version(raiz / version)
            _, r = armar(arrays, meta, desde)
        except Detenido as e:
            return {'version': version, 'error': f'El pronóstico no pasó los controles: {e}.'}
        except (FileNotFoundError, OSError, ValueError, KeyError):
            return {'version': version, 'error': 'No se pudo leer el pronóstico publicado.'}
        _previas.clear()
        _previas[clave] = {'version': version, **r}
    return _previas[clave]
