"""Correcciones de la auditoría (pieza A), en el mundo sintético (mundo.py). Esperados de negocio escritos a mano.

1  Venta de tiendas o series que la versión no tiene: N-xx con código del DWH, series nuevas con pronóstico 0, venta fuera
   registrada e informada al admin, incorporada cuando su tienda se configura.
2  Control de duplicados en FACT_VENTAS: si hay copias, no publica.
3  Forma «propia» (e-commerce) con un día que D.dr no trae (propia_extra.json).
4  Plantilla: hoja Objetivos leída, validada, en la vista previa y aplicada (participación = presupuesto ÷ objetivo).
5  Plantilla: bomba zip, filas, fórmulas (- + = @ tab CR) en csv y xlsx, montos fuera de tope.
8  Cierres programados: se listan y se anulan si aún no ocurren; los que trae el pronóstico, no.
"""
import io
import json
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.datos import formato
from app.reparto import config as cfgdb
from app.reparto import motor, servicio
from app.reparto.base import cargar_base
from app.reparto.publicar import recalcular_y_publicar
from app.seguridad.dependencias import Usuario, requiere_admin, verificar_csrf
from tests.reparto import mundo
from tests.reparto.test_tarea_diaria import Falso

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'jobs'))
import actualizar_venta as job  # noqa: E402


def _cliente(datos, monkeypatch, tiendas=None, cierres=(), **crear):
    mundo.crear(datos / 'base', **crear)
    monkeypatch.setenv('APP_DATOS', str(datos))
    monkeypatch.delenv('APP_SQLITE', raising=False)
    servicio.reiniciar()
    con = servicio.conexion()
    cfgdb.cargar_si_vacia(con, tiendas or [mundo.tienda()], list(cierres))
    con.close()
    from app.api import admin
    app = FastAPI()
    app.include_router(admin.router, prefix='/api')
    app.dependency_overrides[requiere_admin] = lambda: Usuario('admin@sifrah.com', 'Admin', 'admin')
    app.dependency_overrides[verificar_csrf] = lambda: None
    c = TestClient(app)
    c.datos = datos
    return c


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    c = _cliente(tmp_path / 'datos', monkeypatch)
    recalcular_y_publicar(servicio.base(), [mundo.tienda()], [], c.datos / 'publicado')
    yield c
    servicio.reiniciar()


def vigente(c):
    raiz = c.datos / 'publicado'
    return formato.leer_version(raiz / formato.leer_vigente(raiz))


def fila(arr, meta, cod, fam):
    T = meta['cat']['T']
    return next(k for k, x in enumerate(arr['codes']) if T[x[0]].split(' · ')[0] == cod and x[2] == fam)


def tiendas_db():
    con = servicio.conexion()
    try:
        return {t['codigo']: t for t in cfgdb.leer_tiendas(con)}
    finally:
        con.close()


# ───────────── 1 · venta de tiendas y series que la versión no tiene
def test_n_xx_con_codigo_del_dwh_recibe_su_venta(cliente):
    raiz = cliente.datos / 'publicado'
    # el admin asigna a N01 el código 30 (la tienda abrió con su código real); la tarea no la detecta como «nueva»
    assert cliente.put('/api/admin/tiendas/N01', json={'codigo_dwh': '30'}).status_code == 200
    antes, _ = vigente(cliente)
    filas = [('2026-12-13', 30, 'L1', 'F1', 2, 20.0), ('2026-12-14', 30, 'L1', 'F2', 1, 25.0)]
    v = job.actualizar(Falso(filas=filas), hoy='2026-12-15', raiz=raiz)
    arr, meta = formato.leer_version(raiz / v)
    dr = list(meta['dr'])
    # N01 · F1 el 13-12 = 2 u, 20 S/; N01 · F2 el 14-12 = 1 u, 25 S/
    assert arr['r'][fila(arr, meta, 'N01', 0), dr.index('2026-12-13')] == 2
    assert arr['rs'][fila(arr, meta, 'N01', 0), dr.index('2026-12-13')] == 20
    assert arr['r'][fila(arr, meta, 'N01', 1), dr.index('2026-12-14')] == 1
    # real del mes de N01 = 3 u, 45 S/; participación = 1000 ÷ 5000
    x = next(i for i in meta['proy'] if i['cod'] == 'N01')['meses']['2026-12']
    assert (x['real_u'], x['real_s']) == (3.0, 45.0) and x['participacion'] == pytest.approx(0.2)
    assert '30' not in tiendas_db()                                         # no se creó como «nueva»
    assert np.array_equal(arr['p'], antes['p'])                             # el pronóstico no cambia
    assert cliente.get('/api/admin/tiendas').json()['venta_sin_asignar'] == []


