"""Prueba de punta a punta: app real (seguridad + vistas de DATOS + admin de REPARTO) con Entra simulado, sobre una copia
de datos/base en una carpeta temporal (nunca dashboard/datos).

Recorrido: ingreso del admin → /api/yo → vistas → el admin adelanta la apertura de una tienda proyectada que aún no abre
(N08, de febrero de 2027 al 16-01-2027, con S/ 50,000 de presupuesto de prueba en enero) → se publica una versión nueva → las vistas lo reflejan y el ETag cambia → salida.

Esperados de negocio, escritos aparte (no repiten la fórmula del reparto):
  E1  antes del cambio, N08 no tiene pronóstico en enero (abre en febrero): no aparece en el catálogo de tiendas.
  E2  después, N08 aparece; su pronóstico de enero es 0 del 01 al 15 y hay venta pronosticada desde el 16.
  E3  su proyectado de enero en soles ≈ su presupuesto de enero (reparto por presupuesto, sin reescalar: abre en la fecha
      planificada): diferencia < 2 % (solo redondeo de unidades a 0.1 y precio por nodo).
  E4  el total de enero de la cadena sube exactamente lo que suma N08 en enero (las demás tiendas no cambian).
  E5  ETag: el de antes ya no vale (200 con ETag nuevo); el nuevo da 304.
  E6  un usuario sin rol admin recibe 403 en /api/admin/*; sin CSRF, el PUT da 403.
Uso (desde dashboard/backend):  python -m pytest tests/integracion
"""
import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

AQUI = Path(__file__).resolve().parent
BACKEND = AQUI.parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'tests' / 'seguridad'))

ADMIN, USUARIO = 'admin.prueba@sifrah.com', 'usuario.prueba@sifrah.com'


@pytest.fixture(scope='module')
def mundo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('integracion')
    datos = tmp / 'datos'
    shutil.copytree(BACKEND.parent / 'datos' / 'base', datos / 'base')
    os.environ.update(APP_DATOS=str(datos), APP_SQLITE=str(datos / 'app.sqlite'), APP_ULTIMO_PRONOSTICO='2026-12-10')
    from app.reparto import servicio
    servicio.reiniciar()
    sys.path.insert(0, str(BACKEND / 'jobs'))
    import inicializar_config
    inicializar_config.main(publicar=True)

    import falso_entra as fe
    from fastapi.testclient import TestClient
    from app.config import desde_dict
    from app.main import crear_app
    config = desde_dict({'APP_ENTRA_TENANT_ID': fe.INQUILINO, 'APP_ENTRA_CLIENT_ID': 'c', 'APP_ENTRA_CLIENT_SECRET': 's',
                         'APP_URL_PUBLICA': 'http://testserver', 'APP_HTTPS': '0', 'APP_ADMINS': ADMIN,
                         'APP_SQLITE': str(datos / 'app.sqlite'), 'APP_FRONTEND_DIST': str(tmp / 'dist'),
                         'APP_ULTIMO_PRONOSTICO': '2026-12-10'})
    app = crear_app(config, fabrica_msal=fe.FalsoMsal)
    assert app.state.seguridad.routers_faltantes == []
    return app, fe


def ingresar(app, fe, correo):
    from fastapi.testclient import TestClient
    c = TestClient(app, follow_redirects=False)
    r = c.get('/api/auth/login')
    assert r.status_code == 302
    state = parse_qs(urlparse(r.headers['location']).query)['state'][0]
    r = c.post('/api/auth/callback', data={'state': state, 'code': json.dumps(fe.claims(correo=correo, oid='oid-' + correo))})
    assert r.status_code == 303 and r.headers['location'] == '/'
    yo = c.get('/api/yo')
    assert yo.status_code == 200
    return c, yo.json()


def dias_n08_enero(c):
    r = c.get('/api/pronostico', params={'mes': '2027-01', 'tienda': 'N08'})
    assert r.status_code == 200, r.text
    return r.json()


