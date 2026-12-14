"""Tarea diaria de la venta real dentro del servicio y botón «Actualizar ventas» (app.reparto.tarea_venta, /api/admin/venta).

Todo en tmp_path. El job real NUNCA corre: el subproceso es un job falso (éxito que publica una versión, falla con una
contraseña falsa en el texto, cuelgue). Esperados de negocio, calculados a mano:
- horario 08:30 / 09:00 / 10:00: falla 08:30 → reintento 09:00 OK → a las 10:00 no corre (2 corridas);
  éxito 08:30 → nada más (1); todo falla → 3 intentos y la última queda ❌ (y a las 11:00 no hay un 4.º).
- dos workers a la vez a las 08:30 → una sola corrida.
- botón: usuario no admin → 403; sin CSRF → 403; doble clic → 409; de nuevo antes de 2 min → 429; a los 2 min → 200.
"""
import json
import sqlite3
import sys
import threading
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.api import admin
from app.config import desde_dict
from app.main import crear_app
from app.reparto import dwh
from app.reparto import tarea_venta as tv
from app.seguridad.dependencias import requiere_admin, verificar_csrf

CONTRASENA = 'Zx9-ClaveFalsa!'
USUARIO_SQL = 'usuario_dwh_falso'
SERVIDOR_SQL = 'srv-falso.interno'
JOB_FALSO = r'''
import json, sys, time
from pathlib import Path
modo = sys.argv[1]
if modo == 'ok':
    raiz, venta, nombre = Path(sys.argv[2]), sys.argv[3], sys.argv[4]
    (raiz / nombre).mkdir(parents=True, exist_ok=True)
    (raiz / nombre / 'meta.json').write_text(json.dumps({'corte': venta, 'venta_hasta': venta}), encoding='utf-8')
    (raiz / 'VERSION').write_text(nombre, encoding='utf-8')
    time.sleep(float(sys.argv[5]) if len(sys.argv) > 5 else 0)
    print('Versión publicada:', nombre)
elif modo == 'falla':
    import os
    print('Traceback (most recent call last):', file=sys.stderr)
    print('  File "C:\\Servidor\\dashboard\\backend\\jobs\\actualizar_venta.py", line 330, in <module>', file=sys.stderr)
    print("pyodbc.OperationalError: ('08001', '[08001] TCP Provider: no se pudo conectar. DRIVER={ODBC Driver 18 for SQL Server};"
          f"SERVER={os.environ['SIFRAH_SQL_SERVER']};UID={os.environ['SIFRAH_SQL_USER']};"
          f"PWD={os.environ['SIFRAH_SQL_PASSWORD']};TrustServerCertificate=yes') la clave era {os.environ['SIFRAH_SQL_PASSWORD']}",
          file=sys.stderr)
    sys.exit(1)
elif modo == 'cuelga':
    time.sleep(120)
'''


class Reloj:
    def __init__(self, texto='2026-12-12 07:00'):
        self.fijar(texto)

    def fijar(self, texto):
        self.t = datetime.strptime(texto, '%Y-%m-%d %H:%M')

    def __call__(self):
        return self.t


@pytest.fixture
def mundo(tmp_path):
    raiz = tmp_path / 'datos' / 'publicado'
    (raiz / 'v1').mkdir(parents=True)
    (raiz / 'v1' / 'meta.json').write_text(json.dumps({'corte': '2026-12-10', 'venta_hasta': '2026-12-10'}), encoding='utf-8')
    (raiz / 'VERSION').write_text('v1', encoding='utf-8')
    job = tmp_path / 'job_falso.py'
    job.write_text(JOB_FALSO, encoding='utf-8')
    env = {'SYSTEMROOT': __import__('os').environ.get('SYSTEMROOT', ''), 'SIFRAH_SQL_PASSWORD': CONTRASENA,
           'SIFRAH_SQL_USER': USUARIO_SQL, 'SIFRAH_SQL_SERVER': SERVIDOR_SQL}
    reloj = Reloj()
    n = {'i': 0}

    def comando(modo, venta='2026-12-11', espera=0):
        n['i'] += 1
        base = [sys.executable, '-I', '-X', 'utf8', str(job), modo]
        return base + ([str(raiz), venta, f'v{n["i"] + 1}', str(espera)] if modo == 'ok' else [])

    def tarea(**k):
        return tv.TareaVenta(ruta_db=tmp_path / 'app.sqlite', raiz_publicado=raiz, reloj=reloj, env=env,
                             comando=comando('falla'), **k)

    class M:
        pass
    m = M()
    m.raiz, m.reloj, m.comando, m.tarea, m.db, m.tmp = raiz, reloj, comando, tarea, tmp_path / 'app.sqlite', tmp_path
    return m


