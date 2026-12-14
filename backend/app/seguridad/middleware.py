"""Middlewares ASGI puros (sin BaseHTTPMiddleware).

Seguridad (el más externo):
  - cabeceras de seguridad en TODA respuesta (también 4xx/5xx); quita Server y X-Powered-By;
  - límite de tamaño del cuerpo (Content-Length y también conteo real si viene en trozos) → 413;
  - cualquier excepción no atrapada → 500 {"detalle": …} sin trazas (la traza va al log del servidor).
CacheHttp (interno):
  - GET de datos bajo /api: ETag débil (hash del cuerpo) si la ruta no puso uno; Cache-Control por defecto
    según el contrato; If-None-Match igual → 304 sin cuerpo;
  - cualquier otra respuesta GET 200 con ETag (archivos del frontend) → 304 si coincide.
"""
import hashlib
import json
import logging

registro = logging.getLogger('dashboard')

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
PERMISOS = 'camera=(), microphone=(), geolocation=(), payment=(), usb=()'
CACHE_DATOS = 'private, max-age=300, must-revalidate'
CACHE_ADMIN = 'private, no-cache'
SIN_CACHE = 'no-store'


class _Excedido(Exception):
    pass


def _json(estado: int, detalle: str):
    cuerpo = json.dumps({'detalle': detalle}, ensure_ascii=False).encode('utf-8')
    return cuerpo, [(b'content-type', b'application/json; charset=utf-8'), (b'content-length', str(len(cuerpo)).encode())]


class Seguridad:
    def __init__(self, app, https: bool, max_cuerpo: int, max_plantilla: int, ruta_plantilla='/api/admin/plantilla'):
        self.app = app
        self.max_cuerpo, self.max_plantilla, self.ruta_plantilla = max_cuerpo, max_plantilla, ruta_plantilla
        fijas = {
            b'content-security-policy': CSP.encode(),
            b'x-content-type-options': b'nosniff',
            b'x-frame-options': b'DENY',
            b'referrer-policy': b'same-origin',
            b'permissions-policy': PERMISOS.encode(),
            b'cross-origin-opener-policy': b'same-origin',
            b'cross-origin-resource-policy': b'same-origin',
        }
        if https:
            fijas[b'strict-transport-security'] = b'max-age=31536000'
        self.fijas = fijas

    def _cabeceras(self, originales):
        quitar = {b'server', b'x-powered-by'}
        salida = [(k, v) for k, v in originales if k.lower() not in quitar]
        presentes = {k.lower() for k, _ in salida}
        salida += [(k, v) for k, v in self.fijas.items() if k not in presentes]
        return salida

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        limite = self.max_plantilla if scope['path'] == self.ruta_plantilla else self.max_cuerpo
        iniciada = False
        excedido = False

        async def responder(estado, detalle):
            nonlocal iniciada
            iniciada = True
            cuerpo, cab = _json(estado, detalle)
            await send({'type': 'http.response.start', 'status': estado,
                        'headers': self._cabeceras(cab + [(b'cache-control', b'no-store')])})
            await send({'type': 'http.response.body', 'body': cuerpo})

        async def enviar(mensaje):
            nonlocal iniciada
            if excedido:
                # El cuerpo pasó el límite y la ruta atrapó el error (FastAPI lo convierte en 400 «error parsing the
                # body»): su respuesta se cambia por 413.
                if mensaje['type'] == 'http.response.start' and not iniciada:
                    await responder(413, 'La solicitud es demasiado grande.')
                return
            if mensaje['type'] == 'http.response.start':
                iniciada = True
                mensaje = dict(mensaje, headers=self._cabeceras(mensaje.get('headers', [])))
            await send(mensaje)

        largo = dict(scope.get('headers', [])).get(b'content-length')
        if largo is not None:
            try:
                if int(largo) > limite:
                    return await responder(413, 'La solicitud es demasiado grande.')
            except ValueError:
                return await responder(400, 'Solicitud no válida.')
        recibidos = 0

        async def recibir():
            nonlocal recibidos, excedido
            mensaje = await receive()
            if mensaje['type'] == 'http.request':
                recibidos += len(mensaje.get('body', b''))
                if recibidos > limite:
                    excedido = True
                    raise _Excedido()
            return mensaje

        try:
            await self.app(scope, recibir, enviar)
        except _Excedido:
            if not iniciada:
                await responder(413, 'La solicitud es demasiado grande.')
        except Exception:                                   # noqa: BLE001  (nunca se muestra la traza)
            if excedido:                                    # el exceso de cuerpo llegó envuelto en otra excepción
                if not iniciada:
                    await responder(413, 'La solicitud es demasiado grande.')
                return
            registro.exception('Error no atrapado en %s %s', scope.get('method'), scope.get('path'))
            if not iniciada:
                await responder(500, 'Ocurrió un error. Vuelve a intentarlo.')


