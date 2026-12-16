"""Tablero descargable en un solo archivo HTML (decisión #107; desde el 13-12 se baja como .html, ya no en .zip).

- Plantilla: `plantilla_tablero.html` (esta carpeta) = el tablero del 10-12 (CP-12, MD5 10D0B521) con dos marcas,
  `__TITULO__` y `const D = __DATOS_TABLERO__;`, y un parche del JS: fin del modelo de línea / nodo por serie desde
  `D.niv.solo_bottom_desde` (mismo efecto que `Almacen.FIN_S`: desde la fecha, la línea y sus familias = suma de las
  series por tienda, en unidades y en soles con el precio de cada serie). Los datos del D que entran a HTML van escapados
  (`esc`). Se armó con un script de una sola vez; no se lee nada de checkpoints/ en producción.
- Al armar el archivo (`plantilla_lista`): sin comentarios en el JS propio, el CSS y el HTML (`minificar`); la librería
  de gráficos queda intacta (con sus avisos de licencia) y se agrega SheetJS xlsx 0.18.5 (`vendor/`, Apache-2.0) para que
  el botón «Descargar Excel» funcione sin conexión. El archivo no llama a ningún servidor.
- `armar_D(arrays, meta, solo_bottom)`: inversa de `formato.desde_D` (mismas claves que el `D` del HTML antiguo), sin las
  series ni los nodos de las familias ocultas (el tablero no los muestra en ninguna vista). Las series de las tiendas
  ocultas tampoco van: su venta real va sumada por producto, sin tienda (`D.aa`, solo para el año anterior, decisión
  #99 (2)), y su fila de la vista Tiendas, ya calculada (`D.tiendas_fuera`).
- `generar(carpeta_version, destino)`: escribe el HTML comprimido con gzip (`.html.gz`, nivel 9, atómico y determinista:
  mtime del encabezado = `actualizado_en` de la versión, nombre interno = `tablero_pronostico_<venta_hasta>.html`).
  La ruta lo sirve tal cual con `Content-Encoding: gzip` (viaja comprimido; el navegador guarda el .html ya
  descomprimido) o, si el cliente no acepta gzip, descomprimido por trozos.
- `obtener(raiz_publicado, version, meta)`: genera una vez por versión en `<APP_DATOS>/cache_tablero/` (borra los de
  otras versiones, los .zip de antes y los temporales de más de 1 h) y devuelve (ruta del .html.gz, ETag base, nombre
  de descarga `.html`).
"""
import calendar
import datetime as dt
import functools
import gzip
import hashlib
import json
import os
import threading
import time
from pathlib import Path

import numpy as np

from . import formato, minificar
from .almacen import fecha_aa, solo_bottom_desde, validar_solo_bottom

PLANTILLA = Path(__file__).with_name('plantilla_tablero.html')
INFORME = PLANTILLA.with_name('informe_anillo.json')
ESTILO_INFORME = INFORME.with_suffix('.css')
XLSX = Path(__file__).with_name('vendor') / 'xlsx-0.18.5.full.min.js'
LICENCIA_XLSX = ('/*! SheetJS xlsx 0.18.5 · Apache License 2.0 · http://www.apache.org/licenses/LICENSE-2.0 · '
                 '(C) 2013-present SheetJS */')
ARMADO = '11'                      # cambia si cambia la forma de armar el archivo (entra en la firma y en el ETag)
MARCA_D = 'const D = __DATOS_TABLERO__;'
MARCA_TITULO = '__TITULO__'
VIGENCIA_TMP = 3600                # s: temporales huérfanos más viejos que esto se borran al generar
_lock = threading.Lock()


def _lista(a: np.ndarray) -> list:
    """Lista plana; los float enteros van como int (archivo más chico; el valor es el mismo)."""
    a = np.asarray(a).ravel()
    if a.dtype.kind in 'iu':
        return a.tolist()
    return [int(x) if x.is_integer() else x for x in a.astype(np.float64).tolist()]


def titulo(meta: dict) -> str:
    m = meta.get('meses') or []
    periodo = f"{m[0]['t']} – {m[-1]['t']}".replace('-', ' ') if m else ''
    return f'Pronóstico de ventas · {periodo}' if periodo else 'Pronóstico de ventas'


