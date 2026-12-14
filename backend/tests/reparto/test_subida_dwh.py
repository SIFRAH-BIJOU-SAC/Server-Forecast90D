"""Subida del pronóstico bottom al DWH (app.reparto.subida_dwh, jobs/subir_pronostico_dwh.py, /api/admin/subida-dwh).

Nunca toca la base real: la tabla es SQLite en tmp_path (mismo nombre de columnas, sin el prefijo SIFRAH_DWH.dbo.) y el job
del botón es un job falso. Esperados de negocio, calculados a mano (R9):
Catálogo T: 010 (modelo), 103 (proyectada con código), N05 (proyectada sin código → no va), 020 (oculta → no va).
fp = 13, 14 y 15-12; hoy = 14-12 → se suben el 14 y el 15 (2 días). p está en décimas:
  010 L1 F1      p = 99, 5, 4    → 14: 0.5 → 1 (0.5 sube)    · 15: 0.4 → 0
  010 L2 COLLAR  p =  0, 15, -7  → 14: 1.5 → 2               · 15: −0.7 → 0 (negativo → 0)
  103 L1 F1      p =  0, 0, 25   → 14: 0 (el cero va)        · 15: 2.5 → 3
  N05 y 020: 50 cada día → fuera.
Total: 2 tiendas (10, 103), 6 filas, 6 u; L1 = 4 u, L2 = 2 u; familia oculta COLLAR: 2 filas, 2 u.
Por día: 20261214 → 3 filas, 3 u; 20261215 → 3 filas, 3 u.
"""
import datetime as dt
import importlib.util
import io
import json
import sqlite3
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.api import admin
from app.config import desde_dict
from app.datos import formato
from app.main import crear_app
from app.reparto import subida_dwh as sd
from app.reparto import tarea_subida_dwh as tsd
from app.reparto import tarea_venta as tv
from app.seguridad.dependencias import requiere_admin, verificar_csrf

HOY = dt.date(2026, 12, 14)
TABLA = 'FACT_UNIDADES_PROYECTADAS_DS'


def datos(**cambios):
    cat = {'T': ['010 · TIENDA DIEZ', '103 · PROYECTADA CON CODIGO', 'N05 · NUEVA SIN CODIGO', '020 · OCULTA VEINTE'],
           'linea': ['L1', 'L2'], 'familia': ['F1', 'COLLAR'], 'subfamilia': ['S1'], 'personalidad': ['P1']}
    codes = np.array([[0, 0, 0, 0, 0], [0, 1, 1, 0, 0], [1, 0, 0, 0, 0], [2, 0, 0, 0, 0], [3, 0, 0, 0, 0]], dtype=np.int32)
    p = np.array([[99, 5, 4], [0, 15, -7], [0, 0, 25], [50, 50, 50], [50, 50, 50]], dtype=np.int32)
    meta = {'cat': cat, 'fp': ['2026-12-13', '2026-12-14', '2026-12-15'], 'ocultas': [3], 'fam_ocultas': [1]}
    arrays = {'codes': codes, 'p': p}
    for k, v in cambios.items():
        (arrays if k in arrays else meta)[k] = v
    return arrays, meta


# ── armar ──
def test_armar_tiendas_redondeo_rango():
    df, r = sd.armar(*datos(), HOY)
    filas = sorted(map(tuple, df[sd.COLS].values.tolist()))
    assert filas == sorted([
        (20261214, 10, 'L1', 'S1', 'P1', 'F1', 1), (20261215, 10, 'L1', 'S1', 'P1', 'F1', 0),
        (20261214, 10, 'L2', 'S1', 'P1', 'COLLAR', 2), (20261215, 10, 'L2', 'S1', 'P1', 'COLLAR', 0),
        (20261214, 103, 'L1', 'S1', 'P1', 'F1', 0), (20261215, 103, 'L1', 'S1', 'P1', 'F1', 3)])
    assert (r['desde'], r['hasta'], r['dias'], r['tiendas'], r['filas'], r['unidades']) == ('2026-12-14', '2026-12-15', 2, 2, 6, 6)
    assert r['por_linea'] == [{'linea': 'L1', 'unidades': 4}, {'linea': 'L2', 'unidades': 2}]
    assert r['familias_ocultas'] == {'filas': 2, 'unidades': 2, 'familias': ['COLLAR']}
    assert sd.por_dia(df).to_dict('index') == {20261214: {'filas': 3, 'unidades': 3}, 20261215: {'filas': 3, 'unidades': 3}}


