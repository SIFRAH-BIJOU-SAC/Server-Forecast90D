"""Cálculos de las vistas: puerto vectorizado (numpy) del JS del tablero. Sin reglas nuevas.

Citas «l. N» = línea del <script> del HTML base (CP-12, MD5 10D0B521; el script empieza en `const D = ...`), que arman la
plantilla `tablero/new/tablero-plantilla.html` y los parches del cuaderno `actualizar_tablero_niveles.ipynb` (celdas 44-56).
Única regla tomada de la documentación y no del JS: el sesgo (`docs/componentes/tablero_niveles.md` § «Regla del WAPE»):
Σ pron ÷ Σ real − 1 en los días del mes con real, sin días de cierre (el HTML no lo muestra).

Convenciones: F = filtros {T, linea, familia, subfamilia, personalidad} con índices de `cat` (−1 = todos);
moneda 'u' o 's'. Los montos salen sin redondear. None = el JS da null (o un valor no finito).
"""
import datetime as dt
import math
import re
import unicodedata

import numpy as np

from .almacen import A, Almacen, fecha_aa

MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'setiembre', 'octubre',
         'noviembre', 'diciembre']
MENORES = {'de', 'del', 'la', 'las', 'los', 'y', 'e', 'o', 'en', 'a'}
_RE_TIT = re.compile(r'^([(/-]?)([a-záéíóúñ])')
NIVELES_PT = ['linea', 'familia', 'subfamilia', 'personalidad']


# Presentación: tildes que faltan en los nombres del DWH (lista cerrada; palabra completa, ya en título).
# Solo cambia el texto mostrado: códigos, valores de filtro y orden (clave_es ignora tildes) quedan igual.
TILDES = {'Bisuteria': 'Bisutería', 'Regaleria': 'Regalería', 'Libreria': 'Librería', 'Basico': 'Básico',
          'Cosmeticos': 'Cosméticos', 'Jesus': 'Jesús', 'Maria': 'María', 'Huanuco': 'Huánuco', 'Jaen': 'Jaén',
          'Civico': 'Cívico', 'Garzon': 'Garzón', 'Union': 'Unión', 'Marquez': 'Márquez', 'Lurin': 'Lurín',
          'Canada': 'Canadá', 'Qhtatu': 'Qhatu'}


def con_tildes(s: str) -> str:
    """«Bisuteria Basico» → «Bisutería Básico» (palabra por palabra, según TILDES)."""
    return ' '.join(TILDES.get(w, w) for w in s.split(' '))


# ───────────────────────── utilidades ─────────────────────────
def titulo(s: str) -> str:
    """l. 14: «ACCESORIO DE CABELLO» → «Accesorio de Cabello» (+ tildes de presentación, TILDES)."""
    out = []
    for i, w in enumerate(s.lower().split(' ')):
        out.append(w if i > 0 and w in MENORES else _RE_TIT.sub(lambda m: m.group(1) + m.group(2).upper(), w, count=1))
    return con_tildes(' '.join(out))


def nombre(a: Almacen, dim: str, k: int) -> str:
    """l. 299."""
    return titulo(a.cat[dim][k])


def codigo_t(a: Almacen, k: int) -> str:
    """l. 618: código de la tienda = texto antes de ' · '."""
    return a.cat['T'][k].split(' · ')[0]


def nombre_t(a: Almacen, k: int) -> str:
    """l. 621: nombre sin el código, en título."""
    t = a.cat['T'][k]
    return titulo(' · '.join(t.split(' · ')[1:]) or t)


def nombre_cod(a: Almacen, cod, defecto: str = '') -> str:
    """Nombre de una tienda por su código, siempre del catálogo de tiendas (una sola fuente); si no está, `defecto`."""
    nombres = getattr(a, '_nombres_cod', None)
    if nombres is None:
        nombres = a._nombres_cod = {norm_cod(codigo_t(a, k)): nombre_t(a, k) for k in range(len(a.cat['T']))}
    return nombres.get(norm_cod(cod)) or titulo(defecto or '')


def norm_cod(c) -> str:
    """l. 841: '001' y '1' son la misma tienda."""
    s = str(c)
    return str(int(s)) if s.isdigit() else s


def fecha_txt(s: str) -> str:
    """l. 22."""
    y, m, d = map(int, s[:10].split('-'))
    return f'{d} de {MESES[m - 1]} de {y}'


def clave_es(s: str):
    """Orden aproximado a localeCompare('es') (sin tildes, sin mayúsculas). Solo para ordenar la salida."""
    base = ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn').casefold()
    base = ''.join(c if c.isalnum() else ('\x01' if c.isspace() else '\x02' + c) for c in base)   # espacios y signos antes
    return (base, s)


def _f(x):
    """Número JSON: None si no es finito."""
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def _div(n, d):
    """n / d con la semántica del JS cuando d es truthy: None si d == 0."""
    return None if not d else _f(n / d)


# ───────────────────────── series y niveles ─────────────────────────
def filas(a: Almacen, F: dict, excluir: str = None, aa: bool = False) -> np.ndarray:
    """l. 284-298: series visibles que cumplen los filtros (menos `excluir`). aa=True: universo del año anterior
    (decisión #99 (2): también las series de las tiendas fuera del pronóstico, `Almacen.en_aa`)."""
    m = (a.en_aa if aa else a.visible).copy()
    for j, dim in enumerate(A):
        if dim != excluir and F.get(dim, -1) >= 0:
            m &= a.codes[:, j] == F[dim]
    return np.nonzero(m)[0]


def nivel_vista(F: dict) -> str:
    """l. 149-153."""
    if F.get('T', -1) >= 0:
        return 'bottom'
    if F.get('familia', -1) >= 0 or F.get('subfamilia', -1) >= 0 or F.get('personalidad', -1) >= 0:
        return 'nodo'
    return 'linea'


def unidades_vista(a: Almacen, nivel: str, F: dict) -> np.ndarray:
    """l. 154-158: índices de los modelos (líneas o nodos) dentro de los filtros."""
    if nivel == 'linea':
        m = np.ones(len(a.lin_c), bool) if F.get('linea', -1) < 0 else a.lin_c == F['linea']
        return np.nonzero(m)[0]
    if nivel == 'nodo':
        m = np.ones(len(a.nod_c), bool)
        for j, dim in enumerate(A[1:]):
            if F.get(dim, -1) >= 0:
                m &= a.nod_c[:, j] == F[dim]
        return np.nonzero(m)[0]
    return np.zeros(0, np.int64)