def _sin_familias_ocultas(arrays: dict, meta: dict):
    """Quita las series y los nodos de las familias ocultas; reindexa el stock (`stk.i` = índice de serie)."""
    fo = set(int(x) for x in meta.get('fam_ocultas') or [])
    if not fo:
        return arrays, meta
    codes = np.asarray(arrays['codes'])
    queda = ~np.isin(codes[:, 2], list(fo))
    nuevo = np.full(codes.shape[0], -1, dtype=np.int64)
    nuevo[queda] = np.arange(int(queda.sum()))
    arrays = dict(arrays)
    for k in ('p', 'r', 'rs', 'rw', 'rws', 'codes', 'ppu'):
        arrays[k] = np.asarray(arrays[k])[queda]
    stk = meta['stk']
    fila_ok = [j for j, i in enumerate(stk['i']) if nuevo[int(i)] >= 0]
    arrays['stk_v'] = np.asarray(arrays['stk_v'])[fila_ok] if len(stk['i']) else arrays['stk_v']
    nodo_ok = [j for j, u in enumerate(meta['niv']['nodos']) if int(u['c'][1]) not in fo]
    arrays['niv_nodos_v'] = np.asarray(arrays['niv_nodos_v'])[nodo_ok]
    meta = dict(meta, stk=dict(stk, i=[int(nuevo[int(stk['i'][j])]) for j in fila_ok]),
                niv=dict(meta['niv'], nodos=[meta['niv']['nodos'][j] for j in nodo_ok]))
    return arrays, meta


def _sin_tiendas_ocultas(arrays: dict, meta: dict):
    """Quita las series de las tiendas fuera del pronóstico (`ocultas`) y su stock. Sale también:
    - `aa`: su venta real sumada por producto (línea × familia × subfamilia × personalidad), sin tienda, que el JS usa solo
      en el año anterior y solo sin tienda elegida (= `Almacen.en_aa` del dashboard, decisión #99 (2)). Filas en el orden
      de su primera serie; `orden[moneda][mes]` = orden de las filas en el detalle por tienda (el de su primera serie con
      venta el año anterior en ese mes, como `calculos.detalle_tienda`).
    - `tiendas_fuera`: por tienda oculta, lo que la vista Tiendas muestra (series, primera y última venta, últimos 30 días)."""
    oc = set(int(x) for x in meta.get('ocultas') or [])
    codes = np.asarray(arrays['codes'])
    es_oc = np.isin(codes[:, 0], list(oc)) if oc else np.zeros(codes.shape[0], bool)
    R, RS = np.asarray(arrays['r']), np.asarray(arrays['rs'], dtype=np.float64)
    RW, RWS = np.asarray(arrays['rw']), np.asarray(arrays['rws'], dtype=np.float64)
    nr = R.shape[1]
    i_dr = {d: j for j, d in enumerate(meta['dr'])}
    i_corte = i_dr.get(meta['corte'], nr - 1)
    w30 = slice(max(i_corte - 29, 0), i_corte + 1)
    fuera = []
    for k in sorted(oc):
        s = np.nonzero(codes[:, 0] == k)[0]
        if not len(s):
            continue
        pos = (R[s] > 0).any(0)
        fuera.append({'k': k, 'series': int(len(s)), 'prim': int(pos.argmax()) if pos.any() else None,
                      'ult': int(nr - 1 - pos[::-1].argmax()) if pos.any() else None,
                      'u30': _lista(R[s][:, w30].sum())[0], 's30': float(RS[s][:, w30].sum())})
    ix = np.nonzero(es_oc)[0]
    prod, prim, inv = np.unique(codes[ix, 1:], axis=0, return_index=True, return_inverse=True)
    inv = np.asarray(inv).ravel()
    rank = np.empty(len(prod), np.int64)                      # filas en el orden de su primera serie
    rank[np.argsort(prim, kind='stable')] = np.arange(len(prod))
    g = rank[inv]
    n = len(prod)
    suma = lambda M: np.add.reduceat(M[ix][np.argsort(g, kind='stable')], np.r_[0, np.cumsum(np.bincount(g, minlength=n))[:-1]],
                                     axis=0) if n else np.zeros((0, M.shape[1]))
    aa_codes = prod[np.argsort(rank)]
    orden = {}
    meses = [m['k'] for m in meta.get('meses') or []]
    for mon, M in (('u', R), ('s', RS)):
        orden[mon] = {}
        for mes in meses:
            ia = [i_dr[d] for d in _dias_aa(mes) if d in i_dr]
            activa = (M[ix][:, ia] != 0).any(1) if ia else np.zeros(len(ix), bool)
            primera = np.full(n, len(ix) + 1, np.int64)
            np.minimum.at(primera, g[activa], np.nonzero(activa)[0])
            orden[mon][mes] = np.lexsort((np.arange(n), primera)).tolist()
    aa = {'n': n, 'codes': _lista(aa_codes), 'r': _lista(suma(R)), 'rs': _lista(suma(RS)), 'rw': _lista(suma(RW)),
          'rws': _lista(suma(RWS)), 'orden': orden}
    if not len(ix):
        return arrays, meta, aa, fuera
    queda = ~es_oc
    nuevo = np.full(codes.shape[0], -1, dtype=np.int64)
    nuevo[queda] = np.arange(int(queda.sum()))
    arrays = dict(arrays)
    for k in ('p', 'r', 'rs', 'rw', 'rws', 'codes', 'ppu'):
        arrays[k] = np.asarray(arrays[k])[queda]
    stk = meta['stk']
    fila_ok = [j for j, i in enumerate(stk['i']) if nuevo[int(i)] >= 0]
    arrays['stk_v'] = np.asarray(arrays['stk_v'])[fila_ok] if len(stk['i']) else arrays['stk_v']
    t_ok = {t: f for t, f in (stk.get('t') or {}).items() if int(t) not in oc}
    meta = dict(meta, stk=dict(stk, i=[int(nuevo[int(stk['i'][j])]) for j in fila_ok], t=t_ok))
    return arrays, meta, aa, fuera