def test_serie_nueva_de_tienda_conocida_con_pronostico_0(cliente):
    raiz = cliente.datos / 'publicado'
    antes, _ = vigente(cliente)
    # la tienda 10 vende COLLAR (la base no tiene esa serie en la 10): 5 u, 50 S/ el 13-12
    v = job.actualizar(Falso(filas=[('2026-12-13', 10, 'L1', 'COLLAR', 5, 50.0)]), hoy='2026-12-14', raiz=raiz)
    arr, meta = formato.leer_version(raiz / v)
    n = len(antes['codes'])
    assert len(arr['codes']) == n + 1 and np.array_equal(arr['p'][:n], antes['p']) and not arr['p'][n].any()
    assert arr['codes'][n].tolist() == [0, 0, 2, 0, 0] and arr['r'][n, meta['dr'].index('2026-12-13')] == 5
    # el admin vuelve a publicar: la serie se conserva con su venta (p = 0)
    assert cliente.put('/api/admin/tiendas/N01', json={'montos': {'2026-12': 500, '2027-01': 400}}).status_code == 200
    arr2, meta2 = vigente(cliente)
    k = fila(arr2, meta2, '010', 2)
    assert arr2['r'][k, meta2['dr'].index('2026-12-13')] == 5 and not arr2['p'][k].any()


def test_venta_fuera_se_registra_informa_e_incorpora(cliente):
    raiz = cliente.datos / 'publicado'
    # tienda 77 (sin configurar) 3 u / 30 S/ el 13-12; tienda 10 con familia F9 (fuera del tablero) 1 u / 9 S/
    filas = [('2026-12-13', 77, 'L1', 'F1', 3, 30.0), ('2026-12-13', 10, 'L1', 'F9', 1, 9.0)]
    job.actualizar(Falso(filas=filas), hoy='2026-12-14', raiz=raiz)
    sa = cliente.get('/api/admin/tiendas').json()['venta_sin_asignar']
    assert sa == [{'tienda_codigo': '010', 'tienda_nombre': 'ESPEJO DIEZ', 'motivo': 'Producto sin serie en el pronóstico',
                   'unidades': 1.0, 'soles': 9.0, 'desde': '2026-12-13', 'hasta': '2026-12-13'},
                  {'tienda_codigo': '077', 'tienda_nombre': None, 'motivo': 'Tienda sin configurar',
                   'unidades': 3.0, 'soles': 30.0, 'desde': '2026-12-13', 'hasta': '2026-12-13'}]
    # el admin asigna 77 a N01; la siguiente corrida incorpora el 13-12 (sin días nuevos en el DWH igual publica)
    assert cliente.put('/api/admin/tiendas/N01', json={'codigo_dwh': '77'}).status_code == 200
    v = job.actualizar(Falso(filas=[]), hoy='2026-12-14', raiz=raiz)
    arr, meta = formato.leer_version(raiz / v)
    k = fila(arr, meta, 'N01', 0)
    assert arr['r'][k, meta['dr'].index('2026-12-13')] == 3 and arr['rs'][k, meta['dr'].index('2026-12-13')] == 30
    x = next(i for i in meta['proy'] if i['cod'] == 'N01')['meses']['2026-12']
    assert (x['real_u'], x['real_s']) == (3.0, 30.0)
    sa = cliente.get('/api/admin/tiendas').json()['venta_sin_asignar']
    assert [s['tienda_codigo'] for s in sa] == ['010']                     # la de 77 ya se incorporó
    h = cliente.get('/api/admin/cambios').json()['cambios']
    assert h[0]['accion'] == 'Venta incorporada' and h[0]['detalle'] == '3 u de la tienda 77 cargadas a N01'
    # otra corrida: no se vuelve a sumar
    v = job.actualizar(Falso(filas=[]), hoy='2026-12-14', raiz=raiz)
    assert v == formato.leer_vigente(raiz)
    arr, meta = vigente(cliente)
    assert arr['r'][fila(arr, meta, 'N01', 0), meta['dr'].index('2026-12-13')] == 3


