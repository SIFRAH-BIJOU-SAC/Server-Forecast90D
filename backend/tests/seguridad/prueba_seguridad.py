"""Pruebas de seguridad con Entra simulado (sin red), reloj simulado y base SQLite en la carpeta temporal.
Esperados escritos a mano desde los requisitos del responsable («@sifrah.com», «2 roles», «máximo 5 intentos»,
«OWASP»), no copiando las condiciones del código. Corre en segundos:
    PRUEBAS_SCRATCH=<carpeta temporal> python tests/seguridad/prueba_seguridad.py
"""
import candado                                          # noqa: F401  (primero: audit hook E-16)

import gzip
import hashlib
import json
import logging
import secrets
import sqlite3
import sys
import warnings
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

warnings.filterwarnings('ignore')
from starlette.testclient import TestClient            # noqa: E402

from app.config import desde_dict                     # noqa: E402
from app.main import crear_app                         # noqa: E402
from app.seguridad.dependencias import Usuario, requiere_admin, usuario_actual, verificar_csrf   # noqa: E402
from app.seguridad.red import ip_cliente               # noqa: E402
import falso_entra as fe                               # noqa: E402

R = candado.Resultado('prueba_seguridad')
CARPETA = candado.SCRATCH / 'prueba_seguridad'
CARPETA.mkdir(parents=True, exist_ok=True)
ADMIN = 'Jefe.Pronostico@sifrah.com'                    # correo de prueba (no real)
ROUTERS = [(fe.vistas, (usuario_actual, verificar_csrf)), (fe.admin, (requiere_admin, verificar_csrf))]


class Reloj:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def armar(extra=None, ip='10.20.30.40', routers=ROUTERS, con_dist=True):
    sub = CARPETA / secrets.token_hex(4)
    (sub / 'dist' / 'assets').mkdir(parents=True)
    if con_dist:
        (sub / 'dist' / 'index.html').write_text(
            '<!doctype html><title>Pronóstico</title><link rel="stylesheet" crossorigin href="/assets/index-Prb7x.css">'
            '<div id="raiz"></div>', encoding='utf-8')
        (sub / 'dist' / 'assets' / 'app-3f9a1c.js').write_text('console.log(1);' * 200, encoding='utf-8')
        (sub / 'dist' / 'assets' / 'index-Prb7x.css').write_text('.ingreso{display:grid}', encoding='utf-8')
    (sub / 'secreto.txt').write_text('no servir', encoding='utf-8')
    env = {'APP_ENTRA_TENANT_ID': fe.INQUILINO, 'APP_ENTRA_CLIENT_ID': 'cliente-prueba',
           'APP_ENTRA_CLIENT_SECRET': 'secreto-prueba', 'APP_URL_PUBLICA': 'https://pronostico.prueba/',
           'APP_DOMINIO': 'sifrah.com', 'APP_HTTPS': '1', 'APP_ADMINS': ADMIN,
           'APP_SQLITE': str(sub / 'app.sqlite'), 'APP_FRONTEND_DIST': str(sub / 'dist'),
           'APP_MAX_CUERPO_BYTES': '100000', 'APP_MAX_PLANTILLA_BYTES': '300000',
           'APP_IP_REAL_IIS': '1'}                     # lo que pone el web.config del instalador
    env.update(extra or {})
    config = desde_dict(env)
    reloj = Reloj()
    app = crear_app(config, fabrica_msal=fe.FalsoMsal, reloj=reloj, routers=routers)
    esquema = 'https' if config.https else 'http'
    cliente = TestClient(app, base_url=f'{esquema}://testserver', follow_redirects=False, client=(ip, 50000),
                         raise_server_exceptions=False)
    return SimpleNamespace(c=cliente, reloj=reloj, config=config, app=app, carpeta=sub,
                           almacen=app.state.seguridad.almacen)


def ingresar(x, reclamos=None, cambiar_state=False, error=None, sin_cookie=False, xff=None):
    """login → callback (form_post). Sale: la respuesta del callback."""
    cab = {'X-Forwarded-For': xff} if xff else {}
    r = x.c.get('/api/auth/login', headers=cab)
    if r.status_code != 302:
        return r
    state = parse_qs(urlparse(r.headers['location']).query)['state'][0]
    datos = {'state': 'otro' if cambiar_state else state, 'session_state': 's'}
    if error:
        datos['error'] = error
    else:
        datos['code'] = json.dumps(reclamos or fe.claims())
    if sin_cookie:
        x.c.cookies.clear()
    return x.c.post('/api/auth/callback', data=datos, headers=cab)


def set_cookie(r, nombre):
    for valor in r.headers.get_list('set-cookie'):
        if valor.startswith(nombre + '='):
            return valor
    return ''


def atributos(cabecera):
    return {p.strip().split('=')[0].lower() for p in cabecera.split(';')[1:]}


def csrf(x):
    return x.c.get('/api/yo').json()['csrf']


def fallos_db(x, clave):
    con = sqlite3.connect(x.config.ruta_db)
    try:
        return con.execute("SELECT COUNT(*) FROM intentos WHERE clave=? AND tipo='fallo'", (clave,)).fetchone()[0]
    finally:
        con.close()


# ── S01 salud ──
x = armar()
r = x.c.get('/salud')
R.caso('S01', '/salud 200 {"estado":"ok"} sin datos, no-store', r.status_code == 200 and r.json() == {'estado': 'ok'}
       and r.headers.get('cache-control') == 'no-store')

# ── S02 flujo completo ──
r = x.c.get('/api/auth/login')
ci = set_cookie(r, '__Host-ingreso')
R.caso('S02a', 'login → 302 a Microsoft con form_post', r.status_code == 302
       and r.headers['location'].startswith('https://login.falso/') and 'response_mode=form_post' in r.headers['location'])
R.caso('S02b', 'cookie de ingreso __Host-, HttpOnly, Secure, SameSite=None, Path=/',
       ci != '' and {'httponly', 'secure', 'path'} <= atributos(ci) and 'samesite=none' in ci.lower(), ci)
