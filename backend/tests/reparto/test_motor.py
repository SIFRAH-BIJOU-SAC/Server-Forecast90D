"""Motor de reparto con esperados calculados a mano (R9), en el mundo sintético de mundo.py.
Regla del negocio: el monto del mes se reparte en los días abiertos en proporción a los soles del espejo; las unidades de
cada producto = soles asignados ÷ PPU del producto. Espejo 10 vende 20 S/ por día (10 S/ en A y 10 S/ en B)."""
import numpy as np
import pandas as pd
import pytest

from app.reparto import motor
from app.reparto.base import cargar_base
from tests.reparto import mundo

DIC = [f'2026-12-{d}' for d in range(10, 20)]


@pytest.fixture
def base(tmp_path):
    return cargar_base(mundo.crear(tmp_path / 'base'))


def u(res, nodo, dia):
    fam = {'A': 'F1', 'B': 'F2'}[nodo]
    return float(res.series.loc[('N01', 'L1', fam, 'S', 'P'), pd.Timestamp(dia)])


def test_reparto_base(base):
    # dic: abre el 15 → 5 días; 1000 S/ ÷ 5 = 200 S/ por día; A recibe 100 S/ ÷ PPU 10 = 10 u; B 100 S/ ÷ 20 = 5 u
    res = motor.calcular([mundo.tienda()], base)
    assert [u(res, 'A', d) for d in DIC] == [0] * 5 + [10.0] * 5
    assert [u(res, 'B', d) for d in DIC] == [0] * 5 + [5.0] * 5
    # ene: 4 días → 100 S/ por día → A 5 u, B 2.5 u
    assert u(res, 'A', '2027-01-02') == 5.0 and u(res, 'B', '2027-01-02') == 2.5
    i = res.resumen[0]
    assert i['meses']['2026-12']['proyectado_s'] == pytest.approx(1000) and i['meses']['2027-01']['proyectado_s'] == pytest.approx(400)


def test_cambiar_espejo(base):
    # espejo 20 vende solo A (20 S/ por día): los 200 S/ diarios van a A → 20 u; B = 0
    res = motor.calcular([mundo.tienda(espejo='20')], base)
    assert u(res, 'A', '2026-12-16') == 20.0 and u(res, 'B', '2026-12-16') == 0.0


def test_monto_a_la_mitad(base):
    res = motor.calcular([mundo.tienda(montos={'2026-12': 500.0, '2027-01': 400.0})], base)
    assert u(res, 'A', '2026-12-16') == 5.0 and u(res, 'B', '2026-12-16') == 2.5


def test_apertura_a_mitad_de_mes(base):
    # abre el 17 (planificada): 3 días → 333.33 S/ por día → A 16.67 u (×10 redondeado 167), B 8.33 u (83)
    res = motor.calcular([mundo.tienda(apertura='2026-12-17')], base)
    assert res.p10.loc[('N01', 'L1', 'F1', 'S', 'P')].tolist()[:10] == [0] * 7 + [167] * 3
    assert res.p10.loc[('N01', 'L1', 'F2', 'S', 'P')].tolist()[:10] == [0] * 7 + [83] * 3


def test_apertura_real_antes_que_la_planificada_reescala(base):
    # plan 15-12, primera venta 11-12 (conocida al corte 12-12): el presupuesto suponía 5 días; abre 9 → 1000 × 9/5 = 1800 S/
    # en 9 días = 200 S/ por día (igual que con la apertura planificada) → A 10 u desde el 11
    res = motor.calcular([mundo.tienda(primera_venta='2026-12-11')], base)
    assert [u(res, 'A', d) for d in DIC] == [0] + [10.0] * 9
    assert res.resumen[0]['meses']['2026-12']['proyectado_s'] == pytest.approx(1800)


def test_atrasada(base):
    # planificada al 12-12 (≤ corte) y sin venta: abre el 13. El presupuesto suponía 8 días (12..19) y abre 7 (13..19):
    # 1000 × 7/8 = 875 S/ en 7 días = 125 S/ por día → A 62.5 S/ ÷ 10 = 6.25 u (×10 = 62.5 → 62, redondeo al par)
    res = motor.calcular([mundo.tienda(apertura='2026-12-12')], base)
    assert res.resumen[0]['apertura'] == '2026-12-13'
    assert res.p10.loc[('N01', 'L1', 'F1', 'S', 'P')].tolist()[:10] == [0] * 3 + [62] * 7
    assert res.resumen[0]['meses']['2026-12']['ajuste_apertura'] == pytest.approx(7 / 8)