def test_nueva_detectada_sugiere_la_n_xx_y_al_asignarla_desaparece(cliente):
    raiz = cliente.datos / 'publicado'
    job.actualizar(Falso(), hoy='2026-12-15', raiz=raiz)                   # detecta 30 «TREINTA»
    con = servicio.conexion()
    with cfgdb.transaccion(con):                                           # mismo nombre que la N01
        con.execute("UPDATE tiendas_config SET nombre = 'NUEVA UNO' WHERE codigo = '30'")
    con.close()
    r = cliente.get('/api/admin/tiendas').json()
    assert r['nuevas_detectadas'][0]['codigo'] == '30' and r['nuevas_detectadas'][0]['sugerida'] == 'N01'
    assert r['asignables_dwh'] == [{'codigo': 'N01', 'nombre': 'NUEVA UNO'}]
    assert cliente.put('/api/admin/tiendas/N01', json={'codigo_dwh': '30'}).status_code == 200
    r = cliente.get('/api/admin/tiendas').json()
    assert r['nuevas_detectadas'] == [] and r['proyectadas'][0]['codigo_dwh'] == '30' and r['asignables_dwh'] == []
    h = cliente.get('/api/admin/cambios').json()['cambios'][0]
    assert h['cambios'] == [{'tienda_codigo': 'N01', 'tienda_nombre': 'NUEVA UNO', 'campo': 'Código del DWH', 'tipo': 'tienda',
                             'antes': None, 'despues': '30'}]


# ───────────── 2 · duplicados
class FalsoDup(Falso):
    def duplicados(self, desde, hasta):
        self.llamadas.append(('duplicados', pd.Timestamp(desde), pd.Timestamp(hasta)))
        return 2


def test_duplicados_en_fact_ventas_no_publica(cliente):
    raiz = cliente.datos / 'publicado'
    vig = formato.leer_vigente(raiz)
    f = FalsoDup()
    with pytest.raises(job.VentaDuplicada, match='2 filas repetidas'):
        job.actualizar(f, hoy='2026-12-15', raiz=raiz)
    assert formato.leer_vigente(raiz) == vig
    assert f.llamadas[0] == ('duplicados', pd.Timestamp('2026-12-13'), pd.Timestamp('2026-12-14'))


def test_sql_de_duplicados_parametrizada():
    from app.reparto import dwh
    sql = str(dwh.SQL_DUPLICADOS)
    assert ':desde' in sql and ':hasta' in sql and 'HAVING COUNT(*) > 1' in sql and 'v.Nro_Documento' in sql


# ───────────── 3 · forma «propia» con un día que D.dr no trae
def test_forma_propia_con_dia_extra(tmp_path):
    carpeta = mundo.crear(tmp_path / 'base')
    meta = json.loads((carpeta / 'meta.json').read_text(encoding='utf-8'))
    meta['cat']['T'][2] = '001 · E-COMMERCE'                               # la proyectada de la base pasa a ser la 1
    meta['reparto']['proyectadas_base'] = ['1']
    (carpeta / 'meta.json').write_text(json.dumps(meta), encoding='utf-8')
    cfg = {'codigo': '1', 'nombre': 'E-COMMERCE', 'apertura': None, 'montos': {'2026-12': 1000.0, '2027-01': 0.0},
           'espejo': 'propia', 'estado': 'configurada'}
    # sin el día extra: 19-12-2026 − 364 = 20-12-2025 no está en dr → ese día sin forma; 9 días × 30 S/ = 270 S/
    b = cargar_base(carpeta)
    p = motor.calcular([cfg], b).p10
    a = p.xs(('1', 'L1', 'F1', 'S', 'P'))
    assert a[pd.Timestamp('2026-12-19')] == 0 and a[pd.Timestamp('2026-12-10')] == 37        # 1000 × 10/270 ÷ 10 → 3.7 u
    # con el día extra (20-12-2025: F1 3 u, F2 sin venta): peso = 270 + 30 = 300 S/
    # 19-12 F1 = 1000 × 30/300 S/ ÷ 10 S/ = 10 u; 10-12 F1 = 1000 × 10/300 ÷ 10 = 3.33 u; F2 el 19-12 = 0
    (carpeta / 'propia_extra.json').write_text(json.dumps({'tiendas': {'1': {'2025-12-20': [
        {'linea': 'L1', 'familia': 'F1', 'subfamilia': 'S', 'personalidad': 'P', 'u': 3.0}]}}}), encoding='utf-8')
    b = cargar_base(carpeta)
    p = motor.calcular([cfg], b).p10
    a, bb = p.xs(('1', 'L1', 'F1', 'S', 'P')), p.xs(('1', 'L1', 'F2', 'S', 'P'))
    assert a[pd.Timestamp('2026-12-19')] == 100 and a[pd.Timestamp('2026-12-10')] == 33 and bb[pd.Timestamp('2026-12-19')] == 0
    assert bb[pd.Timestamp('2026-12-10')] == 33                             # 1000 × 20/300 S/ ÷ 20 S/ = 3.33 u


