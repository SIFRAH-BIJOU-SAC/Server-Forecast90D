"""Rutas de ingreso (CONTRATO § 5). main.py las monta bajo /api.

  GET  /api/auth/login     → Microsoft (302). IP sobre el tope técnico: 429.
  POST /api/auth/callback  form_post de Microsoft. Protegido por la cookie de ingreso + state/nonce/PKCE (msal).
                           Crea la sesión (id nuevo: rotación) y redirige a / con 303.
  POST /api/auth/logout    con X-CSRF-Token. Sale: {"salida": url de cierre en Microsoft} para que el frontend navegue.
  GET  /api/yo             {correo, nombre, rol, csrf}; no-store.

Intentos (requisito: máximo 5 intentos de ingreso):
  - POR CUENTA: APP_INGRESO_MAX_INTENTOS (5) fallos en APP_INGRESO_VENTANA_MIN (15) → bloqueo de APP_INGRESO_BLOQUEO_MIN.
    Cuentan los rechazos de la app con la cuenta identificada: otro inquilino, invitado, correo fuera del dominio,
    token sin oid. (Las contraseñas erradas ocurren en Microsoft y nunca llegan aquí: las cubre el Smart Lockout de
    Entra, ver iis/LEEME_instalacion.md.)
  - POR IP: solo un tope técnico alto, APP_INGRESO_TOPE_IP (50) en la misma ventana, contra ataques automatizados
    (una oficina con NAT comparte IP: el límite de 5 nunca se aplica por IP). Cuentan los mismos rechazos y además el
    error devuelto por Microsoft (sin cuenta identificada). Sin IP real (pedido desde el propio proxy o configuración
    de IP real incoherente) no se cuenta por IP.
  - NO cuentan: cookie de ingreso ausente o vencida, state que no corresponde (ingresos vencidos, dos pestañas de
    ingreso) ni Microsoft sin responder (falla de red, 503). Quedan en la bitácora.
"""
import html
import math
import re
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..config import faltantes
from ..seguridad.dependencias import Usuario, nombre_cookie_sesion, usuario_actual, verificar_csrf
from ..seguridad.red import es_proxy, ip_cliente
from .entra import url_salida, validar_claims

router = APIRouter()
SIN_CACHE = {'Cache-Control': 'no-store'}

TEXTOS = {
    'dominio': 'Solo pueden ingresar las cuentas de Sifrah.',
    'vencido': 'El ingreso venció o ya se usó. Vuelve a intentarlo.',
    'microsoft': 'Microsoft no completó el ingreso. Vuelve a intentarlo.',
    'red': 'No se pudo conectar con Microsoft. Vuelve a intentarlo en unos minutos.',
    'config': 'El sitio aún no está configurado. Vuelve a intentarlo más tarde.',
}
TITULO = 'Pronóstico de ventas'
_HOJA = re.compile(r'<link\b[^>]*\brel=["\']stylesheet["\'][^>]*>', re.IGNORECASE)
_HREF = re.compile(r'\bhref=["\'](/assets/[A-Za-z0-9._-]+\.css)["\']', re.IGNORECASE)
_cache_hoja = {}


def hoja_estilos(dist: Path) -> str:
    """Ruta de la hoja de estilos del frontend compilado (la misma del sitio, servida por el propio sitio y permitida
    por la CSP: style-src 'self'). Se lee de dist/index.html porque su nombre lleva hash. '' si no hay frontend."""
    indice = Path(dist) / 'index.html'
    try:
        marca = indice.stat().st_mtime_ns
    except OSError:
        return ''
    if _cache_hoja.get(indice) and _cache_hoja[indice][0] == marca:
        return _cache_hoja[indice][1]
    try:
        texto = indice.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    ruta = ''
    for etiqueta in _HOJA.findall(texto):
        hallada = _HREF.search(etiqueta)
        if hallada:
            ruta = hallada.group(1)
            break
    _cache_hoja[indice] = (marca, ruta)
    return ruta


def nombre_cookie_ingreso(https: bool) -> str:
    return '__Host-ingreso' if https else 'ingreso'