def cubierta(a: Almacen, idx: np.ndarray, nivel: str) -> np.ndarray:
    """l. 159-161."""
    if nivel == 'linea':
        return a.UL[idx] >= 0
    if nivel == 'nodo':
        return a.UN[idx] >= 0
    return np.zeros(len(idx), bool)


def fin_serie(a: Almacen, idx: np.ndarray, cub: np.ndarray) -> np.ndarray:
    """Último índice de fp en que el modelo de línea / nodo reemplaza a cada serie (-1 = no cubierta: su bottom siempre).
    Es NIV_FIN, salvo en las líneas que desde una fecha muestran solo la suma bottom (Almacen.FIN_S)."""
    return np.where(cub, a.FIN_S[idx], -1)


def pron_vista(a: Almacen, idx: np.ndarray, F: dict, moneda: str) -> np.ndarray:
    """l. 162-173 (sumarPronVista) y l. 358-359 (÷ 10): pronóstico de la vista por día de fp, en la moneda."""
    nivel = nivel_vista(F)
    fs = fin_serie(a, idx, cubierta(a, idx, nivel))
    fin = a.NIV_FIN
    u = unidades_vista(a, nivel, F)
    if moneda == 's':
        p = np.zeros(a.H)
        for f in np.unique(fs):                                 # -1 = sin modelo: su bottom todos los días
            s = idx[fs == f]
            p[f + 1:] += a.ppu[s] @ a.P[s, f + 1:]
        if nivel == 'linea':
            p[:fin + 1] += a.lin_ppu[u] @ a.LV[u, :fin + 1]
        elif nivel == 'nodo':
            p[:fin + 1] += a.nod_ppu[u] @ a.NV[u, :fin + 1]
        return p / 10
    p = np.zeros(a.H, np.int64)                                 # enteros: suma exacta como en el JS
    for f in np.unique(fs):
        s = idx[fs == f]
        p[f + 1:] += a.P[s, f + 1:].sum(0)
    if nivel == 'linea':
        p[:fin + 1] += a.LV[u, :fin + 1].sum(0)
    elif nivel == 'nodo':
        p[:fin + 1] += a.NV[u, :fin + 1].sum(0)
    return p / 10


def matriz_real(a: Almacen, moneda: str):
    """l. 127-129: real diario y semanal en la moneda (soles = monto registrado)."""
    return (a.RS, a.RWS) if moneda == 's' else (a.R, a.RW)


def real_vista(a: Almacen, idx, moneda):
    R, RW = matriz_real(a, moneda)
    return R[idx].sum(0).astype(np.float64), RW[idx].sum(0).astype(np.float64)


# ───────────────────────── resumen del mes (tarjetas y KPIs) ─────────────────────────
def resumen_mes(a: Almacen, k: str, r: np.ndarray, p: np.ndarray, rl: np.ndarray = None) -> dict:
    """l. 326-345 (resumenMes) + sesgo (regla del WAPE). r, p = real y pronóstico de la vista (por día de dr y fp);
    rl = real del universo del año anterior (por día de dr; por defecto r)."""
    rl = r if rl is None else rl
    dm = a.dias_mes[k]
    real = pron = pron_mes = aa = rc = ab = pr_rc = 0.0
    mx, mxd, dias_real = -1.0, None, 0
    sem_r, sem_p = {}, {}
    for j, f in enumerate(dm['fecha']):
        if dm['cerr'][j]:
            continue
        ir, ip, ia = dm['ir'][j], dm['ip'][j], dm['ia'][j]
        re_ = r[ir] if ir >= 0 else None
        pr = p[ip] if ip >= 0 else None
        if re_ is not None:
            real += re_
            dias_real += 1
        elif pr is not None:
            pron += pr
        if pr is not None:
            pron_mes += pr
        if ia >= 0:
            aa += rl[ia]
        if re_ is not None and pr is not None:
            rc += re_
            ab += abs(re_ - pr)
            pr_rc += pr
            lunes = f - dt.timedelta(days=f.weekday())
            sem_r[lunes] = sem_r.get(lunes, 0.0) + re_
            sem_p[lunes] = sem_p.get(lunes, 0.0) + pr
        es = re_ if re_ is not None else pr
        if es is not None and es > mx:
            mx, mxd = es, (j, re_ is not None)
    total = real + pron
    wsem = sum(abs(sem_r[w] - sem_p[w]) for w in sem_r)
    return {
        'real': _f(real), 'pron': _f(pron), 'pron_mes': _f(pron_mes), 'total': _f(total), 'aa': _f(aa),
        'var': _f(total / aa - 1) if aa else None,
        'wape': _div(ab, rc), 'wape_semanal': _div(wsem, rc),
        'avance': (_f(rc / (pron_mes - pron) - 1) if (pron_mes - pron) else None) if rc else None,
        'sesgo': _f(pr_rc / rc - 1) if rc else None,
        'dias_real': dias_real, 'max': _f(mx),
        'max_fecha': dm['key'][mxd[0]] if mxd else None, 'max_es_real': mxd[1] if mxd else None,
        'estado': 'en curso' if real and pron else 'cerrado' if real else 'proyectado',   # l. 369
    }


# ───────────────────────── stock ─────────────────────────
def stock_vista(a: Almacen, idx: np.ndarray):
    """l. 91-103: Σ stock de las series por día de stk.d; None si ninguna tienda de la vista tiene foto ese día."""
    if not len(a.stk_d):
        return []
    T = a.codes[idx, 0]
    tiene = a.stk_tiene[T]
    foto = a.stk_foto[np.unique(T[tiene])].any(0) if tiene.any() else np.zeros(len(a.stk_d), bool)
    con = idx[tiene & (a.stk_pos[idx] >= 0)]
    suma = (a.stk_v[a.stk_pos[con]] * a.stk_foto[a.codes[con, 0]]).sum(0)
    return [float(s) if f else None for s, f in zip(suma, foto)]


def _stock_dia(a, stock, key):
    """l. 104-108: (hay foto posible, valor)."""
    j = a.iSD.get(key)
    return (False, None) if j is None else (True, stock[j])


# ───────────────────────── vista Pronóstico ─────────────────────────
def semanas_de(a: Almacen, k: str):
    """l. 845-852: semanas de lunes a domingo, cortadas en el borde del mes."""
    out = []
    for j, f in enumerate(a.dias_mes[k]['fecha']):
        if not out or f.weekday() == 0:
            out.append({'ini': f.day, 'fin': f.day, 'idx': []})
        out[-1]['fin'] = f.day
        out[-1]['idx'].append(j)
    return out


