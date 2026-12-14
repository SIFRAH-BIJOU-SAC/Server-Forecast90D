"""Días de venta que la forma «propia» (e-commerce: su venta 364 días antes, celda 3d L192-193 y L202-208) necesita y que
D.dr no trae (hoy: 01-02-2026, que alimenta el 31-01-2027). Escribe datos/base/propia_extra.json con la venta de esos días por
nodo, con la definición de SQL_VENTA (celda 3) y mapa_producto.csv (dwh.mapear_producto).

Uso: python -I -X utf8 extraer_propia_extra.py [crudo.csv]
  · sin argumento: consulta el DWH (variables SIFRAH_SQL_* del .env);
  · con crudo.csv: columnas de SQL_VENTA (fecha AAAAMMDD, tienda, Lr, Fr, Sr, Pr, unidades, soles), p. ej. la misma consulta
    corrida con el MCP de solo lectura.
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.reparto import dwh                                   # noqa: E402
from app.reparto.base import NODO, cargar_base                # noqa: E402
from app.reparto.rutas import carpeta_base                    # noqa: E402

DIA = pd.Timedelta(days=364)


def dias_faltantes(base, tienda='1'):
    """Días fp − 364 que D.dr no trae, solo de las tiendas con espejo «propia» en la base."""
    dr = pd.DatetimeIndex(base.meta['dr'])
    nec = base.fp - DIA
    return nec[~nec.isin(dr)]


def armar(crudo: pd.DataFrame, tienda='1', mapa=None) -> dict:
    d = dwh.mapear_producto(crudo[crudo.tienda.astype(int).astype(str) == tienda], mapa)
    d['fecha'] = pd.to_datetime(d.fecha.astype(str), format='%Y%m%d').dt.strftime('%Y-%m-%d')
    g = d.groupby(['fecha', *NODO], as_index=False).unidades.sum()
    return {f: [{**{k: r[k] for k in NODO}, 'u': float(r['unidades'])} for _, r in x.iterrows()] for f, x in g.groupby('fecha')}


def main(csv=None):
    base = cargar_base(carpeta_base())
    faltan = dias_faltantes(base)
    if csv:
        crudo = pd.read_csv(csv, dtype={'fecha': str}, keep_default_na=False)
    else:
        eng = dwh.get_engine()
        with eng.connect() as con:
            crudo = pd.concat([dwh.leer(con, dwh.SQL_VENTA, dwh._params(desde=f'{f:%Y%m%d}', hasta=f'{f:%Y%m%d}')) for f in faltan])
    crudo = crudo[crudo.fecha.astype(str).isin(set(faltan.strftime('%Y%m%d')))]
    out = {'origen': 'FACT_VENTAS con los filtros de SQL_VENTA (celda 3) y mapa_producto.csv; días que la forma «propia» '
                     '(364 días antes) necesita y D.dr no trae',
           'tiendas': {'1': armar(crudo)}}
    (carpeta_base() / 'propia_extra.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print('Días:', list(out['tiendas']['1']))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else None)
