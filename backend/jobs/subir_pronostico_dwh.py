"""Sube el pronóstico bottom de la versión publicada a SIFRAH_DWH.dbo.FACT_UNIDADES_PROYECTADAS_DS (lógica en
app/reparto/subida_dwh.py; misma regla que la celda 8 de tablero/new/actualizar_tablero_bottom.ipynb).
Rango: desde hoy (fecha local del servidor) hasta el último día del pronóstico. Borra ese rango e inserta en UNA transacción;
después lee la tabla y compara filas y unidades por día.
Uso: python -I -X utf8 subir_pronostico_dwh.py [--vista-previa]   (variables del .env: SIFRAH_SQL_*, APP_DATOS opcional)
Sin --vista-previa ESCRIBE. Código de salida 0 solo si la tabla coincide con lo calculado (o, en vista previa, si los
controles pasan). La última línea es «RESUMEN_JSON {...}» (la lee el servidor para mostrar el resultado)."""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datos import formato                                      # noqa: E402
from app.reparto import subida_dwh as sd                           # noqa: E402
from app.reparto.rutas import carpeta_publicado                    # noqa: E402

MARCA = 'RESUMEN_JSON '


def motor_dwh():
    from sqlalchemy import create_engine
    from app.reparto import dwh
    return create_engine(dwh.get_engine().url, fast_executemany=True)


def main(argv=None, motor=None, hoy=None, raiz=None, tabla=sd.TABLA) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--vista-previa', action='store_true', help='solo calcula y compara; no escribe')
    x = ap.parse_args(argv)
    raiz = Path(raiz or carpeta_publicado())
    desde = hoy or dt.date.today()
    version = formato.leer_vigente(raiz)
    arrays, meta = formato.leer_version(raiz / version)
    print(f'Versión {version} · desde {desde.isoformat()} · {"VISTA PREVIA" if x.vista_previa else "ESCRIBE"}')
    motor = motor or motor_dwh()
    try:
        r = sd.ejecutar(motor, arrays, meta, desde, escribir=not x.vista_previa, tabla=tabla)
    except sd.Detenido as e:
        print(f'DETENIDO: {e}. No se escribió nada.', file=sys.stderr)
        return 2
    r['version'] = version
    ok = x.vista_previa or bool(r['coincide'])
    if not ok:
        print('NO_COINCIDE: la tabla no quedó igual a lo calculado.', file=sys.stderr)
    print(MARCA + json.dumps({k: r[k] for k in ('version', 'desde', 'hasta', 'dias', 'tiendas', 'filas', 'unidades',
                                                 'borradas', 'insertadas', 'coincide', 'tiendas_fuera', 'tiendas_nuevas')},
                             ensure_ascii=False))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