def corridas(m):
    con = sqlite3.connect(m.db)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'corridas_venta'").fetchone():
            return []                                                  # nadie tomó una corrida: la tabla aún no existe
        return [dict(r) for r in con.execute('SELECT * FROM corridas_venta ORDER BY id')]
    finally:
        con.close()


def paso(m, t, hora, modo=None):
    m.reloj.fijar('2026-12-12 ' + hora)
    if modo:
        t.comando = m.comando(modo)
    return t.revisar()


# ── horario ──
def test_falla_0830_reintento_0900_ok_no_corre_1000(mundo):
    t = mundo.tarea()
    assert paso(mundo, t, '08:00', 'falla') is None                    # antes de la hora: nada
    assert paso(mundo, t, '08:30', 'falla') is False                   # automática: falla
    assert paso(mundo, t, '08:45', 'ok') is None                       # entre horas: no reintenta
    assert paso(mundo, t, '09:00', 'ok') is True                       # reintento: OK
    assert paso(mundo, t, '10:00', 'ok') is None                       # ya terminó bien: no corre
    c = corridas(mundo)
    assert [(x['turno'], x['origen'], x['resultado']) for x in c] == [('08:30', 'automatica', 'falla'), ('09:00', 'reintento', 'ok')]
    e = t.estado()
    assert e['ultima']['resultado'] == 'ok' and e['venta_hasta'] == '2026-12-11' and e['ultima']['venta_hasta'] == '2026-12-11'
    assert e['en_curso'] is None


def test_exito_0830_nada_mas(mundo):
    t = mundo.tarea()
    assert paso(mundo, t, '08:30', 'ok') is True
    for h in ('09:00', '10:00', '11:00', '23:59'):
        assert paso(mundo, t, h, 'falla') is None
    assert [(x['turno'], x['resultado']) for x in corridas(mundo)] == [('08:30', 'ok')]


def test_todo_falla_tres_intentos(mundo):
    t = mundo.tarea()
    for h in ('08:30', '08:31', '09:00', '09:30', '10:00', '11:00', '18:00'):
        paso(mundo, t, h, 'falla')
    c = corridas(mundo)
    assert [(x['turno'], x['resultado']) for x in c] == [('08:30', 'falla'), ('09:00', 'falla'), ('10:00', 'falla')]
    e = t.estado()
    assert e['ultima']['resultado'] == 'falla' and e['ultima']['mensaje'] == 'No se pudo conectar con la base de datos.'
    assert e['venta_hasta'] == '2026-12-10'                            # la venta publicada no cambió
    # al día siguiente vuelve a empezar a las 08:30
    mundo.reloj.fijar('2026-12-13 08:30')
    t.comando = mundo.comando('ok', '2026-12-12')
    assert t.revisar() is True and t.estado()['venta_hasta'] == '2026-12-12'


def test_boton_ok_despues_de_falla_evita_reintento(mundo):
    t = mundo.tarea()
    paso(mundo, t, '08:30', 'falla')
    mundo.reloj.fijar('2026-12-12 08:40')
    t.comando = mundo.comando('ok')
    id_ = t.tomar('boton', 'jefe@sifrah.com')
    assert t.correr(id_) is True
    assert paso(mundo, t, '09:00', 'ok') is None and paso(mundo, t, '10:00', 'ok') is None
    assert [x['origen'] for x in corridas(mundo)] == ['automatica', 'boton']


def test_arranque_tarde_corre_la_hora_que_paso(mundo):
    t = mundo.tarea()
    assert paso(mundo, t, '09:20', 'ok') is True                       # el servicio estuvo caído a las 08:30
    assert [(x['turno'], x['origen']) for x in corridas(mundo)] == [('09:00', 'reintento')]


def test_horario_apagado_o_sin_version(mundo):
    assert tv.TareaVenta.desde_env({'APP_TAREA_VENTA': '0'}).activa is False
    t = mundo.tarea(activa=False)
    assert paso(mundo, t, '08:30', 'ok') is None
    (mundo.raiz / 'VERSION').unlink()
    t2 = mundo.tarea()
    assert paso(mundo, t2, '08:30', 'ok') is None and corridas(mundo) == []


def test_horas_configurables():
    t = tv.TareaVenta.desde_env({'APP_VENTA_HORAS': '9:15, 07:45', 'APP_VENTA_TIMEOUT_MIN': '10'})
    assert t.horas == ('07:45', '09:15') and t.timeout_seg == 600 and t.activa is True
    d = tv.TareaVenta.desde_env({})
    assert d.horas == ('08:30', '09:00', '10:00') and d.timeout_seg == 1800
    with pytest.raises(ValueError):
        tv.TareaVenta.desde_env({'APP_VENTA_HORAS': '25:00'})