def _dias_aa(mes: str) -> list:
    """Días del año anterior de cada día del mes (misma regla que el tablero: `almacen.fecha_aa`)."""
    y, m = map(int, mes.split('-'))
    d = dt.date(y, m, 1)
    out = []
    while d.month == m:
        out.append(fecha_aa(d).isoformat())
        d += dt.timedelta(days=1)
    return out


def armar_D(arrays: dict, meta: dict, solo_bottom: dict = None) -> dict:
    """(arrays, meta) de una versión publicada → objeto D del tablero HTML."""
    sb = solo_bottom_desde(meta) if solo_bottom is None else solo_bottom
    arrays, meta = _sin_familias_ocultas(arrays, meta)
    arrays, meta, aa, fuera = _sin_tiendas_ocultas(arrays, meta)
    nb = int(arrays['codes'].shape[0])
    D = {k: meta[k] for k in formato.CLAVES_META if k not in ('niv', 'stk')}
    D.update(nb=nb, p=_lista(arrays['p']), r=_lista(arrays['r']), rs=_lista(arrays['rs']), rw=_lista(arrays['rw']),
             rws=_lista(arrays['rws']), codes=_lista(arrays['codes']), ppu=_lista(arrays['ppu']))
    niv = {k: v for k, v in meta['niv'].items() if k not in ('lineas', 'nodos')}
    niv['lineas'] = [dict(u, v=_lista(arrays['niv_lineas_v'][j])) for j, u in enumerate(meta['niv']['lineas'])]
    niv['nodos'] = [dict(u, v=_lista(arrays['niv_nodos_v'][j])) for j, u in enumerate(meta['niv']['nodos'])]
    validar_solo_bottom(sb, meta['cat']['linea'])
    niv['solo_bottom_desde'] = sb
    D['niv'] = niv
    D['stk'] = dict(meta['stk'], v=_lista(arrays['stk_v']))
    # tiendas con pronóstico del modelo o sin espejo: el JS usa estos campos como texto (vacío = «–»), como el dashboard
    D['proy'] = [dict(p, **{k: '' for k in ('apertura', 'apertura_fuente', 'espejo', 'espejo_nombre', 'criterio')
                            if p.get(k) is None}) for p in meta['proy'] or []]
    # claves del D antiguo que el JS lee o espera; el presupuesto escrito en el navegador no se usa (como en el dashboard)
    D.update(titulo=titulo(meta), nota='', claves={}, proy_editable=[])
    D.update(aa=aa, tiendas_fuera=fuera)              # tiendas fuera del pronóstico: sin series por tienda
    return D


