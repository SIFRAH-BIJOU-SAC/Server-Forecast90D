"""Paridad API ↔ JS real del HTML base (CP-12, MD5 10D0B521).

Corre el <script> del HTML en node (paridad_js.js) y compara contra la API (TestClient, sesión simulada).
Tolerancia: |a − b| ≤ 1e-9 · max(1, |b|) en valores sin redondear; igualdad exacta tras Math.round en lo que el JS redondea
(gráficos y tablas del HTML). Variables: PARIDAD_HTML (HTML base), PARIDAD_TMP (carpeta de trabajo; por defecto, temporal).
Uso directo: python tests/datos/test_paridad.py  (imprime la tabla de paridad y los tiempos).

Año anterior (decisión #99 (2)): la API suma además la venta pasada de las tiendas fuera del pronóstico (ocultas, sin
familias ocultas). Esperado: HTML + extra = API, con el extra calculado aparte en `extra_ly` (no usa `calculos`); todo lo
demás sigue exigiendo igualdad con el HTML.
"""
import datetime as dt
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pytest

AQUI = Path(__file__).resolve().parent
BACKEND = AQUI.parents[1]
sys.path.insert(0, str(BACKEND))
RAIZ = BACKEND.parents[1]
HTML = Path(os.environ.get('PARIDAD_HTML') or RAIZ / 'checkpoints/CP-12_aperturas_y_panel_2026-12-10/candidato/pronostico_niveles.html')
TOL = 1e-9
MESES = ['2026-10', '2026-11', '2026-12', '2027-01']
DIMS_JS = {'linea': 'linea', 'familia': 'familia', 'T': 'tienda', 'subfamilia': 'subfamilia', 'personalidad': 'personalidad'}


def iguales(a, b):
    nulo_b = b is None or not math.isfinite(b)
    if a is None or nulo_b:
        return a is None and nulo_b
    return abs(a - b) <= TOL * max(1.0, abs(b))


def js_round(x):
    return None if x is None else math.floor(x + 0.5)


EMPATES = []        # valores que caen en un .5 y redondean distinto por ruido de punto flotante (se informan)


def red(mio, js):
    """Igual tras Math.round; si no, se acepta solo un empate en .5 con diferencia sin redondear ≤ 1e-9 relativa."""
    if len(mio) != len(js):
        return False
    for x, y in zip(mio, js):
        if js_round(x) == y:
            continue
        if x is None or y is None or abs(abs(x - y) - 0.5) > TOL * max(1.0, abs(y)) + 1e-6 or abs(x % 1 - 0.5) > 1e-6:
            return False
        EMPATES.append((x, y))
    return True


class Registro:
    def __init__(self):
        self.filas = {}

    def ver(self, vista, caso, ok, detalle=''):
        k = (vista, caso)
        prev = self.filas.get(k, (True, ''))
        self.filas[k] = (prev[0] and ok, prev[1] or ('' if ok else detalle))

    def fallas(self):
        return {k: v[1] for k, v in self.filas.items() if not v[0]}


def preparar():
    """Versión publicada en una carpeta temporal + salida del JS (con caché por MD5 del HTML)."""
    from app.datos import almacen, arranque_html
    tmp = Path(os.environ.get('PARIDAD_TMP') or Path(tempfile.gettempdir()) / 'paridad_dashboard')
    tmp.mkdir(parents=True, exist_ok=True)
    carpeta = arranque_html.armar(HTML, tmp / 'datos' / 'publicado', vigente=True)
    os.environ['APP_DATOS'] = str(tmp / 'datos')
    # Paridad con el HTML sin la regla «solo suma bottom» (decisión del 10-12): el HTML ya trae las unidades de línea y nodo
    # de Bisutería desde el 10-12 = Σ series (CP-10), pero sus soles de línea = unidades × PPU de la línea; la API, con la
    # regla, da Σ PPU × unidades de cada serie. La regla con estos datos se prueba aparte (test_solo_bottom_datos_html).
    os.environ['APP_SOLO_BOTTOM_DESDE'] = '-'
    almacen.reiniciar()
    a = almacen.obtener()
    casos = armar_casos(a)
    sal = tmp / f'js_{carpeta.name}.json'
    if not sal.exists():
        (tmp / 'casos.json').write_text(json.dumps(casos), encoding='utf-8')
        subprocess.run(['node', '--max-old-space-size=8192', str(AQUI / 'paridad_js.js'), str(HTML), str(tmp / 'casos.json'),
                        str(sal)], check=True)
    return a, casos, json.loads(sal.read_text(encoding='utf-8'))


