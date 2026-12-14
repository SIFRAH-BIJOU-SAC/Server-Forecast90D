"""Tarea diaria con un DWH simulado (sin red): solo cambian r, rs, rw, rws (y el stock); p, codes, ppu y niv quedan
idénticos bit a bit. Control E-17 (c): clave repetida → se detiene sin publicar."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.datos import formato
from app.reparto import config as cfgdb
from app.reparto import servicio
from app.reparto.publicar import recalcular_y_publicar
from tests.reparto import mundo

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'jobs'))
import actualizar_venta as job  # noqa: E402


VENTA = [('2026-12-13', 10, 'L1', 'F1', 4, 40.0), ('2026-12-14', 10, 'L1', 'F1', 4, 40.0), ('2026-12-14', 20, 'L1', 'F1', 1, 9.5)]


class Falso:
    """DWH simulado: devuelve solo las filas del rango pedido (como el BETWEEN de SQL_VENTA) y anota cada consulta."""

    def __init__(self, duplicar=False, filas=None, primera=None):
        self.duplicar = duplicar
        # por defecto: 13-12 y 14-12: tienda 10 nodo A 4 u / 40 S/; tienda 20 nodo A 1 u / 9.5 S/
        self.filas = VENTA if filas is None else filas
        self.primera = primera or {}
        self.llamadas = []

    def venta(self, desde, hasta):
        self.llamadas.append(('venta', pd.Timestamp(desde), pd.Timestamp(hasta)))
        filas = [f for f in self.filas if pd.Timestamp(desde) <= pd.Timestamp(f[0]) <= pd.Timestamp(hasta)]
        crudo = pd.DataFrame([{'fecha': pd.Timestamp(f), 'tienda': t, 'Lr': l, 'Fr': fa, 'Sr': 'S', 'Pr': 'P', 'unidades': u, 'soles': s}
                              for f, t, l, fa, u, s in filas],
                             columns=['fecha', 'tienda', 'Lr', 'Fr', 'Sr', 'Pr', 'unidades', 'soles'])
        if self.duplicar:
            crudo = pd.concat([crudo, crudo.iloc[:1]])
        m = crudo.rename(columns={'Lr': 'linea', 'Fr': 'familia', 'Sr': 'subfamilia', 'Pr': 'personalidad'})
        return crudo, m.groupby(['fecha', 'tienda', 'linea', 'familia', 'subfamilia', 'personalidad'], as_index=False)[['unidades', 'soles']].sum()

    def stock(self, desde, hasta):
        self.llamadas.append(('stock', pd.Timestamp(desde), pd.Timestamp(hasta)))
        return pd.DataFrame({'fecha': pd.to_datetime(['2026-12-13', '2026-12-14']), 'tienda': [20, 20], 'linea': 'L1', 'familia': 'F1',
                             'subfamilia': 'S', 'personalidad': 'P', 'stock': [8.0, 6.0]})

    def primera_venta(self, tiendas, desde, hasta):
        self.llamadas.append(('primera_venta', tuple(tiendas), pd.Timestamp(desde), pd.Timestamp(hasta)))
        return {t: f for t, f in self.primera.items() if t in tiendas}

    def tiendas_dim(self):
        self.llamadas.append(('tiendas_dim',))
        return pd.DataFrame([{'Codigo_Tienda': 30, 'Nombre_Tienda': 'SIFRAH TREINTA', 'Fecha_Apertura': '2026-12-20', 'Fecha_Cierre': None,
                              'Departamento': 'LIMA', 'Provincia': 'LIMA', 'Grupo_Tienda': 'P.CALLE'},
                             {'Codigo_Tienda': 10, 'Nombre_Tienda': 'SIFRAH ESPEJO DIEZ', 'Fecha_Apertura': '2020-01-01',
                              'Fecha_Cierre': None, 'Departamento': 'LIMA', 'Provincia': 'LIMA', 'Grupo_Tienda': 'C.COMERCIAL'}])


@pytest.fixture
def raiz(tmp_path, monkeypatch):
    datos = tmp_path / 'datos'
    mundo.crear(datos / 'base')
    monkeypatch.setenv('APP_DATOS', str(datos))
    monkeypatch.delenv('APP_SQLITE', raising=False)
    servicio.reiniciar()
    con = servicio.conexion()
    cfgdb.cargar_si_vacia(con, [mundo.tienda()], [])
    con.close()
    recalcular_y_publicar(servicio.base(), [mundo.tienda()], [], datos / 'publicado')
    yield datos / 'publicado'
    servicio.reiniciar()


def test_solo_cambia_el_real(raiz):
    antes, ma = formato.leer_version(raiz / formato.leer_vigente(raiz))
    f = Falso()
    v = job.actualizar(f, hoy='2026-12-15', raiz=raiz)
    despues, md = formato.leer_version(raiz / v)
    for k in ('p', 'codes', 'ppu', 'niv_lineas_v', 'niv_nodos_v'):
        assert antes[k].tobytes() == despues[k].tobytes(), k                   # bit a bit
    # #100: cargado hasta el 12-12 → se pide solo del 13 al 14 (ayer)
    assert [x for x in f.llamadas if x[0] == 'venta'] == [('venta', pd.Timestamp('2026-12-13'), pd.Timestamp('2026-12-14'))]
    dr = pd.DatetimeIndex(md['dr'])
    assert md['venta_hasta'] == '2026-12-14' and dr[-1] == pd.Timestamp('2026-12-14')
    k13, k14 = dr.get_loc(pd.Timestamp('2026-12-13')), dr.get_loc(pd.Timestamp('2026-12-14'))
    assert despues['r'][0, k13] == 4 and despues['r'][2, k14] == 1 and despues['rs'][2, k14] == 10   # 9.5 → 10 (rint, celda 4r)
    assert despues['r'][2, k13] == 0                                            # día nuevo sin venta de la tienda 20: 0
    # días ya cargados (del 01 al 12-12 y los del año anterior): intactos, no se vuelven a consultar
    n = len(ma['dr'])
    assert np.array_equal(despues['r'][:, :n], antes['r']) and np.array_equal(despues['rs'][:, :n], antes['rs'])
    assert despues['r'][0, dr.get_loc(pd.Timestamp('2026-12-01'))] == 1
    # semana del 07-12 (lun) al 13-12 (dom): se completa con el corte 14-12. Tienda 10 nodo A: 6 días cargados × 1 u + 4 u del
    # 13 = 10 u; S/: 6 × 10 + 40 = 100. Tienda 20 nodo A: 6 × 1 + 0 = 6 u, 60 S/. Semanas anteriores: intactas.
    assert md['nwr'] == ma['nwr'] + 1
    assert despues['rw'][0, -1] == 10 and despues['rws'][0, -1] == 100 and despues['rw'][2, -1] == 6 and despues['rws'][2, -1] == 60
    assert np.array_equal(despues['rw'][:, :ma['nwr']], antes['rw'])
    # stock: la tienda 20 nodo A aparece con 8 y 6 el 13 y 14
    sd = md['stk']['d']
    i20 = md['stk']['i'].index(2)
    assert despues['stk_v'][i20, sd.index('2026-12-13')] == 8 and md['stk']['t']['1'][sd.index('2026-12-14')] == '1'
    # tienda nueva detectada (30), la 10 no
    con = servicio.conexion()
    nuevas = [t['codigo'] for t in cfgdb.leer_tiendas(con) if t['estado'] == 'nueva']
    con.close()
    assert nuevas == ['30']


def test_venta_duplicada_se_detiene(raiz):
    vig = formato.leer_vigente(raiz)
    with pytest.raises(job.VentaDuplicada):
        job.actualizar(Falso(duplicar=True), hoy='2026-12-15', raiz=raiz)
    assert formato.leer_vigente(raiz) == vig


def test_carga_incremental(raiz):
    # día 1 (hoy 15-12): trae 13 y 14. Día 2 (hoy 17-12): pide solo 15 y 16; el DWH simulado ahora trae otra cifra para el
    # 13-12 (99 u), pero ese día ya está cargado: no se pide ni se compara, queda en 4.
    job.actualizar(Falso(), hoy='2026-12-15', raiz=raiz)
    filas = [('2026-12-13', 10, 'L1', 'F1', 99, 990.0), ('2026-12-15', 10, 'L1', 'F2', 2, 40.0), ('2026-12-16', 20, 'L1', 'F1', 3, 30.0)]
    f = Falso(filas=filas)
    v = job.actualizar(f, hoy='2026-12-17', raiz=raiz)
    assert [x for x in f.llamadas if x[0] == 'venta'] == [('venta', pd.Timestamp('2026-12-15'), pd.Timestamp('2026-12-16'))]
    arr, md = formato.leer_version(raiz / v)
    dr = pd.DatetimeIndex(md['dr'])
    assert md['venta_hasta'] == '2026-12-16' and list(dr[-4:].strftime('%d')) == ['13', '14', '15', '16']
    assert arr['r'][0, dr.get_loc(pd.Timestamp('2026-12-13'))] == 4
    assert arr['r'][1, dr.get_loc(pd.Timestamp('2026-12-15'))] == 2 and arr['r'][2, dr.get_loc(pd.Timestamp('2026-12-16'))] == 3
    # stock: solo los días nuevos (los del día 1 y los del año anterior ya están)
    assert [x for x in f.llamadas if x[0] == 'stock'] == [('stock', pd.Timestamp('2026-12-15'), pd.Timestamp('2026-12-16'))]


def test_sin_dias_faltantes_no_consulta(raiz):
    # cargado hasta el 12-12 y hoy es 13-12 (ayer = 12-12): no falta ningún día → cero consultas y la versión no cambia
    vig = formato.leer_vigente(raiz)
    f = Falso()
    assert job.actualizar(f, hoy='2026-12-13', raiz=raiz) == vig
    assert f.llamadas == [] and formato.leer_vigente(raiz) == vig


@pytest.fixture
def raiz_40(tmp_path, monkeypatch):
    """Tienda proyectada 40 (numérica, espejo 10): la base (D.proy) trae su real de dic al 12-12: 7 u y 70 S/."""
    datos = tmp_path / 'datos'
    proy = [{'cod': '40', 'fuente': 'proyectada', 'meses': {'2026-12': {'presupuesto': 1000.0, 'real_u': 7.0, 'real_s': 70.0},
                                                            '2027-01': {'presupuesto': 400.0, 'real_u': 0.0, 'real_s': 0.0}}}]
    mundo.crear(datos / 'base', proy=proy)
    monkeypatch.setenv('APP_DATOS', str(datos))
    monkeypatch.delenv('APP_SQLITE', raising=False)
    servicio.reiniciar()
    t40 = mundo.tienda(codigo='40', nombre='CUARENTA')
    con = servicio.conexion()
    cfgdb.cargar_si_vacia(con, [t40], [])
    con.close()
    recalcular_y_publicar(servicio.base(), [t40], [], datos / 'publicado')
    yield datos / 'publicado', t40
    servicio.reiniciar()


def _fila(meta, cod, mes):
    return next(i for i in meta['proy'] if i['cod'] == cod)['meses'][mes]


def test_real_y_participacion_al_publicar_y_con_la_venta_diaria(raiz_40):
    raiz, t40 = raiz_40
    # al publicar (admin): % del presupuesto = 1000 ÷ objetivo 5000 = 20 %; ene 400 ÷ 3000; real = el de la base
    _, m0 = formato.leer_version(raiz / formato.leer_vigente(raiz))
    x = _fila(m0, '40', '2026-12')
    assert x['participacion'] == pytest.approx(0.2) and _fila(m0, '40', '2027-01')['participacion'] == pytest.approx(400 / 3000)
    assert (x['real_u'], x['real_s']) == (7.0, 70.0)
    # venta del 13-12 de la tienda 40: 3 u / 60 S/ en A (serie del tablero) + 1 u / 25 S/ en F9 (producto del mapa que el
    # tablero no tiene como serie): el real de la tienda cuenta todo (3d L78-91) → 7 + 4 = 11 u, 70 + 85 = 155 S/
    filas = [('2026-12-13', 40, 'L1', 'F1', 3, 60.0), ('2026-12-13', 40, 'L1', 'F9', 1, 25.0)]
    f = Falso(filas=filas, primera={'40': '2026-12-13'})
    v = job.actualizar(f, hoy='2026-12-14', raiz=raiz)
    _, m1 = formato.leer_version(raiz / v)
    x = _fila(m1, '40', '2026-12')
    assert (x['real_u'], x['real_s']) == (11.0, 155.0) and x['participacion'] == pytest.approx(0.2)
    assert ('primera_venta', ('40',), pd.Timestamp('2025-08-27'), pd.Timestamp('2026-12-13')) in f.llamadas
    # el admin vuelve a publicar: conserva el real cargado por la tarea
    recalcular_y_publicar(servicio.base(), [t40], [], raiz)
    _, m2 = formato.leer_version(raiz / formato.leer_vigente(raiz))
    x = _fila(m2, '40', '2026-12')
    assert (x['real_u'], x['real_s']) == (11.0, 155.0) and x['participacion'] == pytest.approx(0.2)
    # día siguiente: la primera venta ya es conocida → no se vuelve a pedir; el real suma solo el día nuevo (14-12: 2 u, 30 S/)
    f2 = Falso(filas=filas + [('2026-12-14', 40, 'L1', 'F1', 2, 30.0)], primera={'40': '2026-12-13'})
    v = job.actualizar(f2, hoy='2026-12-15', raiz=raiz)
    _, m3 = formato.leer_version(raiz / v)
    x = _fila(m3, '40', '2026-12')
    assert (x['real_u'], x['real_s']) == (13.0, 185.0)
    assert not [c for c in f2.llamadas if c[0] == 'primera_venta']


def test_admin_despues_de_la_tarea_conserva_el_real(raiz):
    v = job.actualizar(Falso(), hoy='2026-12-15', raiz=raiz)
    real, _ = formato.leer_version(raiz / v)
    recalcular_y_publicar(servicio.base(), [mundo.tienda(espejo='20')], [], raiz)
    arr, meta = formato.leer_version(raiz / formato.leer_vigente(raiz))
    assert np.array_equal(arr['r'], real['r']) and meta['venta_hasta'] == '2026-12-14'
