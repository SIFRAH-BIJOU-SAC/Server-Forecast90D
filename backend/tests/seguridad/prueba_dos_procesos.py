"""Varios procesos reales de uvicorn con la misma base (lo que pasa detrás del balanceador):
  D1  el ingreso empieza en el proceso A y termina en el B; la sesión creada en B sirve en A.
  D2  el cierre de sesión en A se ve en B.
  D3  los fallos de ingreso de una cuenta se suman entre procesos (3 en A + 2 en B → la cuenta queda bloqueada).
  D4  el arranque real del despliegue (uvicorn app.main:app --workers 2): una sesión de la base sirve en todos los
      workers; sin cabecera Server.
Sin red: solo 127.0.0.1. Uso: PRUEBAS_SCRATCH=<carpeta temporal> python tests/seguridad/prueba_dos_procesos.py
"""
import candado                                          # noqa: F401  (primero: audit hook E-16)

import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from app.config import desde_dict
from app.seguridad.almacen import Almacen
import falso_entra as fe

R = candado.Resultado('prueba_dos_procesos')
AQUI = Path(__file__).resolve().parent
CARPETA = candado.SCRATCH / ('dos_procesos_' + secrets.token_hex(3))
CARPETA.mkdir(parents=True)


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def escribir_env(nombre, puerto) -> Path:
    ruta = CARPETA / f'{nombre}.env'
    ruta.write_text('\n'.join([
        f'APP_ENTRA_TENANT_ID={fe.INQUILINO}', 'APP_ENTRA_CLIENT_ID=cliente-prueba', 'APP_ENTRA_CLIENT_SECRET=secreto-prueba',
        f'APP_URL_PUBLICA=http://127.0.0.1:{puerto}', 'APP_DOMINIO=sifrah.com', 'APP_HTTPS=0',
        'APP_ADMINS=jefe.pronostico@sifrah.com', f'APP_SQLITE={CARPETA / (nombre + ".sqlite")}',
        f'APP_FRONTEND_DIST={CARPETA / "dist"}', f'APP_DATOS={CARPETA / ("datos_" + nombre)}',
        'APP_ULTIMO_PRONOSTICO=2026-12-10', 'APP_IP_REAL_IIS=1']) + '\n', encoding='utf-8')
    return ruta


def lanzar(args, env_archivo, cwd):
    env = dict(os.environ, APP_ENV_ARCHIVO=str(env_archivo), PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8',
               PRUEBAS_SCRATCH=str(candado.SCRATCH), PYTHONPATH=str(AQUI / 'arranque'))
    log = open(CARPETA / f'log_{secrets.token_hex(2)}.txt', 'w', encoding='utf-8')
    return subprocess.Popen([sys.executable, *args], cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)


def esperar(puerto, segundos=40) -> bool:
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            if httpx.get(f'http://127.0.0.1:{puerto}/salud', timeout=2).status_code == 200:
                return True
        except httpx.HTTPError:
            time.sleep(0.3)
    return False


def matar(proceso):
    subprocess.run(['taskkill', '/T', '/F', '/PID', str(proceso.pid)], capture_output=True)
    proceso.wait(10)


XFF = {'X-Forwarded-For': '10.9.9.9'}          # IP real que IIS mandaría (prueba local: la conexión es de 127.0.0.1)


def login(cliente, base):
    """GET login en `base`. Sale: (cookie de ingreso, state)."""
    r = cliente.get(base + '/api/auth/login', headers=XFF)
    return r.cookies.get('ingreso'), parse_qs(urlparse(r.headers['location']).query)['state'][0]


def callback(cliente, base, cookie_ingreso, state, reclamos):
    return cliente.post(base + '/api/auth/callback', cookies={'ingreso': cookie_ingreso}, headers=XFF,
                        data={'state': state, 'code': json.dumps(reclamos)})