def pronostico(a: Almacen, F: dict, mes: str, moneda: str, dim: str = 'linea', tienda_detalle: int = -1) -> dict:
    """l. 348-403 (render) y lo que pinta: tarjetas, KPIs, tablas, gráfico, desglose y detalle por tienda."""
    idx = filas(a, F)
    r, rw = real_vista(a, idx, moneda)
    rl, rwl = real_vista(a, filas(a, F, aa=True), moneda)                        # año anterior (decisión #99 (2))
    p = pron_vista(a, idx, F, moneda)
    res = {k: resumen_mes(a, k, r, p, rl) for k in a.meses}                      # l. 366
    una_tienda = a.stk_por_tienda and F.get('T', -1) >= 0                       # l. 110
    stock = stock_vista(a, idx)
    S = res[mes]
    dm = a.dias_mes[mes]
    factura = a.RFS if moneda == 's' else a.RF
    real_factura = None
    if factura is not None:
        dias = [i for i, cerrado in zip(dm['ir'], dm['cerr']) if i >= 0 and not cerrado]
        real_factura = _f(factura[np.ix_(idx, dias)].sum())
    # tabla día a día (l. 450-470)
    mes_dias = []
    for j, key in enumerate(dm['key']):
        ir, ip, ia, cerr = dm['ir'][j], dm['ip'][j], dm['ia'][j], bool(dm['cerr'][j])
        posible, st = _stock_dia(a, stock, key)
        mes_dias.append({'fecha': key, 'cerrado': cerr, 'real': None if cerr or ir < 0 else _f(r[ir]),
                         'pron': None if cerr or ip < 0 else _f(p[ip]), 'ly': None if cerr or ia < 0 else _f(rl[ia]),
                         'evento': a.meta['ev'].get(key), 'stock_dia': posible, 'stock': st, 'hoy': key == a.corte})
    # tabla por semana (l. 427-449, 407-417)
    mes_semanas = []
    for j, w in enumerate(semanas_de(a, mes)):
        real = pron = 0.0
        hay_r = hay_p = False
        eventos = []
        for d in w['idx']:
            ev = a.meta['ev'].get(dm['key'][d])
            if ev:
                eventos.append(ev)
            if dm['cerr'][d]:
                continue
            if dm['ir'][d] >= 0:
                real += r[dm['ir'][d]]
                hay_r = True
            if dm['ip'][d] >= 0:
                pron += p[dm['ip'][d]]
                hay_p = True
        st, posible = None, False
        for d in reversed(w['idx']):
            ps, v = _stock_dia(a, stock, dm['key'][d])
            if not ps:
                continue
            posible = True
            if v is not None:
                st = v
                break
        mes_semanas.append({'semana': j + 1, 'ini': w['ini'], 'fin': w['fin'], 'parcial': len(w['idx']) < 7,
                            'real': _f(real) if hay_r else None, 'pron': _f(pron) if hay_p else None,
                            'stock_dia': posible, 'stock': st, 'eventos': eventos})
    return {
        'una_tienda': bool(una_tienda),
        'kpis': dict(S, real_factura=real_factura, ly=S['aa'], variacion=S['var'], dia_max=None if S['max_fecha'] is None else
                     {'fecha': S['max_fecha'], 'valor': S['max'], 'real': S['max_es_real']}),
        'meses': [dict(res[k], mes=k) for k in a.meses],
        'semanal': grafico_semanal(a, r, rw, p, rwl),
        'diario': grafico_diario(a, r, p, rl),
        'acumulado': grafico_acumulado(a, mes, r, p, rl),
        'mes_dias': mes_dias,
        'mes_semanas': mes_semanas,
        'desglose': {('tienda' if dim == 'T' else dim): desglose(a, F, idx, mes, moneda, dim)},
        'detalle_tienda': detalle_tienda(a, mes, moneda, tienda_detalle, F),
    }


def grafico_semanal(a: Almacen, r, rw, p, rwl=None):
    """l. 510-518: semanas de wk; real hasta nwr, pronóstico desde nwr (Σ por fpw), año anterior = real de 52 semanas antes
    (rwl: real semanal del universo del año anterior; por defecto rw)."""
    rwl = rw if rwl is None else rwl
    pw = np.zeros(a.NW)
    fpw = np.asarray(a.meta['fpw'])
    m = fpw >= a.NWR
    np.add.at(pw, fpw[m], p[m])
    out = []
    for j, s in enumerate(a.wk):
        out.append({'semana': s, 'real': _f(rw[j]) if j < a.NWR else None, 'pron': _f(pw[j]) if j >= a.NWR else None,
                    'ly': _f(rwl[j - 52]) if 52 <= j and j - 52 < a.NWR else None})
    return out


def grafico_diario(a: Almacen, r, p, rl=None):
    """l. 519-533: de cd0 al último día de fp; los días de cierre van vacíos. `wape` por día: el JS no lo calcula (None).
    rl: real del universo del año anterior (por defecto r)."""
    rl = r if rl is None else rl
    d0, d1 = dt.date.fromisoformat(a.meta['cd0']), dt.date.fromisoformat(a.fp[-1])
    out = []
    for n in range((d1 - d0).days + 1):
        d = d0 + dt.timedelta(days=n)
        k, ka = d.isoformat(), fecha_aa(d).isoformat()
        cerr = k[5:] in ('12-25', '01-01')
        fila = {'fecha': k, 'cerrado': cerr, 'real': None, 'pron': None, 'ly': None, 'wape': None}
        if not cerr:
            if k <= a.corte and k in a.iDR:
                fila['real'] = _f(r[a.iDR[k]])
            if k in a.iFP:
                fila['pron'] = _f(p[a.iFP[k]])
            if ka in a.iDR:
                fila['ly'] = _f(rl[a.iDR[ka]])
        out.append(fila)
    return out


def grafico_acumulado(a: Almacen, mes, r, p, rl=None):
    """l. 534-547: real acumulado, pronóstico del mes acumulado, proyección (real + pronóstico) y año anterior
    (rl: real del universo del año anterior; por defecto r)."""
    rl = r if rl is None else rl
    dm = a.dias_mes[mes]
    cr = cp = cy = ca = 0.0
    out, i_hoy = [], None
    for j, key in enumerate(dm['key']):
        cerr, ir, ip, ia = dm['cerr'][j], dm['ir'][j], dm['ip'][j], dm['ia'][j]
        re_ = r[ir] if ir >= 0 and not cerr else None
        pr = p[ip] if ip >= 0 and not cerr else 0.0
        aa = rl[ia] if ia >= 0 and not cerr else 0.0
        cp += pr
        ca += aa
        fila = {'fecha': key, 'pron_mes': _f(cp), 'ly': _f(ca), 'real': None, 'proyeccion': None}
        if re_ is not None:
            cr += re_
            fila['real'] = _f(cr)
            cy = cr
            if key == a.corte or ir >= 0:
                i_hoy = j
        else:
            cy += pr
            fila['proyeccion'] = _f(cy)
        out.append(fila)
    if i_hoy is not None:
        out[i_hoy]['proyeccion'] = out[i_hoy]['real']
    return out


