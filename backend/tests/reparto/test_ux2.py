"""UX-2 (11-12-2026): observaciones de auditoría O1 y O2 de la plantilla, fecha de control que se conserva al publicar (punto 3),
nombres del catálogo en /api/admin/cierres y en la carga inicial (puntos 1 y 7). Mundo sintético de tests/reparto/mundo.py.

Esperados escritos aparte (no repiten el código):
  O1  «'=HYPERLINK("http://x")» en una celda xlsx o csv: la validación quitaría el apóstrofo y guardaría una fórmula → 400.
      «'010» (código con apóstrofo de Excel) no es fórmula: se acepta.
  O2  hoja con <dimension ref="A1:J1"> y una fila 2 fuera del rango declarado: esa fila se lee (N01 diciembre 1.000 → 500 es un
      cambio), y una fórmula en esa fila se rechaza.
  P3  base con ultimo_pronostico 2026-12-10 y sin APP_ULTIMO_PRONOSTICO → la versión publicada trae 2026-12-10; con el .env en
      2026-12-20 → 2026-12-20; sin .env otra vez → se conserva el de la versión anterior (2026-12-20). La tarea diaria lo conserva.
  P7  carga inicial: 107 «OPEN PLAZA HUANUCO» en el presupuesto y «107 · MALL PLAZA HUANUCO» en el catálogo → «MALL PLAZA HUANUCO».
"""
import io
import json
import re
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.datos import formato
from app.reparto import carga_inicial as ci
from app.reparto import config as cfgdb
from app.reparto import servicio
from app.reparto.publicar import recalcular_y_publicar
from app.seguridad.dependencias import Usuario, requiere_admin, verificar_csrf
from tests.reparto import mundo
from tests.reparto.test_admin import CAB, _xlsx


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    datos = tmp_path / 'datos'
    mundo.crear(datos / 'base')
    monkeypatch.setenv('APP_DATOS', str(datos))
    monkeypatch.delenv('APP_SQLITE', raising=False)
    monkeypatch.delenv('APP_ULTIMO_PRONOSTICO', raising=False)
    servicio.reiniciar()
    con = servicio.conexion()
    cfgdb.cargar_si_vacia(con, [mundo.tienda()], [])
    con.close()
    from app.api import admin
    app = FastAPI()
    app.include_router(admin.router, prefix='/api')
    app.dependency_overrides[requiere_admin] = lambda: Usuario('admin@sifrah.com', 'Admin', 'admin')
    app.dependency_overrides[verificar_csrf] = lambda: None
    c = TestClient(app)
    c.datos = datos
    yield c
    servicio.reiniciar()


def _subir(cliente, nombre, contenido):
    return cliente.post('/api/admin/plantilla', files={'archivo': (nombre, contenido)})


# ───────── O1 ─────────
@pytest.mark.parametrize('valor', ["'=HYPERLINK(\"http://x\")", "''=1+1", " '@SUMA(A1)", "'+cmd"])
def test_o1_formula_tras_el_apostrofo_xlsx(cliente, valor):
    r = _subir(cliente, 't.xlsx', _xlsx([CAB, ['N01', valor, '2026-12-15', 1000, 400, '10', None]]))
    assert r.status_code == 400 and r.json()['detail'] == 'La celda B2 de la hoja Tiendas tiene una fórmula.'


def test_o1_formula_tras_el_apostrofo_csv(cliente):
    r = _subir(cliente, 't.csv', b"codigo,tienda\nN01,'=HYPERLINK(\"http://x\")\n")
    assert r.status_code == 400 and r.json()['detail'] == 'La fila 2 tiene una fórmula.'


def test_o1_apostrofo_de_texto_se_acepta(cliente):
    r = _subir(cliente, 't.xlsx', _xlsx([CAB, ["'N01", 'NUEVA UNO', '2026-12-15', 1000, 400, "'010", None]]))
    assert r.status_code == 200 and r.json()['errores'] == [] and r.json()['mensaje'] == 'La plantilla no trae cambios.'