def test_dos_workers_una_sola_corrida(mundo):
    w1, w2 = mundo.tarea(), mundo.tarea()
    mundo.reloj.fijar('2026-12-12 08:30')
    for w in (w1, w2):
        w.comando = mundo.comando('ok', espera=1.5)
    barrera, res = threading.Barrier(2), {}

    def worker(nombre, w):
        barrera.wait()
        res[nombre] = w.revisar()

    hilos = [threading.Thread(target=worker, args=(n, w)) for n, w in (('a', w1), ('b', w2))]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(30)
    assert sorted(res.values(), key=str) == [None, True]
    assert len(corridas(mundo)) == 1
    assert w1.revisar() is None and w2.revisar() is None              # ya se hizo: nadie más corre


def test_worker_que_muere_libera_la_corrida(mundo):
    t = mundo.tarea(lease_seg=60)
    mundo.reloj.fijar('2026-12-12 08:30')
    t.tomar('automatica', turno='08:30')                               # el worker toma la corrida y muere sin cerrarla
    with pytest.raises(tv.EnCurso):
        t.tomar('boton', 'jefe@sifrah.com')
    mundo.reloj.fijar('2026-12-12 08:32')                              # pasó el vencimiento sin renovar
    e = t.estado()
    assert e['en_curso'] is None and e['ultima']['resultado'] == 'falla'
    assert e['ultima']['mensaje'] == 'La actualización se interrumpió porque el servicio se reinició.'
    assert paso(mundo, t, '09:00', 'ok') is True                       # el reintento sí corre


def test_timeout(mundo):
    t = mundo.tarea(timeout_seg=1.5, latido_seg=0.3)
    t.comando = mundo.comando('cuelga')
    mundo.reloj.fijar('2026-12-12 08:30')
    inicio = time.monotonic()
    assert t.revisar() is False
    assert time.monotonic() - inicio < 20
    u = t.estado()['ultima']
    assert u['resultado'] == 'falla' and u['mensaje'].startswith('La actualización tardó más de')


def test_saneo_de_credenciales(mundo):
    t = mundo.tarea()
    paso(mundo, t, '08:30', 'falla')
    f = corridas(mundo)[0]
    todo = json.dumps(f, ensure_ascii=False) + json.dumps(t.estado(), ensure_ascii=False)
    for secreto in (CONTRASENA, USUARIO_SQL, SERVIDOR_SQL, 'C:\\Servidor'):
        assert secreto not in todo
    assert f['mensaje'] == 'No se pudo conectar con la base de datos.'
    assert 'OperationalError' in f['detalle'] and 'PWD=***' in f['detalle'] and 'actualizar_venta.py' in f['detalle']


def test_sanear_textos_sueltos():
    env = {'SIFRAH_SQL_PASSWORD': 'p@ss w;rd', 'OTRO_TOKEN': 'tok-123456'}
    s = tv.sanear('odbc_connect=DRIVER%3D%7BX%7D%3BPWD%3Dp%40ss+w%3Brd mssql://u:p@h/db p@ss w;rd tok-123456 '
                  'password: abc', env)
    assert 'p@ss' not in s and 'tok-123456' not in s and 'u:p@' not in s and 'abc' not in s
    assert tv.mensaje_de('app.reparto.candado.Ocupado: Otra actualización está en curso.') == tv.MSG_OCUPADO
    assert tv.mensaje_de('RuntimeError: faltan variables en el .env: [...]') == tv.MSG_CREDENCIALES
    assert tv.mensaje_de('__main__.VentaDuplicada: venta duplicada') == tv.MSG_DUPLICADA
    assert tv.mensaje_de('KeyError: x') == tv.MSG_GENERICO


# ── botón (API con la seguridad real: sesión, rol y CSRF) ──
ADMIN, USUARIO = 'jefe@sifrah.com', 'vendedor@sifrah.com'


@pytest.fixture
def api(mundo):
    (mundo.tmp / 'dist').mkdir()
    config = desde_dict({'APP_HTTPS': '0', 'APP_ADMINS': ADMIN, 'APP_SQLITE': str(mundo.db),
                         'APP_FRONTEND_DIST': str(mundo.tmp / 'dist'), 'APP_URL_PUBLICA': 'http://testserver',
                         'APP_IP_REAL_IIS': '1'})
    tarea = mundo.tarea()
    app = crear_app(config, tarea_venta=tarea, routers=[(admin.router, (requiere_admin, verificar_csrf))])
    almacen = app.state.seguridad.almacen

    def cliente(correo):
        c = TestClient(app, raise_server_exceptions=False)
        c.cookies.set('sesion', almacen.crear_sesion(correo, correo.split('@')[0], 'oid-' + correo))
        c.csrf = c.get('/api/yo').json()['csrf']
        return c

    mundo.app, mundo.tarea_api, mundo.cliente, mundo.almacen = app, tarea, cliente, almacen
    return mundo