def _agrupar(gid: np.ndarray, M: np.ndarray, G: int) -> np.ndarray:
    """Σ de las filas de M por grupo (G × columnas)."""
    if M.ndim == 1:
        return np.bincount(gid, weights=M, minlength=G).astype(np.float64)
    out = np.zeros((G,) + M.shape[1:])
    if len(gid):
        orden = np.argsort(gid, kind='stable')                  # dentro de cada grupo, en el orden de las series
        gs = gid[orden]
        ini = np.flatnonzero(np.r_[True, gs[1:] != gs[:-1]])
        out[gs[ini]] = np.add.reduceat(np.asarray(M, dtype=np.float64)[orden], ini, axis=0)
    return out


def desglose(a: Almacen, F: dict, idx: np.ndarray, mes: str, moneda: str, dim: str) -> list:
    """l. 473-502 y 200-211: por grupo de `dim`, real del mes + pronóstico de los días por venir (cada grupo con el modelo
    de su propia vista: filtros + grupo) y año anterior; sin venta ni pronóstico no se lista; orden por valor."""
    ai = A.index(dim)
    dm = a.dias_mes[mes]
    ok = ~dm['cerr']
    ir, ia, ip = dm['ir'][ok], dm['ia'][ok], dm['ip'][ok]
    R, _ = matriz_real(a, moneda)
    keys = a.codes[idx, ai]
    grupos, primero, gid = np.unique(keys, return_index=True, return_inverse=True)
    G = len(grupos)
    es = _agrupar(gid, R[idx][:, ir[ir >= 0]].sum(1).astype(np.float64), G)
    # pronóstico de los días sin real (l. 203)
    hs = ip[(ir < 0) & (ip >= 0)]
    Fg = dict(F, **{dim: 0})                     # mismo nivel para todos los grupos (el grupo solo cambia el código)
    nivel = nivel_vista(Fg)
    fs = fin_serie(a, idx, cubierta(a, idx, nivel))
    m = a.ppu[idx] if moneda == 's' else np.ones(len(idx))
    temprano = hs <= a.NIV_FIN
    B = a.P[idx][:, hs] * m[:, None]
    B[hs[None, :] <= fs[:, None]] = 0                                        # l. 165: cubierta → su bottom solo después
    PG = _agrupar(gid, B, G)                                                 # grupo × día por venir (×10)
    if nivel != 'bottom' and temprano.any():
        u = unidades_vista(a, nivel, dict(F, **{dim: -1}))
        if nivel == 'linea':
            ck, V, pp = a.lin_c[u], a.LV[u], a.lin_ppu[u]
        else:
            ck, V, pp = a.nod_c[u, ai - 1], a.NV[u], a.nod_ppu[u]
        val = np.where(temprano[None, :], V[:, hs], 0) * ((pp if moneda == 's' else np.ones(len(u)))[:, None])
        pos = {int(g): j for j, g in enumerate(grupos)}
        for c, v in zip(ck, val):
            if int(c) in pos:
                PG[pos[int(c)]] += v
    for d in range(len(hs)):                                                 # l. 208: día por día, como el JS
        es = es + PG[:, d] / 10
    # año anterior (decisión #99 (2)): universo con las tiendas fuera del pronóstico. Un grupo que solo existe en ellas
    # se lista (valor 0) si su código se puede filtrar (está en las series visibles); si no, solo suma en los totales.
    ia_ = filas(a, F, aa=True)
    k_aa = a.codes[ia_, ai]
    v_aa = R[ia_][:, ia[ia >= 0]].sum(1).astype(np.float64)
    pos = {int(g): j for j, g in enumerate(grupos)}
    filtrable = set(np.unique(a.codes[a.visible, ai]).tolist())
    extra = []
    for n, k in enumerate(k_aa.tolist()):
        if k not in pos and k in filtrable:
            pos[k] = G + len(extra)
            extra.append(k)
            primero = np.r_[primero, len(idx) + n]
    if extra:
        grupos = np.r_[grupos, extra]
        es = np.r_[es, np.zeros(len(extra))]
        G = len(grupos)
    ok_aa = np.array([k in pos for k in k_aa.tolist()], dtype=bool)
    aa = _agrupar(np.array([pos[k] for k in k_aa[ok_aa].tolist()], dtype=np.int64), v_aa[ok_aa], G)
    orden = sorted([j for j in range(G) if es[j] > 0 or aa[j] > 0], key=lambda j: (-es[j], primero[j]))
    total = sum(es[j] for j in orden)
    out = []
    for j in orden:
        k = int(grupos[j])
        cod = codigo_t(a, k) if dim == 'T' else a.cat[dim][k]
        out.append({'id': cod, 'codigo': cod, 'nombre': nombre(a, dim, k), 'valor': _f(es[j]), 'aa': _f(aa[j]), 'ly': _f(aa[j]),
                    'var': _f(es[j] / aa[j] - 1) if aa[j] else None, 'pct': _f(es[j] / total) if total else None})
    return out