# ───────── O2 ─────────
def _dimension_corta(contenido: bytes) -> bytes:
    """Reescribe <dimension> de la hoja para que declare solo la fila 1."""
    entrada, salida = zipfile.ZipFile(io.BytesIO(contenido)), io.BytesIO()
    with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as z:
        for i in entrada.infolist():
            datos = entrada.read(i.filename)
            if i.filename == 'xl/worksheets/sheet1.xml':
                datos, n = re.subn(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:J1"', datos)
                assert n == 1
            z.writestr(i, datos)
    return salida.getvalue()


def test_o2_fila_fuera_de_la_dimension_se_lee(cliente):
    archivo = _dimension_corta(_xlsx([CAB, ['N01', 'NUEVA UNO', '2026-12-15', 500, 400, '10', None]]))
    r = _subir(cliente, 't.xlsx', archivo)
    assert r.status_code == 200
    assert r.json()['cambios'] == [{'tienda_codigo': 'N01', 'tienda_nombre': 'NUEVA UNO', 'campo': 'Presupuesto diciembre 2026',
                                    'tipo': 'monto', 'antes': 1000.0, 'despues': 500.0}]


def test_o2_formula_fuera_de_la_dimension_se_rechaza(cliente):
    wb = Workbook()
    wb.active.title = 'Tiendas'
    wb.active.append(CAB)
    wb.active.append(['N01', 'NUEVA UNO', '2026-12-15', '=1+1', 400, '10'])
    b = io.BytesIO()
    wb.save(b)
    r = _subir(cliente, 't.xlsx', _dimension_corta(b.getvalue()))
    assert r.status_code == 400 and r.json()['detail'] == 'La celda D2 de la hoja Tiendas tiene una fórmula.'


# ───────── punto 3: fecha de control ─────────
def _con_ultimo(datos, fecha):
    p = datos / 'base' / 'meta.json'
    meta = json.loads(p.read_text(encoding='utf-8'))
    meta['ultimo_pronostico'] = fecha
    p.write_text(json.dumps(meta), encoding='utf-8')
    servicio.reiniciar()


def _ultimo(raiz):
    return formato.leer_version(raiz / formato.leer_vigente(raiz))[1]['ultimo_pronostico']


def test_p3_fecha_de_control_se_conserva(cliente, monkeypatch):
    _con_ultimo(cliente.datos, '2026-12-10')
    raiz = cliente.datos / 'publicado'
    recalcular_y_publicar(servicio.base(), [mundo.tienda()], [], raiz)
    assert _ultimo(raiz) == '2026-12-10'                                    # de la base
    # cambio del admin (servicio.aplicar, sin .env): la conserva
    r = cliente.put('/api/admin/tiendas/N01', json={'montos': {'2026-12': 900, '2027-01': 400}})
    assert r.status_code == 200 and _ultimo(raiz) == '2026-12-10'
    monkeypatch.setenv('APP_ULTIMO_PRONOSTICO', '2026-12-20')
    recalcular_y_publicar(servicio.base(), [mundo.tienda()], [], raiz)
    assert _ultimo(raiz) == '2026-12-20'                                    # el .env manda si está
    monkeypatch.delenv('APP_ULTIMO_PRONOSTICO')
    recalcular_y_publicar(servicio.base(), [mundo.tienda()], [], raiz)
    assert _ultimo(raiz) == '2026-12-20'                                    # sin .env: la de la versión anterior


def test_p3_tarea_diaria_conserva_la_fecha(cliente):
    from tests.reparto.test_tarea_diaria import Falso, job
    _con_ultimo(cliente.datos, '2026-12-10')
    raiz = cliente.datos / 'publicado'
    recalcular_y_publicar(servicio.base(), [mundo.tienda()], [], raiz)
    v = job.actualizar(Falso(), hoy='2026-12-15', raiz=raiz)
    assert formato.leer_version(raiz / v)[1]['ultimo_pronostico'] == '2026-12-10'


# ───────── puntos 1 y 7: nombres ─────────
def test_cierres_con_codigo_de_3_digitos_y_nombre_del_catalogo(cliente):
    from app.api import admin
    assert cliente.post('/api/admin/cierres', json={'codigo': '20', 'ultimo_dia': '2026-12-31'}).status_code == 200
    c = cliente.get('/api/admin/cierres').json()['cierres']
    assert [(x['codigo'], x['tienda']) for x in c] == [('020', 'Espejo Veinte')]
    assert cliente.get('/api/admin/tiendas').json()['cierres'][0]['codigo'] == '020'
    # tienda que no está en el catálogo: el nombre registrado sin «SIFRAH»
    assert admin._nombre({}, '66', 'SIFRAH MALL DEL SUR 2') == 'Mall del Sur 2'


def test_carga_inicial_usa_el_nombre_del_catalogo():
    meta = {'cat': {'T': ['107 · MALL PLAZA HUANUCO', 'N01 · NUEVA UNO']}}
    conf = [{'codigo': '107', 'nombre': 'OPEN PLAZA HUANUCO'}, {'codigo': 'N09', 'nombre': 'REAL PLAZA SULLANA'}]
    assert [c['nombre'] for c in ci.con_nombres_del_catalogo(conf, meta)] == ['MALL PLAZA HUANUCO', 'REAL PLAZA SULLANA']
