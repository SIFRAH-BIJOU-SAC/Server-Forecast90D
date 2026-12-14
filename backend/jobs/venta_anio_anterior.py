"""Control del año anterior (decisión #99 (2)): ¿la versión publicada trae la venta pasada de TODAS las tiendas que vendieron?

El año anterior del dashboard suma todas las series de la versión salvo las familias ocultas (`Almacen.en_aa`): las tiendas
del pronóstico y las que no están en él (ocultas: cerradas). Esa venta pasada ya viene en `r`/`rs` de la versión (la tarea
diaria no reescribe días anteriores a octubre 2026, y la venta pasada no se corrige: decisión #100), así que no hace falta un
insumo aparte. Este script lo comprueba contra el DWH, con la misma definición de venta que la tarea diaria
(`app.reparto.dwh`: filtros de documento, promociones, almacenes y producto; Vta_Igv_Prod; cruce MapProd), por
tienda × línea × familia × subfamilia × personalidad × mes calendario, en los días del año anterior que usa el dashboard.

Sale con código 1 si: (a) una tienda vendió en esos días y no tiene series en la versión (su año anterior se perdería), o
(b) las unidades de alguna serie × mes no cuadran. Los soles se informan (la versión redondea a S/ 1 por serie × día).
Solo lectura: no escribe nada. Uso: python -I -X utf8 venta_anio_anterior.py   (variables del .env: SIFRAH_SQL_*)
"""
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import bindparam, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datos import formato                                      # noqa: E402
from app.datos.almacen import fecha_aa                             # noqa: E402

NODO = ['linea', 'familia', 'subfamilia', 'personalidad']


def sql_ly_mes():
    from app.reparto import dwh
    return text(f"""SELECT v.Tiempo_Id / 100 AS mes, v.Codigo_Tienda AS tienda,
       ISNULL(p.Nombre_Linea, '') AS Lr, ISNULL(p.Nombre_Familia, '') AS Fr, ISNULL(p.Nombre_SubFamilia, '') AS Sr,
       ISNULL(p.Personalidad, '') AS Pr,
       CAST(SUM(v.total_unid_vend_prod) AS float) AS unidades, CAST(SUM(v.Vta_Igv_Prod) AS float) AS soles
FROM SIFRAH_DWH.dbo.FACT_VENTAS v
JOIN SIFRAH_DWH.dbo.DIM_PRODUCTO p ON p.Codigo_Producto = v.Codigo_Producto
JOIN SIFRAH_DWH.dbo.DIM_TIENDA t ON t.Codigo_Tienda = v.Codigo_Tienda
WHERE v.Tiempo_Id BETWEEN :desde AND :hasta AND t.Flag_Tipo = :flag AND {dwh._PRODUCTO}
  AND {dwh._FILTROS}
GROUP BY v.Tiempo_Id / 100, v.Codigo_Tienda, p.Nombre_Linea, p.Nombre_Familia, p.Nombre_SubFamilia, p.Personalidad""").bindparams(
        bindparam('tipdoc', expanding=True), bindparam('excluir', expanding=True), bindparam('promo_fuera', expanding=True),
        bindparam('promo_cero', expanding=True))


def ventana(meta) -> tuple:
    """Días del año anterior que usa el dashboard: de fecha_aa(cd0) a fecha_aa(último día de fp), dentro de dr."""
    d0 = fecha_aa(dt.date.fromisoformat(meta['cd0']))
    d1 = fecha_aa(dt.date.fromisoformat(meta['fp'][-1]))
    dias = [x for x in meta['dr'] if d0.isoformat() <= x <= d1.isoformat()]
    return dias[0], dias[-1]


def _cod(etiqueta: str) -> str:
    c = str(etiqueta).split(' · ')[0].strip()
    return str(int(c)) if c.isdigit() else c.upper()