def armar_casos(a):
    T = lambda cod: next(k for k in range(len(a.cat['T'])) if a.cat['T'][k].startswith(cod + ' · '))
    c = lambda dim, v: a.cat[dim].index(v)
    filtros = [('cadena', {}, list(DIMS_JS))]
    filtros += [(f'linea {n}', {'linea': k}, ['linea', 'familia']) for k, n in enumerate(a.cat['linea'])
                if a.visible[a.codes[:, 1] == k].any()]
    filtros += [('tienda 116 proyectada', {'T': T('116')}, ['linea', 'familia']),
                ('tienda 066 con cierre', {'T': T('066')}, ['linea', 'familia']),
                ('tienda 004 normal', {'T': T('004')}, ['linea', 'familia']),
                ('familia ARETE', {'familia': c('familia', 'ARETE')}, ['linea', 'T']),
                ('BISUTERIA+DAMAS+MODA', {'linea': c('linea', 'BISUTERIA'), 'subfamilia': c('subfamilia', 'DAMAS'),
                                          'personalidad': c('personalidad', 'MODA')}, list(DIMS_JS)),
                ('004+BISUTERIA+ARETE', {'T': T('004'), 'linea': c('linea', 'BISUTERIA'), 'familia': c('familia', 'ARETE')},
                 ['linea', 'personalidad'])]
    casos = {'pronostico': [], 'detalle': [], 'tiendas': [], 'resumen': []}
    for nom, F, dims in filtros:
        for mes in MESES:
            for mon in 'us':
                casos['pronostico'].append({'id': f'{nom}|{mes}|{mon}', 'F': F, 'mes': mes, 'moneda': mon, 'dims': dims})
    for nom, t in [('todas', -1), ('116', T('116')), ('066', T('066')), ('004', T('004'))]:
        for mes in MESES:
            for mon in 'us':
                casos['detalle'].append({'id': f'{nom}|{mes}|{mon}', 't': t, 'mes': mes, 'moneda': mon})
    for mes in MESES:
        for mon in 'us':
            casos['tiendas'].append({'id': f'{mes}|{mon}', 'mes': mes, 'moneda': mon})
            for v in ('pron', 'real', 'cierre'):
                casos['resumen'].append({'id': f'{mes}|{mon}|{v}', 'mes': mes, 'moneda': mon, 'vista': v})
    return casos


def cliente():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import vistas
    from app.seguridad.dependencias import Usuario, usuario_actual
    app = FastAPI()
    app.include_router(vistas.router, prefix='/api')
    app.dependency_overrides[usuario_actual] = lambda: Usuario('prueba@sifrah.com', 'Prueba', 'usuario')
    return TestClient(app), vistas


def params_de(a, F):
    p = {}
    for dim, v in F.items():
        if dim == 'T':
            p['tienda'] = a.cat['T'][v].split(' · ')[0]
        else:
            p[{'linea': 'linea', 'familia': 'familia', 'subfamilia': 'subfamilia', 'personalidad': 'personalidad'}[dim]] = a.cat[dim][v]
    return p


DIMS_A = ['T', 'linea', 'familia', 'subfamilia', 'personalidad']


def fecha_ly(d: dt.date) -> dt.date:
    """Alineación del año anterior del HTML (l. 267-271), escrita aparte: dic y ene = misma fecha; resto, 364 días antes."""
    return dt.date(d.year - 1, d.month, d.day) if d.month in (12, 1) else d - dt.timedelta(days=364)


def dias_mes(mes):
    y, m = map(int, mes.split('-'))
    d = dt.date(y, m, 1)
    while d.month == m:
        yield d
        d += dt.timedelta(days=1)