def test_cierre_de_tienda_existente_el_15(base):
    cie = [{'codigo': '10', 'ultimo_dia': '2026-12-15'}]
    res = motor.calcular([mundo.tienda()], base, cie)
    out = motor.armar_pronostico(base, res, cie)
    p = out['p']
    # tienda 10: vende hasta el 15 (días 10..15 = 6 días con 1.0 u en A); desde el 16 y en enero, 0
    assert p[0].tolist() == [10] * 6 + [0] * 8 and p[1].tolist() == [5] * 6 + [0] * 8
    # el espejo usa la forma completa de su tienda: la proyectada no cambia (5a)
    assert u(res, 'A', '2026-12-17') == 10.0
    # «Todas las tiendas» (6d), hasta niv.hasta (índice 9 = 19-12): línea 50 → 50 − 15 = 35 del 16 al 19; nodo A 30 − 10 = 20
    assert out['niv']['lineas'][0]['v'] == [50] * 6 + [35] * 4 + [50] * 4
    assert out['niv']['nodos'][0]['v'] == [30] * 6 + [20] * 4 + [30] * 4
    c = out['cierres_tienda'][0]
    assert c['desde'] == '2026-12-16'


def test_cierre_resta_completo(base):
    cie = [{'codigo': '10', 'ultimo_dia': '2026-12-15'}]
    out = motor.armar_pronostico(base, motor.calcular([mundo.tienda()], base, cie), cie)
    c = out['cierres_tienda'][0]
    assert c['meses']['2026-12']['u'] == pytest.approx(4 * 1.0 + 4 * 0.5)             # 16..19: A 1.0 y B 0.5 por día
    assert c['meses']['2027-01']['u'] == pytest.approx(4 * 1.5)
    assert c['meses']['2026-12']['s'] == pytest.approx(4 * 20)                        # 20 S/ por día


def test_cierre_de_la_proyectada(base):
    cie = [{'codigo': 'N01', 'ultimo_dia': '2026-12-17'}]
    res = motor.calcular([mundo.tienda()], base, cie)
    assert [u(res, 'A', d) for d in DIC] == [0] * 5 + [10.0] * 3 + [0] * 2
    assert res.resumen[0]['meses']['2026-12']['proyectado_s'] == pytest.approx(600)   # 3 días × 200 S/


def test_tienda_nueva_y_series_nuevas(base):
    t2 = mundo.tienda(codigo='N02', nombre='OTRA', espejo='20', montos={'2026-12': 200.0, '2027-01': 0})
    res = motor.calcular([mundo.tienda(), t2], base)
    out = motor.armar_pronostico(base, res, [])
    assert 'N02 · OTRA' in out['cat_T'] and out['n_nuevas'] == 2
    fila = [k for k, c in enumerate(out['codes']) if out['cat_T'][c[0]] == 'N02 · OTRA' and c[2] == 0][0]
    assert out['p'][fila].tolist()[:10] == [0] * 5 + [40] * 5                            # 200 S/ ÷ 5 días = 40 S/, todo en A → 4 u (×10)
    assert out['ppu'][fila] == 10.0


def test_apertura_despues_del_horizonte(base):
    res = motor.calcular([mundo.tienda(apertura='2027-02-01')], base)
    assert res.p10.empty or not res.p10.to_numpy().any()
    out = motor.armar_pronostico(base, res, [])
    assert 2 in out['ocultas']                                                       # sin pronóstico: oculta
    assert res.resumen[0]['meses']['2026-12'].get('sin_dias') and res.avisos


def test_monto_cero(base):
    res = motor.calcular([mundo.tienda(montos={'2026-12': 0, '2027-01': 400.0})], base)
    assert [u(res, 'A', d) for d in DIC] == [0] * 10 and u(res, 'A', '2027-01-01') == 5.0