# ───────────────────────── detalle por tienda ─────────────────────────
def detalle_tienda(a: Almacen, mes: str, moneda: str, t: int = -1, F: dict = None) -> dict:
    """l. 729-780 (ptCalcular) y 212-231 (ptCubierta, ptSumarUnidades): árbol línea → familia → subfamilia → personalidad.
    F: filtros de línea, familia, subfamilia y personalidad (la tienda va en t). Con familia, subfamilia o personalidad el
    modelo de línea no aplica (cubre toda la línea): la raíz y las líneas suman los modelos de nodo, como sumarPronVista."""
    F = {k: v for k, v in (F or {}).items() if k != 'T' and v >= 0}
    por_nodo = nivel_vista(F) == 'nodo'
    dm = a.dias_mes[mes]
    ir, ip, ia, cerr = dm['ir'], dm['ip'], dm['ia'], dm['cerr']
    nd = len(ir)
    en_f = np.ones(a.NB, bool)
    for j, dim in enumerate(A):
        if F.get(dim, -1) >= 0:
            en_f &= a.codes[:, j] == F[dim]
    sel = a.visible & en_f & ((a.codes[:, 0] == t) if t >= 0 else True)
    idx = np.nonzero(sel)[0]
    # año anterior (decisión #99 (2)): con todas las tiendas, también las series de las que no están en el pronóstico
    # (solo año anterior: su real y su pronóstico no entran). Van después de las visibles, con rango al final.
    ext = np.nonzero(a.en_aa & ~a.visible & en_f)[0] if t < 0 else np.zeros(0, np.int64)
    n_vis = len(idx)
    idx = np.r_[idx, ext].astype(np.int64)
    R, _ = matriz_real(a, moneda)
    m = a.ppu[idx] if moneda == 's' else np.ones(len(idx))
    RE = np.where(ir >= 0, R[idx][:, np.maximum(ir, 0)], 0).astype(np.float64)
    PR = np.where(ip >= 0, a.P[idx][:, np.maximum(ip, 0)] * m[:, None] / 10, 0.0)
    RE[n_vis:] = 0.0
    PR[n_vis:] = 0.0
    AA = np.where(ia >= 0, R[idx][:, np.maximum(ia, 0)], 0).astype(np.float64)
    rango_s = np.r_[idx[:n_vis], 10 ** 9 + np.arange(len(ext))]
    algo = (RE != 0).any(1) | (PR != 0).any(1) | (AA != 0).any(1)            # l. 743-745
    idx, RE, PR, AA, rango_s = idx[algo], RE[algo], PR[algo], AA[algo], rango_s[algo]
    tarde = ip[None, :] > a.FIN_S[idx][:, None]                              # por serie (solo suma bottom desde una fecha)
    C = a.codes[idx, 1:5]
    nodos = {}                                # clave (tupla de códigos) → dict

    def nodo(clave, rango):
        x = nodos.get(clave)
        if x is None:
            x = nodos[clave] = {'clave': clave, 'rango': rango, 're': np.zeros(nd), 'pr': np.zeros(nd),
                                'aa': np.zeros(nd)}
        elif x['rango'] >= 10 ** 9:          # creado solo por series fuera del pronóstico: toma el rango que tendría
            x['rango'] = min(x['rango'], rango)
        return x
    nodo((), -1)
    for nivel in range(5 if len(idx) else 0):  # 0 raíz, 1 línea, 2 familia, 3 subfamilia, 4 personalidad
        claves, primero, gid = np.unique(C[:, :nivel], axis=0, return_index=True, return_inverse=True) if nivel \
            else (np.zeros((1, 0), np.int64), np.array([0]), np.zeros(len(idx), np.int64))
        gid = gid.ravel()
        cub = (a.UL[idx] >= 0) if nivel <= 1 and not por_nodo else (a.UN[idx] >= 0)
        con_pr = ~(cub & (t < 0))                                            # l. 212-214, 756
        PRe = np.where(con_pr[:, None] | tarde, PR, 0.0)                    # l. 757
        G = len(claves)
        sre, spr, saa = _agrupar(gid, RE, G), _agrupar(gid, PRe, G), _agrupar(gid, AA, G)
        for g in range(G):
            x = nodo(tuple(int(c) for c in claves[g]), int(rango_s[primero[g]]))
            x['re'] += sre[g]
            x['pr'] += spr[g]
            x['aa'] += saa[g]
    if t < 0:                                                               # l. 760, 215-231
        rango = a.NB
        ok = (ip >= 0) & (ip <= a.NIV_FIN)
        for j, c in enumerate(a.lin_c):
            if por_nodo or F.get('linea', -1) >= 0 and int(c) != F['linea']:
                rango += 1
                continue
            mu = a.lin_ppu[j] if moneda == 's' else 1
            v = np.where(ok, a.LV[j, np.maximum(ip, 0)] * mu / 10, 0.0)
            for cl in [(), (int(c),)]:
                nodo(cl, rango)['pr'] += v
            rango += 1
        en_filtro = _nodos_filtro(a, F)
        for j, c in enumerate(a.nod_c):
            if int(c[1]) in a.fam_ocultas or not en_filtro[j]:
                continue
            mu = a.nod_ppu[j] if moneda == 's' else 1
            v = np.where(ok, a.NV[j, np.maximum(ip, 0)] * mu / 10, 0.0)
            for n in range(0 if por_nodo else 1, 5):
                x = nodo(tuple(int(q) for q in c[:n]), rango)
                if n >= 2 or por_nodo:
                    x['pr'] += v
            rango += 1
    # resumen de cada nodo (l. 761-777)
    dr_ = (ir >= 0) & ~cerr
    dp_ = (ip >= 0) & ~cerr
    ambos = dr_ & (ip >= 0)
    lunes = np.array([(f - dt.timedelta(days=f.weekday())).toordinal() for f in dm['fecha']])
    semanas, sem_id = np.unique(lunes[ambos], return_inverse=True)
    for x in nodos.values():
        re_, pr, aa = x.pop('re'), x.pop('pr'), x.pop('aa')
        real = re_[dr_].sum()
        pron = pr[dp_ & ~(ir >= 0)].sum()
        pron_mes = pr[dp_].sum()
        aat = aa[(ia >= 0) & ~cerr].sum()
        rc = re_[ambos].sum()
        ab = np.abs(re_[ambos] - pr[ambos]).sum()
        dif = np.zeros(len(semanas))
        np.add.at(dif, sem_id, re_[ambos] - pr[ambos])
        total = real + pron
        x.update(real=_f(real), pron_mes=_f(pron_mes), total=_f(total), aa=_f(aat),
                 var=_f(total / aat - 1) if aat else None, wape=_div(ab, rc), wape_semanal=_div(np.abs(dif).sum(), rc))
    # árbol con hijos ordenados (l. 776: total desc, pronóstico desc; empate = orden de creación)
    hijos = {}
    for cl, x in nodos.items():
        if cl:
            hijos.setdefault(cl[:-1], []).append(x)

    def armar(x):
        n = len(x['clave'])
        cod = x['clave'][-1] if n else None
        hs = sorted(hijos.get(x['clave'], []), key=lambda h: (-h['total'], -h['pron_mes'], h['rango']))
        return {'clave': '|'.join(map(str, x['clave'])), 'nivel': NIVELES_PT[n - 1] if n else None,
                'nombre': titulo(a.cat[NIVELES_PT[n - 1]][cod]) if n else
                ('Total de la tienda' if t >= 0 else 'Total de todas las tiendas'),                       # l. 797
                'pron': x['pron_mes'], 'pron_mes': x['pron_mes'], 'real': x['real'], 'total': x['total'], 'aa': x['aa'],
                'ly': x['aa'], 'var': x['var'], 'wape': x['wape_semanal'], 'wape_semanal': x['wape_semanal'],
                'wape_diario': x['wape'], 'hijos': [armar(h) for h in hs]}
    raiz = armar(nodos[()])
    raiz.update(tienda=codigo_t(a, t) if t >= 0 else None, hay_real=bool((ir >= 0).any()))
    return raiz


