"""Vistas de usuario (CONTRATO § 5): /estado, /catalogo, /pronostico, /metricas, /tiendas, /resumen y
/descarga/tablero (tablero completo en un solo archivo .html, decisión #107; viaja comprimido con gzip).

- Router sin prefijo; main.py lo monta bajo /api con usuario_actual y verificar_csrf. Cada ruta también pide usuario_actual
  (si el router se monta solo, igual exige sesión).
- Parámetros: lista blanca. Un parámetro desconocido o un valor que no está en el catálogo → 400 {detalle}.
- Caché: ETag = W/"<versión>-<hash de ruta y parámetros normalizados>", Cache-Control del contrato, 304 si If-None-Match
  coincide, y LRU por proceso con clave (versión, ruta, parámetros normalizados).
"""
import hashlib
import json
import os
import threading
from collections import OrderedDict

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from app.datos import almacen as alm
from app.datos import calculos as calc
from app.seguridad.dependencias import usuario_actual

router = APIRouter()
CACHE_CONTROL = 'private, max-age=300, must-revalidate'
TAMANO_LRU = int(os.environ.get('APP_LRU_VISTAS', '512'))
FILTROS = {'tienda': 'T', 'linea': 'linea', 'familia': 'familia', 'subfamilia': 'subfamilia',
           'personalidad': 'personalidad'}
DIMENSIONES = {'linea', 'familia', 'tienda', 'subfamilia', 'personalidad'}
VISTAS_RESUMEN = {'pron', 'real', 'cierre'}


class ErrorParametro(Exception):
    pass


class _LRU:
    def __init__(self, n):
        self.n, self.d, self.lock = n, OrderedDict(), threading.Lock()

    def get(self, k):
        with self.lock:
            v = self.d.get(k)
            if v is not None:
                self.d.move_to_end(k)
            return v

    def put(self, k, v):
        with self.lock:
            self.d[k] = v
            self.d.move_to_end(k)
            while len(self.d) > self.n:
                self.d.popitem(last=False)

    def clear(self):
        with self.lock:
            self.d.clear()


LRU = _LRU(TAMANO_LRU)


def _error(detalle: str, codigo: int = 400):
    return JSONResponse({'detalle': detalle}, status_code=codigo)


def _params(request: Request, permitidos: set) -> dict:
    q = request.query_params
    extra = set(q.keys()) - permitidos
    if extra:
        raise ErrorParametro('Parámetro no válido.')
    out = {}
    for k in q.keys():
        v = q.getlist(k)
        if len(v) != 1:
            raise ErrorParametro('Parámetro repetido.')
        v = v[0].strip()
        if v:
            out[k] = v
    return out


def _mes(a, p):
    mes = p.get('mes')
    if mes is None:                                   # l. 264-265: abre en el mes del corte
        mes = a.corte[:7] if a.corte[:7] in a.meses else a.meses[0]
    if mes not in a.meses:
        raise ErrorParametro('Mes no válido.')
    return mes


def _moneda(p):
    m = p.get('moneda', 'u')
    if m not in ('u', 's'):
        raise ErrorParametro('Moneda no válida.')
    return m


def _indice_tienda(a, cat_t: list, codigo: str) -> int:
    cod = calc.norm_cod(codigo)
    for o in cat_t:
        if calc.norm_cod(o['codigo']) == cod:
            return next(k for k in range(len(a.cat['T'])) if calc.norm_cod(calc.codigo_t(a, k)) == cod)
    raise ErrorParametro('Tienda no válida.')


def _filtros(a, p) -> dict:
    """Valores del catálogo (sin filtros) → índices de cat. 400 si algo no está."""
    base = _catalogo_base(a)
    F = {}
    for nom, dim in FILTROS.items():
        if nom not in p:
            continue
        if dim == 'T':
            F['T'] = _indice_tienda(a, base['T'], p[nom])
        else:
            if p[nom] not in {o['valor'] for o in base[dim]}:
                raise ErrorParametro(f'Valor no válido: {nom}.')
            F[dim] = a.cat[dim].index(p[nom])
    return F


_cat_cache = {}


def _catalogo_base(a):
    c = _cat_cache.get(a.version)
    if c is None:
        _cat_cache.clear()
        c = _cat_cache[a.version] = calc.catalogo(a, {})
    return c


def _normalizar(p: dict) -> str:
    return json.dumps(sorted(p.items()), ensure_ascii=False)


