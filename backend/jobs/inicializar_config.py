"""Carga inicial de la configuración de tiendas en datos/app.sqlite (solo si tiendas_config está vacía) y primera publicación.
Uso: python -I -X utf8 inicializar_config.py [--sin-publicar]
Entra: presupuesto_tiendas.csv y objetivo_cadena.csv de CP-12 (candidato) y tablero/new/cierres_tiendas.csv; datos/base/."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.reparto import carga_inicial as ci             # noqa: E402
from app.reparto import config as cfgdb                 # noqa: E402
from app.reparto import servicio                        # noqa: E402
from app.reparto.publicar import recalcular_y_publicar  # noqa: E402

RAIZ = Path(__file__).resolve().parents[3]
CAND = RAIZ / 'checkpoints/CP-12_aperturas_y_panel_2026-12-10/candidato'


def main(publicar=True):
    b = servicio.base()
    tiendas = ci.con_nombres_del_catalogo(
        ci.con_espejos_de_la_base(ci.leer_presupuesto(CAND / 'presupuesto_tiendas.csv', b.meses), b.meta), b.meta)
    objetivo = ci.leer_objetivo(CAND / 'objetivo_cadena.csv')
    assert {m: objetivo[m] for m in b.meses} == b.meta['proy_info']['objetivo'], 'objetivo_cadena.csv ≠ objetivo del tablero base'
    cierres = ci.leer_cierres(RAIZ / 'tablero/new/cierres_tiendas.csv')
    con = servicio.conexion()
    try:
        cargada = cfgdb.cargar_si_vacia(con, tiendas, cierres)
        tiendas, cierres = cfgdb.leer_tiendas(con), cfgdb.leer_cierres(con)
    finally:
        con.close()
    print(f'Configuración {"cargada" if cargada else "ya existía"}: {len(tiendas)} tiendas, {len(cierres)} cierres')
    if publicar:
        v, _ = recalcular_y_publicar(b, tiendas, cierres)
        print('Versión publicada:', v)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--sin-publicar', action='store_true')
    main(not ap.parse_args().sin_publicar)