def cuadre(arrays: dict, meta: dict, dwh_mapeado: pd.DataFrame, desde: str, hasta: str) -> pd.DataFrame:
    """dwh_mapeado: mes (AAAAMM), tienda, linea, familia, subfamilia, personalidad, unidades, soles (ya con MapProd).
    Sale: una fila por mes × grupo (en_pronostico | fuera_del_pronostico | familia_oculta | sin_serie) con u y S/ de la
    versión y del DWH."""
    cat, codes = meta['cat'], np.asarray(arrays['codes'])
    llave = pd.DataFrame({'tienda': [_cod(cat['T'][k]) for k in codes[:, 0]],
                          **{a: np.array(cat[a], dtype=object)[codes[:, j + 1]] for j, a in enumerate(NODO)}})
    oc_t = np.isin(codes[:, 0], meta['ocultas'] or [])
    oc_f = np.isin(codes[:, 2], meta['fam_ocultas'] or [])
    llave['grupo'] = np.where(oc_f, 'familia_oculta', np.where(oc_t, 'fuera_del_pronostico', 'en_pronostico'))
    dr = pd.to_datetime(meta['dr'])
    en = (dr >= pd.Timestamp(desde)) & (dr <= pd.Timestamp(hasta))
    mes_dr = dr.year * 100 + dr.month
    partes = []
    for mes in sorted(set(mes_dr[en])):
        sel = np.asarray(en & (mes_dr == mes))
        partes.append(llave.assign(mes=mes, u_version=np.asarray(arrays['r'])[:, sel].sum(1),
                                   s_version=np.asarray(arrays['rs'])[:, sel].sum(1)))
    base = pd.concat(partes)
    d = dwh_mapeado.assign(tienda=dwh_mapeado.tienda.astype(str).map(_cod), mes=dwh_mapeado.mes.astype(int))
    d = d.groupby(['mes', 'tienda', *NODO], as_index=False)[['unidades', 'soles']].sum()
    x = base.merge(d, on=['mes', 'tienda', *NODO], how='outer')
    x['grupo'] = x.grupo.fillna('sin_serie')
    return x.fillna({'u_version': 0, 's_version': 0, 'unidades': 0, 'soles': 0}).rename(
        columns={'unidades': 'u_dwh', 'soles': 's_dwh'})


def evaluar(x: pd.DataFrame) -> list:
    """Problemas que hacen fallar el control (lista vacía = cuadra)."""
    malos = []
    ss = x[(x.grupo == 'sin_serie') & ((x.u_dwh != 0) | (x.s_dwh != 0))]
    if len(ss):
        malos.append(f'tiendas con venta del año anterior sin series en la versión: {sorted(ss.tienda.unique())}')
    du = x[(x.grupo != 'sin_serie') & ((x.u_version - x.u_dwh).abs() > 1e-9)]
    if len(du):
        malos.append(f'{len(du)} series × mes con unidades distintas (p. ej. {du.iloc[0].to_dict()})')
    return malos


def main():
    from app.reparto import dwh
    from app.reparto.rutas import carpeta_publicado
    raiz = Path(carpeta_publicado())
    arrays, meta = formato.leer_version(raiz / formato.leer_vigente(raiz))
    desde, hasta = ventana(meta)
    with dwh.get_engine().connect() as con:
        crudo = dwh.leer(con, sql_ly_mes(), dwh._params(desde=desde.replace('-', ''), hasta=hasta.replace('-', '')))
    x = cuadre(arrays, meta, dwh.mapear_producto(crudo), desde, hasta)
    print(f'año anterior {desde} a {hasta}, versión {meta.get("version")}')
    print(x.groupby(['mes', 'grupo'])[['u_version', 'u_dwh', 's_version', 's_dwh']].sum().round(2).to_string())
    malos = evaluar(x)
    for m in malos:
        print('NO CUADRA:', m)
    return 1 if malos else 0


if __name__ == '__main__':
    sys.exit(main())