def test_armar_desde_el_primer_dia_incluye_los_tres():
    _, r = sd.armar(*datos(), dt.date(2026, 12, 1))
    # día 13: 99 → 9.9 → 10; 0; 0 → +10 u y +3 filas
    assert (r['desde'], r['dias'], r['filas'], r['unidades']) == ('2026-12-13', 3, 9, 16)


@pytest.mark.parametrize('cambio, texto', [
    ({}, 'no hay días desde 2026-12-16'),
    ({'p': np.array([[99, 5, np.nan], [0, 15, -7], [0, 0, 25], [50] * 3, [50] * 3], dtype=float)}, 'pronósticos vacíos'),
    ({'cat': {'T': ['010 · A', '103 · B', 'N05 · C', '020 · D'], 'linea': ['L1', '  '], 'familia': ['F1', 'COLLAR'],
              'subfamilia': ['S1'], 'personalidad': ['P1']}}, 'nombres vacíos'),
    ({'cat': {'T': ['010 · A', '103 · B', 'N05 · C', '020 · D'], 'linea': ['L1', 'L2'], 'familia': ['F1', 'X' * 151],
              'subfamilia': ['S1'], 'personalidad': ['P1']}}, 'más de 150'),
    ({'codes': np.array([[0, 0, 0, 0, 0], [0, 0, 0, 0, 0], [1, 0, 0, 0, 0], [2, 0, 0, 0, 0], [3, 0, 0, 0, 0]])}, 'repetidas'),
])
def test_armar_controles_detienen(cambio, texto):
    desde = dt.date(2026, 12, 16) if not cambio else HOY
    with pytest.raises(sd.Detenido, match=texto):
        sd.armar(*datos(**cambio), desde)


def test_armar_150_caracteres_si_pasa():
    _, r = sd.armar(*datos(cat={'T': ['010 · A', '103 · B', 'N05 · C', '020 · D'], 'linea': ['L1', 'L2'],
                                'familia': ['F1', 'X' * 150], 'subfamilia': ['S1'], 'personalidad': ['P1']}), HOY)
    assert r['filas'] == 6


# ── subir / ejecutar contra una tabla SQLite que imita la del DWH ──
@pytest.fixture
def motor(tmp_path):
    m = create_engine(f'sqlite:///{tmp_path / "dwh_falso.sqlite"}')
    with m.begin() as con:
        con.execute(text(f'''CREATE TABLE {TABLA} (Tiempo_Id INTEGER NOT NULL, Codigo_Tienda INTEGER NOT NULL,
            Nombre_Linea TEXT NOT NULL, Nombre_SubFamilia TEXT NOT NULL, Nombre_Personalidad TEXT NOT NULL,
            Nombre_Familia TEXT NOT NULL, UND_PROYECTADAS INTEGER NOT NULL CHECK (UND_PROYECTADAS >= 0))'''))
        con.execute(text(f'INSERT INTO {TABLA} VALUES (:t, :c, :l, :s, :p, :f, :u)'), [
            dict(t=20261213, c=10, l='L1', s='S1', p='P1', f='F1', u=7),      # antes del rango: se queda
            dict(t=20261214, c=10, l='L1', s='S1', p='P1', f='F1', u=99),     # en el rango: se reemplaza
            dict(t=20261216, c=10, l='L1', s='S1', p='P1', f='F1', u=5)])     # después del rango: se queda
    return m


def contenido(motor):
    with motor.connect() as con:
        return sorted(tuple(r) for r in con.execute(text(f'SELECT * FROM {TABLA}')))


