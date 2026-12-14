"""Correcciones de la auditoría de la tarea de la venta: saneo, rutas con espacios, Job Object (timeout y worker muerto),
cierre solo del dueño, APP_TAREA_VENTA, mensajes de conexión y entorno del job. Esperados escritos a mano."""
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from app.reparto import tarea_venta as tv

BACKEND = str(Path(__file__).resolve().parents[2])
SYSROOT = os.environ.get('SYSTEMROOT', '')
solo_windows = pytest.mark.skipif(os.name != 'nt', reason='Job Object de Windows')

# job falso: «nieto <archivo>» lanza un nieto que duerme, escribe «pid_job pid_nieto» y cuelga
JOB = r'''
import os, subprocess, sys, time
from pathlib import Path
if sys.argv[1] == 'nieto':
    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(90)'])
    Path(sys.argv[2]).write_text(f'{os.getpid()} {p.pid}', encoding='utf-8')
    time.sleep(120)
elif sys.argv[1] == 'falla':
    sys.stderr.write(os.environ['MSG_FALSO'])
    sys.exit(1)
elif sys.argv[1] == 'env':
    Path(sys.argv[2]).write_text('|'.join(f'{k}={os.environ.get(k, "-")}' for k in sys.argv[3:]), encoding='utf-8')
'''
# worker falso: toma una corrida y corre el job (que cuelga); el test lo mata con taskkill /F
WORKER = r'''
import sys
sys.path.insert(0, sys.argv[1])
from app.reparto import tarea_venta as tv
t = tv.TareaVenta(ruta_db=sys.argv[2], raiz_publicado=sys.argv[3], env={'SYSTEMROOT': sys.argv[6]},
                  comando=[sys.executable, '-I', sys.argv[4], 'nieto', sys.argv[5]], timeout_seg=300)
t.correr(t.tomar('boton', 'a@x'))
'''


def vivo(pid: int) -> bool:
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000 | 0x100000, False, int(pid))
    if not h:
        return False
    try:
        return k.WaitForSingleObject(h, 0) == 0x102
    finally:
        k.CloseHandle(h)


def esperar_muertos(pids, seg=5.0) -> bool:
    fin = time.monotonic() + seg
    while time.monotonic() < fin:
        if not any(vivo(p) for p in pids):
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def m(tmp_path):
    raiz = tmp_path / 'publicado'
    (raiz / 'v1').mkdir(parents=True)
    (raiz / 'v1' / 'meta.json').write_text(json.dumps({'venta_hasta': '2026-12-10'}), encoding='utf-8')
    (raiz / 'VERSION').write_text('v1', encoding='utf-8')
    job = tmp_path / 'job.py'
    job.write_text(JOB, encoding='utf-8')

    class M:
        pass
    x = M()
    x.raiz, x.db, x.tmp, x.job = raiz, tmp_path / 'app.sqlite', tmp_path, job
    x.tarea = lambda **k: tv.TareaVenta(ruta_db=x.db, raiz_publicado=raiz, reloj=lambda: datetime(2026, 12, 12, 8, 30),
                                        env=k.pop('env', {'SYSTEMROOT': SYSROOT}), **k)
    return x


def filas(m):
    con = sqlite3.connect(m.db)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute('SELECT * FROM corridas_venta ORDER BY id')]
    finally:
        con.close()


# ── 1. saneo de credenciales en todas sus formas ──
@pytest.mark.parametrize('pw, forma, esperado', [
    ("a'b\"c;=", "a'b\"c;=", '***'),                                  # tal cual
    ("a'b\"c;=", "a\\'b\"c;=", '***'),                                # repr / ascii
    ("a'b\"c;=", 'a\'b\\"c;=', '***'),                                # json
    ("a'b\"c;=", 'a%27b%22c%3B%3D', '***'),                           # quote_plus
    ("a'b\"c;=", "b'a\\'b\"c;='", "b'***'"),                          # bytes
    ('cl\\ave', 'cl\\ave', '***'),
    ('cl\\ave', 'cl\\\\ave', '***'),                                  # repr / json
    ('cl\\ave', 'cl%5Cave', '***'),
    ('cl\\ave', "b'cl\\\\ave'", "b'***'"),
    ('Ñandú€', 'Ñandú€', '***'),
    ('Ñandú€', '\\xd1and\\xfa\\u20ac', '***'),                        # ascii
    ('Ñandú€', '\\u00d1and\\u00fa\\u20ac', '***'),                    # json
    ('Ñandú€', '\\xc3\\x91and\\xc3\\xba\\xe2\\x82\\xac', '***'),      # bytes utf-8
    ('Ñandú€', '%C3%91and%C3%BA%E2%82%AC', '***'),                    # quote_plus
])
def test_saneo_formas_de_la_contrasena(pw, forma, esperado):
    assert tv.sanear(f'antes {forma} despues', {'SIFRAH_SQL_PASSWORD': pw}) == f'antes {esperado} despues'


