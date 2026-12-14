"""Dependencias de FastAPI que usan las demás piezas (CONTRATO § 3).

  usuario_actual  401 si no hay sesión viva. Sale: Usuario(correo, nombre, rol).
  requiere_admin  403 si el rol no es admin.
  verificar_csrf  en POST, PUT, PATCH o DELETE: 403 si falta la cabecera X-CSRF-Token o no coincide con la de la
                  sesión. En GET y HEAD no hace nada (así se puede poner en todo un router).

El estado (configuración y almacén) está en request.app.state.seguridad (lo arma main.crear_app).
"""
import hmac
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from .red import ip_cliente

METODOS_QUE_CAMBIAN = {'POST', 'PUT', 'PATCH', 'DELETE'}
CABECERA_CSRF = 'x-csrf-token'


@dataclass(frozen=True)
class Usuario:
    correo: str
    nombre: str
    rol: str                # 'admin' o 'usuario'


def nombre_cookie_sesion(https: bool) -> str:
    """Con HTTPS, prefijo __Host-: el navegador exige Secure, Path=/ y sin Domain (no la puede pisar un subdominio)."""
    return '__Host-sesion' if https else 'sesion'


def rol_de(correo: str, admins) -> str:
    return 'admin' if correo.lower() in admins else 'usuario'


def usuario_actual(request: Request) -> Usuario:
    estado = request.app.state.seguridad
    if hasattr(request.state, 'sesion'):
        sesion = request.state.sesion
    else:
        sesion, motivo = estado.almacen.usar_sesion(request.cookies.get(nombre_cookie_sesion(estado.config.https)))
        if motivo:
            estado.almacen.registrar('sesion_vencida', ip_cliente(request, estado.redes_xff),
                                     motivo=motivo, ruta=request.url.path)
        request.state.sesion = sesion
    if sesion is None:
        raise HTTPException(401, 'Inicia sesión.')
    return Usuario(sesion.correo, sesion.nombre, rol_de(sesion.correo, estado.config.admins))


def requiere_admin(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
    if usuario.rol != 'admin':
        raise HTTPException(403, 'No tienes permiso para esta acción.')
    return usuario


def verificar_csrf(request: Request, usuario: Usuario = Depends(usuario_actual)) -> None:
    if request.method not in METODOS_QUE_CAMBIAN:
        return
    enviado = request.headers.get(CABECERA_CSRF, '')
    sesion = getattr(request.state, 'sesion', None)
    if not enviado or sesion is None or not hmac.compare_digest(enviado.encode(), sesion.csrf.encode()):
        raise HTTPException(403, 'Solicitud no válida. Recarga la página.')
