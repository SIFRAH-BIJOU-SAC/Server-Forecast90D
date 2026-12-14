"""Arranque: arma una versión publicada desde un HTML del tablero (objeto `const D = {...}`), para desarrollar y probar
sin esperar a REPARTO. No toca el HTML.

Uso (desde dashboard/backend):
    python -m app.datos.arranque_html --html <ruta del HTML> --publicado <dashboard/datos/publicado> [--vigente]
Sale: la carpeta `publicado/html-<MD5[:8] del HTML>/` y, con --vigente, `publicado/VERSION` apuntando a ella.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

from . import formato

MARCA = 'const D = '


def leer_D(ruta_html) -> tuple:
    """Sale: (D, md5 del HTML). El objeto D ocupa una sola línea del HTML que empieza con 'const D = '."""
    datos = Path(ruta_html).read_bytes()
    md5 = hashlib.md5(datos).hexdigest().upper()
    texto = datos.decode('utf-8')
    i = texto.find(MARCA)
    if i < 0:
        raise ValueError('el HTML no trae const D')
    j = texto.find('\n', i)
    return json.loads(texto[i + len(MARCA):j].rstrip().rstrip(';')), md5


def armar(ruta_html, raiz_publicado, vigente: bool = False, ultimo_pronostico=None) -> Path:
    D, md5 = leer_D(ruta_html)
    arrays, meta = formato.desde_D(D)
    meta['actualizado_en'] = dt.datetime.now().isoformat(timespec='seconds')
    meta['ultimo_pronostico'] = ultimo_pronostico
    meta['origen'] = {'html_md5': md5}
    raiz = Path(raiz_publicado)
    raiz.mkdir(parents=True, exist_ok=True)
    carpeta = raiz / f'html-{md5[:8]}'
    if not carpeta.exists():
        formato.escribir_version(carpeta, arrays, meta)
    if vigente:
        formato.fijar_vigente(raiz, carpeta.name)
    return carpeta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--html', required=True)
    ap.add_argument('--publicado', required=True)
    ap.add_argument('--vigente', action='store_true')
    ap.add_argument('--ultimo-pronostico', default=None)
    a = ap.parse_args(argv)
    print(armar(a.html, a.publicado, a.vigente, a.ultimo_pronostico))


if __name__ == '__main__':
    main()
