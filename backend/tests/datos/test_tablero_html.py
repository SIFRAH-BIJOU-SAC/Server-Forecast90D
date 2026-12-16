"""Tablero descargable en un HTML (decisión #107): D reconstruido, JS del archivo en node, ruta /api/descarga/tablero.

- Sintético: esperado de negocio a mano (no usa calculos) para D y para lo que muestra el JS (línea × día, u y S/), con la
  regla «solo suma bottom desde una fecha», una familia oculta y un nombre con «</script>».
- Paridad real: copia de una versión publicada real (PARIDAD_PUBLICADO = carpeta de la versión; si no existe, se omite):
  lo que muestra el JS del HTML generado por línea × día = calculos.pron_vista / real_vista del dashboard.
- Ruta: adjunto .html, gzip una sola vez (o plano si el cliente no acepta gzip), nombre, CSP, ETag fuerte por
  codificación, 304, bitácora, 400 con parámetros, 401 sin sesión, caché por versión.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parents[1]))
REAL = Path(os.environ.get('PARIDAD_PUBLICADO') or
            r'C:\Users\acastro\AppData\Local\Temp\claude\adb8dc95199bdb5f\d24ab9c3-5f5d-4ddc-a086-fe6ef714623d'
            r'\scratchpad\demo\dash\datos\publicado\20261212T183336-02e65f')
FP = ['2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11']


def _version(raiz, nombre, fam_ocultas=(), solo='BISUTERIA'):
    from app.datos import formato
    u = [4, 6, 2, 3, 1]
    r = np.array([[1], [0], [0], [2], [0]])
    arrays = {'p': np.array([[x * 10] * 4 for x in u]), 'r': r, 'rs': r * 10.0, 'rw': r, 'rws': r * 10.0,
              'codes': np.array([[0, 0, 0, 0, 0], [1, 0, 0, 0, 0], [0, 0, 1, 0, 1], [0, 1, 2, 0, 1], [1, 1, 2, 0, 1]]),
              'ppu': np.array([10.0, 20.0, 5.0, 50.0, 50.0]),
              'niv_lineas_v': np.array([[300] * 4, [70] * 4]),
              'niv_nodos_v': np.array([[150] * 4, [50] * 4, [90] * 4]), 'stk_v': np.zeros((0, 0))}
    niv = {'universo': [0, 1], 'hasta': 3, 'solo_suma': [], 'con_bottom': [],
           'lineas': [{'c': 0, 'ppu': 8.0, 'txt': 'x'}, {'c': 1, 'ppu': 40.0, 'txt': 'x'}],
           'nodos': [{'c': [0, 0, 0, 0], 'ppu': 12.0, 'txt': 'x'}, {'c': [0, 1, 0, 1], 'ppu': 6.0, 'txt': 'x'},
                     {'c': [1, 2, 0, 1], 'ppu': 45.0, 'txt': 'x'}],
           'solo_bottom_desde': {solo: '2026-12-10'} if solo else {}}
    meta = {'corte': '2026-12-07', 'venta_hasta': '2026-12-07', 'fp': FP, 'dr': ['2026-12-07'], 'wk': ['s0', 's1'],
            'nwr': 1, 'fpw': [1, 1, 1, 1], 'cd0': '2026-12-07', 'meses': [{'k': '2026-12', 't': 'dic-2026'}],
            'cat': {'T': ['010 · TIENDA UNO', '020 · TIENDA </script> DOS'], 'linea': ['BISUTERIA', 'CARTERAS'],
                    'familia': ['COLLAR', 'ARETE', 'MOCHILA'], 'subfamilia': ['DAMAS'], 'personalidad': ['PREMIUM', 'MODA']},
            'ev': {}, 'proy': [], 'proy_info': {}, 'cierres_tienda': [], 'ocultas': [], 'fam_ocultas': list(fam_ocultas),
            'tiendas': [], 'entrena_hasta': '2026-12-01', 'stk': {'d': [], 'i': [], 't': {}, 'por_tienda': True}, 'niv': niv}
    formato.escribir_version(raiz / nombre, arrays, meta)
    formato.fijar_vigente(raiz, nombre)
    return arrays, meta


FRONT = AQUI.parents[2] / 'frontend'


def _bloques_script(html: str) -> list:
    import re
    return re.findall(r'<script\b[^>]*>(.*?)</script>', html, re.S)


def _sin_textos_internos(html: str):
    """Lo que viaja en el archivo: sin nombres de personas, «supuesto», rutas locales ni comentarios propios (con IDs).
    Las librerías de terceros (gráficos y xlsx) solo traen sus avisos de licencia."""
    import re
    assert 'Armando' not in html and 'acastro' not in html.lower()
    assert not re.search(r'(?i)\bsupuestos?\b', html)
    assert not re.search(r'\b[A-Za-z]:\\\\?[A-Za-z]', html) and '/Users/' not in html and '/home/' not in html
    bloques = _bloques_script(html)
    app = [b for b in bloques if 'const D = ' in b]
    libs = [b for b in bloques if 'const D = ' not in b]
    assert len(app) == 1 and len(libs) == 2
    assert libs[1].lstrip().startswith('/*! SheetJS xlsx 0.18.5 · Apache License 2.0')
    fuera = re.sub(r'<script\b[^>]*>.*?</script>', '', html, flags=re.S)
    assert '<!--' not in fuera and '/*' not in fuera            # HTML y CSS sin comentarios
    # JS propio: sin comentarios (el árbol de oxc los cuenta si está instalado; si no, búsqueda de IDs en «//»)
    ids = re.compile(r'#\d+|\b[A-Z]-\d+|\b[A-Z]{1,3}-[A-Z]?\d+|(?i:celda \d|cuaderno|armando)')
    for linea in app[0].split('\n'):
        if linea.startswith('const D = '):
            continue
        m = re.search(r'(?<![:"\'\\])//(.*)$', linea)
        assert not (m and ids.search(m.group(1))), linea[:160]
    # comentarios de las librerías: solo avisos de licencia
    for lib in libs:
        for c in re.findall(r'/\*.*?\*/', lib, re.S):
            assert re.search(r'(?i)licen|copyright|\(c\)', c), c[:200]


def _nombre_en_gz(crudo: bytes) -> str:
    """Nombre guardado en el encabezado gzip (FNAME), leído a mano (RFC 1952): 1f 8b, CM=8, FLG con FNAME (0x08)."""
    assert crudo[:3] == b'\x1f\x8b\x08' and crudo[3] & 0x08, crudo[:4]
    fin = crudo.index(b'\x00', 10)
    return crudo[10:fin].decode('latin-1')


def _html_del_gz(gz: Path, tmp: Path) -> Path:
    """El .html.gz del caché: un solo miembro gzip con el HTML. Lo deja en tmp y devuelve su ruta."""
    import gzip
    crudo = gz.read_bytes()
    nombre = _nombre_en_gz(crudo)
    assert nombre.startswith('tablero_pronostico') and nombre.endswith('.html'), nombre
    sal = tmp / f'{gz.name}__{nombre}'
    sal.write_bytes(gzip.decompress(crudo))
    return sal


def _correr_js(html: Path, tmp: Path) -> dict:
    if html.suffix == '.gz':
        html = _html_del_gz(html, tmp)
    sal = tmp / f'{html.stem}_js.json'
    subprocess.run(['node', '--max-old-space-size=8192', str(AQUI / 'tablero_js.js'), str(html), str(sal)], check=True)
    return json.loads(sal.read_text(encoding='utf-8'))


@pytest.fixture()
def datos(tmp_path, monkeypatch):
    from app.datos import almacen
    monkeypatch.setenv('APP_DATOS', str(tmp_path))
    almacen.reiniciar()
    yield tmp_path / 'publicado'
    almacen.reiniciar()


def test_D_sintetico(datos):
    from app.datos import formato, tablero_html as t
    arrays, meta = _version(datos, 'v1')
    D = t.armar_D(*formato.leer_version(datos / 'v1'))
    assert D['nb'] == 5 and D['p'] == [40] * 4 + [60] * 4 + [20] * 4 + [30] * 4 + [10] * 4
    assert D['r'] == [1, 0, 0, 2, 0] and D['rs'] == [10, 0, 0, 20, 0] and D['rws'] == [10, 0, 0, 20, 0]
    assert D['codes'][5:10] == [1, 0, 0, 0, 0] and D['ppu'] == [10, 20, 5, 50, 50]
    assert [u['v'] for u in D['niv']['lineas']] == [[300] * 4, [70] * 4] and D['niv']['nodos'][2]['v'] == [90] * 4
    assert D['niv']['solo_bottom_desde'] == {'BISUTERIA': '2026-12-10'} and D['stk']['v'] == []
    assert D['proy_editable'] == [] and D['titulo'] == 'Pronóstico de ventas · dic 2026 – dic 2026'
    # ida y vuelta con la conversión del HTML antiguo
    a2, m2 = formato.desde_D(D)
    for k in formato.ARRAYS:
        assert np.array_equal(np.asarray(a2[k], dtype=np.float64), np.asarray(arrays[k], dtype=np.float64)), k
    assert all(m2[k] == meta[k] for k in formato.CLAVES_META)
    html = t.html_desde(D)
    # plantilla + 1 bloque <script> (la librería xlsx); los datos no abren ni cierran etiquetas
    assert html.count('</script>') == t.PLANTILLA.read_text(encoding='utf-8').count('</script>') + 1
    assert '__DATOS_TABLERO__' not in html and '<title>Pronóstico de ventas · dic 2026 – dic 2026</title>' in html


@pytest.mark.parametrize('fam_ocultas', [(), (1,)])
def test_js_sintetico_esperado_a_mano(datos, tmp_path, fam_ocultas):
    """Bisutería: modelo de línea (30 u, PPU 8) hasta el 09-12; desde el 10-12, Σ series (4 + 6 + 2 u; S/ 40 + 120 + 10).
    Con la familia ARETE oculta, la serie de 2 u (S/ 10) sale. Carteras: modelo de línea 7 u × 40. Real del 07-12."""
    from app.datos import tablero_html as t
    _version(datos, 'v1', fam_ocultas)
    html = t.generar(datos / 'v1', tmp_path / 'tab.html.gz')
    js = _correr_js(html, tmp_path)
    oc = bool(fam_ocultas)
    bu, bs = (10, 160) if oc else (12, 170)
    esperado = {
        '0|u': [30, 30, bu, bu], '0|s': [240, 240, bs, bs], '1|u': [7] * 4, '1|s': [280] * 4,
        '-1|u': [37, 37, bu + 7, bu + 7], '-1|s': [520, 520, bs + 280, bs + 280]}
    for k, v in esperado.items():
        assert np.allclose(js['pron'][k], v, rtol=1e-12), (k, js['pron'][k], v)
    assert js['real']['0|u'] == [1] and js['real']['0|s'] == [10] and js['real']['-1|s'] == [30]
    assert js['red'] == 0
    # sin la regla: Bisutería = modelo de línea todos los días
    _version(datos, 'v2', fam_ocultas, solo=None)
    js2 = _correr_js(t.generar(datos / 'v2', tmp_path / 'tab2.html.gz'), tmp_path)
    assert js2['pron']['0|u'] == [30] * 4 and js2['pron']['0|s'] == [240] * 4


def _paridad(a, js):
    from app.datos import calculos as c
    filas = []
    for k in range(-1, len(a.cat['linea'])):
        F = {} if k < 0 else {'linea': k}
        idx = c.filas(a, F)
        for mon in 'us':
            p, r = c.pron_vista(a, idx, F, mon), c.real_vista(a, idx, mon)[0]
            pj, rj = np.array(js['pron'][f'{k}|{mon}']), np.array(js['real'][f'{k}|{mon}'])
            ok = np.allclose(pj, p, rtol=1e-9, atol=1e-6) and np.allclose(rj, r, rtol=1e-9, atol=1e-6)
            filas.append((k, mon, ok, float(p.sum()), float(pj.sum()), float(np.abs(pj - p).max()),
                          float(np.abs(rj - r).max())))
    return filas


@pytest.mark.skipif(not (REAL / 'MANIFIESTO.json').is_file(), reason='sin versión publicada real')
def test_paridad_version_real(datos, tmp_path):
    from app.datos import almacen, tablero_html as t
    shutil.copytree(REAL, datos / REAL.name)
    (datos / 'VERSION').write_text(REAL.name, encoding='utf-8')
    almacen.reiniciar()
    a = almacen.obtener()
    ruta, etag, nombre = t.obtener(datos, a.version, a.meta)
    assert nombre == f"tablero_pronostico_{a.meta['venta_hasta']}.html" and ruta.name.endswith('.html.gz')
    html = _html_del_gz(ruta, tmp_path)
    assert html.name.endswith(f"tablero_pronostico_{a.meta['venta_hasta']}.html")
    js = _correr_js(html, tmp_path)
    filas = _paridad(a, js)
    print(f'\nHTML: {html.stat().st_size / 1e6:.2f} MB · gz: {ruta.stat().st_size / 1e6:.2f} MB')
    assert ruta.stat().st_size < 15e6                       # lo que viaja por la red (comprimido)
    _sin_textos_internos(html.read_text(encoding='utf-8'))
    for f in filas:
        print('línea', f[0], f[1], 'OK' if f[2] else 'DIF', f'{f[3]:,.1f}', f'{f[4]:,.1f}', f'{f[5]:.2e}', f'{f[6]:.2e}')
    assert all(f[2] for f in filas), [f for f in filas if not f[2]]
    assert js['red'] == 0
    assert a.solo_bottom and set(a.solo_bottom) <= set(js['lineas'])
    # ida y vuelta: el D del archivo lleva los arrays publicados sin las series de las familias ocultas (proy solo
    # cambia None → '') ni las de las tiendas ocultas (su venta va sumada por producto, sin tienda, en D.aa)
    from app.datos import formato
    arr, meta = formato.leer_version(datos / REAL.name)
    D = t.armar_D(arr, meta)
    fo, to = set(meta['fam_ocultas']), set(meta['ocultas'])
    assert fo and to, 'la versión real tiene familias y tiendas ocultas'
    queda = np.array([int(c[2]) not in fo and int(c[0]) not in to for c in arr['codes']])
    assert D['nb'] == int(queda.sum()) < len(queda)
    assert not fo & set(D['codes'][2::5]) and not to & set(D['codes'][0::5])
    oc = np.array([int(c[2]) not in fo and int(c[0]) in to for c in arr['codes']])
    assert sum(D['aa']['r']) == int(arr['r'][oc].sum()) > 0 and not set(D['stk']['t']) & {str(x) for x in to}
    a2, m2 = formato.desde_D(D)
    for k in ('p', 'r', 'rs', 'rw', 'rws', 'codes', 'ppu'):
        assert np.array_equal(a2[k].astype(np.float64), arr[k][queda].astype(np.float64)), k
    assert np.array_equal(a2['niv_lineas_v'], arr['niv_lineas_v'])
    nod = [j for j, u in enumerate(meta['niv']['nodos']) if u['c'][1] not in fo]
    assert np.array_equal(a2['niv_nodos_v'], arr['niv_nodos_v'][nod])
    # stock: cada serie que queda conserva su fila de stock
    viejo = {int(i): j for j, i in enumerate(meta['stk']['i'])}
    pos = np.nonzero(queda)[0]
    for jn, i_n in enumerate(m2['stk']['i']):
        assert np.array_equal(a2['stk_v'][jn], arr['stk_v'][viejo[int(pos[i_n])]])
    assert len(m2['stk']['i']) == sum(1 for i in meta['stk']['i'] if queda[int(i)])
    assert all(m2[k] == meta[k] for k in formato.CLAVES_META if k not in ('niv', 'proy', 'stk'))


# ───────────────────────── ruta ─────────────────────────
class _Bitacora:
    def __init__(self):
        self.eventos = []

    def registrar(self, evento, ip='', correo='', motivo='', oid='', ruta=''):
        self.eventos.append((evento, correo, motivo, ruta))


def _cliente(sesion=True):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app.api import vistas
    from app.seguridad.dependencias import Usuario, usuario_actual
    app = FastAPI()
    app.include_router(vistas.router, prefix='/api')
    bit = _Bitacora()
    app.state.seguridad = SimpleNamespace(almacen=bit, redes_xff=())

    def sin():
        raise HTTPException(401, 'Inicia sesión.')
    app.dependency_overrides[usuario_actual] = (lambda: Usuario('ana@x.pe', 'Ana', 'usuario')) if sesion else sin
    return TestClient(app), bit


GZ = {'Accept-Encoding': 'gzip, deflate'}
PLANO = {'Accept-Encoding': 'identity'}


def _bajar(http, headers, metodo='GET'):
    """Sale: (respuesta, bytes tal como llegan por la red, sin que el cliente los descomprima)."""
    with http.stream(metodo, '/api/descarga/tablero', headers=headers) as r:
        return r, b''.join(r.iter_raw())


def _html_esperado(carpeta) -> bytes:
    from app.datos import tablero_html as t
    return t.html_de_version(carpeta)[0].encode('utf-8')


def _cabeceras_comunes(r):
    assert r.headers['content-disposition'] == 'attachment; filename="tablero_pronostico_2026-12-07.html"'
    assert r.headers['content-type'] == 'text/html; charset=utf-8'
    assert r.headers['content-security-policy'] == "default-src 'none'; sandbox"
    assert r.headers['x-content-type-options'] == 'nosniff' and r.headers['cache-control'] == 'private, no-cache'
    assert r.headers['vary'] == 'Accept-Encoding'


def test_ruta_descarga_con_gzip(datos):
    """Cliente que acepta gzip: viaja comprimido una sola vez (1f 8b; al descomprimir, el HTML empieza con <!DOCTYPE o
    <html), Content-Encoding gzip, Content-Length = bytes comprimidos, y el HTML es idéntico al de la versión."""
    import gzip
    from app.datos import tablero_html as t
    _version(datos, 'v1')
    http, bit = _cliente()
    r, crudo = _bajar(http, GZ)
    assert r.status_code == 200
    _cabeceras_comunes(r)
    assert r.headers['content-encoding'] == 'gzip' and int(r.headers['content-length']) == len(crudo)
    assert r.headers['etag'] == f'"tablero-v1-{t.firma_plantilla()}-gzip"'
    assert crudo[:2] == b'\x1f\x8b' and _nombre_en_gz(crudo) == 'tablero_pronostico_2026-12-07.html'
    html = gzip.decompress(crudo)
    assert html.lstrip()[:9].lower() in (b'<!doctype', ) or html.lstrip()[:5].lower() == b'<html'
    assert html[:2] != b'\x1f\x8b' and html == _html_esperado(datos / 'v1')
    ruta = next((datos.parent / 'cache_tablero').glob('*.html.gz'))
    assert crudo == ruta.read_bytes()                              # se sirve el archivo tal cual
    # mismo archivo con el cliente de siempre (descomprime solo, como fetch en el navegador)
    assert http.get('/api/descarga/tablero', headers=GZ).content == html
    assert [e[:2] for e in bit.eventos] == [('descarga_tablero', 'ana@x.pe')] * 2


def test_ruta_descarga_sin_gzip(datos):
    """Cliente que no acepta gzip: HTML plano (sin Content-Encoding), Content-Length = largo del HTML."""
    from app.datos import tablero_html as t
    _version(datos, 'v1')
    http, bit = _cliente()
    r, crudo = _bajar(http, PLANO)
    assert r.status_code == 200
    _cabeceras_comunes(r)
    assert 'content-encoding' not in r.headers
    esperado = _html_esperado(datos / 'v1')
    assert crudo == esperado and int(r.headers['content-length']) == len(esperado)
    assert r.headers['etag'] == f'"tablero-v1-{t.firma_plantilla()}"'
    assert bit.eventos[0][:3] == ('descarga_tablero', 'ana@x.pe', 'v1')


def test_ruta_etag_por_codificacion_304_y_version(datos):
    _version(datos, 'v1')
    http, bit = _cliente()
    eg = _bajar(http, GZ)[0].headers['etag']
    ep = _bajar(http, PLANO)[0].headers['etag']
    assert eg != ep and not eg.startswith('W/') and not ep.startswith('W/')
    # 304 solo con el ETag de la misma codificación
    for cab, etag in ((GZ, eg), (PLANO, ep)):
        r, crudo = _bajar(http, dict(cab, **{'If-None-Match': etag}))
        assert r.status_code == 304 and crudo == b'' and r.headers['etag'] == etag
        assert r.headers['vary'] == 'Accept-Encoding'
    assert _bajar(http, dict(PLANO, **{'If-None-Match': eg}))[0].status_code == 200
    assert _bajar(http, dict(GZ, **{'If-None-Match': ep}))[0].status_code == 200
    assert [e[2] for e in bit.eventos] == ['v1', 'v1', 'v1 (sin cambios)', 'v1 (sin cambios)', 'v1', 'v1']
    assert http.get('/api/descarga/tablero', params={'x': '1'}).status_code == 400
    # versión nueva: otro ETag y el archivo anterior se borra
    _version(datos, 'v2', (1,))
    r3 = _bajar(http, dict(GZ, **{'If-None-Match': eg}))[0]
    assert r3.status_code == 200 and r3.headers['etag'] != eg
    assert [p.name for p in (datos.parent / 'cache_tablero').glob('tablero_*')] == [
        f'tablero_v2_{__import__("app.datos.tablero_html", fromlist=["x"]).firma_plantilla()}.html.gz']


def test_gz_determinista(datos, tmp_path):
    """Mismos bytes en dos corridas; mtime del encabezado = actualizado_en como UTC (12-12-2026 18:33:36 =
    1797100416 s, calculado aparte); sin fecha, 0."""
    import struct
    from app.datos import tablero_html as t
    _version(datos, 'v1')
    a = t.generar(datos / 'v1', tmp_path / 'a.html.gz').read_bytes()
    b = t.generar(datos / 'v1', tmp_path / 'b.html.gz').read_bytes()
    assert a == b and struct.unpack('<I', a[4:8])[0] == 0 and a[8] == 2      # XFL 2 = compresión máxima
    assert t._fecha_gz({'actualizado_en': '2026-12-12T18:33:36'}) == 1797100416
    assert t._fecha_gz({'actualizado_en': 'x'}) == 0 and t._fecha_gz({}) == 0


def test_ruta_sin_sesion(datos):
    _version(datos, 'v1')
    http, bit = _cliente(sesion=False)
    assert http.get('/api/descarga/tablero').status_code == 401 and bit.eventos == []


def test_ruta_head_y_archivo_borrado(datos, monkeypatch):
    """HEAD: cabeceras sin cuerpo (antes 404); con gzip, largo comprimido; sin gzip, largo del HTML. Si el archivo
    desaparece entre obtener() y abrirlo, se rearma (200); si tampoco se puede abrir, 503 con mensaje (no 500)."""
    from app.datos import tablero_html as t
    _version(datos, 'v1')
    http, bit = _cliente()
    r, crudo = _bajar(http, GZ, 'HEAD')
    assert r.status_code == 200 and crudo == b'' and r.headers['content-type'] == 'text/html; charset=utf-8'
    ruta = next((datos.parent / 'cache_tablero').glob('*.html.gz'))
    assert r.headers['content-encoding'] == 'gzip' and int(r.headers['content-length']) == ruta.stat().st_size
    r, crudo = _bajar(http, PLANO, 'HEAD')
    assert r.status_code == 200 and crudo == b'' and 'content-encoding' not in r.headers
    assert int(r.headers['content-length']) == len(_html_esperado(datos / 'v1')) and bit.eventos == []
    real = t.obtener
    llamadas = []

    def borra_la_primera(*a, **k):
        res = real(*a, **k)
        llamadas.append(k.get('regenerar', False))
        if len(llamadas) == 1:
            res[0].unlink()
        return res
    monkeypatch.setattr(t, 'obtener', borra_la_primera)
    r, crudo = _bajar(http, GZ)
    assert r.status_code == 200 and llamadas == [False, True] and crudo == ruta.read_bytes()
    monkeypatch.setattr(t, 'obtener', lambda *a, **k: (datos / 'no_existe.html.gz', '"x"', 'x.html'))
    r = http.get('/api/descarga/tablero')
    assert r.status_code == 503 and 'no está disponible' in r.json()['detalle']
    # no se puede abrir por otra causa (una carpeta: PermissionError en Windows) o no se pudo generar: 503, no 500
    monkeypatch.setattr(t, 'obtener', lambda *a, **k: (datos, '"x"', 'x.html'))
    r = http.get('/api/descarga/tablero')
    assert r.status_code == 503 and 'no está disponible' in r.json()['detalle']

    def sin_permiso(*a, **k):
        raise PermissionError('ocupado')
    monkeypatch.setattr(t, 'obtener', sin_permiso)
    r = http.get('/api/descarga/tablero')
    assert r.status_code == 503 and 'no está disponible' in r.json()['detalle']


def test_temporales_huerfanos(datos):
    """Al generar: se borran los temporales de más de 1 h, los archivos de otras versiones y los .zip de antes (también
    el de la misma versión); un temporal reciente queda (puede ser de otro proceso que está generando)."""
    from app.datos import tablero_html as t
    _version(datos, 'v1')
    cache = datos.parent / 'cache_tablero'
    cache.mkdir()
    viejo, nuevo = cache / 'tablero_v0_X.html.gz.tmp-1-2', cache / 'tablero_v1_X.html.gz.tmp-3-4'
    otra, zip_v0, zip_v1 = cache / 'tablero_v0_X.html.gz', cache / 'tablero_v0_X.zip', cache / 'tablero_v1_Y.zip'
    zip_tmp = cache / 'tablero_v0_X.zip.tmp-5-6'
    for f in (viejo, nuevo, otra, zip_v0, zip_v1, zip_tmp):
        f.write_bytes(b'x')
    hace_2h = __import__('time').time() - 7200
    for f in (viejo, zip_tmp):
        os.utime(f, (hace_2h, hace_2h))
    ruta, _, nombre = t.obtener(datos, 'v1', {'venta_hasta': '2026-12-07'})
    assert ruta.name == f'tablero_v1_{t.firma_plantilla()}.html.gz' and nombre == 'tablero_pronostico_2026-12-07.html'
    assert sorted(p.name for p in cache.iterdir()) == sorted([ruta.name, nuevo.name])


def test_app_completa_una_sola_compresion_sin_bufer(datos, tmp_path, monkeypatch):
    """Con las capas reales (Seguridad → GZip → CacheHttp): con gzip, el .html.gz sale tal cual (GZip no lo vuelve a
    comprimir: una sola capa, 1f 8b y adentro el HTML); sin gzip, el HTML plano (GZip tampoco lo toca). Con su largo,
    sin pasar por el búfer de CacheHttp; 304 con el ETag de cada codificación; HEAD 200."""
    import gzip
    from fastapi.testclient import TestClient
    from app.config import desde_dict
    from app.main import crear_app
    from app.seguridad import middleware
    from app.seguridad.dependencias import Usuario, usuario_actual
    _version(datos, 'v1')
    monkeypatch.setenv('APP_ENV_ARCHIVO', str(tmp_path / 'no_existe.env'))
    app = crear_app(desde_dict({'APP_DATOS': str(datos.parent), 'APP_SQLITE': str(tmp_path / 's.sqlite'),
                                'APP_URL_PUBLICA': 'http://testserver'}))
    app.dependency_overrides[usuario_actual] = lambda: Usuario('ana@x.pe', 'Ana', 'usuario')
    juntadas = []
    original = middleware.CacheHttp._emitir

    async def espia(self, scope, *a, **k):
        juntadas.append(scope['path'])
        return await original(self, scope, *a, **k)
    monkeypatch.setattr(middleware.CacheHttp, '_emitir', espia)
    http = TestClient(app, base_url='http://testserver')
    r, crudo = _bajar(http, {'Accept-Encoding': 'gzip'})
    assert r.status_code == 200 and r.headers['content-encoding'] == 'gzip'
    assert r.headers['content-type'] == 'text/html; charset=utf-8' and 'accept-encoding' in r.headers['vary'].lower()
    ruta = next((datos.parent / 'cache_tablero').glob('*.html.gz'))
    assert crudo == ruta.read_bytes() and int(r.headers['content-length']) == len(crudo) and crudo[:2] == b'\x1f\x8b'
    html = gzip.decompress(crudo)
    assert html[:2] != b'\x1f\x8b' and html == _html_esperado(datos / 'v1')   # una sola compresión
    assert html.lstrip()[:9].lower() == b'<!doctype' or html.lstrip()[:5].lower() == b'<html'
    assert r.headers['content-disposition'] == 'attachment; filename="tablero_pronostico_2026-12-07.html"'
    assert r.headers['content-security-policy'] == "default-src 'none'; sandbox"
    assert r.headers['x-content-type-options'] == 'nosniff'
    p, crudo_p = _bajar(http, {'Accept-Encoding': 'identity'})
    assert p.status_code == 200 and 'content-encoding' not in p.headers and crudo_p == html
    assert int(p.headers['content-length']) == len(html) and p.headers['etag'] != r.headers['etag']
    assert '/api/descarga/tablero' not in juntadas
    for cab, etag in (({'Accept-Encoding': 'gzip'}, r.headers['etag']), ({'Accept-Encoding': 'identity'}, p.headers['etag'])):
        n, c = _bajar(http, dict(cab, **{'If-None-Match': etag}))
        assert n.status_code == 304 and c == b''
    h, c = _bajar(http, {'Accept-Encoding': 'gzip'}, 'HEAD')
    assert h.status_code == 200 and c == b'' and int(h.headers['content-length']) == len(crudo)
    # otra ruta de la API sigue pasando por el búfer (ETag calculado) y por GZip
    http.get('/api/estado', headers={'Accept-Encoding': 'gzip'})
    assert '/api/estado' in juntadas


def test_familias_ocultas_fuera_del_archivo(datos):
    """Esperado a mano: 5 series, la familia 1 (ARETE) oculta = serie 2. Stock en las series 0, 2 y 3 (filas 0, 1, 2):
    queda el de las series 0 y 3, que pasan a ser 0 y 2. Nodos: el [0, 1, 0, 1] (familia 1) sale."""
    from app.datos import formato, tablero_html as t
    arrays, meta = _version(datos, 'v1', (1,))
    arr, meta = formato.leer_version(datos / 'v1')
    arr = dict(arr, stk_v=np.array([[5, 6], [7, 8], [9, 10]]))
    meta = dict(meta, stk={'d': ['2026-12-06', '2026-12-07'], 'i': [0, 2, 3], 't': {'0': '11'}, 'por_tienda': True})
    D = t.armar_D(arr, meta)
    assert D['nb'] == 4 and D['codes'] == [0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 2, 0, 1, 1, 1, 2, 0, 1]
    assert D['p'] == [40] * 4 + [60] * 4 + [30] * 4 + [10] * 4 and D['r'] == [1, 0, 2, 0] and D['ppu'] == [10, 20, 50, 50]
    assert D['stk']['i'] == [0, 2] and D['stk']['v'] == [5, 6, 9, 10]
    assert [u['c'] for u in D['niv']['nodos']] == [[0, 0, 0, 0], [1, 2, 0, 1]] and D['niv']['nodos'][1]['v'] == [90] * 4
    assert D['fam_ocultas'] == [1] and D['cat']['familia'] == ['COLLAR', 'ARETE', 'MOCHILA']
    # sin familias ocultas, nada cambia
    D0 = t.armar_D(arr, dict(meta, fam_ocultas=[]))
    assert D0['nb'] == 5


def test_tiendas_ocultas_sumadas_sin_tienda(datos):
    """Esperado a mano: tienda 1 oculta = series 1 (producto 0|0|0|0, 5 u, S/ 50) y 4 (producto 1|2|0|1, 7 u, S/ 70).
    En el archivo quedan las series 0, 2 y 3 (todas de la tienda 0); la venta de la tienda 1 va en D.aa, una fila por
    producto, sin tienda, en el orden de su primera serie; su fila de Tiendas: 2 series, venta el día 0, 12 u y S/ 120 en
    los últimos 30 días. Stock en las series 1 y 2: queda solo el de la 2 (ahora 1); los días abiertos de la tienda 1 salen."""
    from app.datos import formato, tablero_html as t
    _version(datos, 'v1')
    arr, meta = formato.leer_version(datos / 'v1')
    r = np.array([[1], [5], [0], [2], [7]])
    arr = dict(arr, r=r, rs=r * 10.0, rw=r, rws=r * 10.0, stk_v=np.array([[3], [4]]))
    meta = dict(meta, ocultas=[1], stk={'d': ['2026-12-07'], 'i': [1, 2], 't': {'0': '1', '1': '1'}, 'por_tienda': True})
    D = t.armar_D(arr, meta)
    assert D['nb'] == 3 and D['codes'] == [0, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 1, 2, 0, 1]
    assert D['r'] == [1, 0, 2] and D['rs'] == [10, 0, 20] and D['ppu'] == [10, 5, 50]
    assert D['aa'] == {'n': 2, 'codes': [0, 0, 0, 0, 1, 2, 0, 1], 'r': [5, 7], 'rs': [50, 70], 'rw': [5, 7], 'rws': [50, 70],
                       'orden': {'u': {'2026-12': [0, 1]}, 's': {'2026-12': [0, 1]}}}
    assert D['tiendas_fuera'] == [{'k': 1, 'series': 2, 'prim': 0, 'ult': 0, 'u30': 12, 's30': 120.0}]
    assert D['stk']['i'] == [1] and D['stk']['v'] == [4] and D['stk']['t'] == {'0': '1'}
    assert D['ocultas'] == [1] and D['cat']['T'][1] == '020 · TIENDA </script> DOS'   # su fila de Tiendas sigue
    # sin tiendas ocultas: nada cambia y D.aa vacío
    D0 = t.armar_D(arr, dict(meta, ocultas=[]))
    assert D0['nb'] == 5 and D0['aa']['n'] == 0 and D0['tiendas_fuera'] == [] and D0['stk']['i'] == [1, 2]


def test_xss_nombres_del_catalogo(datos, tmp_path):
    """Una familia, una tienda y un evento con HTML activo: en ninguna vista entra como etiqueta (se ve como texto)."""
    from app.datos import formato, tablero_html as t
    _version(datos, 'v1')
    arr, meta = formato.leer_version(datos / 'v1')
    ataque = '<img src=x onerror=alert(1)>'
    meta['cat'] = dict(meta['cat'], familia=[ataque, 'ARETE', 'MOCHILA'], T=['010 · ' + ataque, '020 · TIENDA DOS'])
    meta['ev'] = {'2026-12-08': ataque}
    meta['tiendas'] = [{'tienda': 20, 'motivo': ataque}]
    html = tmp_path / 'xss.html'
    html.write_text(t.html_desde(t.armar_D(arr, meta)), encoding='utf-8')
    r = subprocess.run(['node', str(AQUI / 'xss_js.js'), str(html), '<img'], capture_output=True, text=True,
                       encoding='utf-8', check=True)
    res = json.loads(r.stdout)
    assert res['vistas'] > 25, res
    assert res['activos'] == [], res['activos'][:3]
    # control: con el escape quitado, la misma prueba sí lo detecta (la prueba no es ciega)
    sin = html.read_text(encoding='utf-8')
    assert sin.count('const esc = s =>') == 1
    (tmp_path / 'xss_sin.html').write_text(sin.replace('const esc = s =>', 'const esc = s => s; const _x = s =>', 1),
                                          encoding='utf-8')
    r2 = subprocess.run(['node', str(AQUI / 'xss_js.js'), str(tmp_path / 'xss_sin.html'), '<img'],
                        capture_output=True, text=True, encoding='utf-8', check=True)
    assert json.loads(r2.stdout)['activos'], 'la prueba de control no detectó el HTML activo'


@pytest.mark.parametrize('entrada, esperado', [
    ('a = 1; // nota\nb = 2;', 'a = 1;\nb = 2;'),
    ('// solo comentario\nx();\n', 'x();\n'),
    ("s = 'http://x // no'; t = \"/* no */\";", "s = 'http://x // no'; t = \"/* no */\";"),
    ('r = /\\/\\/ y [/*]/g.test(s); // fin', 'r = /\\/\\/ y [/*]/g.test(s);'),
    ('q = a / b / c; /* div */ z = 1;', 'q = a / b / c; z = 1;'),
    ('h = `x // ${a /* c */ + `y ${b} // z`} /* w */`;', 'h = `x // ${a + `y ${b} // z`} /* w */`;'),
    ('return /a\\/b/.test(x)', 'return /a\\/b/.test(x)'),
    ('f(x) /* varias\nlíneas */ g(y)', 'f(x)\ng(y)'),
    ('a\n  /* bloque */\nb', 'a\nb'),
    ('o = {k: 1} // obj\n', 'o = {k: 1}\n'),
])
def test_minificar_js_esperado_a_mano(entrada, esperado):
    from app.datos import minificar
    assert minificar.js(entrada) == esperado


def test_minificar_css_y_html():
    from app.datos import minificar
    assert minificar.css('a { color: red; } /* x */\nb::after { content: "/* no */"; }') == \
        'a { color: red; }\nb::after { content: "/* no */"; }'
    doc = '<p>hola</p>\n<!-- Armando 13-11 -->\n<style>/* c */\np{x:1}</style>\n<script>let a = `\n\n`; // c\n</script>' \
          '<script>/*! licencia */var b=1;</script>'
    assert minificar.html(doc, conservar=lambda c: 'licencia' in c) == \
        '<p>hola</p>\n<style>\np{x:1}\n</style>\n<script>let a = `\n\n`;\n</script><script>/*! licencia */var b=1;</script>'


def test_minificar_mismo_arbol_sintactico(tmp_path):
    """El JS propio de la plantilla, antes y después de quitar los comentarios: mismo árbol (oxc) y 0 comentarios."""
    from app.datos import tablero_html as t
    if not (FRONT / 'node_modules' / 'rolldown').is_dir():
        pytest.skip('sin rolldown en el frontend')
    import re
    from app.datos import minificar
    app = [b for b in _bloques_script(t.PLANTILLA.read_text(encoding='utf-8')) if t.MARCA_D in b][0]
    (tmp_path / 'a.js').write_text(app, encoding='utf-8')
    (tmp_path / 'b.js').write_text(minificar.js(app), encoding='utf-8')
    r = subprocess.run(['node', str(AQUI / 'comparar_ast.js'), str(FRONT), str(tmp_path / 'a.js'), str(tmp_path / 'b.js')],
                       capture_output=True, text=True)
    res = json.loads(r.stdout)
    assert res['igual'] is True and res['comentarios'] == 0, res
    assert len(re.findall(r'//', app)) > 100                        # la plantilla original sí tenía comentarios


def test_textos_internos_detecta(datos):
    """La prueba de textos falla con un comentario o un nombre (control) y pasa con el archivo generado."""
    from app.datos import formato, tablero_html as t
    _version(datos, 'v1')
    html = t.html_desde(t.armar_D(*formato.leer_version(datos / 'v1')))
    _sin_textos_internos(html)
    for malo in ('<!-- nota -->', 'Armando', '<p>Este supuesto</p>', 'C:\\Users\\x', '<style>/* #34 */</style>'):
        with pytest.raises(AssertionError):
            _sin_textos_internos(html.replace('<title>', malo + '<title>', 1))
    with pytest.raises(AssertionError):
        _sin_textos_internos(html.replace('const H = ', '// S-K6 ver\nconst H = ', 1))
    assert 'presupuesto' in html.lower()                              # «presupuesto» no cuenta como «supuesto»


def test_excel_sin_conexion(datos, tmp_path):
    """La librería xlsx viaja dentro del archivo: el botón Excel arma el libro sin pedir nada a la red."""
    from app.datos import formato, tablero_html as t
    _version(datos, 'v1')
    html = t.html_desde(t.armar_D(*formato.leer_version(datos / 'v1')))
    assert 'cdnjs' not in html and 'https://cdn' not in html
    f = tmp_path / 'x.html'
    f.write_text(html, encoding='utf-8')
    prog = tmp_path / 'xls.js'
    prog.write_text(r"""