def pagina(request: Request, mensaje: str, estado: int, cabeceras: dict = None, reintentar: bool = True) -> HTMLResponse:
    """Página corta con el estilo del sitio (hoja de estilos del frontend; nada en línea: la CSP lo prohíbe)."""
    hoja = hoja_estilos(request.app.state.seguridad.config.carpeta_dist)
    enlace_hoja = f'<link rel="stylesheet" href="{html.escape(hoja)}">' if hoja else ''
    boton = '<a class="boton" href="/api/auth/login">Volver a intentar</a>' if reintentar else ''
    texto = ('<!doctype html><html lang="es"><head><meta charset="utf-8">'
             '<meta name="viewport" content="width=device-width, initial-scale=1">'
             f'<title>{TITULO} · Sifrah</title>{enlace_hoja}</head>'
             '<body><main class="ingreso"><div class="ingreso-caja"><div class="logo">SIFRAH</div>'
             f'<h1>{TITULO}</h1><p>{html.escape(mensaje)}</p>{boton}'
             '<p class="c-gr"><a href="/">Ir al inicio</a></p></div></main></body></html>')
    return HTMLResponse(texto, status_code=estado, headers=dict(SIN_CACHE, **(cabeceras or {})))


def _bloqueo(request: Request, segundos: int) -> HTMLResponse:
    minutos = max(1, math.ceil(segundos / 60))
    unidad = 'minuto' if minutos == 1 else 'minutos'
    return pagina(request, f'Demasiados intentos fallidos. Vuelve a intentarlo en {minutos} {unidad}.', 429,
                  {'Retry-After': str(segundos)}, reintentar=False)


def claves_ip(ip: str, estado) -> list:
    """Clave del tope técnico por IP. No se cuenta por IP si la IP es la del propio proxy (la real no se conoce) o si la
    configuración de la IP real no es coherente (estado.contar_ip = False): queda el conteo por cuenta."""
    if not estado.contar_ip or es_proxy(ip, estado.config.proxies_confiables):
        return []
    return ['ip:' + ip]


def _ctx(request: Request):
    estado = request.app.state.seguridad
    return estado, estado.config, estado.almacen, ip_cliente(request, estado.redes_xff)


def _borrar_ingreso(respuesta, config):
    respuesta.delete_cookie(nombre_cookie_ingreso(config.https), path='/', secure=config.https, httponly=True,
                            samesite='none' if config.https else 'lax')


@router.get('/auth/login')
async def ingreso(request: Request):
    estado, config, almacen, ip = _ctx(request)
    if faltantes(config):
        return pagina(request, TEXTOS['config'], 503, reintentar=False)
    espera = almacen.segundos_bloqueo(claves_ip(ip, estado))
    if espera:
        almacen.registrar('bloqueado', ip, motivo='ingreso con IP sobre el tope', ruta=request.url.path)
        return _bloqueo(request, espera)
    try:
        flujo = await run_in_threadpool(estado.entra.iniciar_flujo)
    except Exception as falla:                                   # noqa: BLE001  Microsoft no responde, etc.
        almacen.registrar('falla', ip, motivo=f'al iniciar: {type(falla).__name__}', ruta=request.url.path)
        return pagina(request, TEXTOS['red'], 503)
    respuesta = RedirectResponse(flujo['auth_uri'], status_code=302, headers=SIN_CACHE)
    # SameSite=None: el form_post de Microsoft es un POST entre sitios y sin esta cookie no se sabe de qué ingreso viene
    respuesta.set_cookie(nombre_cookie_ingreso(config.https), almacen.guardar_ingreso(flujo), max_age=600, path='/',
                         httponly=True, secure=config.https, samesite='none' if config.https else 'lax')
    return respuesta