def _etiquetas(texto: str) -> set:
    return {e.strip().removeprefix('W/') for e in texto.split(',') if e.strip()}


def coincide(if_none_match: str, etag: str) -> bool:
    """Comparación débil (RFC 9110 § 13.1.2): sin «W/», igual; '*' coincide con todo."""
    pedidas = _etiquetas(if_none_match)
    return '*' in pedidas or etag.removeprefix('W/') in pedidas


def politica_api(ruta: str) -> str:
    """Cache-Control por defecto de un GET bajo /api (si la ruta no puso uno)."""
    if ruta.startswith('/api/auth/') or ruta == '/api/yo':
        return SIN_CACHE
    if ruta.startswith('/api/admin/'):
        return CACHE_ADMIN
    return CACHE_DATOS


# rutas de la API que sirven un archivo grande por trozos con su propio ETag: no se juntan en memoria (van por `_paso`)
RUTAS_ARCHIVO = frozenset({'/api/descarga/tablero'})


class CacheHttp:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('GET', 'HEAD'):
            return await self.app(scope, receive, send)
        cabeceras = {k.lower(): v for k, v in scope.get('headers', [])}
        pedida = cabeceras.get(b'if-none-match', b'').decode('latin-1')
        if scope['path'].startswith('/api/') and scope['path'] not in RUTAS_ARCHIVO:
            return await self._api(scope, receive, send, pedida)
        return await self._paso(scope, receive, send, pedida)

    async def _api(self, scope, receive, send, pedida):
        """Junta la respuesta completa (JSON chico) para poder calcular el ETag."""
        inicio, trozos = None, []

        async def juntar(mensaje):
            nonlocal inicio
            if mensaje['type'] == 'http.response.start':
                inicio = mensaje
            elif mensaje['type'] == 'http.response.body':
                trozos.append(mensaje.get('body', b''))
                if not mensaje.get('more_body', False):
                    await self._emitir(scope, send, inicio, b''.join(trozos), pedida)
            else:
                await send(mensaje)

        await self.app(scope, receive, juntar)

    async def _emitir(self, scope, send, inicio, cuerpo, pedida):
        cab = list(inicio.get('headers', []))
        nombres = {k.lower() for k, _ in cab}
        if inicio['status'] == 200:
            if b'cache-control' not in nombres:
                cab.append((b'cache-control', politica_api(scope['path']).encode()))
            control = dict((k.lower(), v) for k, v in cab)[b'cache-control'].decode('latin-1')
            if 'no-store' not in control:
                if b'etag' not in nombres:
                    cab.append((b'etag', b'W/"' + hashlib.sha256(cuerpo).hexdigest()[:32].encode() + b'"'))
                etag = dict((k.lower(), v) for k, v in cab)[b'etag'].decode('latin-1')
                if pedida and coincide(pedida, etag):
                    return await self._no_modificado(send, cab)
        await send(dict(inicio, headers=cab))
        await send({'type': 'http.response.body', 'body': cuerpo})

    @staticmethod
    async def _no_modificado(send, cab):
        dejar = {b'etag', b'cache-control', b'vary', b'last-modified', b'expires'}
        await send({'type': 'http.response.start', 'status': 304, 'headers': [(k, v) for k, v in cab if k.lower() in dejar]})
        await send({'type': 'http.response.body', 'body': b''})

    async def _paso(self, scope, receive, send, pedida):
        """Sin juntar el cuerpo (archivos): si el ETag coincide, 304 y el cuerpo se descarta."""
        cortar = False

        async def enviar(mensaje):
            nonlocal cortar
            if mensaje['type'] == 'http.response.start':
                cab = mensaje.get('headers', [])
                etag = dict((k.lower(), v) for k, v in cab).get(b'etag', b'').decode('latin-1')
                if mensaje['status'] == 200 and pedida and etag and coincide(pedida, etag):
                    cortar = True
                    return await self._no_modificado(send, cab)
            elif cortar and mensaje['type'] == 'http.response.body':
                return
            await send(mensaje)

        await self.app(scope, receive, enviar)