def esperar_fin(t, seg=30):
    fin = time.monotonic() + seg
    while t.estado()['en_curso'] is not None and time.monotonic() < fin:
        time.sleep(0.1)


def test_boton_no_admin_403(api):
    c = api.cliente(USUARIO)
    assert c.get('/api/admin/venta').status_code == 403
    assert c.post('/api/admin/venta', headers={'X-CSRF-Token': c.csrf}).status_code == 403
    assert corridas(api) == []


def test_boton_sin_csrf_403(api):
    c = api.cliente(ADMIN)
    r = c.post('/api/admin/venta')
    assert r.status_code == 403 and corridas(api) == []


def test_boton_doble_clic_409_y_espera_429(api):
    c = api.cliente(ADMIN)
    api.reloj.fijar('2026-12-12 11:00')
    api.tarea_api.comando = api.comando('ok', espera=1.5)
    h = {'X-CSRF-Token': c.csrf}
    r = c.post('/api/admin/venta', headers=h)
    assert r.status_code == 200 and r.json()['en_curso']['origen'] == 'boton' and r.json()['en_curso']['quien'] == ADMIN
    r2 = c.post('/api/admin/venta', headers=h)                         # doble clic
    assert r2.status_code == 409 and r2.json()['detalle'] == 'Ya hay una actualización de la venta en curso.'
    esperar_fin(api.tarea_api)
    e = c.get('/api/admin/venta').json()
    assert e['ultima']['resultado'] == 'ok' and e['venta_hasta'] == '2026-12-11' and e['espera_seg'] == 121
    api.reloj.fijar('2026-12-12 11:01')                                # 1 min después
    r3 = c.post('/api/admin/venta', headers=h)
    assert r3.status_code == 429 and r3.headers['retry-after'] == '61'
    api.reloj.fijar('2026-12-12 11:02')                                # a los 2 min ya se puede
    assert c.post('/api/admin/venta', headers=h).status_code == 200
    esperar_fin(api.tarea_api)
    assert len(corridas(api)) == 2
    # auditoría: quién presionó
    ev = [e for e in api.almacen.eventos() if e['evento'] == 'actualizar_venta']
    assert len(ev) == 2 and {e['correo'] for e in ev} == {ADMIN}


def test_boton_409_si_corre_la_automatica(api):
    c = api.cliente(ADMIN)
    api.reloj.fijar('2026-12-12 08:30')
    api.tarea_api.tomar('automatica', turno='08:30')
    r = c.post('/api/admin/venta', headers={'X-CSRF-Token': c.csrf})
    assert r.status_code == 409
    e = c.get('/api/admin/venta').json()
    assert e['en_curso']['origen'] == 'automatica' and e['en_curso']['turno'] == '08:30'


# ── mapa_producto.csv dentro del dashboard ──
def test_mapa_producto(tmp_path, monkeypatch):
    monkeypatch.delenv('APP_MAPA_PRODUCTO', raising=False)
    monkeypatch.setenv('APP_DATOS', str(tmp_path / 'sin_base'))
    defecto = dwh.ruta_mapa()
    assert defecto.parts[-4:] == ('dashboard', 'datos', 'base', 'mapa_producto.csv') and defecto.exists()
    monkeypatch.setenv('APP_MAPA_PRODUCTO', str(tmp_path / 'otro.csv'))
    assert dwh.ruta_mapa() == tmp_path / 'otro.csv'


def test_horario_arranca_y_se_detiene_con_la_app(api):
    t = api.tarea(revisar_seg=0.2)
    api.reloj.fijar('2026-12-12 08:30')
    t.comando = api.comando('ok')
    app = crear_app(desde_dict({'APP_SQLITE': str(api.db)}), tarea_venta=t, horario=True, routers=[])
    with TestClient(app):
        fin = time.monotonic() + 20
        while not corridas(api) or corridas(api)[-1]['resultado'] == 'en_curso':
            assert time.monotonic() < fin
            time.sleep(0.1)
    assert t.parar.is_set() and [(x['turno'], x['resultado']) for x in corridas(api)] == [('08:30', 'ok')]
    sin = crear_app(desde_dict({'APP_SQLITE': str(api.db)}), tarea_venta=api.tarea(), routers=[])
    with TestClient(sin):
        assert sin.state.tarea_venta._hilo is None                     # crear_app() de las pruebas no arranca el horario