x.c.cookies.clear()
r = ingresar(x)
cs = set_cookie(r, '__Host-sesion')
R.caso('S02c', 'callback → 303 a /', r.status_code == 303 and r.headers['location'] == '/', r.status_code)
R.caso('S02d', 'cookie de sesión __Host-, HttpOnly, Secure, SameSite=Lax, Path=/, sin Domain',
       {'httponly', 'secure', 'path'} <= atributos(cs) and 'samesite=lax' in cs.lower() and 'domain' not in atributos(cs), cs)
R.caso('S02e', 'callback borra la cookie de ingreso', set_cookie(r, '__Host-ingreso').startswith('__Host-ingreso=""')
       or 'max-age=0' in set_cookie(r, '__Host-ingreso').lower(), set_cookie(r, '__Host-ingreso'))
r = x.c.get('/api/yo')
yo = r.json()
R.caso('S02f', '/api/yo → correo, nombre, rol usuario y csrf; no-store',
       r.status_code == 200 and yo['correo'] == 'ana.perez@sifrah.com' and yo['rol'] == 'usuario'
       and len(yo['csrf']) >= 40 and r.headers['cache-control'] == 'no-store', yo)
R.caso('S02g', 'ruta de datos con sesión → 200', x.c.get('/api/datos').status_code == 200)

# ── S03 base: solo el hash, WAL, ingreso de un solo uso ──
clave = x.c.cookies.get('__Host-sesion')
crudo = x.config.ruta_db.read_bytes() + (x.config.ruta_db.with_name('app.sqlite-wal').read_bytes()
                                         if x.config.ruta_db.with_name('app.sqlite-wal').exists() else b'')
con = sqlite3.connect(x.config.ruta_db)
hashes = [f[0] for f in con.execute('SELECT id_hash FROM sesiones')]
ingresos = con.execute('SELECT COUNT(*) FROM ingresos').fetchone()[0]
modo = con.execute('PRAGMA journal_mode').fetchone()[0]
con.close()
R.caso('S03a', 'la base guarda el SHA-256 del id, nunca el id', clave.encode() not in crudo
       and hashlib.sha256(clave.encode()).hexdigest() in hashes)
R.caso('S03b', 'id de sesión de 256 bits (43 caracteres base64url)', len(clave) == 43)
R.caso('S03c', 'modo WAL', modo == 'wal', modo)
R.caso('S03d', 'el ingreso usado se borra (queda solo el abandonado en S02a, que vence a los 10 min)', ingresos == 1, ingresos)

# ── S04 rotación ──
anterior = clave
r = ingresar(x)
nueva = x.c.cookies.get('__Host-sesion')
x2 = TestClient(x.app, base_url='https://testserver', follow_redirects=False, client=('127.0.0.1', 1))
x2.cookies.set('__Host-sesion', anterior)
R.caso('S04', 'al volver a ingresar el id cambia y el anterior deja de servir (401)',
       r.status_code == 303 and nueva != anterior and x2.get('/api/yo').status_code == 401)

# ── S05 roles ──
R.caso('S05a', 'usuario contra ruta admin GET → 403', x.c.get('/api/admin/tiendas').status_code == 403)
R.caso('S05b', 'usuario contra ruta admin PUT con CSRF válido → 403',
       x.c.put('/api/admin/tiendas/T01', headers={'X-CSRF-Token': csrf(x)}).status_code == 403)
xa = armar()
ingresar(xa, fe.claims(correo='jefe.pronostico@SIFRAH.com', oid='oid-jefe'))
R.caso('S05c', 'correo de APP_ADMINS (sin importar mayúsculas) → rol admin', xa.c.get('/api/yo').json()['rol'] == 'admin')
R.caso('S05d', 'admin: GET admin 200 y PUT con CSRF 200', xa.c.get('/api/admin/tiendas').status_code == 200
       and xa.c.put('/api/admin/tiendas/T01', headers={'X-CSRF-Token': csrf(xa)}).status_code == 200)
R.caso('S05e', 'admin: PUT sin CSRF → 403', xa.c.put('/api/admin/tiendas/T01').status_code == 403)
R.caso('S05f', 'sin sesión: ruta admin → 401, ruta de datos → 401',
       TestClient(x.app, base_url='https://testserver').get('/api/admin/tiendas').status_code == 401
       and TestClient(x.app, base_url='https://testserver').get('/api/datos').status_code == 401)

# ── S06 CSRF ──
r = x.c.post('/api/accion', content=b'{}')
R.caso('S06a', 'POST sin X-CSRF-Token → 403 {detalle}', r.status_code == 403 and 'detalle' in r.json(), r.text)
R.caso('S06b', 'POST con token ajeno → 403', x.c.post('/api/accion', headers={'X-CSRF-Token': 'a' * 43}).status_code == 403)
R.caso('S06c', 'POST con token de la sesión → 200', x.c.post('/api/accion', headers={'X-CSRF-Token': csrf(x)}).status_code == 200)
R.caso('S06d', 'token de OTRA sesión (admin) no sirve', x.c.post('/api/accion', headers={'X-CSRF-Token': csrf(xa)}).status_code == 403)
r = x.c.post('/api/auth/logout')
R.caso('S06e', 'logout sin CSRF → 403 y la sesión sigue', r.status_code == 403 and x.c.get('/api/yo').status_code == 200)
R.caso('S06f', 'logout por GET no cierra sesión', x.c.get('/api/auth/logout').status_code in (404, 405)
       and x.c.get('/api/yo').status_code == 200)
r = x.c.post('/api/auth/logout', headers={'X-CSRF-Token': csrf(x)})
R.caso('S06g', 'logout POST con CSRF → 200, url de salida de Microsoft, cookie borrada y sesión muerta',
       r.status_code == 200 and r.json()['salida'].startswith('https://login.microsoftonline.com/')
       and 'max-age=0' in set_cookie(r, '__Host-sesion').lower()
       and x2.get('/api/yo', cookies={'__Host-sesion': nueva}).status_code == 401)