def test_regla_97_modelo_en_parte(tmp_path):
    # el modelo pronostica N01 en la línea L1 desde el 18-12 solo en A (5.0 u); B de esa línea → 0; antes del 18, reparto
    mp = pd.DataFrame({'tienda': 'N01', 'linea': 'L1', 'familia': 'F1', 'subfamilia': 'S', 'personalidad': 'P',
                       'fecha': pd.to_datetime(['2026-12-18', '2026-12-19', '2027-01-01', '2027-01-02', '2027-01-03', '2027-01-04']),
                       'p10': [50, 50, 7, 7, 7, 7]})
    b = cargar_base(mundo.crear(tmp_path / 'b', modelo_proy=mp))
    res = motor.calcular([mundo.tienda()], b)
    assert [u(res, 'A', d) for d in DIC] == [0] * 5 + [10.0] * 3 + [5.0] * 2
    assert [u(res, 'B', d) for d in DIC] == [0] * 5 + [5.0] * 3 + [0.0] * 2
    assert u(res, 'A', '2027-01-01') == 0.7 and u(res, 'B', '2027-01-01') == 0.0
    # resumen = suma del gráfico, sin reescalar al presupuesto: dic = 3 días × 200 S/ + 2 × 5 u × 10 = 700
    assert res.resumen[0]['meses']['2026-12']['proyectado_s'] == pytest.approx(700)


def test_tienda_del_modelo_no_se_proyecta(base):
    res = motor.calcular([mundo.tienda(codigo='10')], base)
    assert res.resumen[0]['fuente'] == 'modelo' and res.p10.empty


def test_quitar_cierre_de_la_base_no_se_permite(base):
    base.meta['cierres_tienda'] = [{'cod': '010', 'ultimo': '2027-01-02'}]
    with pytest.raises(ValueError):
        motor.armar_pronostico(base, motor.calcular([mundo.tienda()], base, []), [])


def test_elegibles(base):
    assert set(motor.elegibles_espejo(base).index) == {'10', '20'}


def test_forma_del_pronostico_vigente(tmp_path):
    # #99 (1): la base trae en forma_p una forma vieja del espejo 10 (A = 3.0 u/día) y en p la vigente (A = 1.0, B = 0.5).
    # La proyectada copia la vigente: 200 S/ por día repartidos 10 S/ A : 10 S/ B → A 10 u, B 5 u (como test_reparto_base).
    # Con la forma vieja serían A 30 S/ : B 10 S/ → A 150 S/ ÷ 10 = 15 u.
    b = cargar_base(mundo.crear(tmp_path / 'b', forma_fila=[0], forma_p=np.full((1, mundo.H), 30)))
    res = motor.calcular([mundo.tienda()], b)
    assert u(res, 'A', '2026-12-16') == 10.0 and u(res, 'B', '2026-12-16') == 5.0


def test_espejo_con_cierre_en_la_base(tmp_path):
    # espejo 10 cerrado en la base el 16-12 (como 66 y 95): su forma vale 0 desde el 17. N01 abre el 15: en dic solo los días
    # 15 y 16 tienen forma → 1000 S/ ÷ 2 = 500 S/ por día → A 250 S/ ÷ 10 = 25 u, B 250 ÷ 20 = 12.5 u; del 17 al 19, 0.
    # Enero: el espejo no tiene forma → sin días (no se proyecta), como antes.
    b = cargar_base(mundo.crear(tmp_path / 'b', cierres_tienda=[{'cod': '010', 'ultimo': '2026-12-16'}]))
    res = motor.calcular([mundo.tienda()], b)
    assert [u(res, 'A', d) for d in DIC] == [0] * 5 + [25.0] * 2 + [0] * 3
    assert [u(res, 'B', d) for d in DIC] == [0] * 5 + [12.5] * 2 + [0] * 3
    assert res.resumen[0]['meses']['2027-01'].get('sin_dias')


def test_plan_posterior_a_la_primera_venta_reescala(base):
    # Tarea 4 (revisión): ya vende desde el 11-12 (conocida al corte 12-12) y el plan dice 17-12. Regla 3d L165-166 y L218-220:
    # apertura = primera venta; el presupuesto de dic se supone para los días del plan (17..19 = 3 días × 20 S/ del espejo = 60)
    # y se reescala a los días abiertos (11..19 = 9 días = 180 S/): 1000 × 180/60 = 3000 S/ en dic.
    res = motor.calcular([mundo.tienda(apertura='2026-12-17', primera_venta='2026-12-11')], base)
    i = res.resumen[0]
    assert i['apertura'] == '2026-12-11' and i['meses']['2026-12']['ajuste_apertura'] == pytest.approx(3.0)
    assert i['meses']['2026-12']['proyectado_s'] == pytest.approx(3000, abs=5)          # unidades redondeadas a 0.1
    # enero: el plan es anterior al mes → todo el mes en ambos casos → sin reescalar
    assert i['meses']['2027-01']['ajuste_apertura'] == 1.0
