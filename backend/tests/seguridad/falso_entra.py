"""Entra simulado (imita msal.ConfidentialClientApplication) y routers de prueba. Sin red.

El «código» que devuelve Microsoft lleva los claims en JSON: así el falso no guarda estado y sirve igual en
varios procesos (prueba de dos uvicorn). El state sí se valida contra el flujo, como msal.
"""
import json
import secrets

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

INQUILINO = 'inquilino-prueba-sifrah'


class FalsoMsal:
    excepcion_inicio = None
    excepcion_canje = None

    def __init__(self, client_id, client_credential=None, authority=None):
        self.cuentas = []

    def initiate_auth_code_flow(self, scopes, redirect_uri=None, prompt=None, domain_hint=None, response_mode=None, **kw):
        if FalsoMsal.excepcion_inicio is not None:
            raise FalsoMsal.excepcion_inicio
        state = secrets.token_hex(8)
        return {'state': state, 'nonce': secrets.token_hex(8), 'code_verifier': secrets.token_hex(16),
                'auth_uri': f'https://login.falso/authorize?state={state}&response_mode={response_mode}',
                'redirect_uri': redirect_uri, 'scope': ['openid', 'profile']}

    def acquire_token_by_auth_code_flow(self, flujo, respuesta, scopes=None, **kw):
        if FalsoMsal.excepcion_canje is not None:
            raise FalsoMsal.excepcion_canje
        if respuesta.get('state') != flujo.get('state'):
            raise ValueError('state mismatch')
        if 'error' in respuesta:
            return {'error': respuesta['error'], 'error_description': respuesta.get('error_description', '')}
        claims = json.loads(respuesta['code'])
        self.cuentas = [{'local_account_id': claims.get('oid', ''), 'home_account_id': f"{claims.get('oid', '')}.x"}]
        return {'id_token_claims': claims, 'id_token': 'x'}

    def get_accounts(self, username=None):
        return list(self.cuentas)

    def remove_account(self, cuenta):
        self.cuentas.remove(cuenta)


def claims(correo='ana.perez@sifrah.com', tid=INQUILINO, oid='oid-ana', nombre='Ana Pérez'):
    c = {'tid': tid, 'preferred_username': correo, 'name': nombre}
    if oid:
        c['oid'] = oid
    return c


# ── routers de prueba (imitan vistas y admin; los reales los construyen DATOS y REPARTO) ──
vistas = APIRouter()
admin = APIRouter()


@vistas.get('/datos')
def datos(mes: str = 'oct'):
    return {'mes': mes, 'valores': [1, 2, 3]}


@vistas.get('/grande')
def grande():
    return {'filas': [{'fecha': f'2026-10-{d:02d}', 'real': d * 1.5, 'pron': d * 1.7} for d in range(1, 29)] * 20}


@vistas.get('/con_etag')
def con_etag():
    return JSONResponse({'v': 1}, headers={'ETag': '"v20261210-abc"'})


@vistas.get('/validar')
def validar(n: int):
    return {'n': n}


@vistas.get('/falla')
def falla():
    raise RuntimeError('detalle interno secreto C:\\ruta\\oculta')


@vistas.post('/accion')
async def accion(request: Request):
    cuerpo = await request.body()
    return {'recibido': len(cuerpo)}


@vistas.post('/con_cuerpo')
def con_cuerpo(cuerpo: dict):
    """Cuerpo JSON leído por FastAPI (no por la ruta): FastAPI atrapa los errores de lectura y los vuelve 400."""
    return {'claves': len(cuerpo)}


@admin.get('/admin/tiendas')
def admin_tiendas():
    return {'proyectadas': []}


@admin.put('/admin/tiendas/{codigo}')
def admin_cambiar(codigo: str):
    return {'version': 'v2', 'codigo': codigo}


@admin.post('/admin/plantilla')
async def admin_plantilla(request: Request):
    return {'recibido': len(await request.body())}