def _responder(request: Request, ruta: str, params: dict, calcular):
    """ETag/304, LRU y Cache-Control. `params` = parámetros ya validados y normalizados."""
    a = alm.obtener()
    norm = _normalizar(params)
    etag = 'W/"%s-%s"' % (a.version, hashlib.sha256(f'{ruta}?{norm}'.encode()).hexdigest()[:16])
    cab = {'ETag': etag, 'Cache-Control': CACHE_CONTROL}
    pedida = request.headers.get('if-none-match', '')
    if pedida and any(x.strip() in (etag, etag[2:], '*') for x in pedida.split(',')):
        return Response(status_code=304, headers=cab)
    clave = (a.version, ruta, norm)
    cuerpo = LRU.get(clave)
    if cuerpo is None:
        cuerpo = json.dumps(calcular(a), ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
        LRU.put(clave, cuerpo)
    return Response(cuerpo, media_type='application/json', headers=cab)


def _ruta(request: Request, nombre: str, permitidos: set, preparar):
    """preparar(a, p) → (params normalizados, función a → dict). Errores de parámetros → 400."""
    try:
        a = alm.obtener()
        p = _params(request, permitidos)
        norm, calcular = preparar(a, p)
    except ErrorParametro as e:
        return _error(str(e))
    except FileNotFoundError:
        return _error('Aún no hay datos publicados.', 503)
    return _responder(request, nombre, norm, calcular)


@router.get('/estado')
def estado(request: Request, usuario=Depends(usuario_actual)):
    def preparar(a, p):
        cfg = getattr(getattr(request.app.state, 'seguridad', None), 'config', None)
        ultimo = getattr(cfg, 'ultimo_pronostico', None) or os.environ.get('APP_ULTIMO_PRONOSTICO') \
            or a.meta.get('ultimo_pronostico')
        return {}, lambda a: {'ultimo_pronostico': ultimo or None, 'venta_hasta': a.meta.get('venta_hasta') or a.corte,
                              'actualizado_en': a.meta.get('actualizado_en'), 'version': a.version}
    return _ruta(request, 'estado', set(), preparar)


@router.get('/catalogo')
def catalogo(request: Request, usuario=Depends(usuario_actual)):
    """Sin parámetros: todas las opciones. Con filtros: opciones disponibles de cada filtro según los demás (l. 301-315)."""
    def preparar(a, p):
        F = _filtros(a, p)
        def calcular(a):
            c = calc.catalogo(a, F)
            return {'tiendas': c['T'], 'lineas': c['linea'], 'familias': c['familia'], 'subfamilias': c['subfamilia'],
                    'personalidades': c['personalidad'],
                    'meses': [{'k': m['k'], 'mes': m['k'], 'etiqueta': m['t']} for m in a.meta['meses']],
                    'mes_inicial': a.corte[:7] if a.corte[:7] in a.meses else a.meses[0]}
        return p, calcular
    return _ruta(request, 'catalogo', set(FILTROS), preparar)


@router.get('/pronostico')
def pronostico(request: Request, usuario=Depends(usuario_actual)):
    """Parámetros: mes, moneda, filtros; `desglose` (linea|familia|tienda|subfamilia|personalidad, def. linea) y
    `detalle_tienda` (código; def. todas)."""
    def preparar(a, p):
        mes, moneda, F = _mes(a, p), _moneda(p), _filtros(a, p)
        dim = p.get('desglose', 'linea')
        if dim not in DIMENSIONES:
            raise ErrorParametro('Desglose no válido.')
        td = _indice_tienda(a, _catalogo_base(a)['T'], p['detalle_tienda']) if 'detalle_tienda' in p else -1
        norm = dict(p, mes=mes, moneda=moneda, desglose=dim)
        return norm, lambda a: calc.pronostico(a, F, mes, moneda, 'T' if dim == 'tienda' else dim, td)
    return _ruta(request, 'pronostico', {'mes', 'moneda', 'desglose', 'detalle_tienda', *FILTROS}, preparar)


@router.get('/metricas')
def metricas(request: Request, usuario=Depends(usuario_actual)):
    def preparar(a, p):
        mes, moneda = _mes(a, p), _moneda(p)
        return {'mes': mes, 'moneda': moneda}, lambda a: calc.metricas(a, mes, moneda)
    return _ruta(request, 'metricas', {'mes', 'moneda'}, preparar)


@router.get('/tiendas')
def tiendas(request: Request, usuario=Depends(usuario_actual)):
    def preparar(a, p):
        mes, moneda = _mes(a, p), _moneda(p)
        return {'mes': mes, 'moneda': moneda}, lambda a: calc.tiendas(a, mes, moneda)
    return _ruta(request, 'tiendas', {'mes', 'moneda'}, preparar)


CSP_DESCARGA = "default-src 'none'; sandbox"     # si alguien lo abre en el sitio, no corre nada (se baja como adjunto)


def _trozos(f, tam=1 << 20):
    try:
        while True:
            b = f.read(tam)
            if not b:
                break
            yield b
    finally:
        f.close()


def _trozos_html(f, tam=1 << 20):
    """El .html.gz descomprimido por trozos (sin cargarlo entero); cierra el archivo al terminar o si se corta."""
    import gzip
    try:
        with gzip.GzipFile(fileobj=f, mode='rb') as z:
            yield from _trozos(z, tam)
    finally:
        f.close()


def _acepta_gzip(request: Request) -> bool:
    """Misma regla que GZipMiddleware de Starlette («gzip» en Accept-Encoding): así, cuando este archivo sale sin
    comprimir, GZip tampoco lo comprime, y cuando sale comprimido, GZip lo deja pasar (ya trae Content-Encoding)."""
    return 'gzip' in request.headers.get('accept-encoding', '')


def _largo_gzip(f) -> int:
    """Tamaño del HTML sin comprimir: ISIZE de los últimos 4 bytes (archivo de un solo miembro, < 4 GB)."""
    f.seek(-4, os.SEEK_END)
    largo = int.from_bytes(f.read(4), 'little')
    f.seek(0)
    return largo


@router.api_route('/descarga/tablero', methods=['GET', 'HEAD'])
def descarga_tablero(request: Request, usuario=Depends(usuario_actual)):
    """Tablero completo e interactivo en un solo archivo .html (decisión #107; hasta el 12-12 iba dentro de un .zip), de
    la versión vigente. Cualquier usuario con sesión. Se genera una vez por versión como .html.gz y:
    - si el cliente acepta gzip: se sirve tal cual por trozos con `Content-Encoding: gzip` (viaja comprimido; el
      navegador guarda el .html). GZip no lo vuelve a comprimir (ya trae Content-Encoding);
    - si no: se descomprime por trozos al enviarlo (Content-Length = tamaño del HTML).
    CacheHttp no lo junta en memoria (RUTAS_ARCHIVO). ETag fuerte por versión, plantilla y codificación (Vary:
    Accept-Encoding); queda en la bitácora quién lo bajó. HEAD: solo cabeceras (sin bitácora)."""
    from app.datos import tablero_html
    from app.seguridad.middleware import coincide
    from app.seguridad.red import ip_cliente
    if request.query_params:
        return _error('Parámetro no válido.')
    f = None
    try:
        a = alm.obtener()
        for intento in range(2):                        # si el archivo se borró entre obtener() y abrirlo: se rearma
            ruta, etag, nombre = tablero_html.obtener(alm.raiz_publicado(), a.version, a.meta, regenerar=intento > 0)
            try:
                f = open(ruta, 'rb')
                break
            except FileNotFoundError:
                continue
            except OSError:                             # p. ej. PermissionError: no se puede abrir ahora
                break
    except FileNotFoundError:
        return _error('Aún no hay datos publicados.', 503)
    except OSError:                                     # no se pudo generar o leer el archivo (permisos, disco)
        return _error('El tablero no está disponible en este momento. Intenta de nuevo en unos minutos.', 503)
    if f is None:
        return _error('El tablero no está disponible en este momento. Intenta de nuevo en unos minutos.', 503)
    comprimido = _acepta_gzip(request)
    try:
        largo = os.fstat(f.fileno()).st_size if comprimido else _largo_gzip(f)
    except OSError:                                     # archivo dañado o cortado: no se sirve
        f.close()
        return _error('El tablero no está disponible en este momento. Intenta de nuevo en unos minutos.', 503)
    etag = f'{etag[:-1]}-gzip"' if comprimido else etag
    cab = {'ETag': etag, 'Cache-Control': 'private, no-cache', 'Content-Security-Policy': CSP_DESCARGA,
           'X-Content-Type-Options': 'nosniff', 'Content-Disposition': f'attachment; filename="{nombre}"',
           'Content-Length': str(largo), 'Vary': 'Accept-Encoding'}
    if comprimido:
        cab['Content-Encoding'] = 'gzip'
    pedida = request.headers.get('if-none-match', '')
    sin_cambios = bool(pedida and coincide(pedida, etag))
    seg = getattr(request.app.state, 'seguridad', None)
    if seg is not None and request.method == 'GET':
        seg.almacen.registrar('descarga_tablero', ip_cliente(request, seg.redes_xff), correo=usuario.correo,
                              motivo=f'{a.version}{" (sin cambios)" if sin_cambios else ""}', ruta=request.url.path)
    tipo = 'text/html; charset=utf-8'
    if sin_cambios:
        f.close()
        return Response(status_code=304, headers={'ETag': etag, 'Cache-Control': 'private, no-cache',
                                                  'Vary': 'Accept-Encoding'})
    if request.method == 'HEAD':
        f.close()
        return Response(status_code=200, media_type=tipo, headers=cab)
    if comprimido:
        return StreamingResponse(_trozos(f), media_type=tipo, headers=cab)
    return StreamingResponse(_trozos_html(f), media_type=tipo, headers=cab)


@router.get('/resumen')
def resumen(request: Request, usuario=Depends(usuario_actual)):
    """Parámetros: mes, moneda, vista (pron|real|cierre; def. pron) y los filtros de /pronostico (tienda, linea, familia,
    subfamilia, personalidad), que se aplican a la tabla por semana."""
    def preparar(a, p):
        mes, moneda, vista, F = _mes(a, p), _moneda(p), p.get('vista', 'pron'), _filtros(a, p)
        if vista not in VISTAS_RESUMEN:
            raise ErrorParametro('Vista no válida.')
        norm = dict({k: p[k] for k in FILTROS if k in p}, mes=mes, moneda=moneda, vista=vista)
        return norm, lambda a: calc.resumen(a, mes, moneda, vista, F)
    return _ruta(request, 'resumen', {'mes', 'moneda', 'vista', *FILTROS}, preparar)