# ───────────── 4 · objetivos en la plantilla
def _xlsx(tiendas, objetivos=None):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Tiendas'
    for f in tiendas:
        ws.append(f)
    if objetivos is not None:
        o = wb.create_sheet('Objetivos')
        for f in objetivos:
            o.append(f)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


CAB = ['codigo', 'tienda', 'apertura', '2026-12', '2027-01', 'espejo', 'ultimo_dia']
N01 = ['N01', 'NUEVA UNO', '15-12-2026', 1000, 400, '10', None]


def test_objetivos_de_la_plantilla(cliente):
    wb = load_workbook(io.BytesIO(cliente.get('/api/admin/plantilla').content))
    assert [[c.value for c in f] for f in wb['Objetivos'].iter_rows()] == [['mes', 'objetivo'], ['2026-12', 5000], ['2027-01', 3000]]
    archivo = _xlsx([CAB, N01], [['mes', 'objetivo'], ['2026-12', 4000], ['2027-01', 3000]])
    prev = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', archivo)}).json()
    assert prev['errores'] == [] and prev['cambios'] == [{'tienda_codigo': None, 'tienda_nombre': None, 'tipo': 'monto',
                                                         'campo': 'Objetivo de la cadena diciembre 2026', 'antes': 5000.0,
                                                         'despues': 4000.0}]
    ap = cliente.post('/api/admin/plantilla?confirmar=1', files={'archivo': ('t.xlsx', archivo)}).json()
    assert ap['mensaje'] == 'Cambios guardados y publicados.'
    _, meta = vigente(cliente)
    # participación de N01 en diciembre = 1000 ÷ 4000 = 25 %; enero sin cambio 400 ÷ 3000
    x = next(i for i in meta['proy'] if i['cod'] == 'N01')['meses']
    assert x['2026-12']['participacion'] == pytest.approx(0.25) and x['2027-01']['participacion'] == pytest.approx(400 / 3000)
    assert meta['proy_info']['objetivo'] == {'2026-12': 4000.0, '2027-01': 3000.0}
    wb = load_workbook(io.BytesIO(cliente.get('/api/admin/plantilla').content))
    assert wb['Objetivos']['B2'].value == 4000
    h = cliente.get('/api/admin/cambios').json()['cambios'][0]
    assert h['accion'] == 'Objetivo de la cadena' and h['cambios'][0]['antes'] == 5000.0 and h['cambios'][0]['despues'] == 4000.0
    # la tarea diaria conserva el objetivo corregido
    v = job.actualizar(Falso(filas=[]), hoy='2026-12-15', raiz=cliente.datos / 'publicado')
    _, meta = formato.leer_version(cliente.datos / 'publicado' / v)
    assert next(i for i in meta['proy'] if i['cod'] == 'N01')['meses']['2026-12']['participacion'] == pytest.approx(0.25)