# ── S07 rechazos que cuentan como intento ──
x = armar()
casos = [('dominio ajeno', dict(reclamos=fe.claims(correo='ana@gmail.com'))),
         ('invitado #ext#', dict(reclamos=fe.claims(correo='ana_gmail.com#ext#@sifrah.com'))),
         ('tenant distinto', dict(reclamos=fe.claims(tid='otro-inquilino')))]
for i, (nombre, kw) in enumerate(casos, 1):
    r = ingresar(x, **kw)
    R.caso(f'S07{"abc"[i - 1]}', f'{nombre} → 403 sin sesión y suma 1 al tope técnico de la IP (van {i})',
           r.status_code == 403 and not set_cookie(r, '__Host-sesion') and fallos_db(x, 'ip:10.20.30.40') == i,
           (r.status_code, fallos_db(x, 'ip:10.20.30.40')))
r = ingresar(x, cambiar_state=True)
R.caso('S07d', 'state que no corresponde → 403 y NO cuenta (ni IP ni cuenta)', r.status_code == 403
       and fallos_db(x, 'ip:10.20.30.40') == 3 and 'venció' in r.text, (r.status_code, fallos_db(x, 'ip:10.20.30.40')))
x = armar()
r = ingresar(x, error='access_denied')
R.caso('S07e', 'error devuelto por Microsoft → 403 y cuenta para el tope de la IP', r.status_code == 403
       and fallos_db(x, 'ip:10.20.30.40') == 1)
r = ingresar(x, sin_cookie=True)
R.caso('S07f', 'callback sin cookie de ingreso (vencido) → 403 y NO cuenta', r.status_code == 403
       and fallos_db(x, 'ip:10.20.30.40') == 1)
R.caso('S07g', 'dominio ajeno también cuenta por cuenta', (ingresar(x, fe.claims(correo='ana@gmail.com')).status_code == 403)
       and fallos_db(x, 'cuenta:ana@gmail.com') == 1)
eventos = [e['evento'] for e in x.almacen.eventos()]
R.caso('S07h', 'bitácora con los rechazos y sin tokens', eventos.count('rechazo') == 3
       and not any('id_token' in json.dumps(e) for e in x.almacen.eventos()))
R.caso('S07i', 'callback por GET no se acepta', x.c.get('/api/auth/callback?code=x&state=y').status_code in (404, 405))
fe.FalsoMsal.excepcion_canje = ConnectionError('sin red')
r = ingresar(x)
fe.FalsoMsal.excepcion_canje = None
R.caso('S07j', 'Microsoft no responde → 503 y NO cuenta', r.status_code == 503 and fallos_db(x, 'ip:10.20.30.40') == 2)

# ── S08 cinco fallos de una cuenta → bloqueo de 15 min de esa cuenta ──
x = armar()
ANA_RECHAZO = fe.claims(tid='otro-inquilino')            # ana.perez@sifrah.com rechazada (otro inquilino)
respuestas = [ingresar(x, ANA_RECHAZO) for _ in range(5)]
codigos = [r.status_code for r in respuestas]
r5 = respuestas[-1]
R.caso('S08a', 'fallos 1-4 → 403; el 5.º → 429', codigos == [403, 403, 403, 403, 429], codigos)
R.caso('S08b', '429 con Retry-After 900 y el texto «Demasiados intentos fallidos. Vuelve a intentarlo en 15 minutos.»',
       r5.headers.get('retry-after') == '900'
       and '<p>Demasiados intentos fallidos. Vuelve a intentarlo en 15 minutos.</p>' in r5.text,
       (r5.headers.get('retry-after'), r5.text[-300:]))
x.reloj.t += 14 * 60 + 59
r = ingresar(x)
R.caso('S08c', 'a los 14:59 la cuenta sigue bloqueada aunque ahora sea válida («1 minuto»); otra cuenta en la misma IP entra',
       r.status_code == 429 and 'Vuelve a intentarlo en 1 minuto.' in r.text
       and ingresar(x, fe.claims(correo='bruno@sifrah.com', oid='oid-bruno')).status_code == 303, r.status_code)
x.reloj.t += 2
r = ingresar(x)
R.caso('S08d', 'a los 15:01 se levanta y la cuenta válida entra', r.status_code == 303 and x.c.get('/api/yo').status_code == 200,
       r.status_code)
R.caso('S08e', 'bitácora registra el bloqueo', 'bloqueo' in [e['evento'] for e in x.almacen.eventos()])

# ── S08f detrás de IIS sin IP real: no se bloquea a todos ──
x = armar(ip='127.0.0.1')
codigos = [ingresar(x, fe.claims(correo=f'p{i}@gmail.com')).status_code for i in range(6)]
r = ingresar(x)
R.caso('S08f', 'desde el proxy sin X-Forwarded-For: 6 fallos de cuentas distintas no bloquean a la cuenta válida',
       codigos == [403] * 6 and r.status_code == 303, (codigos, r.status_code))
codigos = [ingresar(x, fe.claims(correo='q@gmail.com')).status_code for _ in range(5)]
R.caso('S08g', 'desde el proxy sin X-Forwarded-For: igual se bloquea la cuenta al 5.º fallo', codigos[-1] == 429, codigos)

# ── S09 conteo por cuenta (desde IPs distintas, detrás del proxy confiable) ──
x = armar(ip='127.0.0.1')
for i in range(5):
    ingresar(x, fe.claims(tid='otro-inquilino'), xff=f'200.1.1.{i}')
r = ingresar(x, xff='200.1.1.9')
R.caso('S09a', '5 fallos de la misma cuenta desde 5 IPs → la cuenta queda bloqueada en otra IP',
       r.status_code == 429, r.status_code)
r = ingresar(x, fe.claims(correo='bruno@sifrah.com', oid='oid-bruno'), xff='200.1.1.9')
R.caso('S09b', 'otra cuenta desde esa IP sí entra (la IP no llegó a 5)', r.status_code == 303, r.status_code)