class Extra:
    """Año anterior de las tiendas fuera del pronóstico (decisión #99 (2)) para filtros F y moneda, calculado aparte de
    `calculos`: series de tiendas ocultas sin familias ocultas; d = por día de dr, w = por semana de wk[:nwr]."""

    def __init__(self, a, F, moneda):
        m = np.isin(a.codes[:, 0], list(a.meta['ocultas'])) & ~np.isin(a.codes[:, 2], list(a.meta['fam_ocultas']))
        for j, dim in enumerate(DIMS_A):
            if F.get(dim, -1) >= 0:
                m &= a.codes[:, j] == F[dim]
        self.a, self.filas = a, np.nonzero(m)[0]
        self.M = (a.RS if moneda == 's' else a.R)[self.filas].astype(np.float64)
        self.d = self.M.sum(0)
        self.w = (a.RWS if moneda == 's' else a.RW)[self.filas].sum(0).astype(np.float64)

    def dia(self, fecha: str) -> float:
        k = fecha_ly(dt.date.fromisoformat(fecha)).isoformat()
        return float(self.d[self.a.iDR[k]]) if k in self.a.iDR else 0.0

    def cols_mes(self, mes):
        return [self.a.iDR[fecha_ly(d).isoformat()] for d in dias_mes(mes)
                if d.isoformat()[5:] not in ('12-25', '01-01') and fecha_ly(d).isoformat() in self.a.iDR]

    def mes(self, mes) -> float:
        return float(self.d[self.cols_mes(mes)].sum())

    def por(self, ai, mes, n=None) -> dict:
        """Σ del mes por código de la dimensión ai (n = 1..4: prefijo de línea…personalidad, como clave del detalle)."""
        v = self.M[:, self.cols_mes(mes)].sum(1)
        out = {}
        for f, x in zip(self.filas, v):
            k = int(self.a.codes[f, ai]) if n is None else tuple(int(q) for q in self.a.codes[f, 1:1 + n])
            out[k] = out.get(k, 0.0) + float(x)
        return out


def con_extra(js_vals, extra):
    return [None if e is None else e + x for e, x in zip(js_vals, extra)]