procesos = []
try:
    pa, pb = puerto_libre(), puerto_libre()
    env_ab = escribir_env('ab', pa)
    procesos += [lanzar([str(AQUI / 'servidor_prueba.py'), str(p)], env_ab, AQUI) for p in (pa, pb)]
    A, B = f'http://127.0.0.1:{pa}', f'http://127.0.0.1:{pb}'
    listos = esperar(pa) and esperar(pb)
    R.caso('D0', 'dos procesos uvicorn arriba, misma base', listos)
    c = httpx.Client(follow_redirects=False, timeout=10)

    # D1
    ci, state = login(c, A)
    r = callback(c, B, ci, state, fe.claims())
    sesion = r.cookies.get('sesion')
    yo_a = c.get(A + '/api/yo', cookies={'sesion': sesion or ''})
    yo_b = c.get(B + '/api/yo', cookies={'sesion': sesion or ''})
    R.caso('D1', 'ingreso iniciado en A y terminado en B; la sesión sirve en A y en B (mismo csrf)',
           r.status_code == 303 and yo_a.status_code == 200 and yo_b.status_code == 200
           and yo_a.json()['csrf'] == yo_b.json()['csrf'], (r.status_code, yo_a.status_code))
    # CSRF entre procesos
    token = yo_a.json().get('csrf', '') if yo_a.status_code == 200 else ''
    r1 = c.post(B + '/api/accion', cookies={'sesion': sesion}, headers={'X-CSRF-Token': token})
    r2 = c.post(B + '/api/accion', cookies={'sesion': sesion})
    R.caso('D1b', 'el token CSRF entregado por A vale en B; sin token → 403', r1.status_code == 200 and r2.status_code == 403)

    # D2
    r = c.post(A + '/api/auth/logout', cookies={'sesion': sesion}, headers={'X-CSRF-Token': token})
    R.caso('D2', 'logout en A → la sesión ya no sirve en B (401)',
           r.status_code == 200 and c.get(B + '/api/yo', cookies={'sesion': sesion}).status_code == 401)

    # D3
    codigos = []
    for i, base in enumerate((A, A, A, B, B)):
        ci, state = login(c, base)
        codigos.append(callback(c, base, ci, state, fe.claims(tid='otro-inquilino')).status_code)
    ci, state = login(c, A)
    r = callback(c, A, ci, state, fe.claims())
    ci, state = login(c, B)
    r_otra = callback(c, B, ci, state, fe.claims(correo='bruno@sifrah.com', oid='oid-bruno'))
    R.caso('D3', 'fallos de una cuenta 3 en A + 2 en B → el 5.º da 429; esa cuenta sigue bloqueada en A; otra cuenta de '
           'la misma IP entra en B', codigos == [403, 403, 403, 403, 429] and r.status_code == 429
           and r_otra.status_code == 303, (codigos, r.status_code, r_otra.status_code))
    for p in procesos:
        matar(p)
    procesos.clear()

    # D4 arranque real con --workers 2
    pc = puerto_libre()
    env_w = escribir_env('workers', pc)
    backend = candado.BACKEND
    procesos.append(lanzar(['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(pc), '--workers', '2',
                            '--no-server-header', '--no-proxy-headers', '--log-level', 'warning'], env_w, backend))
    arriba = esperar(pc, 60)
    config = desde_dict({'APP_SQLITE': str(CARPETA / 'workers.sqlite')})
    alm = Almacen(config.ruta_db, 1800, 8 * 3600, 5, 900, 900)
    clave = alm.crear_sesion('ana.perez@sifrah.com', 'Ana', 'oid-ana')
    respuestas = []
    for _ in range(30):
        with httpx.Client(timeout=10) as nuevo:                # conexión nueva cada vez: reparte entre workers
            respuestas.append(nuevo.get(f'http://127.0.0.1:{pc}/api/yo', cookies={'sesion': clave}))
    estados = {r.status_code for r in respuestas}
    R.caso('D4', 'uvicorn app.main:app --workers 2: 30 pedidos con la sesión de la base → todos 200, sin Server',
           arriba and estados == {200} and all('server' not in r.headers for r in respuestas), (arriba, estados))
    log = ''.join(p.read_text(encoding='utf-8', errors='replace') for p in CARPETA.glob('log_*.txt'))
    faltan = [m for m in ('vistas', 'admin') if not (backend / 'app' / 'api' / f'{m}.py').exists()]
    R.caso('D4b', f'el arranque avisa claro los routers que faltan ({faltan or "ninguno"}) y no avisa de los que existen',
           all(f'falta app.api.{m}' in log for m in faltan)
           and not any(f'falta app.api.{m}' in log for m in ('vistas', 'admin') if m not in faltan), log[-500:])
    R.caso('D4c', 'ningún proceso hijo intentó escribir fuera de la carpeta de pruebas', 'E-16' not in log, log[-500:])
finally:
    for p in procesos:
        matar(p)

sys.exit(R.cerrar())
