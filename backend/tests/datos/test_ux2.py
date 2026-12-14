"""UX-2 (11-12-2026): /api/resumen con filtros (tabla por semana), árbol de Detalle con filtros y vs_presupuesto (O3).

Mundo de test_sintetico.py (R8): 3 series, octubre 2026, real 01 y 02-10 (corte 02-10), pronóstico 02, 03 y 04-10, modelo de
la línea L0 = 10 u/día hasta el 03-10 (cubre s0, tienda 010 del universo), sin modelos de nodo, PPU 2.
| Serie | Tienda | Línea | Familia | Pron u/día | Real 01, 02 |
| s0 | 010 | L0 | FAM A | 5 | 4, 6 |
| s1 | 020 | L0 | FAM A | 3 | 3, 1 |
| s2 | 010 | L1 | FAM B | 2 | 1, 1 |
Todo cae en la semana 1 (01 al 04-10). Esperado a mano, vista «Pronóstico», unidades:
- Sin filtros: filas L0 = (5 + 3) × 3 = 24, L1 = 2 × 3 = 6; Total = modelo L0 (10 + 10) + s0 el 04 (5) + s1 (9) + s2 (6) = 40.
- Línea L0: fila L0 = 24; Total = 20 + 5 + 9 = 34.
- Tienda 020: fila L0 = 9; Total = 9 (con tienda, solo su propia serie). Tienda 010: L0 15, L1 6, Total 21.
- Familia FAM B: fila L1 = 6; Total = 6 (sin modelo de nodo: su serie).
- Vista «Real + pronóstico», línea L0: real 01 (4 + 3) + 02 (6 + 1) + pronóstico 03 (10 + 3) + 04 (5 + 3) = 35; fila L0 =
  7 + 7 + (5 + 3) + (5 + 3) = 30. Soles = × 2.
- Detalle: línea L0 → raíz 34 (modelo de línea) con FAM A 24; FAM B → raíz 6.
- O3: tienda con fuente «modelo» sin proyectado y presupuesto 100 → vs_presupuesto null; proyectada con 90 de 100 → −0.1.
"""
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.datos.test_sintetico import mundo  # noqa: E402,F401  (fixture)


def _sem(a, F, vista='pron', moneda='u'):
    from app.datos import calculos as c
    s = c.resumen_semanal(a, '2026-10', moneda, vista, F)
    return {f['linea']: f['total'] for f in s['filas']}, s['total_mes']


def test_semanas_con_filtros(mundo):
    a = mundo
    assert _sem(a, {}) == ({'Linea Cero': 24, 'Linea Uno': 6}, 40)
    assert _sem(a, {'linea': 0}) == ({'Linea Cero': 24}, 34)
    assert _sem(a, {'T': 1}) == ({'Linea Cero': 9}, 9)
    assert _sem(a, {'T': 0}) == ({'Linea Cero': 15, 'Linea Uno': 6}, 21)
    assert _sem(a, {'familia': 1}) == ({'Linea Uno': 6}, 6)
    assert _sem(a, {'linea': 0}, 'cierre') == ({'Linea Cero': 30}, 35)
    assert _sem(a, {'T': 1}, 'pron', 's') == ({'Linea Cero': 18}, 18)


def test_semanas_cuadran_con_pronostico(mundo):
    from app.datos import calculos as c
    for F in ({}, {'linea': 0}, {'T': 1}, {'familia': 1}, {'T': 0, 'linea': 1}):
        k = c.pronostico(mundo, F, '2026-10', 'u', 'linea', F.get('T', -1))['kpis']
        assert _sem(mundo, F)[1] == pytest.approx(k['pron_mes']) and _sem(mundo, F, 'cierre')[1] == pytest.approx(k['total'])


def test_detalle_con_filtros(mundo):
    from app.datos import calculos as c
    raiz = c.detalle_tienda(mundo, '2026-10', 'u', -1, {'linea': 0})
    assert raiz['pron_mes'] == pytest.approx(34)
    assert [(h['nombre'], h['pron_mes']) for h in raiz['hijos']] == [('Linea Cero', pytest.approx(34))]
    assert [(h['nombre'], h['pron_mes']) for h in raiz['hijos'][0]['hijos']] == [('Fam a', pytest.approx(24))]
    assert c.detalle_tienda(mundo, '2026-10', 'u', -1, {'familia': 1})['pron_mes'] == pytest.approx(6)
    assert c.detalle_tienda(mundo, '2026-10', 'u', -1, {})['pron_mes'] == pytest.approx(40)          # sin filtros: igual
    d = c.pronostico(mundo, {'familia': 1}, '2026-10', 'u')['detalle_tienda']                          # /pronostico lo pasa
    assert d['pron_mes'] == pytest.approx(6)


def test_o3_vs_presupuesto_sin_proyectado(mundo):
    from app.datos import calculos as c
    mundo.meta['proy'] = [
        {'cod': '030', 'nombre': 'MODELO', 'fuente': 'modelo', 'apertura': '2026-09-01',
         'meses': {'2026-10': {'presupuesto': 100.0}}},
        {'cod': '040', 'nombre': 'PROY', 'fuente': 'proyectada', 'apertura': '2026-10-01',
         'meses': {'2026-10': {'presupuesto': 100.0, 'proyectado_s': 90.0, 'proyectado_u': 9.0}}}]
    f = {x['codigo']: x['vs_presupuesto'] for x in c.resumen(mundo, '2026-10', 'u')['proyectadas']}
    assert f['030'] is None and f['040'] == pytest.approx(-0.1)


def test_api_resumen_filtros_etag_y_lista_blanca(mundo):
    from app.api import vistas
    from app.seguridad.dependencias import Usuario, usuario_actual
    vistas.LRU.clear()
    app = FastAPI()
    app.include_router(vistas.router, prefix='/api')
    app.dependency_overrides[usuario_actual] = lambda: Usuario('u@sifrah.com', 'U', 'usuario')
    c = TestClient(app)
    todo = c.get('/api/resumen?mes=2026-10')
    lin = c.get('/api/resumen', params={'mes': '2026-10', 'linea': 'LINEA CERO'})
    tie = c.get('/api/resumen', params={'mes': '2026-10', 'tienda': '020'})
    assert todo.status_code == lin.status_code == tie.status_code == 200
    assert todo.json()['semanal']['total_mes'] == 40 and lin.json()['semanal']['total_mes'] == 34
    assert tie.json()['semanal']['total_mes'] == 9
    assert len({todo.headers['etag'], lin.headers['etag'], tie.headers['etag']}) == 3     # ETag por parámetros
    assert c.get('/api/resumen', params={'mes': '2026-10', 'linea': 'LINEA CERO'},
                 headers={'If-None-Match': lin.headers['etag']}).status_code == 304
    assert len(todo.json()['proyectadas']) == len(lin.json()['proyectadas'])            # las tiendas no usan los filtros
    assert c.get('/api/resumen', params={'linea': 'NO EXISTE'}).status_code == 400
    assert c.get('/api/resumen', params={'tienda': '999'}).status_code == 400
    assert c.get('/api/resumen', params={'otro': 'x'}).status_code == 400