# ── S10 ventana de 15 min ──
x = armar()
for _ in range(4):
    ingresar(x, fe.claims(correo='ana@gmail.com'))
x.reloj.t += 16 * 60
r = ingresar(x, fe.claims(correo='ana@gmail.com'))
R.caso('S10a', '4 fallos, 16 min después 1 más → 403, sin bloqueo (fuera de la ventana)', r.status_code == 403, r.status_code)
x = armar()
for i in range(4):
    ingresar(x, fe.claims(tid='otro-inquilino'))
ingresar(x)
r = ingresar(x, fe.claims(tid='otro-inquilino'))
R.caso('S10b', 'un ingreso correcto reinicia el conteo de la cuenta (4 fallos, ingreso, 1 fallo → 403)',
       r.status_code == 403 and fallos_db(x, 'cuenta:ana.perez@sifrah.com') == 1, r.status_code)

# ── S11 IP real detrás de IIS ──
def pedido(directa, xff=''):
    return SimpleNamespace(client=SimpleNamespace(host=directa), headers={'x-forwarded-for': xff} if xff else {})


redes = desde_dict({}).proxies_confiables
casos = [(('127.0.0.1', '10.0.0.5'), '10.0.0.5', 'IIS local + XFF'),
         (('127.0.0.1', '6.6.6.6, 10.0.0.5'), '10.0.0.5', 'valor de la izquierda (falsificable) ignorado'),
         (('127.0.0.1', '6.6.6.6, 127.0.0.1'), '127.0.0.1',
          'último valor = el propio proxy: no se sigue a la izquierda (lo escribió el cliente)'),
         (('127.0.0.1', '6.6.6.6, basura'), '127.0.0.1', 'último valor inválido: no se usa ninguno'),
         (('127.0.0.1', '10.0.0.5:51234'), '10.0.0.5', 'ARR con puerto'),
         (('::1', '[2001:db8::1]:443'), '2001:db8::1', 'IPv6 con puerto'),
         (('10.0.0.7', '1.2.3.4'), '10.0.0.7', 'conexión directa no confiable: XFF ignorado'),
         (('127.0.0.1', 'basura'), '127.0.0.1', 'XFF inválido'),
         (('127.0.0.1', ''), '127.0.0.1', 'sin XFF')]
R.caso('S11', 'IP real: ' + '; '.join(c[2] for c in casos),
       all(ip_cliente(pedido(*e), redes) == s for e, s, _ in casos),
       [(ip_cliente(pedido(*e), redes), s) for e, s, _ in casos])

# ── S12 sesión vencida → 401 ──
x = armar()
ingresar(x)
x.reloj.t += 29 * 60
ok29 = x.c.get('/api/yo').status_code
x.reloj.t += 31 * 60
r = x.c.get('/api/yo')
R.caso('S12a', 'inactividad: a los 29 min 200; 31 min sin uso → 401 {detalle}', ok29 == 200 and r.status_code == 401
       and r.json() == {'detalle': 'Inicia sesión.'}, (ok29, r.status_code))
R.caso('S12b', 'bitácora: sesion_vencida por inactividad',
       any(e['evento'] == 'sesion_vencida' and e['motivo'] == 'inactividad' for e in x.almacen.eventos()))
x = armar()
ingresar(x)
vivas = []
for _ in range(24):                     # uso cada 20 min durante 8 h
    x.reloj.t += 20 * 60
    vivas.append(x.c.get('/api/yo').status_code)
x.reloj.t += 60
R.caso('S12c', 'tope: en uso cada 20 min sigue viva hasta 8 h; pasadas las 8 h → 401',
       vivas == [200] * 24 and x.c.get('/api/yo').status_code == 401, vivas[-3:])

# ── S13 cabeceras ──
x = armar()
ingresar(x)
esperadas = {'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY', 'referrer-policy': 'same-origin',
             'strict-transport-security': 'max-age=31536000'}
for ruta, cod in (('/salud', 'S13a'), ('/api/datos', 'S13b'), ('/api/no-existe', 'S13c'), ('/api/falla', 'S13d'), ('/', 'S13e')):
    h = x.c.get(ruta).headers
    csp = h.get('content-security-policy', '')
    R.caso(cod, f'{ruta}: CSP estricta, HSTS, nosniff, frame-ancestors, Referrer y Permissions-Policy, sin Server',
           all(h.get(k) == v for k, v in esperadas.items()) and "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
           and 'unsafe' not in csp and 'http' not in csp and 'camera=()' in h.get('permissions-policy', '')
           and 'server' not in h and 'x-powered-by' not in h, dict(h))
x = armar({'APP_HTTPS': '0', 'APP_URL_PUBLICA': 'http://pronostico.prueba'})
r = ingresar(x)
R.caso('S13f', 'sin HTTPS: sin HSTS y cookie «sesion» sin __Host- ni Secure',
       'strict-transport-security' not in x.c.get('/salud').headers and set_cookie(r, 'sesion')
       and 'secure' not in atributos(set_cookie(r, 'sesion')) and x.c.get('/api/yo').status_code == 200)

# ── S14 errores sin trazas ──
x = armar()
ingresar(x)
r = x.c.get('/api/falla')
R.caso('S14a', 'excepción → 500 {detalle} sin traza ni rutas', r.status_code == 500 and set(r.json()) == {'detalle'}
       and 'secreto' not in r.text and 'Traceback' not in r.text and 'ruta' not in r.text, r.text)
r = x.c.get('/api/validar?n=abc')
R.caso('S14b', 'parámetro inválido → 422 {detalle} sin eco del valor', r.status_code == 422
       and r.json() == {'detalle': 'Parámetros no válidos.'}, r.text)
r = x.c.get('/api/no-existe')
R.caso('S14c', 'ruta /api inexistente → 404 {detalle}', r.status_code == 404 and r.json() == {'detalle': 'No encontrado.'})