def comparar_todo(a, casos, js, http, reg: Registro):
    tiempos = []
    for c, o in zip(casos['pronostico'], js['pronostico']):
        nom = c['id'].split('|')[0]
        caso = f"{nom} · {'u' if c['moneda'] == 'u' else 'S/'}"
        X = Extra(a, c['F'], c['moneda'])
        for dim in c['dims']:
            p = dict(params_de(a, c['F']), mes=c['mes'], moneda=c['moneda'], desglose=DIMS_JS[dim])
            t0 = time.perf_counter()
            res = http.get('/api/pronostico', params=p)
            tiempos.append(time.perf_counter() - t0)
            assert res.status_code == 200, res.text
            R = res.json()
            # desglose: filas del HTML en el mismo orden; año anterior = HTML + extra del grupo; además, grupos que solo
            # tienen año anterior en tiendas fuera del pronóstico (valor 0), si su código se puede filtrar
            ai = DIMS_A.index(dim)
            cod = lambda k: a.cat['T'][k].split(' · ')[0] if dim == 'T' else a.cat[dim][k]
            g = {k: (es, aa) for k, es, aa in o['desglose'][dim]['g']}
            ids = [cod(k) for k in o['desglose'][dim]['orden']]
            xg = X.por(ai, c['mes'])
            filtrable = set(np.unique(a.codes[a.visible, ai]).tolist())
            nuevos = {cod(k) for k, v in xg.items() if v > 0 and k in filtrable and cod(k) not in ids}
            api_ids = [x['id'] for x in R['desglose'][DIMS_JS[dim]]]
            ok = [i for i in api_ids if i in set(ids)] == ids and set(api_ids) == set(ids) | nuevos
            mapa = {cod(k): k for k in set(g) | set(xg)}
            for x in R['desglose'][DIMS_JS[dim]]:
                k = mapa[x['id']]
                es, aa = g.get(k, (0.0, 0.0))
                ok &= iguales(x['valor'], es) and iguales(x['aa'], aa + xg.get(k, 0.0))
            reg.ver('Desglose', caso, ok, f"{c['id']} {dim}")
        # diario sin redondear contra r y p del JS
        ok = True
        for x in R['diario']:
            k = x['fecha']
            if x['cerrado']:
                continue
            er = o['r'][a.iDR[k]] if (k <= a.corte and k in a.iDR) else None
            ep = o['p'][a.iFP[k]] if k in a.iFP else None
            ok &= iguales(x['real'], er) and iguales(x['pron'], ep)
        ly_js = con_extra(o['chart_dia'][0], [0.0 if x['cerrado'] else X.dia(x['fecha']) for x in R['diario']])
        ok &= all(red([x[s] for x in R['diario']], e) for s, e in zip(('ly', 'real', 'pron'), [ly_js] + o['chart_dia'][1:]))
        reg.ver('Diario (gráfico)', caso, ok, c['id'])
        xw = [float(X.w[j - 52]) if 52 <= j and j - 52 < a.NWR else 0.0 for j in range(len(R['semanal']))]
        ly_js = con_extra(o['chart_semana'][0], xw)
        ok = all(red([x[s] for x in R['semanal']], e) for s, e in zip(('ly', 'real', 'pron'), [ly_js] + o['chart_semana'][1:]))
        reg.ver('Semanal (gráfico)', caso, ok, c['id'])
        acum, xa = 0.0, []
        for x in R['acumulado']:
            acum += 0.0 if x['fecha'][5:] in ('12-25', '01-01') else X.dia(x['fecha'])
            xa.append(acum)
        ly_js = con_extra(o['chart_acum'][0], xa)
        ok = all(red([x[s] for x in R['acumulado']], e) for s, e in zip(('ly', 'pron_mes', 'real', 'proyeccion'),
                                                                        [ly_js] + o['chart_acum'][1:]))
        reg.ver('Acumulado del mes', caso, ok, c['id'])
        # KPIs y tarjetas (año anterior y variación = HTML + extra)
        ok = True
        for m in R['meses']:
            e = dict(o['res'][m['mes']])
            e['aa'] = e['aa'] + X.mes(m['mes'])
            e['var'] = e['total'] / e['aa'] - 1 if e['aa'] else None
            for kp, kj in [('real', 'real'), ('pron', 'pron'), ('pron_mes', 'pronMes'), ('total', 'total'), ('aa', 'aa'),
                           ('var', 'var'), ('wape', 'wape'), ('wape_semanal', 'wapeSem'), ('avance', 'avance'), ('max', 'mx')]:
                ok &= iguales(m[kp], e[kj])
            ok &= m['dias_real'] == e['diasReal'] and m['max_fecha'] == e['mxd']
            ok &= iguales(R['kpis']['ly'], R['kpis']['aa']) if m['mes'] == c['mes'] else True
        ok &= iguales(R['kpis']['aa'], o['res'][c['mes']]['aa'] + X.mes(c['mes']))
        reg.ver('KPIs y tarjetas', caso, ok, c['id'])
        e = o['res'][c['mes']]
        if e['real'] and e['wape'] is not None:
            reg.ver('WAPE diario y semanal', caso, iguales(R['kpis']['wape'], e['wape']) and iguales(R['kpis']['wape_semanal'], e['wapeSem']), c['id'])
        # tablas del mes (redondeo de fmt)
        sem = R['mes_semanas']
        ok = red([x['real'] for x in sem], o['tabla_semana']['real']) and red([x['pron'] for x in sem], o['tabla_semana']['pron'])
        ok &= red([x['stock'] for x in sem], o['tabla_semana']['stk'])
        reg.ver('Tabla por semana', caso, ok, c['id'])
        dias = [x for x in R['mes_dias'] if not x['cerrado']]
        ok = red([x['real'] for x in dias], o['tabla_dia']['real']) and red([x['pron'] for x in dias], o['tabla_dia']['pron'])
        st = {k: v for k, v in zip(a.stk_d, o['stock'])}
        ok &= all(iguales(x['stock'], st.get(x['fecha'])) for x in R['mes_dias'] if x['stock_dia'])
        reg.ver('Tabla día a día y stock', caso, ok, c['id'])
        reg.ver('Una tienda (oculta WAPE)', caso, R['una_tienda'] == o['una_tienda'], c['id'])
    # métricas: cadena y líneas
    cad = {c['id']: o for c, o in zip(casos['pronostico'], js['pronostico'])}
    for mes in MESES:
        for mon in 'us':
            M = http.get('/api/metricas', params={'mes': mes, 'moneda': mon}).json()
            ok = True
            for nom, x in [('cadena', M['cadena'])] + [(f"linea {l['linea']}", l) for l in M['lineas']]:
                e = cad[f'{nom}|{mes}|{mon}']['res'][mes]
                ses = (e['pronMes'] - e['pron']) / e['real'] - 1 if e['real'] else None
                ok &= iguales(x['wape'], e['wape']) and iguales(x['wape_semanal'], e['wapeSem']) and iguales(x['sesgo'], ses)
            reg.ver('Métricas (WAPE, sesgo)', f"{mes} · {'u' if mon == 'u' else 'S/'}", ok, f'{mes} {mon}')
    # detalle por tienda
    for c, o in zip(casos['detalle'], js['detalle']):
        p = {'mes': c['mes'], 'moneda': c['moneda']}
        if c['t'] >= 0:
            p['detalle_tienda'] = a.cat['T'][c['t']].split(' · ')[0]
        R = http.get('/api/pronostico', params=p).json()['detalle_tienda']
        errores = []
        # año anterior: con todas las tiendas, cada nodo suma el extra de su clave; con una tienda, nada cambia
        xn = {}
        if c['t'] < 0:
            X = Extra(a, {}, c['moneda'])
            xn[''] = X.mes(c['mes'])
            for n in range(1, 5):
                xn.update({'|' + '|'.join(map(str, k)): v for k, v in X.por(None, c['mes'], n).items()})

        def solo_extra(x, ruta):
            """Nodo que solo existe por tiendas fuera del pronóstico: sin real ni pronóstico; año anterior = extra."""
            mio = '|' + x['clave']
            if not (x['real'] == 0 and x['pron_mes'] == 0 and iguales(x['aa'], xn.get(mio, 0.0))):
                errores.append(f'{ruta}: nodo solo extra {mio} con real {x["real"]}, pron {x["pron_mes"]}, aa {x["aa"]}')
            for h in x['hijos']:
                solo_extra(h, ruta + '/' + h['clave'])

        def cmp(x, e, ruta):
            clave_js = e['k']
            mio = ('|' + x['clave']) if x['clave'] else ''
            if mio != clave_js:
                errores.append(f'{ruta}: clave {mio} vs {clave_js}')
                return
            s = dict(e['s'])
            s['aa'] = s['aa'] + xn.get(mio, 0.0)
            s['var'] = s['total'] / s['aa'] - 1 if s['aa'] else None
            for kp, kj in [('real', 'real'), ('pron_mes', 'pronMes'), ('total', 'total'), ('aa', 'aa'), ('var', 'var'),
                           ('wape_diario', 'wape'), ('wape', 'wapeSem')]:
                if not iguales(x[kp], s[kj]):
                    errores.append(f'{ruta} {kp}: {x[kp]} vs {s[kj]}')
            claves_js = [eh['k'] for eh in e['hijos']]
            hijos = [h for h in x['hijos'] if '|' + h['clave'] in claves_js]
            for h in x['hijos']:
                if '|' + h['clave'] not in claves_js:
                    solo_extra(h, ruta + '/' + h['clave'])
            if len(hijos) != len(e['hijos']):
                errores.append(f'{ruta}: {len(hijos)} hijos vs {len(e["hijos"])}')
                return
            for h, eh in zip(hijos, e['hijos']):
                cmp(h, eh, ruta + '/' + str(eh['k']))
        cmp(R, o['raiz'], 'raiz')
        ok = not errores and R['hay_real'] == o['hayReal']
        nom = c['id'].split('|')[0]
        reg.ver('Detalle por tienda', f"{'todas' if nom == 'todas' else 'tienda ' + nom} · {'u' if c['moneda'] == 'u' else 'S/'}",
                ok, f"{c['id']} {errores[:3]}")
    # Tiendas
    for c, o in zip(casos['tiendas'], js['tiendas']):
        R = http.get('/api/tiendas', params={'mes': c['mes'], 'moneda': c['moneda']}).json()
        js_t = {t['cod']: t for t in o['T'] if t['cod'] != '' and (t['entra'] or True)}
        ok = True
        vistos = set()
        for x in R['pronosticadas']:
            t = js_t[x['codigo']]
            vistos.add(x['codigo'])
            pron = t['pron'] * (t['ppuMedio'] if c['moneda'] == 's' else 1)
            v30 = t['s30'] if c['moneda'] == 's' else t['u30']
            ok &= t['entra'] and iguales(x['pron_mes'], pron) and iguales(x['pron'][c['mes']], pron) and iguales(x['pron_u'], t['pron']) and iguales(x['venta_30d'], v30)
            ok &= x['vende_desde'] == t['prim'] and x['desde_inicio'] == t['desdeInicio'] and x['nueva'] == t['nueva']
            ok &= (x['estado'] == 'proyectada') == t['proy']
        for x in R['no_entran']:
            t = js_t[x['codigo']]
            vistos.add(x['codigo'])
            v30 = t['s30'] if c['moneda'] == 's' else t['u30']
            ok &= (not t['entra']) and x['motivo'] == t['motivo'] and x['detalle'] == t['detalle'] and iguales(x['venta_30d'], v30)
            ok &= x['ultima_venta'] == t['ult'] and x['vende_desde'] == t['prim']
        # el JS lista las tiendas con código y (entra o con series): mismas que la API
        ok &= vistos == {t['cod'] for t in o['T']}
        k = R['kpis']
        ok &= o['kpis'][:2] == [k['pronosticadas'], k['no_entran']] and o['kpis'][2] == js_round(k['pron_total'])
        reg.ver('Tiendas', f"{c['mes']} · {'u' if c['moneda'] == 'u' else 'S/'}", ok, c['id'])
    # Resumen
    for c, o in zip(casos['resumen'], js['resumen']):
        R = http.get('/api/resumen', params={'mes': c['mes'], 'moneda': c['moneda'], 'vista': c['vista']}).json()
        S = R['semanal']
        # nombres: el JS no lleva tildes; la API las agrega solo en el texto (calculos.TILDES)
        from app.datos.calculos import con_tildes
        ok = [f['linea'] + '|' + f['familia'] + '|' + f['subfamilia'] + '|' + f['personalidad'] for f in S['filas']] == \
            ['|'.join(con_tildes(x) for x in f['k'].split('|')) for f in o['filas']]
        if ok:
            for f, e in zip(S['filas'], o['filas']):
                ok &= all(iguales(x, y) for x, y in zip(f['valores'], e['v'])) and iguales(f['total'], e['tot'])
        ok &= all(iguales(x, y) for x, y in zip(S['total'], o['total']))
        k = R['kpis']
        ok &= o['kpis'] == [k['proyectadas'], js_round(k['proyectado']), js_round(k['presupuesto']), js_round(k['real'])]
        reg.ver('Resumen', f"{c['mes']} · {'u' if c['moneda'] == 'u' else 'S/'} · {c['vista']}", ok, c['id'])
    return tiempos


