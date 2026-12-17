"""Consultas al DWH (solo lectura), todas con SQLAlchemy text() y parámetros enlazados. Credenciales solo desde el .env.
Definiciones copiadas del cuaderno (celdas 1, 3, 4c y 3d): mismos filtros de documento, promociones, almacenes y producto.
El cruce de producto (MapProd de la celda 3 L24-32, con COLLATE Latin1_General_BIN) se hace en Python con mapa_producto.csv:
igualdad exacta sin espacios finales (SQL Server ignora los espacios finales al comparar)."""
import os
from pathlib import Path

import pandas as pd
from sqlalchemy import bindparam, text

TIPDOC_VENTA = (2, 4, 5)
TIPDOC_FACTURA_APARTE = (1,)
TIENDAS_EXCLUIR = (0, 3, 27, 28, 29, 9996, 9997, 9998)
PROMO_EXCLUIR = ('TITGRATU',)
PROMO_EXCLUIR_SI_CERO = ('SALE',)
TIPO_MOV_STOCK = 1
FAMILIA_JUNTAR = {('BISUTERIA', 'COLLAR'): 'COLLAR + ARETE'}


def ruta_mapa() -> Path:
    """mapa_producto.csv (copia sin cambios de tablero/new/mapa_producto.csv): APP_MAPA_PRODUCTO si está; si no,
    <APP_DATOS>/base/mapa_producto.csv y, si ahí no está, dashboard/datos/base/mapa_producto.csv."""
    from app.reparto.rutas import CARPETA_DASHBOARD, carpeta_base
    if os.environ.get('APP_MAPA_PRODUCTO'):
        return Path(os.environ['APP_MAPA_PRODUCTO'])
    ruta = carpeta_base() / 'mapa_producto.csv'
    return ruta if ruta.exists() else CARPETA_DASHBOARD / 'datos' / 'base' / 'mapa_producto.csv'


def cargar_sql_env() -> list:
    """Lee del .env (APP_ENV_ARCHIVO; si no está, el que busca python-dotenv) SOLO las claves SIFRAH_SQL_* y las pone en
    os.environ sin pisar las que ya estén (el entorno manda). El resto del archivo (p. ej. el secreto de Entra) no se carga.
    Devuelve las claves que agregó."""
    try:
        from dotenv import dotenv_values
    except ImportError:
        return []
    agregadas = []
    for k, v in dotenv_values(os.environ.get('APP_ENV_ARCHIVO') or None).items():
        if k.startswith('SIFRAH_SQL_') and v is not None and k not in os.environ:
            os.environ[k] = v
            agregadas.append(k)
    return agregadas


def get_engine():
    """Como la celda 2 del cuaderno, pero SIN valores por defecto de credenciales: si falta una variable, se detiene."""
    from urllib.parse import quote_plus
    from sqlalchemy import create_engine
    cargar_sql_env()
    faltan = [v for v in ('SIFRAH_SQL_SERVER', 'SIFRAH_SQL_DATABASE', 'SIFRAH_SQL_USER', 'SIFRAH_SQL_PASSWORD') if not os.getenv(v)]
    if faltan:
        raise RuntimeError(f'faltan variables en el .env: {faltan}')
    driver = os.getenv('SIFRAH_SQL_DRIVER', 'ODBC Driver 18 for SQL Server')
    odbc = (f"DRIVER={{{driver}}};SERVER={os.getenv('SIFRAH_SQL_SERVER')};DATABASE={os.getenv('SIFRAH_SQL_DATABASE')};"
            f"UID={os.getenv('SIFRAH_SQL_USER')};PWD={os.getenv('SIFRAH_SQL_PASSWORD')};TrustServerCertificate=yes;Encrypt=yes;")
    return create_engine('mssql+pyodbc:///?odbc_connect=' + quote_plus(odbc))