def test_punta_a_punta(mundo):
    app, fe = mundo
    c, yo = ingresar(app, fe, ADMIN)
    assert yo['rol'] == 'admin' and yo['csrf']

    estado = c.get('/api/estado').json()
    assert estado['ultimo_pronostico'] == '2026-12-10'
    v1 = estado['version']
    for ruta in ('/api/catalogo', '/api/metricas', '/api/tiendas', '/api/resumen', '/api/admin/tiendas', '/api/admin/cambios',
                 '/api/pronostico?mes=2026-12&moneda=s', '/api/resumen?mes=2026-12&moneda=s&vista=real'):
        assert c.get(ruta).status_code == 200, ruta

    # E1
    assert 'N08' not in {t['codigo'] for t in c.get('/api/catalogo').json()['tiendas']}
    cad1 = c.get('/api/pronostico', params={'mes': '2027-01'})
    total1, etag1 = cad1.json()['kpis']['total'], cad1.headers['etag']
    assert c.get('/api/pronostico', params={'mes': '2027-01'}, headers={'If-None-Match': etag1}).status_code == 304

    cfg = next(t for t in c.get('/api/admin/tiendas').json()['proyectadas'] if t['codigo'] == 'N08')
    assert cfg['apertura'] == '2027-02-01'
    assert cfg['montos']['2027-01'] == 0
    presupuesto_enero = 50000.0                        # monto de prueba que el admin pone para enero
    cuerpo = {'apertura': '2027-01-16', 'montos': dict(cfg['montos'], **{'2027-01': presupuesto_enero})}

    # E6: sin CSRF no se guarda nada
    assert c.put('/api/admin/tiendas/N08', json=cuerpo).status_code == 403
    r = c.put('/api/admin/tiendas/N08', json=cuerpo, headers={'X-CSRF-Token': yo['csrf']})
    assert r.status_code == 200, r.text
    v2 = r.json()['version']
    assert v2 and v2 != v1
    assert c.get('/api/estado').json()['version'] == v2

    # E2
    assert 'N08' in {t['codigo'] for t in c.get('/api/catalogo').json()['tiendas']}
    d = dias_n08_enero(c)
    antes = [x['pron'] or 0 for x in d['mes_dias'] if x['fecha'] < '2027-01-16']
    desde = [x['pron'] or 0 for x in d['mes_dias'] if x['fecha'] >= '2027-01-16']
    assert len(antes) == 15 and sum(antes) == 0
    assert sum(desde) > 0

    # E3
    fila = next(t for t in c.get('/api/resumen', params={'mes': '2027-01', 'moneda': 's'}).json()['proyectadas']
                if t['codigo'] == 'N08')
    assert fila['presupuesto'] == presupuesto_enero
    assert abs(fila['proyectado'] / presupuesto_enero - 1) < 0.02, (fila['proyectado'], presupuesto_enero)

    # E4 y E5
    cad2 = c.get('/api/pronostico', params={'mes': '2027-01'}, headers={'If-None-Match': etag1})
    assert cad2.status_code == 200 and cad2.headers['etag'] != etag1
    assert cad2.json()['kpis']['total'] - total1 == pytest.approx(d['kpis']['total'], abs=0.5)
    assert c.get('/api/pronostico', params={'mes': '2027-01'}, headers={'If-None-Match': cad2.headers['etag']}).status_code == 304

    # historial del admin
    cambios = c.get('/api/admin/cambios').json()['cambios']
    assert any(x['usuario'] == ADMIN and x['version'] == v2 and 'N08' in x['detalle'] for x in cambios)

    # E6: un usuario no ve la administración
    cu, yu = ingresar(app, fe, USUARIO)
    assert yu['rol'] == 'usuario'
    assert cu.get('/api/pronostico', params={'mes': '2027-01'}).status_code == 200
    assert cu.get('/api/admin/tiendas').status_code == 403
    assert cu.put('/api/admin/tiendas/N08', json={'apertura': '2027-01-20'}, headers={'X-CSRF-Token': yu['csrf']}).status_code == 403

    # salida
    r = c.post('/api/auth/logout', headers={'X-CSRF-Token': yo['csrf']})
    assert r.status_code == 200 and r.json()['salida'].startswith('https://login.microsoftonline.com/')
    assert c.get('/api/yo').status_code == 401
    assert c.get('/api/pronostico').status_code == 401