@pytest.fixture(scope='module')
def entorno():
    if not HTML.is_file():
        pytest.skip('sin HTML base')
    antes = os.environ.get('APP_SOLO_BOTTOM_DESDE')
    a, casos, js = preparar()
    http, vistas = cliente()
    yield a, casos, js, http, vistas
    if antes is None:
        os.environ.pop('APP_SOLO_BOTTOM_DESDE', None)
    else:
        os.environ['APP_SOLO_BOTTOM_DESDE'] = antes


def test_paridad(entorno):
    a, casos, js, http, vistas = entorno
    reg = Registro()
    comparar_todo(a, casos, js, http, reg)
    assert not reg.fallas(), reg.fallas()


def test_solo_bottom_datos_html(entorno, monkeypatch):
    """Verifica la regla solo bottom en los datos del HTML para tres líneas:
    Bisutería desde el 10-12 y Carteras y mochilas y Complementos de vestir desde el 11-12.
    """
    from app.datos import almacen, calculos as c, formato
    a = entorno[0]
    monkeypatch.delenv('APP_SOLO_BOTTOM_DESDE', raising=False)
    b = almacen.Almacen(*formato.leer_version(almacen.raiz_publicado() / a.version))
    fechas = almacen.SOLO_BOTTOM_DESDE
    assert fechas == {
        'BISUTERIA': '2026-12-10',
        'CARTERAS Y MOCHILAS': '2026-12-11',
        'COMPLEMENTOS DE VESTIR': '2026-12-11',
    }
    verificadas = set()
    for k, nom in enumerate(a.cat['linea']):
        idx = np.nonzero(a.visible & (a.codes[:, 1] == k))[0]
        if not len(idx):
            continue
        F = {'linea': k}
        for mon in 'us':
            sin, con = c.pron_vista(a, idx, F, mon), c.pron_vista(b, idx, F, mon)
            if nom not in fechas:
                assert np.allclose(sin, con, rtol=1e-12, atol=0), nom
                continue
            corte = a.fp.index(fechas[nom])
            verificadas.add(nom)
            assert np.allclose(sin[:corte], con[:corte], rtol=1e-12, atol=0)
            suma = (a.P[idx].sum(0) if mon == 'u' else a.ppu[idx] @ a.P[idx]) / 10
            assert np.allclose(con[corte:], suma[corte:], rtol=1e-12, atol=1e-9)
    assert verificadas == fechas.keys()