def test_ejecutar_escribe_y_coincide(motor):
    r = sd.ejecutar(motor, *datos(), HOY, escribir=True, tabla=TABLA, lote=4, imprimir=lambda *_: None)
    assert (r['borradas'], r['insertadas'], r['coincide']) == (1, 6, True)
    assert r['tiendas_fuera'] == [] and r['tiendas_nuevas'] == [103]
    assert r['tabla_antes'] == {'dias': 1, 'filas': 1, 'unidades': 99, 'tiendas': 1}
    assert contenido(motor) == sorted([
        (20261213, 10, 'L1', 'S1', 'P1', 'F1', 7), (20261216, 10, 'L1', 'S1', 'P1', 'F1', 5),
        (20261214, 10, 'L1', 'S1', 'P1', 'F1', 1), (20261215, 10, 'L1', 'S1', 'P1', 'F1', 0),
        (20261214, 10, 'L2', 'S1', 'P1', 'COLLAR', 2), (20261215, 10, 'L2', 'S1', 'P1', 'COLLAR', 0),
        (20261214, 103, 'L1', 'S1', 'P1', 'F1', 0), (20261215, 103, 'L1', 'S1', 'P1', 'F1', 3)])


def test_ejecutar_vista_previa_no_escribe(motor):
    antes = contenido(motor)
    r = sd.ejecutar(motor, *datos(), HOY, escribir=False, tabla=TABLA, imprimir=lambda *_: None)
    assert r['coincide'] is None and r['borradas'] is None and contenido(motor) == antes


def test_ejecutar_detiene_si_la_tabla_tiene_otra_tienda(motor):
    with motor.begin() as con:
        con.execute(text(f"INSERT INTO {TABLA} VALUES (20261215, 30, 'L1', 'S1', 'P1', 'F1', 4)"))
    antes = contenido(motor)
    with pytest.raises(sd.Detenido, match=r'\[30\]'):
        sd.ejecutar(motor, *datos(), HOY, escribir=True, tabla=TABLA, imprimir=lambda *_: None)
    assert contenido(motor) == antes


def test_subir_rollback_si_falla_un_insert(motor):
    df, _ = sd.armar(*datos(), HOY)
    df.loc[5, 'UND_PROYECTADAS'] = -1                       # el 6.º registro (tercer lote de 2) viola el CHECK
    antes = contenido(motor)
    with pytest.raises(IntegrityError):
        sd.subir(motor, df, 20261214, 20261215, tabla=TABLA, lote=2)
    assert contenido(motor) == antes                         # ni el DELETE ni los dos primeros lotes quedaron


def test_job_vista_previa_y_escritura(motor, tmp_path, monkeypatch):
    raiz = tmp_path / 'publicado'
    raiz.mkdir()
    (raiz / 'VERSION').write_text('v7', encoding='utf-8')
    monkeypatch.setattr(formato, 'leer_version', lambda carpeta, verificar_md5=True: datos())
    spec = importlib.util.spec_from_file_location('job_subir', Path(sd.__file__).resolve().parents[2] / 'jobs' / 'subir_pronostico_dwh.py')
    job = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(job)

    def correr(argv):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = job.main(argv, motor=motor, hoy=HOY, raiz=raiz, tabla=TABLA)
        return rc, tsd.resumen_de(out.getvalue())
    rc, r = correr(['--vista-previa'])
    assert rc == 0 and r['version'] == 'v7' and r['borradas'] is None and contenido(motor)[1][-1] == 99
    rc, r = correr([])
    assert rc == 0 and (r['borradas'], r['insertadas'], r['coincide'], r['filas'], r['unidades']) == (1, 6, True, 6, 6)
    assert (r['desde'], r['hasta'], r['tiendas']) == ('2026-12-14', '2026-12-15', 2)