def test_saneo_valor_completo_en_cadena_de_conexion():
    s = tv.sanear("DRIVER={ODBC 18};SERVER=srv x,1433;DATABASE=BD;UID=us'r;PWD={a;b}}c};Encrypt=yes", {})
    assert s == 'DRIVER={ODBC 18};SERVER=***;DATABASE=***;UID=***;PWD=***;Encrypt=yes'
    assert tv.sanear("Password=ab'c\"d", {}) == 'Password=***'
    env = {'SIFRAH_SQL_USER': 'usr_ñ;x', 'SIFRAH_SQL_SERVER': 'srv.interno,1433'}
    assert tv.sanear("usuario 'usr_ñ;x' en srv.interno,1433 y u='usr_\\xf1;x'", env) == "usuario '***' en *** y u='***'"


# ── 2. rutas con espacios ──
@pytest.mark.parametrize('texto, esperado', [
    ('File "C:\\Program Files\\Sifrah App\\dashboard\\jobs\\actualizar_venta.py", line 330, in <module>',
     'File "actualizar_venta.py", line 330, in <module>'),
    ("No such file: 'D:/datos sifrah/base/mapa producto.csv'", "No such file: 'mapa producto.csv'"),
    ('File "\\\\srv-archivos\\comp artido\\x\\dwh.py", line 2', 'File "dwh.py", line 2'),
    ("acceso: 'C:\\\\Program Files\\\\Sifrah App\\\\x.lock'", "acceso: 'x.lock'"),
    ('error en C:\\Program Files\\Sifrah App\\x.log al abrir', 'error en x.log al abrir'),
    ('en /home/svc dash/app/x.py', 'en x.py'),
    ('File "/opt/mi app/jobs/a.py", line 3', 'File "a.py", line 3'),
])
def test_rutas_con_espacios(texto, esperado):
    assert tv.sanear(texto, {}) == esperado


# ── 3. Job Object: el tope de tiempo y la muerte del worker matan también a los nietos ──
@solo_windows
def test_timeout_mata_al_nieto(m):
    pids = m.tmp / 'pids.txt'
    t = m.tarea(comando=[sys.executable, '-I', str(m.job), 'nieto', str(pids)], timeout_seg=3, latido_seg=1)
    assert t.correr(t.tomar('boton', 'a@x')) is False
    pid_job, pid_nieto = map(int, pids.read_text().split())
    assert esperar_muertos([pid_job, pid_nieto], 5.0)
    assert filas(m)[0]['mensaje'] == 'La actualización tardó más de 0.05 minutos y se detuvo.'


@solo_windows
def test_worker_matado_mata_al_job_y_al_nieto(m):
    pids = m.tmp / 'pids.txt'
    worker = m.tmp / 'worker.py'
    worker.write_text(WORKER, encoding='utf-8')
    p = subprocess.Popen([sys.executable, '-I', str(worker), BACKEND, str(m.db), str(m.raiz), str(m.job), str(pids), SYSROOT])
    fin = time.monotonic() + 30
    while not (pids.exists() and pids.read_text().strip()) and time.monotonic() < fin:
        time.sleep(0.1)
    pid_job, pid_nieto = map(int, pids.read_text().split())
    assert vivo(pid_job) and vivo(pid_nieto)
    subprocess.run(['taskkill', '/F', '/PID', str(p.pid)], capture_output=True)
    p.wait(10)
    try:
        assert esperar_muertos([pid_job, pid_nieto], 5.0), 'el job o su nieto sobrevivieron al worker'
    finally:
        for pid in (pid_job, pid_nieto):
            subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True)


# ── 5. cierre solo del dueño y latido < lease ──
def test_cierre_no_pisa_una_corrida_vencida(m):
    t = m.tarea()
    i = t.tomar('boton', 'a@x')
    con = sqlite3.connect(m.db)
    con.execute("UPDATE corridas_venta SET resultado = 'falla', mensaje = 'vencida' WHERE id = ?", (i,))
    con.commit()
    con.close()
    assert t._cerrar(i, True) is False
    assert (filas(m)[0]['resultado'], filas(m)[0]['mensaje']) == ('falla', 'vencida')


