"""Rutas del admin con stubs de seguridad (dependency_overrides), en el mundo sintético; todo en tmp_path."""
import io
import threading

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.datos import formato
from app.reparto import config as cfgdb
from app.reparto import servicio
from app.seguridad.dependencias import Usuario, requiere_admin, verificar_csrf
from tests.reparto import mundo


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    datos = tmp_path / 'datos'
    mundo.crear(datos / 'base')
    monkeypatch.setenv('APP_DATOS', str(datos))
    monkeypatch.delenv('APP_SQLITE', raising=False)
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


def publicado(c):
    raiz = c.datos / 'publicado'
    return formato.leer_version(raiz / formato.leer_vigente(raiz))


def fila(arr, meta, cod, fam):
    T = meta['cat']['T']
    return next(k for k, x in enumerate(arr['codes']) if T[x[0]].startswith(cod + ' ') and x[2] == fam)


def test_get_tiendas(cliente):
    r = cliente.get('/api/admin/tiendas').json()
    assert r['proyectadas'][0] == {'codigo': 'N01', 'nombre': 'Nueva Uno', 'espejo': '10', 'montos': {'2026-12': 1000.0, '2027-01': 400.0},
                                   'apertura': '2026-12-15', 'cierre': None, 'codigo_dwh': None}
    assert [e['codigo'] for e in r['elegibles_espejo']] == ['10', '20'] and r['nuevas_detectadas'] == []
    assert r['objetivos'] == {'2026-12': 5000.0, '2027-01': 3000.0} and r['venta_sin_asignar'] == []


@pytest.mark.parametrize('cuerpo,texto', [
    ({'espejo': '99'}, 'La tienda espejo 099 no existe.'),
    ({'apertura': '2026-12-15', 'cierre': '2026-12-01'}, 'El cierre debe ser igual o posterior a la apertura.'),
    ({'montos': {'2026-12': -5}}, 'El presupuesto de diciembre 2026 no puede ser negativo.'),
    ({'montos': {'2026-12': 'abc'}}, 'El presupuesto de diciembre 2026 no es un número.'),
    ({'montos': {'2026-12': 1e300}}, 'El presupuesto de diciembre 2026 es demasiado grande.'),
    ({'montos': {'2026-12': 'NaN'}}, 'El presupuesto de diciembre 2026 no es un número.'),
    ({'apertura': '2026-13-01'}, 'La apertura no es una fecha válida (dd-mm-aaaa).'),
    ({'montos': {'2030-01': 5}}, 'El mes enero 2030 no está en el pronóstico.'),
    ({'otro': 1}, 'La solicitud trae campos que no se pueden cambiar.'),
    ({'codigo_dwh': '10'}, 'El código del DWH 010 ya es una tienda del pronóstico.'),
    ({'codigo_dwh': 'abc'}, 'El código del DWH debe ser un número de hasta 4 dígitos.')])
def test_put_invalido(cliente, cuerpo, texto):
    r = cliente.put('/api/admin/tiendas/N01', json=cuerpo)
    assert r.status_code == 400 and r.json()['detail'] == texto
    assert not (cliente.datos / 'publicado' / 'VERSION').exists()          # nada se publicó


def test_put_espejo_y_monto(cliente):
    r = cliente.put('/api/admin/tiendas/N01', json={'espejo': '20', 'montos': {'2026-12': 500, '2027-01': 400},
                                                    'apertura': '2026-12-15', 'cierre': None})
    assert r.status_code == 200 and r.json()['mensaje'] == 'Cambios guardados y publicados.'
    arr, meta = publicado(cliente)
    assert meta['version'] == r.json()['version']
    # espejo 20 (solo A) y 500 S/ en 5 días → 100 S/ por día → A 10 u (×10 = 100), B 0
    assert arr['p'][fila(arr, meta, 'N01', 0)].tolist()[:10] == [0] * 5 + [100] * 5
    assert arr['p'][fila(arr, meta, 'N01', 1)].tolist()[:10] == [0] * 10
    h = cliente.get('/api/admin/cambios').json()['cambios']
    assert h[0]['usuario'] == 'admin@sifrah.com' and h[0]['version'] == meta['version'] and h[0]['accion'] == 'Cambio de tienda'
    assert h[0]['cambios'] == [
        {'tienda_codigo': 'N01', 'tienda_nombre': 'NUEVA UNO', 'campo': 'Tienda espejo', 'tipo': 'tienda', 'antes': '10', 'despues': '20'},
        {'tienda_codigo': 'N01', 'tienda_nombre': 'NUEVA UNO', 'campo': 'Presupuesto diciembre 2026', 'tipo': 'monto', 'antes': 1000.0,
         'despues': 500.0}]
    assert h[0]['detalle'] == 'N01 NUEVA UNO · Tienda espejo: 10 → 20; Presupuesto diciembre 2026: S/ 1.000 → S/ 500'


def test_cierre_tienda_del_modelo(cliente):
    r = cliente.post('/api/admin/cierres', json={'codigo': '010', 'ultimo_dia': '2026-12-15'})
    assert r.status_code == 200
    arr, meta = publicado(cliente)
    assert arr['p'][0].tolist() == [10] * 6 + [0] * 8
    assert cliente.post('/api/admin/cierres', json={'codigo': '77', 'ultimo_dia': '2026-12-15'}).status_code == 400