@router.post('/auth/callback')
async def regreso(request: Request):
    estado, config, almacen, ip = _ctx(request)
    if faltantes(config):
        return pagina(request, TEXTOS['config'], 503, reintentar=False)
    formulario = await request.form()
    datos = {k: v for k, v in formulario.items() if isinstance(v, str)}
    flujo = almacen.sacar_ingreso(request.cookies.get(nombre_cookie_ingreso(config.https)))   # un solo uso, siempre

    def respuesta_con_cookie_borrada(respuesta):
        _borrar_ingreso(respuesta, config)
        return respuesta

    def no_cuenta(motivo):
        """Ingreso vencido o state que no corresponde: no es un intento de adivinar nada (no suma fallos)."""
        almacen.registrar('rechazo', ip, motivo=motivo + ' (no cuenta)', ruta=request.url.path)
        return respuesta_con_cookie_borrada(pagina(request, TEXTOS['vencido'], 403))

    def fallo(motivo, texto, correo='', oid=''):
        claves = claves_ip(ip, estado) + (['cuenta:' + correo] if correo else [])
        bloqueadas = almacen.registrar_fallo(claves)
        almacen.registrar('rechazo', ip, correo, motivo, oid, request.url.path)
        if bloqueadas:
            almacen.registrar('bloqueo', ip, correo, ', '.join(c.split(':', 1)[0] for c in bloqueadas), oid,
                              request.url.path)
            return respuesta_con_cookie_borrada(_bloqueo(request, almacen.segundos_bloqueo(bloqueadas)))
        return respuesta_con_cookie_borrada(pagina(request, texto, 403))

    espera = almacen.segundos_bloqueo(claves_ip(ip, estado))
    if espera:
        almacen.registrar('bloqueado', ip, motivo='regreso con IP sobre el tope', ruta=request.url.path)
        return respuesta_con_cookie_borrada(_bloqueo(request, espera))
    if flujo is None:
        return no_cuenta('ingreso ausente, vencido o ya usado')
    try:
        resultado = await run_in_threadpool(estado.entra.canjear_codigo, flujo, datos)
    except ValueError:
        return no_cuenta('state no corresponde')
    except Exception as falla:                                   # noqa: BLE001  red caída, nonce distinto…
        almacen.registrar('falla', ip, motivo=f'al canjear: {type(falla).__name__}', ruta=request.url.path)
        return respuesta_con_cookie_borrada(pagina(request, TEXTOS['red'], 503))
    if not isinstance(resultado, dict) or 'error' in resultado or 'id_token_claims' not in resultado:
        error = resultado.get('error', 'sin id_token') if isinstance(resultado, dict) else 'respuesta inválida'
        return fallo(f'error de Microsoft: {str(error)[:60]}', TEXTOS['microsoft'])
    claims = resultado['id_token_claims']
    try:
        await run_in_threadpool(estado.entra.olvidar_cuenta, claims)     # el token no se guarda
    except Exception:                                                     # noqa: BLE001  caché de msal en memoria
        pass
    entra_ok, motivo, correo = validar_claims(claims, config.tenant_id, config.dominio)
    oid = str(claims.get('oid') or '')
    espera = almacen.segundos_bloqueo(['cuenta:' + correo] if correo else [])
    if espera:
        almacen.registrar('bloqueado', ip, correo, 'cuenta bloqueada', oid, request.url.path)
        return respuesta_con_cookie_borrada(_bloqueo(request, espera))
    if not entra_ok:
        return fallo(motivo, TEXTOS['dominio'], correo, oid)
    cookie = nombre_cookie_sesion(config.https)
    clave = almacen.crear_sesion(correo, str(claims.get('name') or '')[:200], oid, anterior=request.cookies.get(cookie, ''))
    almacen.limpiar_fallos(['cuenta:' + correo])        # el tope por IP no se reinicia con un ingreso correcto
    almacen.registrar('ingreso', ip, correo, '', oid, request.url.path)
    respuesta = RedirectResponse('/', status_code=303, headers=SIN_CACHE)
    respuesta.set_cookie(cookie, clave, max_age=config.tope_seg, path='/', httponly=True, secure=config.https,
                         samesite='lax')
    return respuesta_con_cookie_borrada(respuesta)


@router.post('/auth/logout', dependencies=[Depends(verificar_csrf)])
def salida(request: Request):
    estado, config, almacen, ip = _ctx(request)
    cookie = nombre_cookie_sesion(config.https)
    sesion = almacen.borrar_sesion(request.cookies.get(cookie))
    if sesion is not None:
        almacen.registrar('salida', ip, sesion.correo, '', sesion.oid, request.url.path)
    respuesta = JSONResponse({'salida': url_salida(config.tenant_id, config.url_publica)}, headers=SIN_CACHE)
    respuesta.delete_cookie(cookie, path='/', secure=config.https, httponly=True, samesite='lax')
    return respuesta


@router.get('/yo')
def yo(request: Request, usuario: Usuario = Depends(usuario_actual)):
    return JSONResponse({'correo': usuario.correo, 'nombre': usuario.nombre, 'rol': usuario.rol,
                         'csrf': request.state.sesion.csrf}, headers=SIN_CACHE)