# ── S15 tamaño de las peticiones ──
token = csrf(x)
r = x.c.post('/api/accion', content=b'x' * 150_000, headers={'X-CSRF-Token': token})
R.caso('S15a', 'cuerpo de 150 KB con límite 100 KB → 413', r.status_code == 413, r.status_code)


def trozos():
    for _ in range(30):
        yield b'y' * 10_000


r = x.c.post('/api/accion', content=trozos(), headers={'X-CSRF-Token': token})
R.caso('S15b', 'sin Content-Length (en trozos) por encima del límite → 413', r.status_code == 413, r.status_code)
R.caso('S15c', 'cuerpo chico → 200', x.c.post('/api/accion', content=b'x' * 1000, headers={'X-CSRF-Token': token}).status_code == 200)
xa = armar()
ingresar(xa, fe.claims(correo=ADMIN, oid='oid-jefe'))
ta = csrf(xa)
R.caso('S15d', 'plantilla del admin: 250 KB pasa (límite propio 300 KB); 350 KB → 413',
       xa.c.post('/api/admin/plantilla', content=b'z' * 250_000, headers={'X-CSRF-Token': ta}).status_code == 200
       and xa.c.post('/api/admin/plantilla', content=b'z' * 350_000, headers={'X-CSRF-Token': ta}).status_code == 413)

# ── S16 ETag / 304 a través del middleware ──
r = x.c.get('/api/datos?mes=oct')
etag = r.headers.get('etag', '')
R.caso('S16a', 'GET de datos: ETag y Cache-Control «private, max-age=300, must-revalidate»',
       etag.startswith('W/"') and r.headers.get('cache-control') == 'private, max-age=300, must-revalidate', dict(r.headers))
r = x.c.get('/api/datos?mes=oct', headers={'If-None-Match': etag})
R.caso('S16b', 'If-None-Match igual → 304 sin cuerpo, con ETag y cabeceras de seguridad',
       r.status_code == 304 and r.content == b'' and r.headers.get('etag') == etag
       and 'content-security-policy' in r.headers, (r.status_code, r.content[:50]))
R.caso('S16c', 'otros parámetros → otro ETag, 200', x.c.get('/api/datos?mes=nov', headers={'If-None-Match': etag}).status_code == 200)
r = x.c.get('/api/con_etag', headers={'If-None-Match': 'W/"v20261210-abc", "otro"'})
R.caso('S16d', 'ETag puesto por la ruta (versión + parámetros) se respeta: lista con W/ → 304', r.status_code == 304
       and r.headers.get('etag') == '"v20261210-abc"', r.status_code)
r = x.c.get('/api/yo')
R.caso('S16e', '/api/yo: no-store y sin ETag', r.headers.get('cache-control') == 'no-store' and 'etag' not in r.headers)
r = xa.c.get('/api/admin/tiendas')
R.caso('S16f', 'GET admin: «private, no-cache» con ETag (revalida siempre)',
       r.headers.get('cache-control') == 'private, no-cache' and 'etag' in r.headers
       and xa.c.get('/api/admin/tiendas', headers={'If-None-Match': r.headers['etag']}).status_code == 304)
r = TestClient(x.app, base_url='https://testserver').get('/api/datos', headers={'If-None-Match': etag})
R.caso('S16g', 'sin sesión el ETag no evita el 401', r.status_code == 401)

# ── S17 compresión ──
r = x.c.get('/api/grande', headers={'Accept-Encoding': 'gzip'})
R.caso('S17a', 'JSON grande → gzip', r.headers.get('content-encoding') == 'gzip' and len(r.json()['filas']) == 560)
r2 = x.c.get('/api/grande', headers={'Accept-Encoding': 'gzip', 'If-None-Match': r.headers['etag']})
R.caso('S17b', 'con gzip el 304 también funciona', r2.status_code == 304 and r2.content == b'')

# ── S18 frontend compilado ──
r = x.c.get('/')
R.caso('S18a', '/ → index.html con no-cache', r.status_code == 200 and 'raiz' in r.text and r.headers['cache-control'] == 'no-cache')
r = x.c.get('/assets/app-3f9a1c.js', headers={'Accept-Encoding': 'gzip'})
R.caso('S18b', 'archivo con hash → caché de 1 año inmutable y gzip',
       r.status_code == 200 and r.headers['cache-control'] == 'public, max-age=31536000, immutable'
       and r.headers.get('content-encoding') == 'gzip', dict(r.headers))
r2 = x.c.get('/assets/app-3f9a1c.js', headers={'If-None-Match': r.headers['etag']})
R.caso('S18c', 'archivo con ETag → 304', r2.status_code == 304 and r2.content == b'')
R.caso('S18d', 'ruta de la SPA → index.html', 'raiz' in x.c.get('/tiendas/admin').text)
r = x.c.get('/..%2Fsecreto.txt')
r2 = x.c.get('/assets/..%2F..%2Fsecreto.txt')
R.caso('S18e', 'recorrido de carpetas: no sirve archivos fuera de dist', 'no servir' not in r.text and 'no servir' not in r2.text
       and r.status_code == 404, (r.status_code, r2.status_code))
R.caso('S18f', 'archivo inexistente → 404', x.c.get('/assets/nada.js').status_code == 404)
x0 = armar(con_dist=False)
R.caso('S18g', 'sin frontend compilado → 503 {detalle}', x0.c.get('/').status_code == 503)

# ── S19 routers de otros ejecutores aún no construidos ──
import app.main as modulo_main                          # noqa: E402
_routers_reales = modulo_main.ROUTERS
modulo_main.ROUTERS = (('app.api.prueba_inexistente_v', (usuario_actual,), 'DATOS'),
                       ('app.api.prueba_inexistente_a', (requiere_admin,), 'REPARTO'))
x = armar(routers=None)
modulo_main.ROUTERS = _routers_reales
R.caso('S19', 'router que aún no existe: arranca, lo informa y responde 404 JSON',
       x.app.state.seguridad.routers_faltantes == ['app.api.prueba_inexistente_v', 'app.api.prueba_inexistente_a']
       and x.c.get('/api/estado').status_code == 404 and x.c.get('/salud').status_code == 200,
       x.app.state.seguridad.routers_faltantes)