@pytest.mark.parametrize('objetivos,error', [
    ([['mes', 'objetivo'], ['2026-12', -1]], 'Hoja Objetivos, fila 2 · diciembre 2026: el objetivo de la cadena de diciembre 2026 '
                                             'no puede ser negativo.'),
    ([['mes', 'objetivo'], ['2026-12', 'abc']], 'Hoja Objetivos, fila 2 · diciembre 2026: el objetivo de la cadena de diciembre '
                                                '2026 no es un número.'),
    ([['mes', 'objetivo'], ['2026-12', 0]], 'Hoja Objetivos, fila 2 · diciembre 2026: el objetivo de la cadena de diciembre 2026 '
                                            'debe ser mayor que 0.'),
    ([['mes', 'objetivo'], ['2030-05', 10]], 'Hoja Objetivos, fila 2 · 2030-05: el mes mayo 2030 no está en el pronóstico.')])
def test_objetivos_invalidos(cliente, objetivos, error):
    r = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', _xlsx([CAB, N01], objetivos))}).json()
    assert r['errores'] == [error] and r['mensaje'] == 'La plantilla tiene 1 fila con errores; corrígela y vuelve a subirla.'


def test_tienda_nueva_por_plantilla_con_codigo_texto(cliente):
    # «004» y 4 son la misma tienda (código de texto); la nueva se agrega con su monto y espejo
    archivo = _xlsx([CAB, N01, ['N05', 'CINCO', '16-12-2026', 300, 0, '020', None]])
    prev = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', archivo)}).json()
    assert prev['errores'] == [] and {c['campo'] for c in prev['cambios']} == {'Nombre', 'Apertura', 'Tienda espejo',
                                                                              'Presupuesto diciembre 2026'}
    assert cliente.post('/api/admin/plantilla?confirmar=1', files={'archivo': ('t.xlsx', archivo)}).status_code == 200
    arr, meta = vigente(cliente)
    # espejo 20 (solo F1, 20 S/ por día), 300 S/ del 16 al 19-12 (4 días) → 75 S/ por día → 7.5 u
    assert arr['p'][fila(arr, meta, 'N05', 0)].tolist()[6:10] == [75] * 4
    # cierre de la tienda 10 con código «010» como texto
    archivo = _xlsx([CAB, N01, ['N05', 'CINCO', '16-12-2026', 300, 0, '020', None], ['010', 'ESPEJO DIEZ', None, None, None, None,
                                                                                    '17-12-2026']])
    prev = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', archivo)}).json()
    assert prev['cambios'] == [{'tienda_codigo': '010', 'tienda_nombre': 'ESPEJO DIEZ', 'campo': 'Cierre', 'tipo': 'fecha',
                                'antes': None, 'despues': '2026-12-17'}]
    wb = load_workbook(io.BytesIO(cliente.get('/api/admin/plantilla').content))
    assert wb['Tiendas']['F3'].value == '020'                              # espejo de N05 como texto


# ───────────── 5 · seguridad de la plantilla
@pytest.mark.parametrize('celda', ['-2+3+cmd|x', '+cmd|calc', '=1+1', '@SUM(A1)', '\tx', '\rx', ' =1', '-cmd'])
@pytest.mark.parametrize('ext', ['csv', 'xlsx'])
def test_formulas_rechazadas(cliente, celda, ext):
    if ext == 'csv':
        contenido = ('codigo,tienda\nN01,"' + celda + '"\n').encode()
    else:
        contenido = _xlsx([CAB, ['N01', celda, '15-12-2026', 1000, 400, '10', None]])
    r = cliente.post('/api/admin/plantilla', files={'archivo': ('t.' + ext, contenido)})
    assert r.status_code == 400 and 'fórmula' in r.json()['detail']


def test_numeros_con_signo_no_son_formula(cliente):
    r = cliente.post('/api/admin/plantilla', files={'archivo': ('t.csv', 'codigo,tienda,2026-12\nN01,NUEVA UNO,-5\n'.encode())})
    assert r.status_code == 200 and r.json()['errores'] == ['Fila 2 · N01 Nueva Uno: el presupuesto de diciembre 2026 no puede ser negativo.']


def test_bomba_zip(cliente):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<x/>')
        z.writestr('xl/worksheets/sheet1.xml', ' ' * 6_000_000)              # 6 MB descomprimidos, pocos KB comprimidos
    assert len(b.getvalue()) < 100_000
    r = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', b.getvalue())})
    assert r.status_code == 400 and r.json()['detail'] == 'El archivo es demasiado grande una vez abierto.'