# ───────────────────────── métricas ─────────────────────────
def metricas(a: Almacen, mes: str, moneda: str) -> dict:
    """Regla del WAPE (docs): cadena y cada línea con resumenMes (l. 326-345) + sesgo."""
    def una(F):
        idx = filas(a, F)
        r, _ = real_vista(a, idx, moneda)
        s = resumen_mes(a, mes, r, pron_vista(a, idx, F, moneda))
        return {'wape': s['wape'], 'wape_semanal': s['wape_semanal'], 'sesgo': s['sesgo'], 'real': s['real']}
    lineas = sorted({int(c) for c in a.codes[a.visible, 1]}, key=lambda c: clave_es(nombre(a, 'linea', c)))
    return {'mes': mes, 'moneda': moneda, 'cadena': una({}),
            'lineas': [dict(una({'linea': c}), linea=a.cat['linea'][c], nombre=nombre(a, 'linea', c)) for c in lineas]}


# ───────────────────────── Tiendas ─────────────────────────
def _motivo(a: Almacen, o: dict, of) -> tuple:
    """l. 644-661."""
    entrena = a.meta.get('entrena_hasta') or '2026-09-30'
    if of and of.get('motivo'):
        m = str(of['motivo'])
        if 'e-commerce' in m:
            return 'Venta online', 'Canal e-commerce.'
        if 'sin venta' in m:
            return 'Sin venta', f'Sin ventas al {fecha_txt(entrena)}.'
        if 'días vendiendo' in m:
            return 'Histórico insuficiente', 'No cumple con los criterios de histórico de datos.'
        if 'cerrada' in m:
            return 'Cerrada', f'No abrió en la última semana antes del {fecha_txt(entrena)}.'
        return 'Fuera del pronóstico', m
    sd = lambda n: (dt.date.fromisoformat(entrena) + dt.timedelta(days=n)).isoformat()
    if o['cod'].isdigit() and int(o['cod']) == 1:
        return 'Venta online', 'Canal e-commerce.'
    if re.match(r'^N\d', o['cod']):
        return 'Código provisional', 'Código temporal de una tienda nueva en el tablero anterior.'
    if not o['ult']:
        return 'Sin venta', 'Sin ventas en el periodo del tablero.'
    if o['ult'] < sd(-6):
        return 'Cerrada', f"Sin venta desde el {fecha_txt(o['ult'])}."
    if o['prim'] > sd(-30) or o['prim'] > (a.meta.get('bundle_train_end') or '2026-05-31'):
        return 'Histórico insuficiente', 'No cumple con los criterios de histórico de datos.'
    return 'Fuera del pronóstico', 'No figura en el pronóstico de este corte.'


def tiendas(a: Almacen, mes: str, moneda: str) -> dict:
    """l. 619-642 (TIENDAS) y 664-711 (renderTiendas)."""
    entrena = a.meta.get('entrena_hasta') or '2026-09-30'
    nt = len(a.cat['T'])
    vis = ~a.oculta_f                                                        # l. 626: solo se saltan familias ocultas
    T = a.codes[vis, 0]
    series = np.bincount(T, minlength=nt)
    R = a.R[vis]
    i_corte = a.iDR.get(a.corte, a.NR - 1)
    i30 = i_corte - 29
    pos = R > 0
    con = pos.any(1)
    prim = np.full(nt, a.NR, np.int64)
    np.minimum.at(prim, T[con], pos[con].argmax(1))
    prim[prim == a.NR] = -1
    ult = np.full(nt, -1, np.int64)
    np.maximum.at(ult, T[con], a.NR - 1 - pos[con][:, ::-1].argmax(1))
    u30 = _agrupar(T, R[:, max(i30, 0):i_corte + 1].sum(1).astype(np.float64), nt)
    s30 = _agrupar(T, a.RS[vis][:, max(i30, 0):i_corte + 1].sum(1), nt)
    mes_h = np.array([f[:7] for f in a.fp])
    Pv = a.P[vis]
    pron = {k: _agrupar(T, Pv[:, mes_h == k].sum(1).astype(np.float64), nt) / 10 for k in a.meses}
    q = Pv.sum(1).astype(np.float64)
    ppu_s, ppu_u = _agrupar(T, q * a.ppu[vis], nt), _agrupar(T, q, nt)
    ppu_medio = np.divide(ppu_s, ppu_u, out=np.zeros(nt), where=ppu_u != 0)  # l. 670-674
    oficial = {str(x['tienda']): x for x in a.meta.get('tiendas') or []}
    proy_cod = {norm_cod(x['cod']) for x in a.meta.get('proy') or [] if x.get('fuente') == 'proyectada'}
    cierre = {norm_cod(c['cod']): c['ultimo'] for c in a.meta.get('cierres_tienda') or []}
    limite_nueva = (dt.date.fromisoformat(entrena) - dt.timedelta(days=365)).isoformat()
    entran, fuera = [], []
    for k in range(nt):
        cod = codigo_t(a, k)
        o = {'k': k, 'cod': cod, 'prim': a.dr[prim[k]] if prim[k] >= 0 else None,
             'ult': a.dr[ult[k]] if ult[k] >= 0 else None}
        entra = k not in a.ocultas
        if cod == '' or not (entra or series[k] > 0):                        # l. 641
            continue
        desde_inicio = bool(prim[k] == 0)
        of = oficial.get(str(int(cod))) if cod.isdigit() else None
        of = of or oficial.get(cod)
        nueva = bool(of.get('nueva_menos_de_un_anio')) if of else \
            (bool(o['prim']) and not desde_inicio and o['prim'] > limite_nueva)
        v30 = float(s30[k]) if moneda == 's' else float(u30[k])            # l. 668
        base = {'codigo': cod, 'nombre': nombre_t(a, k), 'vende_desde': o['prim'], 'desde_inicio': desde_inicio,
                'venta_30d': v30}
        if entra:
            fx = ppu_medio[k] if moneda == 's' else 1                         # l. 667: soles = u × PPU medio de la tienda
            pu = float(pron[mes][k])
            base.update(pron={m: _f(float(pron[m][k]) * fx) for m in a.meses}, pron_mes=_f(pu * fx), pron_u=pu,
                        nueva=nueva, estado='proyectada' if norm_cod(cod) in proy_cod else 'nueva' if nueva else 'historia',
                        cierre=cierre.get(norm_cod(cod)))
            entran.append(base)
        else:
            mo, de = _motivo(a, o, of)
            base.update(tienda=cod, motivo=mo, detalle=de, ultima_venta=o['ult'])
            fuera.append(base)
    total_u = sum(x['pron_u'] for x in entran)
    for x in entran:
        x['pct'] = _f(x['pron_u'] / total_u) if total_u else None             # l. 696 (en unidades)
    fuera.sort(key=lambda x: (clave_es(x['motivo']), clave_es(x['nombre'])))
    entran.sort(key=lambda x: -x['pron_u'])
    motivos = {}
    for x in fuera:
        motivos[x['motivo']] = motivos.get(x['motivo'], 0) + 1
    proyectadas = [x for x in filas_proyectadas(a, mes, moneda) if x['fuente'] == 'proyectada']
    return {'mes': mes, 'moneda': moneda,
            'kpis': {'pronosticadas': len(entran), 'nuevas': sum(x['nueva'] for x in entran), 'no_entran': len(fuera),
                     'motivos': motivos, 'pron_total': _f(sum(x['pron_mes'] for x in entran)), 'evaluado_al': entrena},
            'pronosticadas': entran, 'no_entran': fuera, 'proyectadas': proyectadas,
            'cierres': cierres_tienda(a)}