# ── S20 configuración incompleta ──
x = armar({'APP_ENTRA_CLIENT_SECRET': ''})
r = x.c.get('/api/auth/login')
R.caso('S20', 'falta una variable → 503 sin nombres ni valores', r.status_code == 503 and 'secreto' not in r.text
       and 'APP_' not in r.text)

# ── S21 inyección SQL (A03) ──
x = armar()
r = ingresar(x, fe.claims(correo="o'brien@sifrah.com", nombre="Robert'); DROP TABLE sesiones;--", oid="x' OR '1'='1"))
yo = x.c.get('/api/yo').json()
con = sqlite3.connect(x.config.ruta_db)
tablas = {f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
con.close()
R.caso('S21a', "comillas e inyección en correo, nombre y oid: se guardan tal cual y las tablas siguen",
       r.status_code == 303 and yo['correo'] == "o'brien@sifrah.com" and yo['nombre'].startswith("Robert');")
       and {'sesiones', 'ingresos', 'intentos', 'bitacora'} <= tablas, (yo, tablas))
r = ingresar(x, fe.claims(correo="x@sifrah.com' OR '1'='1"))
R.caso('S21b', "correo con «' OR '1'='1» → rechazado (fuera del dominio)", r.status_code == 403)
x.c.cookies.set('__Host-sesion', "' OR 1=1 --")
R.caso('S21c', 'cookie con inyección → 401', x.c.get('/api/yo').status_code == 401)

# ── S22 los demás ejecutores pueden sobrescribir las dependencias ──
x = armar()
x.app.dependency_overrides[usuario_actual] = lambda: Usuario('prueba@sifrah.com', 'Prueba', 'admin')
x.app.dependency_overrides[verificar_csrf] = lambda: None
R.caso('S22', 'dependency_overrides: rutas de datos y admin sin cookie → 200',
       x.c.get('/api/datos').status_code == 200 and x.c.put('/api/admin/tiendas/T1').status_code == 200)

# ── S23 redirección abierta (A01) ──
x = armar()
r = x.c.get('/api/auth/login')
state = parse_qs(urlparse(r.headers['location']).query)['state'][0]
r = x.c.post('/api/auth/callback?next=https://malo.example', data={'state': state, 'code': json.dumps(fe.claims()),
                                                                    'redirect': 'https://malo.example'})
R.caso('S23', 'el callback siempre redirige a «/» (ignora next/redirect)', r.status_code == 303 and r.headers['location'] == '/')

# ════ Correcciones del 11-12-2026 (auditoría de seguridad) ════
# Esperados desde el requisito: «máximo 5 intentos» es por persona (cuenta); una oficina con NAT comparte IP.

# ── S24 oficina con NAT: muchas personas detrás de una IP (IIS con IP real 190.40.1.1) ──
NAT = '190.40.1.1'
x = armar(ip='127.0.0.1')
vencidos = [ingresar(x, fe.claims(correo=f'persona{i}@sifrah.com', oid=f'oid-p{i}'), sin_cookie=True, xff=NAT).status_code
            for i in range(5)]
r = ingresar(x, fe.claims(correo='persona6@sifrah.com', oid='oid-p6'), xff=NAT)
R.caso('S24a', 'NAT: 5 ingresos vencidos de 5 personas distintas → la sexta persona entra (los vencidos no cuentan)',
       vencidos == [403] * 5 and r.status_code == 303 and fallos_db(x, 'ip:' + NAT) == 0, (vencidos, r.status_code))
x = armar(ip='127.0.0.1')
fallas = [ingresar(x, fe.claims(correo=f'persona{i}@sifrah.com', oid=f'oid-p{i}', tid='otro-inquilino'),
                   xff=NAT).status_code for i in range(5)]
r = ingresar(x, fe.claims(correo='persona6@sifrah.com', oid='oid-p6'), xff=NAT)
R.caso('S24b', 'NAT: 5 fallos de 5 cuentas distintas tras la misma IP → la sexta persona entra',
       fallas == [403] * 5 and r.status_code == 303, (fallas, r.status_code))
x = armar(ip='127.0.0.1')
fallas = [ingresar(x, fe.claims(tid='otro-inquilino'), xff=NAT).status_code for _ in range(5)]
r_otra = ingresar(x, fe.claims(correo='bruno@sifrah.com', oid='oid-bruno'), xff=NAT)
r_misma = ingresar(x, xff=NAT)
R.caso('S24c', 'NAT: una cuenta con 5 fallos → bloqueada (429); otra persona de la misma IP entra',
       fallas == [403, 403, 403, 403, 429] and r_misma.status_code == 429 and r_otra.status_code == 303,
       (fallas, r_misma.status_code, r_otra.status_code))
x = armar()
r1 = x.c.get('/api/auth/login')
s1 = parse_qs(urlparse(r1.headers['location']).query)['state'][0]
cookie1 = x.c.cookies.get('__Host-ingreso')
r2 = x.c.get('/api/auth/login')                          # segunda pestaña: otra cookie de ingreso
s2 = parse_qs(urlparse(r2.headers['location']).query)['state'][0]
ra = x.c.post('/api/auth/callback', data={'state': s1, 'code': json.dumps(fe.claims())})   # cookie 2 + state 1
x.c.cookies.set('__Host-ingreso', cookie1)
rb = x.c.post('/api/auth/callback', data={'state': s1, 'code': json.dumps(fe.claims())})
R.caso('S24d', 'dos pestañas de ingreso del mismo usuario: la que no corresponde da 403 sin contar; la otra entra',
       ra.status_code == 403 and rb.status_code == 303 and fallos_db(x, 'ip:10.20.30.40') == 0
       and fallos_db(x, 'cuenta:ana.perez@sifrah.com') == 0, (ra.status_code, rb.status_code))
R.caso('S24e', 'tope técnico por IP por defecto = 50 (configurable, APP_INGRESO_TOPE_IP)',
       x.config.tope_ip == 50 and x.almacen.tope_ip == 50 and x.config.max_intentos == 5)
x = armar({'APP_INGRESO_TOPE_IP': '7'})
codigos = [ingresar(x, fe.claims(correo=f'z{i}@gmail.com')).status_code for i in range(7)]
r = x.c.get('/api/auth/login')
R.caso('S24f', 'tope técnico por IP (7 en la prueba): 7 fallos de cuentas distintas → 429 y la IP queda detenida',
       codigos == [403] * 6 + [429] and r.status_code == 429 and r.headers.get('retry-after') == '900', (codigos, r.status_code))

# ── S25 X-Forwarded-For falsificado por el cliente ──
x = armar(ip='127.0.0.1')
for _ in range(3):
    ingresar(x, fe.claims(correo='ana@gmail.com'), xff='6.6.6.6, ' + NAT)    # el cliente escribió 6.6.6.6; IIS agregó NAT
R.caso('S25a', 'XFF con valor del cliente a la izquierda: se cuenta la IP que agregó IIS, nunca la del cliente',
       fallos_db(x, 'ip:' + NAT) == 3 and fallos_db(x, 'ip:6.6.6.6') == 0)
x = armar()                                              # conexión directa desde 10.20.30.40 (no es proxy)
for _ in range(3):
    ingresar(x, fe.claims(correo='ana@gmail.com'), xff='1.2.3.4')
R.caso('S25b', 'XFF desde una conexión que no es el proxy: se ignora (cuenta la IP de la conexión)',
       fallos_db(x, 'ip:10.20.30.40') == 3 and fallos_db(x, 'ip:1.2.3.4') == 0)
x = armar(ip='127.0.0.1')
for i in range(6):
    ingresar(x, fe.claims(correo='ana@gmail.com'), xff=f'{NAT}, 127.0.0.1')
R.caso('S25c', 'XFF cuyo último valor es el proxy: no se toma el valor del cliente; solo cuenta la cuenta',
       fallos_db(x, 'ip:' + NAT) == 0 and fallos_db(x, 'ip:127.0.0.1') == 0
       and ingresar(x, fe.claims(correo='ana@gmail.com'), xff=f'{NAT}, 127.0.0.1').status_code == 429)


# ── S26 configuración de la IP real incoherente → error claro al arrancar y conteo solo por cuenta ──
class Captura(logging.Handler):
    def __init__(self):
        super().__init__()
        self.textos = []

    def emit(self, registro):
        self.textos.append((registro.levelname, registro.getMessage()))


captura = Captura()
logging.getLogger('dashboard').addHandler(captura)
x = armar({'APP_IP_REAL_IIS': '0'}, ip='127.0.0.1')
errores = [t for nivel, t in captura.textos if nivel == 'ERROR' and 'IP real' in t]
for _ in range(6):
    ingresar(x, fe.claims(correo='ana@gmail.com'), xff=NAT)
R.caso('S26a', 'sin la marca de URL Rewrite: log de ERROR claro, XFF ignorado y sin conteo por IP; la cuenta igual se bloquea',
       len(errores) == 1 and 'URL Rewrite' in errores[0] and x.app.state.seguridad.contar_ip is False
       and x.app.state.seguridad.redes_xff == () and fallos_db(x, 'ip:' + NAT) == 0
       and ingresar(x, fe.claims(correo='ana@gmail.com'), xff=NAT).status_code == 429, errores)
captura.textos.clear()
x = armar({'APP_PROXIES_CONFIABLES': '127.0.0.1,10.0.0.0/8'})
errores = [t for nivel, t in captura.textos if nivel == 'ERROR' and 'IP real' in t]
ingresar(x, fe.claims(correo='ana@gmail.com'))
R.caso('S26b', 'proxies con redes que no son la propia máquina: ERROR y conteo solo por cuenta',
       len(errores) == 1 and '10.0.0.0/8' in errores[0] and fallos_db(x, 'ip:10.20.30.40') == 0
       and fallos_db(x, 'cuenta:ana@gmail.com') == 1, errores)
captura.textos.clear()
x = armar()
R.caso('S26c', 'configuración coherente (la del instalador): sin errores y con conteo por IP',
       not [t for nivel, t in captura.textos if nivel == 'ERROR'] and x.app.state.seguridad.contar_ip is True)
logging.getLogger('dashboard').removeHandler(captura)
web = (candado.BACKEND.parent / 'iis' / 'web.config').read_text(encoding='utf-8')
ps1 = (candado.BACKEND.parent / 'iis' / 'instalar.ps1').read_text(encoding='utf-8')
generado = web.replace('<!--REGLA_IP-->', '<rewrite/>').replace(
    '<!--MARCA_IP-->', '<environmentVariable name="APP_IP_REAL_IIS" value="1" />')
import xml.dom.minidom                                  # noqa: E402
variables = {e.getAttribute('name'): e.getAttribute('value')
             for e in xml.dom.minidom.parseString(generado.encode('utf-8')).getElementsByTagName('environmentVariable')}
R.caso('S26d', 'instalador: sin URL Rewrite se detiene (throw) antes de instalar nada; el web.config generado lleva la marca',
       ps1.index("throw 'Falta el módulo URL Rewrite") < ps1.index('pip install') and 'Write-Warning \'URL Rewrite' not in ps1
       and "Replace('<!--MARCA_IP-->'" in ps1 and "Replace('<!--REGLA_IP-->', $regla)" in ps1
       and variables.get('APP_IP_REAL_IIS') == '1' and '<!--MARCA_IP-->' in web)

# ── S27 cuerpo en trozos por encima del límite → 413 (también si FastAPI lee el cuerpo) ──
x = armar()
ingresar(x)
token = csrf(x)
r = x.c.post('/api/con_cuerpo', content=trozos(), headers={'X-CSRF-Token': token, 'Content-Type': 'application/json'})
R.caso('S27a', 'en trozos, ruta con cuerpo JSON leído por FastAPI → 413 {detalle} (no 400)',
       r.status_code == 413 and r.json() == {'detalle': 'La solicitud es demasiado grande.'}
       and 'content-security-policy' in r.headers, (r.status_code, r.text[:100]))
r = x.c.post('/api/con_cuerpo', content=b'{"a": 1}', headers={'X-CSRF-Token': token, 'Content-Type': 'application/json'})
R.caso('S27b', 'la misma ruta con cuerpo chico → 200', r.status_code == 200 and r.json() == {'claves': 1}, r.status_code)
r = x.c.post('/api/auth/callback', content=trozos(), headers={'Content-Type': 'application/x-www-form-urlencoded'})
R.caso('S27c', 'callback de ingreso con cuerpo en trozos excesivo → 413', r.status_code == 413, r.status_code)

# ── S28 correo: solo preferred_username o upn (nunca «email») ──
x = armar()
solo_email = {'tid': fe.INQUILINO, 'oid': 'oid-e', 'name': 'E', 'email': 'ana.perez@sifrah.com'}
r = ingresar(x, solo_email)
R.caso('S28a', 'token sin preferred_username ni upn, con email @sifrah.com → 403, sin sesión', r.status_code == 403
       and not set_cookie(r, '__Host-sesion'), r.status_code)
r = ingresar(x, {'tid': fe.INQUILINO, 'oid': 'oid-u', 'name': 'U', 'upn': 'Uno.Upn@sifrah.com', 'email': 'otro@gmail.com'})
R.caso('S28b', 'token con upn @sifrah.com (sin preferred_username) → entra con el upn',
       r.status_code == 303 and x.c.get('/api/yo').json()['correo'] == 'uno.upn@sifrah.com', r.status_code)
r = ingresar(x, {'tid': fe.INQUILINO, 'oid': 'oid-g', 'name': 'G', 'upn': 'ana_gmail.com#EXT#@sifrah.com'})
R.caso('S28c', 'upn de invitado (#EXT#) → 403', r.status_code == 403, r.status_code)

# ── S29 páginas del ingreso con el estilo del sitio (CSS servido por el sitio, sin nada en línea) ──
x = armar()
for _ in range(5):
    r = ingresar(x, fe.claims(tid='otro-inquilino'))
css = x.c.get('/assets/index-Prb7x.css')
csp = r.headers.get('content-security-policy', '')
R.caso('S29a', '429: hoja de estilos del sitio (/assets/…css de dist/index.html), clases del ingreso y texto pedido',
       r.status_code == 429 and '<link rel="stylesheet" href="/assets/index-Prb7x.css">' in r.text
       and 'class="ingreso"' in r.text and 'class="ingreso-caja"' in r.text
       and 'Demasiados intentos fallidos. Vuelve a intentarlo en 15 minutos.' in r.text
       and css.status_code == 200 and css.headers['content-type'].startswith('text/css'), r.text)
R.caso('S29b', 'sin estilos ni scripts en línea y la CSP sigue estricta (style-src \'self\', sin unsafe)',
       'style=' not in r.text and '<style' not in r.text and '<script' not in r.text
       and "style-src 'self'" in csp and 'unsafe' not in csp, csp)
R.caso('S29c', 'el 429 no ofrece «Volver a intentar» (llevaría a otro 429); sí «Ir al inicio»',
       'Volver a intentar' not in r.text and 'Ir al inicio' in r.text)
r = ingresar(x, fe.claims(correo='ana@gmail.com'))
R.caso('S29d', 'rechazo (403): misma página con estilo y botón «Volver a intentar»', r.status_code == 403
       and 'index-Prb7x.css' in r.text and 'class="boton"' in r.text and 'Volver a intentar' in r.text)
x0 = armar({'APP_ENTRA_CLIENT_SECRET': ''}, con_dist=False)
r = x0.c.get('/api/auth/login')
R.caso('S29e', 'sin frontend compilado la página sale igual (sin hoja de estilos), sin errores', r.status_code == 503
       and '<link' not in r.text and 'El sitio aún no está configurado.' in r.text, r.text)

# ── S30 textos visibles en español correcto, con mayúscula y sin términos internos ──
from app.auth.rutas import TEXTOS                       # noqa: E402
from app.main import TEXTOS_HTTP                        # noqa: E402
visibles = list(TEXTOS.values()) + list(TEXTOS_HTTP.values()) + [
    'La solicitud es demasiado grande.', 'Solicitud no válida.', 'Ocurrió un error. Vuelve a intentarlo.',
    'Parámetros no válidos.', 'Inicia sesión.', 'No tienes permiso para esta acción.', 'Solicitud no válida. Recarga la página.',
    'El sitio aún no está publicado.', 'No encontrado.']
internos = ('APP_', 'state', 'token', 'msal', 'oid', 'csrf', 'CSRF', 'proxy', 'IIS', 'supuesto', '.env', 'tenant', 'min.')
R.caso('S30', 'textos para la persona: mayúscula inicial, punto final y sin términos internos',
       all(t[0].isupper() and t.endswith('.') and not any(i in t for i in internos) for t in visibles),
       [t for t in visibles if not (t[0].isupper() and t.endswith('.')) or any(i in t for i in internos)])

# ── S31 requirements: todas las versiones fijas y con hashes ──
req = (candado.BACKEND.parent / 'requirements.txt').read_text(encoding='utf-8').splitlines()
paquetes = [l for l in req if l and not l.startswith((' ', '#'))]
R.caso('S31', 'requirements.txt: cada paquete con «==» y con --hash (incluye python-dotenv, openpyxl, httpx)',
       paquetes and all('==' in p and p.endswith('\\') for p in paquetes)
       and {'python-dotenv', 'openpyxl', 'httpx'} <= {p.split('==')[0] for p in paquetes}
       and sum('--hash=sha256:' in l for l in req) >= len(paquetes), [p for p in paquetes if '==' not in p])

sys.exit(R.cerrar())