# ── botón (API con la seguridad real) y tarea en subproceso con job falso ──
CONTRASENA = 'Zx9-ClaveFalsa!'
ADMIN, USUARIO = 'jefe@sifrah.com', 'vendedor@sifrah.com'
JOB_FALSO = r'''
import json, os, sys, time
modo = sys.argv[1]
espera = float(sys.argv[2]) if len(sys.argv) > 2 else 0
time.sleep(espera)
r = {"version": "v7", "desde": "2026-12-14", "hasta": "2026-12-15", "dias": 2, "tiendas": 2, "filas": 6, "unidades": 6,
     "borradas": 1, "insertadas": 6, "coincide": modo == "ok", "tiendas_fuera": [], "tiendas_nuevas": [103]}
if modo == "ok":
    print("ESCRITO: 1 filas borradas, 6 insertadas.")
    print("RESUMEN_JSON " + json.dumps(r))
elif modo == "no_coincide":
    print("RESUMEN_JSON " + json.dumps(r))
    print("NO_COINCIDE: la tabla no quedo igual.", file=sys.stderr)
    sys.exit(1)
elif modo == "detenido":
    print("DETENIDO: la tabla tiene tiendas que se borrarian sin volver a subirse: [30]. PWD=" + os.environ["SIFRAH_SQL_PASSWORD"],
          file=sys.stderr)
    sys.exit(2)
'''


class Reloj:
    def __init__(self):
        self.t = dt.datetime(2026, 12, 14, 11, 0)

    def __call__(self):
        return self.t


@pytest.fixture
def api(tmp_path, monkeypatch):
    raiz = tmp_path / 'datos' / 'publicado'
    (raiz / 'v7').mkdir(parents=True)
    (raiz / 'v7' / 'meta.json').write_text(json.dumps({'corte': '2026-12-13', 'venta_hasta': '2026-12-13'}), encoding='utf-8')
    (raiz / 'VERSION').write_text('v7', encoding='utf-8')
    monkeypatch.setattr(formato, 'leer_version', lambda carpeta, verificar_md5=True: datos())
    job = tmp_path / 'job_falso.py'
    job.write_text(JOB_FALSO, encoding='utf-8')
    env = {'SYSTEMROOT': __import__('os').environ.get('SYSTEMROOT', ''), 'SIFRAH_SQL_PASSWORD': CONTRASENA}
    db = tmp_path / 'app.sqlite'
    reloj = Reloj()

    def comando(modo, espera=0):
        return [sys.executable, '-I', '-X', 'utf8', str(job), modo, str(espera)]

    venta = tv.TareaVenta(ruta_db=db, raiz_publicado=raiz, reloj=reloj, env=env, comando=comando('ok'))
    subida = tsd.TareaSubidaDwh(ruta_db=db, raiz_publicado=raiz, reloj=reloj, env=env, comando=comando('ok'))
    (tmp_path / 'dist').mkdir()
    config = desde_dict({'APP_HTTPS': '0', 'APP_ADMINS': ADMIN, 'APP_SQLITE': str(db), 'APP_FRONTEND_DIST': str(tmp_path / 'dist'),
                         'APP_URL_PUBLICA': 'http://testserver', 'APP_IP_REAL_IIS': '1'})
    app = crear_app(config, tarea_venta=venta, tarea_subida_dwh=subida, routers=[(admin.router, (requiere_admin, verificar_csrf))])
    almacen = app.state.seguridad.almacen

    def cliente(correo):
        c = TestClient(app, raise_server_exceptions=False)
        c.cookies.set('sesion', almacen.crear_sesion(correo, correo.split('@')[0], 'oid-' + correo))
        c.csrf = c.get('/api/yo').json()['csrf']
        return c

    class M:
        pass
    m = M()
    m.venta, m.subida, m.comando, m.cliente, m.almacen, m.reloj, m.db = venta, subida, comando, cliente, almacen, reloj, db
    return m


def esperar_fin(t, seg=30):
    fin = time.monotonic() + seg
    while t.estado()['en_curso'] is not None and time.monotonic() < fin:
        time.sleep(0.1)


def corridas(m):
    con = sqlite3.connect(m.db)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'corridas_subida_dwh'").fetchone():
            return []
        return con.execute('SELECT resultado FROM corridas_subida_dwh').fetchall()
    finally:
        con.close()