def test_validacion_y_cache(entorno):
    a, casos, js, http, vistas = entorno
    for p in [{'mes': '2026-09'}, {'moneda': 'x'}, {'linea': 'NO EXISTE'}, {'tienda': '999'}, {'tienda': '003'},
              {'familia': 'OTROS CARTERAS Y MOCHILAS'}, {'desglose': 'sku'}, {'otro': '1'}, {'linea': "x' OR 1=1"}]:
        r = http.get('/api/pronostico', params=p)
        assert r.status_code == 400 and set(r.json()) == {'detalle'}, (p, r.status_code, r.text)
    r = http.get('/api/pronostico', params={'mes': '2026-11'})
    assert r.headers['cache-control'] == 'private, max-age=300, must-revalidate' and a.version in r.headers['etag']
    r2 = http.get('/api/pronostico', params={'mes': '2026-11'}, headers={'If-None-Match': r.headers['etag']})
    assert r2.status_code == 304
    r3 = http.get('/api/pronostico', params={'mes': '2026-11', 'moneda': 'u', 'desglose': 'linea'})
    assert r3.headers['etag'] == r.headers['etag']          # parámetros normalizados: misma clave
    assert http.get('/api/estado').json()['version'] == a.version
    c = http.get('/api/catalogo').json()
    assert {x['codigo'] for x in c['tiendas']}.isdisjoint({a.cat['T'][k].split(' · ')[0] for k in a.ocultas})