def test_cierre_de_otro_dueno_no_cambia_nada(m):
    t1, t2 = m.tarea(), m.tarea()
    i = t1.tomar('boton', 'a@x')
    assert t2._cerrar(i, True) is False                 # otro worker (sin el token) no la cierra
    assert filas(m)[0]['resultado'] == 'en_curso'
    assert t1._cerrar(i, True) is True
    assert filas(m)[0]['resultado'] == 'ok'


def test_latido_debe_ser_menor_que_lease(m):
    t = m.tarea(latido_seg=90, lease_seg=90)
    with pytest.raises(ValueError, match='latido'):
        t.iniciar()
    assert t._hilo is None
    with pytest.raises(ValueError, match='latido'):
        t.lanzar_boton('a@x')
    with pytest.raises(ValueError, match='latido'):
        tv.TareaVenta.desde_env({}, latido_seg=100, lease_seg=90)
    tv.TareaVenta.desde_env({}).validar()                # por defecto 15 < 90


def test_tabla_anterior_sin_token_se_migra(m):
    con = sqlite3.connect(m.db)
    con.execute(tv.ESQUEMA[0].replace(", token TEXT NOT NULL DEFAULT ''", ''))
    con.commit()
    con.close()
    t = m.tarea()
    i = t.tomar('boton', 'a@x')
    assert t._cerrar(i, True) is True and filas(m)[0]['resultado'] == 'ok'


# ── 6. APP_TAREA_VENTA ──
@pytest.mark.parametrize('valor, activa', [('0', False), ('false', False), ('FALSE', False), ('No', False), (' off ', False),
                                           ('falso', False), ('1', True), ('si', True), ('', True)])
def test_app_tarea_venta(valor, activa):
    assert tv.TareaVenta.desde_env({'APP_TAREA_VENTA': valor}).activa is activa


# ── 7. mensajes: solo ODBC cuenta como conexión ──
@pytest.mark.parametrize('texto, msg', [
    ('sqlite3.OperationalError: database is locked', tv.MSG_GENERICO),
    ('sqlite3.InterfaceError: Error binding parameter', tv.MSG_GENERICO),
    ('pyodbc.ProgrammingError: Invalid column name', tv.MSG_GENERICO),
    ("pyodbc.InterfaceError: ('28000', \"[28000] Login failed for user 'x'. (18456)\")", tv.MSG_RECHAZADO),
    ("pyodbc.OperationalError: ('08S01', '[08S01] Communication link failure')", tv.MSG_CONEXION),
    ('[08001] Named Pipes Provider: Could not open a connection', tv.MSG_CONEXION),
    ('A network-related or instance-specific error occurred', tv.MSG_CONEXION),
    ("pyodbc.OperationalError: ('HYT00', '[HYT00] Login timeout expired')", tv.MSG_CONEXION),
])
def test_mensajes(texto, msg):
    assert tv.mensaje_de(texto) == msg


# ── 8. el job no hereda secretos de la app ──
def test_env_del_job_sin_secretos(m):
    salida = m.tmp / 'env.txt'
    claves = ['APP_ENTRA_CLIENT_SECRET', 'APP_ENTRA_CLIENT_ID', 'APP_ENTRA_TENANT_ID', 'OTRO_TOKEN', 'SIFRAH_SQL_PASSWORD',
              'SIFRAH_SQL_USER', 'APP_ENV_ARCHIVO', 'APP_DATOS', 'APP_SQLITE', 'APP_MAPA_PRODUCTO', 'SYSTEMROOT']
    env = {'SYSTEMROOT': SYSROOT, 'APP_ENTRA_CLIENT_SECRET': 'sec-entra-1', 'APP_ENTRA_CLIENT_ID': 'id-1',
           'APP_ENTRA_TENANT_ID': 'ten-1', 'OTRO_TOKEN': 'tok-1', 'SIFRAH_SQL_PASSWORD': 'pw-sql-1', 'SIFRAH_SQL_USER': 'us-1',
           'APP_ENV_ARCHIVO': 'e.env', 'APP_DATOS': 'd', 'APP_SQLITE': 's.sqlite', 'APP_MAPA_PRODUCTO': 'm.csv'}
    t = m.tarea(env=env, comando=[sys.executable, '-I', str(m.job), 'env', str(salida)] + claves)
    t.correr(t.tomar('boton', 'a@x'))
    assert salida.read_text(encoding='utf-8') == '|'.join([
        'APP_ENTRA_CLIENT_SECRET=-', 'APP_ENTRA_CLIENT_ID=-', 'APP_ENTRA_TENANT_ID=-', 'OTRO_TOKEN=-',
        'SIFRAH_SQL_PASSWORD=pw-sql-1', 'SIFRAH_SQL_USER=us-1', 'APP_ENV_ARCHIVO=e.env', 'APP_DATOS=d',
        'APP_SQLITE=s.sqlite', 'APP_MAPA_PRODUCTO=m.csv', f'SYSTEMROOT={SYSROOT}'])