SQL_DIM = text("""SELECT Codigo_Tienda, Nombre_Tienda, Grupo_Tienda, CONVERT(char(10), Fecha_Apertura, 23) AS Fecha_Apertura,
       CONVERT(char(10), Fecha_Cierre, 23) AS Fecha_Cierre, Metros_Venta, Latitud, Longitud, Region_Prov, Departamento, Provincia
FROM SIFRAH_DWH.dbo.DIM_TIENDA WHERE Flag_Tipo = :flag""").bindparams(flag='TIENDA')

_FILTROS = """v.Id_tipdocventa IN :tipdoc
  AND v.Codigo_Tienda NOT IN :excluir
  AND ISNULL(v.Promo_Documento, '') NOT IN :promo_fuera
  AND NOT (ISNULL(v.Promo_Documento, '') IN :promo_cero AND v.Vta_Igv_Prod = 0)"""
_PRODUCTO = "p.Flag_Tipo_Producto = :flag_prod AND ISNULL(p.Tipo_Producto, '') = :tipo_prod"

SQL_VENTA = text(f"""SELECT v.Tiempo_Id AS fecha, v.Codigo_Tienda AS tienda,
       ISNULL(p.Nombre_Linea, '') AS Lr, ISNULL(p.Nombre_Familia, '') AS Fr, ISNULL(p.Nombre_SubFamilia, '') AS Sr,
       ISNULL(p.Personalidad, '') AS Pr,
       CAST(SUM(v.total_unid_vend_prod) AS float) AS unidades, CAST(SUM(v.Vta_Igv_Prod) AS float) AS soles
FROM SIFRAH_DWH.dbo.FACT_VENTAS v
JOIN SIFRAH_DWH.dbo.DIM_PRODUCTO p ON p.Codigo_Producto = v.Codigo_Producto
JOIN SIFRAH_DWH.dbo.DIM_TIENDA t ON t.Codigo_Tienda = v.Codigo_Tienda
WHERE v.Tiempo_Id BETWEEN :desde AND :hasta AND t.Flag_Tipo = :flag AND {_PRODUCTO}
  AND {_FILTROS}
GROUP BY v.Tiempo_Id, v.Codigo_Tienda, p.Nombre_Linea, p.Nombre_Familia, p.Nombre_SubFamilia, p.Personalidad""").bindparams(
    bindparam('tipdoc', expanding=True), bindparam('excluir', expanding=True), bindparam('promo_fuera', expanding=True),
    bindparam('promo_cero', expanding=True))

SQL_PRIMERA = text(f"""SELECT v.Codigo_Tienda AS tienda, MIN(v.Tiempo_Id) AS primera
FROM SIFRAH_DWH.dbo.FACT_VENTAS v
WHERE v.Codigo_Tienda IN :tiendas AND v.Tiempo_Id BETWEEN :desde AND :hasta AND {_FILTROS}
GROUP BY v.Codigo_Tienda""").bindparams(
    bindparam('tiendas', expanding=True), bindparam('tipdoc', expanding=True), bindparam('excluir', expanding=True),
    bindparam('promo_fuera', expanding=True), bindparam('promo_cero', expanding=True))

SQL_STOCK = text(f"""SELECT i.Fecha_Carga AS fecha, i.Codigo_Tienda AS tienda,
       ISNULL(p.Nombre_Linea, '') AS Lr, ISNULL(p.Nombre_Familia, '') AS Fr, ISNULL(p.Nombre_SubFamilia, '') AS Sr,
       ISNULL(p.Personalidad, '') AS Pr, CAST(SUM(i.Cantidad) AS float) AS stock
FROM SIFRAH_DWH.dbo.FACT_INVENTARIO i
JOIN SIFRAH_DWH.dbo.DIM_PRODUCTO p ON p.Codigo_Producto = i.Codigo_Producto
JOIN SIFRAH_DWH.dbo.DIM_TIENDA t ON t.Codigo_Tienda = i.Codigo_Tienda
WHERE i.Tipo_Mov = :tipo_mov AND i.Fecha_Carga BETWEEN :desde AND :hasta AND t.Flag_Tipo = :flag AND {_PRODUCTO}
  AND i.Codigo_Tienda NOT IN :excluir
GROUP BY i.Fecha_Carga, i.Codigo_Tienda, p.Nombre_Linea, p.Nombre_Familia, p.Nombre_SubFamilia, p.Personalidad""").bindparams(
    bindparam('excluir', expanding=True))