def test_recarga_por_version(entorno, tmp_path):
    """Cambiar publicado/VERSION hace que el proceso cargue la otra versión."""
    from app.datos import almacen, formato
    a = entorno[0]
    raiz = almacen.raiz_publicado()
    arrays, meta = formato.leer_version(raiz / a.version)
    arrays['p'] = arrays['p'] * 0
    formato.escribir_version(raiz / 'prueba-cero', arrays, meta) if not (raiz / 'prueba-cero').exists() else None
    try:
        formato.fijar_vigente(raiz, 'prueba-cero')
        b = almacen.obtener()
        assert b.version == 'prueba-cero' and b.P.sum() == 0
    finally:
        formato.fijar_vigente(raiz, a.version)
    assert almacen.obtener().version == a.version


def test_sin_sesion(entorno):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from app.api import vistas
    from app.seguridad.dependencias import usuario_actual
    app = FastAPI()
    app.include_router(vistas.router, prefix='/api')

    def sin():
        raise HTTPException(401, 'Inicia sesión.')
    app.dependency_overrides[usuario_actual] = sin
    assert TestClient(app).get('/api/pronostico').status_code == 401


if __name__ == '__main__':
    a, casos, js = preparar()
    http, vistas = cliente()
    reg = Registro()
    vistas.LRU.clear()
    t0 = time.perf_counter()
    tiempos = comparar_todo(a, casos, js, http, reg)
    print(f'comparación completa: {time.perf_counter() - t0:.1f} s')
    for (v, c), (ok, d) in sorted(reg.filas.items()):
        print(f"{v:28s} | {c:40s} | {'OK' if ok else 'DIF ' + d}")
    print('fallas:', len(reg.fallas()), '· empates en .5 aceptados:', EMPATES)
    # tiempos: sin caché (LRU vacía) y con caché
    import statistics
    for ruta, p in [('/api/pronostico', {'mes': '2026-12', 'moneda': 's'}),
                    ('/api/pronostico', {'mes': '2026-11', 'moneda': 'u', 'linea': 'BISUTERIA', 'familia': 'ARETE'}),
                    ('/api/pronostico', {'mes': '2026-12', 'moneda': 'u', 'tienda': '004', 'desglose': 'familia'}),
                    ('/api/metricas', {'mes': '2026-11', 'moneda': 'u'}), ('/api/tiendas', {'mes': '2026-12', 'moneda': 's'}),
                    ('/api/resumen', {'mes': '2026-12', 'moneda': 'u', 'vista': 'cierre'}), ('/api/catalogo', {})]:
        sin, con = [], []
        for _ in range(5):
            vistas.LRU.clear()
            t = time.perf_counter(); http.get(ruta, params=p); sin.append(time.perf_counter() - t)
            t = time.perf_counter(); http.get(ruta, params=p); con.append(time.perf_counter() - t)
        print(f'{ruta} {p}: sin caché {1000 * statistics.median(sin):.0f} ms · con caché {1000 * statistics.median(con):.1f} ms')