# ── 4. re-auditoría: sanear antes de recortar, PWD%3D sin odbc_connect y .env solo con SIFRAH_SQL_* ──
def test_cola_descarta_el_pedazo_cortado():
    assert tv._cola('abc def;ghi', 20) == 'abc def;ghi'          # no recorta
    assert tv._cola('abc def;ghi', 6) == '…ghi'                  # «ef;ghi»: «ef» quedó partido y se descarta
    assert tv._cola('abc def;ghi', 7) == '…def;ghi'              # el corte cae tras el espacio: nada partido
    assert tv._cola('abcdefghij', 4) == '…'                      # sin separador: todo es pedazo partido


def test_correr_sanea_antes_de_recortar(m):
    pw = 'MuyLargaClaveSecreta2026XYZ'
    msg = 'Error PWD=' + pw + ';' + 'x' * 1490                   # 1528 caracteres; MAX_DETALLE = 1500
    t = m.tarea(comando=[sys.executable, '-I', str(m.job), 'falla'],
                env={'SYSTEMROOT': SYSROOT, 'SIFRAH_SQL_PASSWORD': pw, 'MSG_FALSO': msg})
    assert t.correr(t.tomar('boton', 'a@x')) is False
    f = filas(m)[0]
    # saneado: «Error PWD=***;» + 1490 x = 1504 → se recorta a 1500 («r PWD=***;...») y se descarta el pedazo «r »
    assert f['detalle'] == '…PWD=***;' + 'x' * 1490
    assert f['salida'] == 'Error PWD=***;' + 'x' * 1490          # MAX_SALIDA = 4000: no se recorta
    assert 'XYZ' not in f['detalle'] + f['salida']


@pytest.mark.parametrize('texto, esperado', [
    ('url ...UID%3Dusr%3BPWD%3Dp%40ss&x=1 fin', 'url ...UID%3D***%3BPWD%3D***&x=1 fin'),
    ('a PWD%3Dab', 'a PWD%3D***'),                                 # credencial corta, al final
    ('SERVER%3Dsrv%2C1433%3BDATABASE%3DBD;Encrypt', 'SERVER%3D***%3BDATABASE%3D***;Encrypt'),
    ('pwd%3dclave%3bresto', 'pwd%3d***%3bresto'),                 # minúsculas
])
def test_saneo_url_codificado_sin_odbc_connect(texto, esperado):
    assert tv.sanear(texto, {}) == esperado


def test_get_engine_lee_del_env_solo_sifrah_sql(tmp_path, monkeypatch):
    from app.reparto import dwh
    envf = tmp_path / 'falso.env'
    envf.write_text('APP_ENTRA_CLIENT_SECRET=secreto_falso\nAPP_ENTRA_CLIENT_ID=id_falso\nSIFRAH_SQL_SERVER=srv_archivo\n'
                    'SIFRAH_SQL_DATABASE=bd\nSIFRAH_SQL_USER=usr\nSIFRAH_SQL_PASSWORD=pwfalsa\n', encoding='utf-8')
    for k in ('APP_ENTRA_CLIENT_SECRET', 'APP_ENTRA_CLIENT_ID', 'SIFRAH_SQL_DATABASE', 'SIFRAH_SQL_USER',
              'SIFRAH_SQL_PASSWORD', 'SIFRAH_SQL_DRIVER'):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv('SIFRAH_SQL_SERVER', 'srv_entorno')        # el entorno manda sobre el archivo
    monkeypatch.setenv('APP_ENV_ARCHIVO', str(envf))
    monkeypatch.setattr('sqlalchemy.create_engine', lambda url: url)   # sin conectarse a ninguna base
    url = dwh.get_engine()
    assert 'APP_ENTRA_CLIENT_SECRET' not in os.environ and 'APP_ENTRA_CLIENT_ID' not in os.environ
    assert (os.environ['SIFRAH_SQL_SERVER'], os.environ['SIFRAH_SQL_DATABASE'], os.environ['SIFRAH_SQL_USER'],
            os.environ['SIFRAH_SQL_PASSWORD']) == ('srv_entorno', 'bd', 'usr', 'pwfalsa')
    assert 'SERVER%3Dsrv_entorno%3BDATABASE%3Dbd%3BUID%3Dusr%3BPWD%3Dpwfalsa%3B' in url