# Control de duplicados (E-17 c) sobre FACT_VENTAS crudo, días nuevos: filas idénticas en TODAS las columnas (carga repetida).
# No se usa documento × producto: un mismo producto aparece en varias líneas legítimas de un documento (MCP, 01..09-12-2026:
# 78 grupos documento × producto repetidos y 0 filas idénticas; 09-12: 15 y 0), y ese control detendría la tarea casi a diario.
_COLS_FV = ('Codigo_Empresa, Codigo_Tienda, Codigo_Empleado, Codigo_Cliente, Codigo_Producto, Codigo_Antiguedad, Tiempo_Id, '
            'Codigo_Promocion, Nro_Documento, Id_tipdocventa, Hora_Venta, Vta_SinIgv_Prod, Vta_Igv_Prod, total_unid_vend_prod, '
            'cost_vent_total_prod, marg_bru_total_prod, marg_bru_porc_prod, ppu_prod, cost_prom_unid_prod, vent_pre_list_sinigv_prod, '
            'vent_pre_list_prod, total_dscto_sinigv_prod, total_dscto_igv_prod, Promo_Documento, CouponNo, CouponCode, Dscto_Producto, '
            'Dscto_Documento, Codigo_Promocion_Documento, Id_Segmento')
SQL_DUPLICADOS = text(f"""SELECT COUNT(*) AS grupos, ISNULL(SUM(n - 1), 0) AS filas_de_mas
FROM (SELECT COUNT(*) AS n FROM SIFRAH_DWH.dbo.FACT_VENTAS v
      WHERE v.Tiempo_Id BETWEEN :desde AND :hasta AND v.Id_tipdocventa IN :tipdoc AND v.Codigo_Tienda NOT IN :excluir
      GROUP BY {', '.join('v.' + c.strip() for c in _COLS_FV.split(','))}
      HAVING COUNT(*) > 1) d""").bindparams(bindparam('tipdoc', expanding=True), bindparam('excluir', expanding=True))


def duplicados(con, desde, hasta) -> int:
    """Filas de más (copias idénticas) en FACT_VENTAS entre desde y hasta. 0 = sin duplicados."""
    d = leer(con, SQL_DUPLICADOS, dict(tipdoc=list(TIPDOC_VENTA), excluir=list(TIENDAS_EXCLUIR),
                                       desde=f'{pd.Timestamp(desde):%Y%m%d}', hasta=f'{pd.Timestamp(hasta):%Y%m%d}'))
    return int(d.filas_de_mas.iloc[0] or 0)


def _params(tipdoc=TIPDOC_VENTA, **extra):
    return dict(tipdoc=list(tipdoc), excluir=list(TIENDAS_EXCLUIR), promo_fuera=list(PROMO_EXCLUIR),
                promo_cero=list(PROMO_EXCLUIR_SI_CERO), flag='TIENDA', flag_prod='MERCADERIA', tipo_prod='ITEM', **extra)


def leer(con, sql, params):
    return pd.read_sql(sql, con, params=params)


def mapear_producto(df: pd.DataFrame, mapa: pd.DataFrame = None) -> pd.DataFrame:
    """Lr, Fr, Sr, Pr (crudos) → linea, familia, subfamilia, personalidad del modelo; sin fila en el mapa = no entra (JOIN de PM).
    COLLAR → COLLAR + ARETE (FAMILIA_JUNTAR, celda 3 L73-75)."""
    mapa = pd.read_csv(ruta_mapa(), keep_default_na=False) if mapa is None else mapa
    llave_m = ['Linea_Raw', 'Familia_Raw', 'SubFamilia_Raw', 'Personalidad_Raw']
    m = mapa.assign(**{c: mapa[c].astype(str).str.rstrip(' ') for c in llave_m}).drop_duplicates(llave_m)
    d = df.assign(**{c: df[c].astype(str).str.rstrip(' ') for c in ['Lr', 'Fr', 'Sr', 'Pr']})
    d = d.merge(m, left_on=['Lr', 'Fr', 'Sr', 'Pr'], right_on=llave_m, how='inner')
    d = d.rename(columns={'Linea_Modelo': 'linea', 'Familia_Modelo': 'familia', 'SubFamilia_Modelo': 'subfamilia',
                          'Personalidad_Modelo': 'personalidad'})
    for (l, f), nueva in FAMILIA_JUNTAR.items():
        d.loc[(d.linea == l) & (d.familia == f), 'familia'] = nueva
    return d


