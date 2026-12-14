"""App FastAPI del dashboard de pronóstico.

Arranque:  uvicorn app.main:app  (desde dashboard/backend; ver iis/).  `app` se arma la primera vez que se pide
(PEP 562), así importar este módulo no abre la base ni lee el .env.

Rutas:
  /api/auth/*, /api/yo          ingreso con Entra ID (app.auth.rutas)
  /api/...                      app.api.vistas:router (usuario) y app.api.admin:router (admin), con CSRF en lo que cambia
  /salud                        {"estado": "ok"}, sin datos
  /assets/*                     frontend compilado con hash: caché de 1 año, inmutable
  todo lo demás (GET)           frontend/dist/<archivo> o index.html (no-cache)
Capas (de afuera hacia adentro): Seguridad (cabeceras, tamaño, errores) → GZip → CacheHttp (ETag/304) → rutas.
Tarea diaria de la venta real: app.reparto.tarea_venta (horario interno en cada worker, una sola corrida en el servidor);
el horario arranca solo con la app de producción (`app`), no con crear_app() de las pruebas.
"""
import importlib
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from .auth.entra import ClienteEntra
from .auth.rutas import router as router_auth
from .config import Configuracion, avisos, desde_dict, errores_proxies, faltantes, leer_env
from .seguridad.almacen import Almacen
from .seguridad.dependencias import requiere_admin, usuario_actual, verificar_csrf
from .seguridad.middleware import CacheHttp, Seguridad

registro = logging.getLogger('dashboard')

ROUTERS = (
    # (módulo, dependencias de todo el router, quién lo construye)
    ('app.api.vistas', (usuario_actual, verificar_csrf), 'DATOS'),
    ('app.api.admin', (requiere_admin, verificar_csrf), 'REPARTO'),
)
INMUTABLE = 'public, max-age=31536000, immutable'
TEXTOS_HTTP = {401: 'Inicia sesión.', 403: 'No tienes permiso para esta acción.', 404: 'No encontrado.',
               405: 'Método no permitido.', 413: 'La solicitud es demasiado grande.', 429: 'Demasiadas solicitudes.'}


@dataclass
class EstadoSeguridad:
    config: Configuracion
    almacen: Almacen
    entra: ClienteEntra
    routers_faltantes: list
    redes_xff: tuple = ()           # proxies de los que se acepta X-Forwarded-For (vacío si la configuración no es coherente)
    contar_ip: bool = True          # False si la configuración de la IP real no es coherente: solo se cuenta por cuenta


def _cargar_router(modulo: str):
    """Sale: el router, o None si el módulo aún no existe. Cualquier otro error de importación se propaga."""
    try:
        return importlib.import_module(modulo).router
    except ModuleNotFoundError as error:
        if error.name and modulo.startswith(error.name):
            return None
        raise


def _archivo_frontend(dist: Path, ruta: str):
    """Archivo pedido dentro de dist (sin salir de la carpeta), o None."""
    try:
        base = dist.resolve()
        candidato = (base / ruta).resolve()
    except (OSError, ValueError):
        return None
    if candidato != base and base not in candidato.parents:
        return None
    return candidato if candidato.is_file() else None