def test_demasiadas_filas(cliente):
    csv = 'codigo,tienda\n' + 'N01,X\n' * 2001
    r = cliente.post('/api/admin/plantilla', files={'archivo': ('t.csv', csv.encode())})
    assert r.status_code == 400 and 'más de 2.000 filas' in r.json()['detail']


@pytest.mark.parametrize('monto,error', [(1e300, 'es demasiado grande'), (-1, 'no puede ser negativo'), ('nan', 'no es un número')])
def test_montos_fuera_de_tope(cliente, monto, error):
    r = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', _xlsx([CAB, ['N01', 'NUEVA UNO', '15-12-2026', monto, 400,
                                                                                       '10', None]]))}).json()
    assert r['errores'] == [f'Fila 2 · N01 Nueva Uno: el presupuesto de diciembre 2026 {error}.']
    assert r['mensaje'] != 'La plantilla no trae cambios.'


def test_sin_cambios(cliente):
    r = cliente.post('/api/admin/plantilla', files={'archivo': ('t.xlsx', _xlsx([CAB, N01]))}).json()
    assert r == {'errores': [], 'cambios': [], 'mensaje': 'La plantilla no trae cambios.'}


# ───────────── 8 · cierres programados
def test_cierre_programado_se_anula(cliente):
    futuro = (date.today() + timedelta(days=5)).isoformat()
    assert cliente.post('/api/admin/cierres', json={'codigo': '10', 'ultimo_dia': futuro}).status_code == 200
    r = cliente.get('/api/admin/cierres').json()['cierres']
    # catálogo «010 · ESPEJO DIEZ»: código con 3 dígitos y el nombre como lo da /api/catalogo
    assert r == [{'codigo': '010', 'tienda': 'Espejo Diez', 'ultimo_dia': futuro, 'nota': '', 'programado': True, 'anulable': True,
                  'motivo_no_anulable': None}]
    d = cliente.delete('/api/admin/cierres/010')
    assert d.status_code == 200 and d.json()['mensaje'] == 'Cambios guardados y publicados.'
    assert cliente.get('/api/admin/cierres').json()['cierres'] == []
    arr, meta = vigente(cliente)
    assert arr['p'][0].tolist() == [10] * 14                                # la tienda 10 vuelve a su pronóstico completo
    h = cliente.get('/api/admin/cambios').json()['cambios'][0]
    assert h['cambios'][0]['campo'] == 'Cierre' and h['cambios'][0]['antes'] == futuro and h['cambios'][0]['despues'] is None


def test_cierre_que_ya_ocurrio_no_se_anula(cliente):
    pasado = (date.today() - timedelta(days=3)).isoformat()
    assert cliente.post('/api/admin/cierres', json={'codigo': '10', 'ultimo_dia': pasado}).status_code == 200
    c = cliente.get('/api/admin/cierres').json()['cierres'][0]
    assert c['programado'] is False and c['anulable'] is False
    r = cliente.delete('/api/admin/cierres/10')
    assert r.status_code == 400 and r.json()['detail'] == 'Este cierre ya ocurrió.'


def test_cierre_del_pronostico_no_se_anula(tmp_path, monkeypatch):
    cie = [{'cod': '020', 'etiqueta': '020 · ESPEJO VEINTE', 'nombre': 'ESPEJO VEINTE', 'ultimo': '2026-12-31', 'desde': '2027-01-01',
            'nota': '', 'meses': {}}]
    c = _cliente(tmp_path / 'datos', monkeypatch, cierres=[{'codigo': '20', 'tienda': 'ESPEJO VEINTE', 'ultimo_dia': '2026-12-31'}],
                 cierres_tienda=cie)
    try:
        x = c.get('/api/admin/cierres').json()['cierres'][0]
        assert x['programado'] is True and x['anulable'] is False
        assert x['motivo_no_anulable'] == 'Este cierre ya está incluido en el pronóstico; no se puede anular desde aquí.'
        assert c.delete('/api/admin/cierres/20').status_code == 400
        assert c.post('/api/admin/cierres', json={'codigo': '20', 'ultimo_dia': '2027-01-15'}).status_code == 400
    finally:
        servicio.reiniciar()