def test_get_vista_previa_sin_tocar_la_base(api):
    e = api.cliente(ADMIN).get('/api/admin/subida-dwh').json()
    v = e['vista_previa']
    assert (v['version'], v['desde'], v['hasta'], v['tiendas'], v['filas'], v['unidades']) == ('v7', '2026-12-14', '2026-12-15', 2, 6, 6)
    assert v['por_linea'] == [{'linea': 'L1', 'unidades': 4}, {'linea': 'L2', 'unidades': 2}]
    assert e['en_curso'] is None and e['ultima'] is None and corridas(api) == []


def test_no_admin_403_y_sin_csrf_403(api):
    u = api.cliente(USUARIO)
    assert u.get('/api/admin/subida-dwh').status_code == 403
    assert u.post('/api/admin/subida-dwh', headers={'X-CSRF-Token': u.csrf}).status_code == 403
    assert api.cliente(ADMIN).post('/api/admin/subida-dwh').status_code == 403
    assert corridas(api) == []


def test_boton_ok_409_429_y_bitacora(api):
    c = api.cliente(ADMIN)
    h = {'X-CSRF-Token': c.csrf}
    api.subida.comando = api.comando('ok', 1.5)
    r = c.post('/api/admin/subida-dwh', headers=h)
    assert r.status_code == 200 and r.json()['en_curso']['quien'] == ADMIN
    r2 = c.post('/api/admin/subida-dwh', headers=h)
    assert r2.status_code == 409 and r2.json()['detalle'] == 'Ya hay una subida del pronóstico al DWH en curso.'
    r3 = c.post('/api/admin/venta', headers=h)                       # la venta no se lanza mientras sube
    assert r3.status_code == 409 and 'subida del pronóstico' in r3.json()['detalle']
    esperar_fin(api.subida)
    u = c.get('/api/admin/subida-dwh').json()['ultima']
    assert u['resultado'] == 'ok' and u['quien'] == ADMIN
    assert (u['resumen']['borradas'], u['resumen']['insertadas'], u['resumen']['coincide']) == (1, 6, True)
    api.reloj.t = dt.datetime(2026, 12, 14, 11, 1)
    r4 = c.post('/api/admin/subida-dwh', headers=h)
    assert r4.status_code == 429 and r4.headers['retry-after'] == '61'
    ev = [e for e in api.almacen.eventos() if e['evento'] == 'subir_pronostico_dwh']
    assert len(ev) == 1 and ev[0]['correo'] == ADMIN


def test_409_si_corre_la_venta_y_lease_vencido_no_bloquea(api):
    c = api.cliente(ADMIN)
    id_venta = api.venta.tomar('automatica', turno='08:30')
    r = c.post('/api/admin/subida-dwh', headers={'X-CSRF-Token': c.csrf})
    assert r.status_code == 409 and r.json()['detalle'] == 'Hay una actualización de la venta en curso. Intenta cuando termine.'
    assert corridas(api) == []
    api.reloj.t = dt.datetime(2026, 12, 14, 11, 5)                   # el worker de la venta murió: su corrida venció
    assert id_venta and c.post('/api/admin/subida-dwh', headers={'X-CSRF-Token': c.csrf}).status_code == 200
    esperar_fin(api.subida)


@pytest.mark.parametrize('modo, mensaje', [('detenido', tsd.MSG_DETENIDO), ('no_coincide', tsd.MSG_NO_COINCIDE)])
def test_fallas_mensaje_claro_y_sin_contrasena(api, modo, mensaje):
    c = api.cliente(ADMIN)
    api.subida.comando = api.comando(modo)
    assert c.post('/api/admin/subida-dwh', headers={'X-CSRF-Token': c.csrf}).status_code == 200
    esperar_fin(api.subida)
    u = c.get('/api/admin/subida-dwh').json()['ultima']
    assert u['resultado'] == 'falla' and u['mensaje'] == mensaje
    assert CONTRASENA not in json.dumps(u)
    if modo == 'no_coincide':
        assert u['resumen']['coincide'] is False
    else:
        assert '[30]' in u['detalle'] and u['resumen'] is None