def venta(con, desde, hasta, mapa=None) -> pd.DataFrame:
    """Venta real diaria por tienda × nodo: unidades y soles (Vta_Igv_Prod), definición de la celda 3 (SQL_VENTA)."""
    d = leer(con, SQL_VENTA, _params(desde=f'{pd.Timestamp(desde):%Y%m%d}', hasta=f'{pd.Timestamp(hasta):%Y%m%d}'))
    d = mapear_producto(d, mapa)
    d['fecha'] = pd.to_datetime(d.fecha.astype(str), format='%Y%m%d')
    return d.groupby(['fecha', 'tienda', 'linea', 'familia', 'subfamilia', 'personalidad'], as_index=False)[['unidades', 'soles']].sum()


def stock(con, desde, hasta, mapa=None) -> pd.DataFrame:
    d = leer(con, SQL_STOCK, dict(tipo_mov=TIPO_MOV_STOCK, desde=f'{pd.Timestamp(desde):%Y%m%d}', hasta=f'{pd.Timestamp(hasta):%Y%m%d}',
                                  flag='TIENDA', flag_prod='MERCADERIA', tipo_prod='ITEM', excluir=list(TIENDAS_EXCLUIR)))
    d = mapear_producto(d, mapa)
    d['fecha'] = pd.to_datetime(d.fecha.astype(str).str[:10].str.replace('-', ''), format='%Y%m%d')
    return d.groupby(['fecha', 'tienda', 'linea', 'familia', 'subfamilia', 'personalidad'], as_index=False).stock.sum()


def primera_venta(con, tiendas, desde, hasta) -> dict:
    if not tiendas:
        return {}
    p = {k: v for k, v in _params().items() if k in ('tipdoc', 'excluir', 'promo_fuera', 'promo_cero')}
    d = leer(con, SQL_PRIMERA, dict(p, tiendas=[int(t) for t in tiendas], desde=f'{pd.Timestamp(desde):%Y%m%d}',
                                    hasta=f'{pd.Timestamp(hasta):%Y%m%d}'))
    return {str(int(r.tienda)): f"{pd.Timestamp(str(r.primera)):%Y-%m-%d}" for r in d.itertuples()}


def tiendas_dim(con) -> pd.DataFrame:
    return pd.read_sql(SQL_DIM, con)


def tiendas_nuevas(dim: pd.DataFrame, en_config, en_modelo) -> list:
    """Tiendas de DIM_TIENDA (Flag_Tipo = 'TIENDA', sin Fecha_Cierre) que no están en la configuración ni en el modelo:
    salen como «nueva, sin configurar» y no entran al pronóstico hasta que el admin les asigne monto y espejo."""
    conocidas = {str(c) for c in en_config} | {str(c) for c in en_modelo}
    d = dim[dim.Fecha_Cierre.isna()]
    d = d[~d.Codigo_Tienda.astype(int).astype(str).isin(conocidas) & ~d.Codigo_Tienda.astype(int).isin(TIENDAS_EXCLUIR)]
    return [{'codigo': str(int(r.Codigo_Tienda)), 'nombre': str(r.Nombre_Tienda).replace('SIFRAH ', '').strip(),
             'apertura_dwh': r.Fecha_Apertura, 'departamento': r.Departamento, 'provincia': r.Provincia,
             'formato': r.Grupo_Tienda} for r in d.itertuples()]