def cierres_tienda(a: Almacen) -> list:
    """l. 1017-1040: lo que deja de sumar cada cierre por mes (u y S/), tal como lo arma el cuaderno."""
    return [{'codigo': c['cod'], 'nombre': nombre_cod(a, c['cod'], c['nombre']), 'ultimo_dia': c['ultimo'], 'desde': c['desde'],
             'nota': c.get('nota'), 'meses': {k: (c.get('meses') or {}).get(k, {'u': 0.0, 's': 0.0}) for k in a.meses}}
            for c in a.meta.get('cierres_tienda') or []]


# ───────────────────────── Resumen ─────────────────────────
def resumen(a: Almacen, mes: str, moneda: str, vista: str = 'pron', F: dict = None) -> dict:
    """l. 913-953 (renderResumen) y 853-882 (semCalcular, semSumarUnidades l. 232-244, semTotalLineas l. 245-263)."""
    en_s = moneda == 's'
    inf = a.meta.get('proy_info') or {}
    real_hasta = inf.get('real_hasta') or a.corte
    proy = a.meta.get('proy') or []
    M = lambda t: (t.get('meses') or {}).get(mes) or {}
    proy_v = lambda t: M(t).get('proyectado_s' if en_s else 'proyectado_u')
    real_v = lambda t: M(t).get('real_s' if en_s else 'real_u')
    pr = [t for t in proy if t.get('fuente') == 'proyectada']
    tot_ps = sum(M(t).get('proyectado_s') or 0 for t in pr)
    tot_b = sum(M(t).get('presupuesto') or 0 for t in pr)
    kpis = {'proyectadas': len(pr), 'abiertas': sum(t['apertura'] <= real_hasta for t in pr),
            'proyectado': _f(sum(proy_v(t) or 0 for t in pr)), 'proyectado_s': _f(tot_ps), 'presupuesto': _f(tot_b),
            'vs_presupuesto': _f(tot_ps / tot_b - 1) if tot_b else None,
            'real': _f(sum(real_v(t) or 0 for t in pr)), 'real_hasta': real_hasta, 'base': inf.get('base'),
            'total_cadena': (inf.get('total_cadena') or {}).get(mes)}
    return {'mes': mes, 'moneda': moneda, 'vista': vista, 'kpis': kpis, 'proyectadas': filas_proyectadas(a, mes, moneda),
            'semanal': resumen_semanal(a, mes, moneda, vista, F)}


def filas_proyectadas(a: Almacen, mes: str, moneda: str) -> list:
    """l. 934-946: tabla de tiendas proyectadas (primero las proyectadas, por fecha de apertura)."""
    en_s = moneda == 's'
    M = lambda t: (t.get('meses') or {}).get(mes) or {}
    orden = sorted(a.meta.get('proy') or [], key=lambda t: (0 if t.get('fuente') == 'proyectada' else 1, t.get('apertura') or ''))
    filas_p = []
    for t in orden:
        x = M(t)
        vs = x['proyectado_s'] / x['presupuesto'] - 1 \
            if x.get('presupuesto') and x.get('proyectado_s') is not None and not x.get('sin_dias') else None   # sin proyectado: null
        esp = t.get('espejo')
        filas_p.append({'codigo': t['cod'], 'nombre': nombre_cod(a, t['cod'], t['nombre']), 'apertura': t.get('apertura'),
                        'apertura_fuente': t.get('apertura_fuente'), 'fuente': t.get('fuente'),
                        'espejo': esp, 'espejo_nombre': nombre_cod(a, esp, t.get('espejo_nombre') or '') or None
                        if esp and esp != 'propia' else None,
                        'criterio': t.get('criterio'),
                        'alternativas': [{'codigo': z['cod'], 'nombre': nombre_cod(a, z['cod'], z['nombre']), 'detalle': z['detalle']}
                                         for z in t.get('alternativas') or []],
                        'participacion': x.get('participacion'), 'presupuesto': x.get('presupuesto'),
                        'proyectado': x.get('proyectado_s' if en_s else 'proyectado_u'), 'proyectado_u': x.get('proyectado_u'),
                        'proyectado_s': x.get('proyectado_s'), 'vs_presupuesto': _f(vs),
                        'real': x.get('real_s' if en_s else 'real_u'), 'real_u': x.get('real_u'), 'real_s': x.get('real_s'),
                        'sin_dias': bool(x.get('sin_dias'))})
    return filas_p


def _nodos_filtro(a: Almacen, F: dict) -> np.ndarray:
    """Modelos de nodo (nod_c) que cumplen los filtros de línea, familia, subfamilia y personalidad."""
    m = np.ones(len(a.nod_c), bool)
    for j, dim in enumerate(A[1:]):
        if F.get(dim, -1) >= 0:
            m &= a.nod_c[:, j] == F[dim]
    return m