def test_tienda_nueva(cliente):
    r = cliente.post('/api/admin/tiendas', json={'codigo': 'N02', 'nombre': 'OTRA', 'apertura': '2026-12-15', 'espejo': '20',
                                                 'montos': {'2026-12': 200}})
    assert r.status_code == 200
    arr, meta = publicado(cliente)
    assert arr['p'][fila(arr, meta, 'N02', 0)].tolist()[:10] == [0] * 5 + [40] * 5
    dup = cliente.post('/api/admin/tiendas', json={'codigo': 'N02', 'nombre': 'X', 'espejo': '20', 'montos': {'2026-12': 1}})
    assert dup.status_code == 400 and 'ya existe' in dup.json()['detail']


def _xlsx(filas):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Tiendas'
    for f in filas:
        ws.append(f)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


CAB = ['codigo', 'tienda', 'apertura', '2026-12', '2027-01', 'espejo', 'ultimo_dia', 'departamento', 'provincia', 'formato']


def test_plantilla_descarga_y_subida(cliente):
    r = cliente.get('/api/admin/plantilla')
    ws = load_workbook(io.BytesIO(r.content))['Tiendas']
    assert [c.value for c in ws[1]][:7] == CAB[:7] and ws['A2'].value == 'N01' and ws['C2'].value == '15-12-2026'
    ok = _xlsx([CAB, ['N01', 'NUEVA UNO', '2026-12-15', 500, 400, '10', None]])
    prev = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', ok)}).json()
    assert prev['errores'] == [] and prev['cambios'] == [{'tienda_codigo': 'N01', 'tienda_nombre': 'NUEVA UNO',
                                                         'campo': 'Presupuesto diciembre 2026', 'tipo': 'monto',
                                                         'antes': 1000.0, 'despues': 500.0}]
    assert not (cliente.datos / 'publicado' / 'VERSION').exists()          # la vista previa no aplica
    ap = cliente.post('/api/admin/plantilla?confirmar=1', files={'archivo': ('t.xlsx', ok)}).json()
    arr, meta = publicado(cliente)
    assert ap['version'] == meta['version'] and arr['p'][fila(arr, meta, 'N01', 0)].tolist()[5] == 50


def test_plantilla_filas_invalidas(cliente):
    malo = _xlsx([CAB, ['N01', 'NUEVA UNO', '2026-13-01', -1, 400, '99', None], ['N03', 'X', '2026-12-15', 10, 0, '10', None],
                  ['N03', 'X', '2026-12-15', 10, 0, '10', None]])
    r = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', malo)}).json()
    assert r['errores'] == ['Fila 2 · N01 Nueva Uno: la apertura no es una fecha válida (dd-mm-aaaa); el presupuesto de diciembre 2026 '
                            'no puede ser negativo; la tienda espejo 099 no existe.',
                            'Fila 4 · N03 X: el código está repetido en el archivo.']
    assert r['mensaje'] == 'La plantilla tiene 2 filas con errores; corrígelas y vuelve a subirla.'
    assert cliente.post('/api/admin/plantilla?confirmar=1', files={'archivo': ('t.xlsx', malo)}).status_code == 400


@pytest.mark.parametrize('nombre,contenido,texto', [
    ('t.xlsx', None, 'fórmula'), ('t.csv', b'codigo,tienda\nN01,=HYPERLINK("x")\n', 'fórmula'),
    ('t.txt', b'codigo\n', 'xlsx o csv'), ('t.csv', b'x' * 1_000_001, '1 MB')])
def test_plantilla_rechazada(cliente, nombre, contenido, texto):
    if contenido is None:
        wb = Workbook()
        wb.active.title = 'Tiendas'
        wb.active.append(CAB)
        wb.active.append(['N01', 'NUEVA UNO', '2026-12-15', '=1+1', 400, '10'])
        b = io.BytesIO()
        wb.save(b)
        contenido = b.getvalue()
    r = cliente.post('/api/admin/plantilla', files={'archivo': (nombre, contenido)})
    assert r.status_code == 400 and texto in r.json()['detail']


def test_dos_admins_a_la_vez(cliente):
    salidas = []

    def guardar(monto):
        salidas.append(cliente.put('/api/admin/tiendas/N01', json={'montos': {'2026-12': monto, '2027-01': 400}}).status_code)
    hilos = [threading.Thread(target=guardar, args=(m,)) for m in (300, 700)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert salidas == [200, 200]
    arr, meta = publicado(cliente)                                         # la versión vigente se lee entera (MD5 del manifiesto)
    con = servicio.conexion()
    final = cfgdb.leer_tienda(con, 'N01')['montos']['2026-12']
    con.close()
    # la versión vigente corresponde a la configuración guardada al final (300 → 30 S/ por día de A → 3 u; 700 → 7 u)
    assert arr['p'][fila(arr, meta, 'N01', 0)].tolist()[5] == int(final / 5 / 2 / 10 * 10)
    assert len(cliente.get('/api/admin/cambios').json()['cambios']) == 3      # carga inicial + 2


def test_guarda_tres_versiones(cliente):
    for m in (100, 200, 300, 400, 500):
        assert cliente.put('/api/admin/tiendas/N01', json={'montos': {'2026-12': m, '2027-01': 400}}).status_code == 200
    vers = [p for p in (cliente.datos / 'publicado').iterdir() if p.is_dir()]
    assert len(vers) == 3 and np.all([(p / 'MANIFIESTO.json').exists() for p in vers])