# ── 5. auditoría del 12-12: saneo con espacio codificado, doble codificación y llaves codificadas; WAL con reintentos ──
@pytest.mark.parametrize('texto, esperado', [
    ('x DRIVER%3D%7BODBC%7D%3B%20PWD%3Dclave%3BUID%3Du fin', 'x DRIVER%3D%7BODBC%7D%3B%20PWD%3D***%3BUID%3D*** fin'),
    ('a%3B+PWD%3Dclave&b=1', 'a%3B+PWD%3D***&b=1'),
    ('url PWD%253Dclave%253BUID%253Dusr%253BX fin', 'url PWD%253D***%253BUID%253D***%253BX fin'),
    ('a%253B%2520PWD%253Dclave%253Bz', 'a%253B%2520PWD%253D***%253Bz'),
    ('c PWD%3D%7Bp%3Bss%20w%7D%3BUID%3Du', 'c PWD%3D***%3BUID%3D***'),               # «;» y espacio dentro de las llaves
    ('c PWD%3D%7Bab%7D%7Dcd%7D%3Bx', 'c PWD%3D***%3Bx'),                              # «%7D%7D» = «}» dentro del valor
    ('c pwd%3d%7bclave%7d', 'c pwd%3d***'),                                           # minúsculas, al final
    ('c PWD%253D%257Bp%253Bq%257D%253Bx', 'c PWD%253D***%253Bx'),                     # llaves con doble codificación
    ('HOLAPWD%3Dno', 'HOLAPWD%3Dno'),                                                 # «PWD» dentro de otra palabra: no
])
def test_saneo_codificaciones_raras(texto, esperado):
    assert tv.sanear(texto, {}) == esperado


class _ConBloqueo:
    """Conexión que responde «database is locked» a las primeras n órdenes «PRAGMA journal_mode=WAL»."""
    def __init__(self, con, n, mensaje='database is locked'):
        object.__setattr__(self, '_c', con)
        object.__setattr__(self, '_n', n)
        object.__setattr__(self, '_m', mensaje)
        object.__setattr__(self, 'wal', 0)

    def execute(self, sql, *a):
        if sql == 'PRAGMA journal_mode=WAL':
            object.__setattr__(self, 'wal', self.wal + 1)
            if self.wal <= self._n:
                raise sqlite3.OperationalError(self._m)
        return self._c.execute(sql, *a)

    def __getattr__(self, k):
        return getattr(self._c, k)

    def __setattr__(self, k, v):
        setattr(self._c, k, v)


def test_conectar_reintenta_wal_bloqueada(tmp_path, monkeypatch):
    real = sqlite3.connect
    hechas = []

    def conectar(*a, **k):
        c = _ConBloqueo(real(*a, **k), 3)
        hechas.append(c)
        return c
    monkeypatch.setattr(tv.sqlite3, 'connect', conectar)
    monkeypatch.setattr(tv, 'ESPERA_WAL', 0.001)
    con = tv.TareaVenta(ruta_db=tmp_path / 'v.sqlite').conectar()
    assert hechas[0].wal == 4                                          # 3 bloqueos + el que entra
    assert con.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
    con.close()


def test_conectar_wal_otro_error_o_sin_fin(tmp_path, monkeypatch):
    real = sqlite3.connect
    hechas = []
    modo = {'n': 10 ** 6, 'm': 'database is locked'}

    def conectar(*a, **k):
        c = _ConBloqueo(real(*a, **k), modo['n'], modo['m'])
        hechas.append(c)
        return c
    monkeypatch.setattr(tv.sqlite3, 'connect', conectar)
    monkeypatch.setattr(tv, 'ESPERA_WAL', 0.001)
    with pytest.raises(sqlite3.OperationalError, match='locked'):      # nunca se libera: se rinde tras INTENTOS_WAL
        tv.TareaVenta(ruta_db=tmp_path / 'v.sqlite').conectar()
    assert hechas[-1].wal == tv.INTENTOS_WAL == 20
    modo.update(n=1, m='disk I/O error')                               # otro error: sin reintentos
    with pytest.raises(sqlite3.OperationalError, match='disk I/O'):
        tv.TareaVenta(ruta_db=tmp_path / 'v2.sqlite').conectar()
    assert hechas[-1].wal == 1