def resumen_semanal(a: Almacen, mes: str, moneda: str, vista: str, F: dict = None) -> dict:
    """l. 853-882: filas por nodo (línea|familia|subfamilia|personalidad) y semana; Total = Σ modelos de línea (+ bottom sin
    modelo) salvo en 'real'. Con filtros (mismos que /pronostico): solo las series y modelos de nodo que los cumplen, y el
    Total con el modelo del nivel de la vista (sumarPronVista, l. 162-173): línea, nodo o, con tienda, solo bottom."""
    F = F or {}
    nivel = nivel_vista(F)
    dm = a.dias_mes[mes]
    sem = semanas_de(a, mes)
    nw = len(sem)
    de_sem = np.zeros(len(dm['key']), np.int64)
    for j, w in enumerate(sem):
        de_sem[w['idx']] = j
    ir, ip, cerr = dm['ir'], dm['ip'], dm['cerr']
    idx = filas(a, F)
    R, _ = matriz_real(a, moneda)
    m = a.ppu[idx] if moneda == 's' else np.ones(len(idx))
    RE = np.where(ir >= 0, R[idx][:, np.maximum(ir, 0)], 0).astype(np.float64)
    sin_nodo = np.ones(len(idx), bool) if nivel == 'bottom' else a.UN[idx] < 0   # con tienda: cada serie con su bottom
    con_pr = (ip >= 0)[None, :] & (sin_nodo[:, None] | (ip[None, :] > a.FIN_S[idx][:, None]))
    PR = np.where(con_pr, a.P[idx][:, np.maximum(ip, 0)] / 10 * m[:, None], 0.0)
    if vista == 'pron':
        VAL = PR
    elif vista == 'real':
        VAL = RE
    else:
        VAL = np.where((ir >= 0)[None, :], RE, PR)
    VAL = np.where(cerr[None, :], 0.0, VAL)
    nodo_c = a.codes[idx, 1:5]
    claves, gid = np.unique(nodo_c, axis=0, return_inverse=True)
    gid = gid.ravel()
    existe = _agrupar(gid, (VAL != 0).any(1).astype(np.int64), len(claves)) > 0
    V = _agrupar(gid, VAL, len(claves)) @ np.eye(nw)[de_sem]
    filas_ = {tuple(int(x) for x in claves[g]): V[g] for g in range(len(claves)) if existe[g]}
    ok_u = ~cerr & (ip >= 0) & (ip <= a.NIV_FIN)
    if vista == 'cierre':
        ok_u &= ir < 0
    if vista != 'real' and nivel != 'bottom':                               # l. 232-244
        en_filtro = _nodos_filtro(a, F)
        for j, c in enumerate(a.nod_c):
            if int(c[1]) in a.fam_ocultas or not en_filtro[j]:
                continue
            mu = a.nod_ppu[j] if moneda == 's' else 1
            v = np.where(ok_u, a.NV[j, np.maximum(ip, 0)] / 10 * mu, 0.0)
            k = tuple(int(x) for x in c)
            filas_[k] = filas_.get(k, np.zeros(nw)) + np.bincount(de_sem, weights=v, minlength=nw)
    salida = []
    for k, v in filas_.items():
        tot = v.sum()
        if np.floor(tot + 0.5) == 0:                                        # l. 876
            continue
        nom = [titulo(a.cat[A[j + 1]][c]) for j, c in enumerate(k)]
        salida.append({'linea': nom[0], 'familia': nom[1], 'subfamilia': nom[2], 'personalidad': nom[3],
                       'clave': '|'.join(map(str, k)), 'valores': [_f(x) for x in v], 'total': _f(tot)})
    salida.sort(key=lambda f: clave_es('|'.join([f['linea'], f['familia'], f['subfamilia'], f['personalidad']])))
    if vista == 'real':
        total = np.sum([f['valores'] for f in salida], axis=0) if salida else np.zeros(nw)
    else:                                                                   # l. 245-263
        cub = cubierta(a, idx, nivel)
        tot_b = np.where((ip >= 0)[None, :] & (ip[None, :] > fin_serie(a, idx, cub)[:, None]),
                         a.P[idx][:, np.maximum(ip, 0)] / 10 * m[:, None], 0.0)
        if vista == 'cierre':
            tot_b = np.where((ir >= 0)[None, :], RE, tot_b)
        tot_b = np.where(cerr[None, :], 0.0, tot_b).sum(0)
        total = np.bincount(de_sem, weights=tot_b, minlength=nw)
        V, PPU = (a.LV, a.lin_ppu) if nivel == 'linea' else (a.NV, a.nod_ppu)
        for j in unidades_vista(a, nivel, F):                               # modelos del nivel dentro de los filtros
            mu = PPU[j] if moneda == 's' else 1
            total = total + np.bincount(de_sem, weights=np.where(ok_u, V[j, np.maximum(ip, 0)] / 10 * mu, 0.0),
                                        minlength=nw)
    mm = int(mes[5:])
    return {'semanas': [f"Semana {j + 1} ({w['ini'] if w['ini'] == w['fin'] else str(w['ini']) + '–' + str(w['fin'])} "
                        f"{MESES[mm - 1][:3]})" for j, w in enumerate(sem)],
            'semanas_detalle': [{'semana': j + 1, 'ini': w['ini'], 'fin': w['fin']} for j, w in enumerate(sem)],
            'filas': salida, 'total': [_f(x) for x in total], 'total_mes': _f(np.sum(total))}


# ───────────────────────── catálogo ─────────────────────────
OCULTA_EN_FILTRO = {'familia': {'OTROS CARTERAS Y MOCHILAS'}}               # l. 311


def catalogo(a: Almacen, F: dict = None) -> dict:
    """l. 301-315 (armarFiltros): opciones de cada filtro = valores de las series visibles que cumplen los demás filtros
    (+ el elegido). Sin ocultas ni familias ocultas."""
    F = F or {}
    out = {}
    for ai, dim in enumerate(A):
        disp = set(a.codes[filas(a, F, excluir=dim), ai].tolist())
        if F.get(dim, -1) >= 0:
            disp.add(F[dim])
        ops = []
        for k in sorted(disp):
            if dim == 'T' and k in a.ocultas or dim == 'familia' and (k in a.fam_ocultas or
                                                                     a.cat[dim][k] in OCULTA_EN_FILTRO['familia']):
                continue
            if dim == 'T':
                ops.append({'codigo': codigo_t(a, k), 'nombre': nombre_t(a, k)})
            else:
                ops.append({'codigo': a.cat[dim][k], 'valor': a.cat[dim][k], 'nombre': nombre(a, dim, k)})
        ops.sort(key=lambda o: clave_es(o['nombre']))
        out[dim] = ops
    return out