const fs = require('fs'), vm = require('vm');
const s = fs.readFileSync(process.argv[2], 'utf8');
const bl = [...s.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const red = [];
class El { constructor() { this.style = {}; this.dataset = {}; this.options = []; this.innerHTML = ''; this.textContent = '';
  this.value = ''; this.classList = { add() {}, remove() {}, toggle() {} }; } add(o) { this.options.push(o); } appendChild() {} closest() { return null; } }
const els = {};
const document = { getElementById: id => els[id] || (els[id] = new El()), createElement: () => new El(), querySelectorAll: () => [], head: new El(), body: new El() };
const ctx = { document, console, Option: function (t, v) { this.text = t; this.value = v; }, location: { hash: '' },
  getComputedStyle: () => ({ fontFamily: '' }), setTimeout, URL, Blob: function () {}, addEventListener() {}, alert: m => red.push('alert ' + m),
  echarts: { init: () => ({ setOption() {}, resize() {} }) }, fetch: () => { red.push('fetch'); return Promise.reject(1); },
  XMLHttpRequest: function () { red.push('xhr'); } };
ctx.window = ctx; ctx.self = ctx; vm.createContext(ctx);
bl.slice(1).forEach(b => vm.runInContext(b, ctx));
const r = vm.runInContext('xlsCargar().then(X => { const L = xlsLibro(X); return [Object.keys(L.wb.Sheets), X.write(L.wb, {type: "buffer", bookType: "xlsx"}).length, L.hojas.diario.length]; })', ctx);
r.then(v => process.stdout.write(JSON.stringify({ v, red })), e => process.stdout.write(JSON.stringify({ error: String(e), red })));
""", encoding='utf-8')
    r = subprocess.run(['node', str(prog), str(f)], capture_output=True, text=True, check=True)
    res = json.loads(r.stdout)
    assert res.get('v') and res['v'][0] == ['Diario', 'Mensual', 'Filtros'] and res['v'][1] > 1000, res
    assert res['v'][2] == 1 + 31 and res['red'] == [], res                  # encabezado + 31 días de diciembre


def test_html_sin_bom(tmp_path, monkeypatch):
    from app.datos import tablero_html as t

    assert '\ufeff' not in t.html_desde({'titulo': 'Prueba'})
    for nombre in ('ESTILO_INFORME', 'INFORME'):
        original = getattr(t, nombre)
        copia = tmp_path / original.name
        copia.write_text(original.read_text(encoding='utf-8-sig'), encoding='utf-8-sig')
        monkeypatch.setattr(t, nombre, copia)
    assert '\ufeff' not in t.html_desde({'titulo': 'Prueba'})


def test_informes_anillo():
    from app.datos import tablero_html as t
    html = t.html_desde({'titulo': 'Prueba'})
    assert '\ufeff' not in html
    for texto in ('Ver informe', 'Cerrar', 'Anillo Premium', 'S/ 2,643', 'Mega Plaza Independencia',
                  'Jockey Plaza 2', 'aria-modal', 'showModal', 'buscarInforme(sel', 'ANILLO', 'PREMIUM',
                  'Anillo Glow', 'GLOW', 'S/ 144,919', 'Huancayo Real 2', 'Gamarra 2'):
        assert texto in html
    inicio = html.index('const informesAnillo =')
    condicion = html[inicio:html.index('function abrirInforme', inicio)]
    casos = """
    const cat = {familia:['COLLAR','ANILLO'], personalidad:['PREMIUM','GLOW','MODA'], linea:['BISUTERIA','OTRA']};
    const probar = (familia, personalidad, linea) => buscarInforme({familia, personalidad, linea}, cat)?.personalidad;
    console.log(JSON.stringify([0,1,2].map(p => [probar(1,p,-1), probar(1,p,0), probar(0,p,0), probar(1,p,1)])));
    """
    resultado = subprocess.run(['node'], input=condicion + casos, capture_output=True, encoding='utf-8', check=True)
    assert json.loads(resultado.stdout) == [[p, p, None, None] for p in ('PREMIUM', 'GLOW', None)]


def test_cifras_glow():
    import re
    from pathlib import Path
    from app.datos.tablero_html import INFORME

    def cifras(texto):
        texto = re.sub(r'(?<=\d),(?=\d{3}\b)', '', texto.replace('−', '-'))
        return set(re.findall(r'(?<![\d.])[+-]?\d+(?:\.\d+)?%?', texto))

    # Texto íntegro de pypdf. La caída calculada solo figura en la entrega, fuera del JSON.
    pdf = Path(__file__).with_name('glow.txt').read_text(encoding='utf-8')
    glow = next(i for i in json.loads(INFORME.read_text(encoding='utf-8')) if i['personalidad'] == 'GLOW')
    assert not cifras(json.dumps(glow, ensure_ascii=False)) - cifras(pdf)
    filas = glow['tiendas']['filas']
    assert len(filas) == 10
    assert filas == sorted(filas, key=lambda r: (int(r[1]) - int(r[2]), int(r[4])), reverse=True)