def crear_app(config: Configuracion = None, fabrica_msal=None, reloj=None, routers=None, tarea_venta=None,
              horario: bool = False, tarea_subida_dwh=None) -> FastAPI:
    """Arma la app. En pruebas: config, msal falso, reloj simulado, routers de prueba [(router, deps)] y tarea_venta
    (TareaVenta con un job falso). horario=True arranca el horario interno de la venta real (solo producción).
    tarea_subida_dwh: botón «Subir pronóstico al DWH» (sin horario); si no se da y sí tarea_venta (pruebas), usa la misma
    base, carpeta, reloj y entorno que tarea_venta."""
    config = config or desde_dict(leer_env())
    almacen = Almacen(config.ruta_db, config.inactividad_seg, config.tope_seg, config.max_intentos,
                      config.ventana_seg, config.bloqueo_seg, reloj or time.time, tope_ip=config.tope_ip)
    from .reparto import tarea_subida_dwh as tsd
    from .reparto import tarea_venta as tv
    tarea = tarea_venta or tv.TareaVenta.desde_env()
    if tarea_subida_dwh is not None:
        subida = tarea_subida_dwh
    elif tarea_venta is not None:
        subida = tsd.TareaSubidaDwh(ruta_db=tarea._ruta_db, raiz_publicado=tarea._raiz, reloj=tarea.reloj, env=tarea._env)
    else:
        subida = tsd.TareaSubidaDwh.desde_env()

    @asynccontextmanager
    async def ciclo(app_):
        if horario:
            tarea.iniciar()
        try:
            yield
        finally:
            tarea.detener()
            subida.detener()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=ciclo)
    app.state.tarea_venta = tarea
    app.state.tarea_subida_dwh = subida
    faltan_routers = []
    errores_ip = errores_proxies(config)
    app.state.seguridad = EstadoSeguridad(config, almacen, ClienteEntra(config, fabrica=fabrica_msal), faltan_routers,
                                          redes_xff=() if errores_ip else config.proxies_confiables,
                                          contar_ip=not errores_ip)
    for texto in errores_ip:
        registro.error('ERROR de configuración (IP real): %s', texto)

    # ── errores: {"detalle"} sin trazas ──
    @app.exception_handler(StarletteHTTPException)
    async def error_http(request: Request, exc: StarletteHTTPException):
        estandar = HTTPStatus(exc.status_code).phrase if exc.status_code in HTTPStatus._value2member_map_ else ''
        if isinstance(exc.detail, str) and exc.detail and exc.detail != estandar:
            detalle = exc.detail                                   # texto propio de la ruta
        else:                                                      # texto en inglés de Starlette
            detalle = TEXTOS_HTTP.get(exc.status_code, 'Solicitud no válida.')
        return JSONResponse({'detalle': detalle}, status_code=exc.status_code, headers=getattr(exc, 'headers', None))

    @app.exception_handler(RequestValidationError)
    async def error_validacion(request: Request, exc: RequestValidationError):
        return JSONResponse({'detalle': 'Parámetros no válidos.'}, status_code=422)

    # ── rutas propias ──
    @app.get('/salud')
    def salud():
        return JSONResponse({'estado': 'ok'}, headers={'Cache-Control': 'no-store'})

    app.include_router(router_auth, prefix='/api')

    if routers is None:
        for modulo, deps, dueno in ROUTERS:
            router = _cargar_router(modulo)
            if router is None:
                faltan_routers.append(modulo)
                registro.warning('AVISO: falta %s:router (lo construye %s); sus rutas no están disponibles.', modulo, dueno)
                continue
            app.include_router(router, prefix='/api', dependencies=[Depends(d) for d in deps])
    else:
        for router, deps in routers:
            app.include_router(router, prefix='/api', dependencies=[Depends(d) for d in deps])

    @app.api_route('/api/{resto:path}', methods=['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE'], include_in_schema=False)
    def api_inexistente(resto: str):
        return JSONResponse({'detalle': 'No encontrado.'}, status_code=404)

    @app.api_route('/{ruta:path}', methods=['GET', 'HEAD'], include_in_schema=False)
    def frontend(ruta: str):
        dist = config.carpeta_dist
        archivo = _archivo_frontend(dist, ruta) if ruta else None
        if archivo is not None:
            control = INMUTABLE if ruta.startswith('assets/') else 'no-cache'
            return FileResponse(archivo, headers={'Cache-Control': control})
        if '.' in ruta.rsplit('/', 1)[-1]:
            return JSONResponse({'detalle': 'No encontrado.'}, status_code=404)
        indice = _archivo_frontend(dist, 'index.html')
        if indice is None:
            return JSONResponse({'detalle': 'El sitio aún no está publicado.'}, status_code=503,
                                headers={'Cache-Control': 'no-store'})
        return FileResponse(indice, headers={'Cache-Control': 'no-cache'})     # rutas de la SPA

    # ── capas (la última agregada es la más externa) ──
    app.add_middleware(CacheHttp)
    # el tablero descargable (/api/descarga/tablero) sale ya comprimido con su Content-Encoding: GZip no lo toca
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(Seguridad, https=config.https, max_cuerpo=config.max_cuerpo, max_plantilla=config.max_plantilla)

    for nombre in faltantes(config):
        registro.warning('AVISO: falta la variable %s en el .env: nadie podrá ingresar.', nombre)
    for texto in avisos(config):
        registro.warning('AVISO: %s', texto)
    return app


_app = None


def __getattr__(nombre):
    """`app.main.app` se arma la primera vez que se pide (uvicorn app.main:app)."""
    global _app
    if nombre == 'app':
        if _app is None:
            logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
            _app = crear_app(horario=True)
        return _app
    raise AttributeError(nombre)