def _json_script(D: dict) -> str:
    """JSON seguro dentro de <script>: sin «</», «<!--» ni separadores de línea de JS."""
    s = json.dumps(D, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    return (s.replace('</', '<\\/').replace('<!--', '<\\u0021--')
            .replace('\u2028', '\\u2028').replace('\u2029', '\\u2029'))


@functools.lru_cache(maxsize=2)
def _plantilla_armada(firma: str) -> str:
    texto = PLANTILLA.read_text(encoding='utf-8')
    if texto.count(MARCA_D) != 1 or texto.count(MARCA_TITULO) != 1:
        raise ValueError('la plantilla del tablero no tiene las marcas esperadas')
    texto = texto.replace('__ESTILO_INFORME__', ESTILO_INFORME.read_text(encoding='utf-8-sig'))
    texto = texto.replace('__INFORME_ANILLO__', _json_script(json.loads(INFORME.read_text(encoding='utf-8-sig'))))
    texto = minificar.html(texto, conservar=lambda contenido: MARCA_D not in contenido)
    xlsx = XLSX.read_text(encoding='utf-8')
    if '</script' in xlsx.lower() or '<script' in xlsx.lower():
        raise ValueError('la librería xlsx no se puede incrustar tal cual')
    i = texto.rindex('<script>', 0, texto.index(MARCA_D))
    return texto[:i] + f'<script>\n{LICENCIA_XLSX}\n{xlsx}\n</script>\n' + texto[i:]


def plantilla_lista() -> str:
    """Plantilla lista para recibir los datos: sin comentarios propios y con la librería xlsx adentro."""
    return _plantilla_armada(firma_plantilla())


def html_desde(D: dict, plantilla: str = None) -> str:
    plantilla = plantilla_lista() if plantilla is None else plantilla
    if plantilla.count(MARCA_D) != 1 or plantilla.count(MARCA_TITULO) != 1:
        raise ValueError('la plantilla del tablero no tiene las marcas esperadas')
    tit = D['titulo'].replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return plantilla.replace(MARCA_TITULO, tit).replace(MARCA_D, f'const D = {_json_script(D)};')


def firma_plantilla() -> str:
    h = hashlib.md5(ARMADO.encode())
    for f in (PLANTILLA, INFORME, ESTILO_INFORME, XLSX, Path(minificar.__file__)):
        h.update(f.read_bytes())
    return h.hexdigest().upper()[:8]


def nombre_html(meta: dict) -> str:
    vh = str(meta.get('venta_hasta') or meta.get('corte') or '')
    return f'tablero_pronostico_{vh}.html' if vh else 'tablero_pronostico.html'


def nombre_descarga(meta: dict) -> str:
    return nombre_html(meta)


def _fecha_gz(meta: dict) -> int:
    """mtime del encabezado gzip (s desde 1970), fijo por versión: `actualizado_en` leído como UTC; sin fecha válida,
    0 (= «sin fecha» en gzip). Así el mismo contenido da los mismos bytes en cualquier proceso."""
    try:
        t = dt.datetime.fromisoformat(str(meta.get('actualizado_en'))[:19])
        return calendar.timegm(t.timetuple()) if 1980 <= t.year < 2106 else 0
    except ValueError:
        return 0


def html_de_version(carpeta_version) -> tuple:
    """Sale: (texto del HTML, meta)."""
    arrays, meta = formato.leer_version(carpeta_version)
    return html_desde(armar_D(arrays, meta)), meta


def generar(carpeta_version, destino) -> Path:
    """Escribe el HTML comprimido con gzip (un solo miembro, nivel 9) de forma atómica y devuelve la ruta."""
    texto, meta = html_de_version(carpeta_version)
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(f'{destino.name}.tmp-{os.getpid()}-{threading.get_ident()}')
    try:
        with open(tmp, 'wb') as crudo:
            with gzip.GzipFile(filename=nombre_html(meta), mode='wb', compresslevel=9, fileobj=crudo,
                               mtime=_fecha_gz(meta)) as z:
                z.write(texto.encode('utf-8'))
        os.replace(tmp, destino)
    except PermissionError:          # Windows: otro proceso ya lo generó y lo está sirviendo (mismo contenido)
        tmp.unlink(missing_ok=True)
        if not destino.is_file():
            raise
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return destino


def _limpiar(cache: Path, ruta: Path, ahora: float = None):
    """Borra los archivos de otras versiones (y los .zip de antes del 13-12) y los temporales huérfanos de más de
    VIGENCIA_TMP segundos."""
    ahora = time.time() if ahora is None else ahora
    for viejo in cache.glob('tablero_*'):
        if viejo == ruta:
            continue
        try:
            if '.tmp-' in viejo.name:
                if ahora - viejo.stat().st_mtime > VIGENCIA_TMP:
                    viejo.unlink()
            else:
                viejo.unlink()
        except OSError:              # otro proceso lo está sirviendo o ya lo borró
            pass


def obtener(raiz_publicado, version: str, meta: dict, regenerar: bool = False):
    """Sale: (ruta del .html.gz, ETag base, nombre de descarga .html). Lo genera una sola vez por versión y plantilla.
    La ruta agrega al ETag la codificación con que lo sirve (gzip o sin comprimir)."""
    raiz_publicado = Path(raiz_publicado)
    firma = firma_plantilla()
    cache = raiz_publicado.parent / 'cache_tablero'
    ruta = cache / f'tablero_{version}_{firma}.html.gz'
    if regenerar or not ruta.is_file():
        with _lock:
            if regenerar or not ruta.is_file():
                generar(raiz_publicado / version, ruta)
                _limpiar(cache, ruta)
    return ruta, f'"tablero-{version}-{firma}"', nombre_descarga(meta)
