"""Almacén en memoria de la versión publicada (CONTRATO § 3).

- `obtener() -> Almacen`: singleton por proceso. En cada llamada mira `publicado/VERSION` (mtime y tamaño); si cambió,
  carga la versión nueva y la cambia de golpe (las consultas en curso siguen con la anterior). Así sirve con varios procesos.
- `version_actual() -> str`.
- Carpeta de datos: variable de entorno `APP_DATOS` (por defecto `dashboard/datos`); la versión vive en `<APP_DATOS>/publicado`.

Al cargar se hace lo que el JS del tablero hace una vez al abrir la página (citas a `app.js` = el <script> del tablero, CP-12):
- PROMEDIAR (l. 29-34 y 134-138): el 04-11 de cada serie y de cada modelo de línea y nodo = Math.round((día antes + día después) / 2).
- Índices de días (l. 8), días de cada mes (l. 273-282), feriados de cierre 25-12 y 01-01 (l. 20-21), fecha del año anterior (l. 267-271).
- Unidad que cubre cada serie (NIV_UL, NIV_UN; l. 143-148): solo tiendas de `niv.universo`.
- Solo suma bottom desde una fecha por línea (SOLO_BOTTOM_DESDE, decisión del 10-12): `FIN_S` por serie y modelos en 0.
- El presupuesto escrito en el navegador (l. 35-83) no existe aquí: `proy_editable` viene vacío y lo reemplaza el admin.
"""
import datetime as dt
import os
import threading
from pathlib import Path

import numpy as np

from . import formato

CARPETA_DASHBOARD = Path(__file__).resolve().parents[3]
PROMEDIAR = ['2026-11-04']                                   # app.js l. 29
FERIADOS_CIERRE = {'12-25', '01-01'}                         # app.js l. 20
A = ['T', 'linea', 'familia', 'subfamilia', 'personalidad']  # app.js l. 5
# Decisión del 10-12-2026 (checkpoints/CP-10_bisuteria_corrida_tablero_2026-12-10): desde esa fecha, en Bisutería todas
# las vistas y todos los niveles muestran la suma de las series bottom (tienda × producto), no el modelo de línea ni los
# de nodo. Línea (nombre del catálogo) → primer día. Se puede cambiar con APP_SOLO_BOTTOM_DESDE y queda en cada versión
# publicada (meta.niv.solo_bottom_desde). Decisión #106: Carteras y mochilas desde el 11-12-2026 (pronóstico nuevo del bottom
# cargado con jobs/cargar_pronostico_linea.py). Una línea que no está en el catálogo detiene la carga (no se ignora).
SOLO_BOTTOM_DESDE = {'BISUTERIA': '2026-12-10', 'CARTERAS Y MOCHILAS': '2026-12-11', 'COMPLEMENTOS DE VESTIR': '2026-12-11'}


def raiz_publicado() -> Path:
    return Path(os.environ.get('APP_DATOS') or CARPETA_DASHBOARD / 'datos') / 'publicado'


def js_round(x):
    """Math.round de JS (mitades hacia +∞)."""
    return np.floor(np.asarray(x, dtype=np.float64) + 0.5)


def _fecha(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def solo_bottom_desde(meta: dict = None) -> dict:
    """Línea → primer día (ISO) desde el que se muestra solo la suma de sus series bottom.
    Orden: `meta['niv']['solo_bottom_desde']` de la versión publicada si la trae; si no, la variable de entorno
    `APP_SOLO_BOTTOM_DESDE` («LINEA=AAAA-MM-DD», varias separadas por coma; «-» = ninguna); vacía = SOLO_BOTTOM_DESDE."""
    guardado = ((meta or {}).get('niv') or {}).get('solo_bottom_desde')
    if guardado is not None:
        return {str(k): _fecha(str(v)).isoformat() for k, v in guardado.items()}
    texto = (os.environ.get('APP_SOLO_BOTTOM_DESDE') or '').strip()
    if not texto:
        return dict(SOLO_BOTTOM_DESDE)
    if texto == '-':
        return {}
    out = {}
    for par in texto.split(','):
        linea, _, fecha = par.partition('=')
        if not linea.strip() or not fecha.strip():
            raise ValueError(f'APP_SOLO_BOTTOM_DESDE: «{par}» no tiene la forma LINEA=AAAA-MM-DD')
        out[linea.strip().upper()] = _fecha(fecha.strip()).isoformat()
    return out


def validar_solo_bottom(solo_bottom: dict, lineas) -> None:
    """Toda línea de solo_bottom_desde debe estar en el catálogo de líneas; si no, ValueError (antes se ignoraba en silencio)."""
    faltan = sorted(set(solo_bottom) - set(lineas))
    if faltan:
        raise ValueError(f'solo_bottom_desde: línea(s) que no están en el catálogo: {faltan}')


def fecha_aa(d: dt.date) -> dt.date:
    """app.js l. 267-271: diciembre y enero = misma fecha del año anterior; el resto, 364 días antes."""
    if d.month in (12, 1):
        return dt.date(d.year - 1, d.month, d.day)
    return d - dt.timedelta(days=364)


class Almacen:
    def __init__(self, arrays: dict, meta: dict):
        self.meta = meta
        self.version = meta['version']
        self.codes = arrays['codes'].astype(np.int64)
        self.ppu = arrays['ppu'].astype(np.float64)
        self.NB, self.H = arrays['p'].shape
        self.NR, self.NWR = arrays['r'].shape[1], int(meta['nwr'])
        self.fp, self.dr, self.wk = meta['fp'], meta['dr'], meta['wk']
        self.NW = len(self.wk)
        self.iFP = {k: i for i, k in enumerate(self.fp)}
        self.iDR = {k: i for i, k in enumerate(self.dr)}
        self.corte = meta['corte']
        self.cat = meta['cat']
        self.meses = [m['k'] for m in meta['meses']]
        # real: unidades y soles (monto registrado, app.js l. 126-129)
        self.R = arrays['r'].astype(np.int64)
        self.RS = arrays['rs'].astype(np.float64)
        self.RF = arrays.get('rf')
        self.RFS = arrays.get('rfs')
        self.RW = arrays['rw'].astype(np.int64)
        self.RWS = arrays['rws'].astype(np.float64)
        # pronóstico ×10 con PROMEDIAR (app.js l. 29-34) y modelos de línea / nodo (l. 134-138)
        P = arrays['p'].astype(np.int64)
        LV = arrays['niv_lineas_v'].astype(np.int64)
        NV = arrays['niv_nodos_v'].astype(np.int64)
        for k in PROMEDIAR:
            d = _fecha(k)
            h, ant, sig = (self.iFP.get((d + dt.timedelta(days=x)).isoformat()) for x in (0, -1, 1))
            if None in (h, ant, sig):
                continue
            for M in (P, LV, NV):
                M[:, h] = js_round((M[:, ant] + M[:, sig]) / 2).astype(np.int64)
        self.P, self.LV, self.NV = P, LV, NV
        niv = meta['niv']
        self.niv = niv
        self.NIV_FIN = self.H - 1 if niv.get('hasta') is None else int(niv['hasta'])   # app.js l. 131
        self.lin_c = np.array([u['c'] for u in niv['lineas']], dtype=np.int64)
        self.lin_ppu = np.array([u['ppu'] for u in niv['lineas']], dtype=np.float64)
        self.nod_c = np.array([u['c'] for u in niv['nodos']], dtype=np.int64).reshape(-1, 4)
        self.nod_ppu = np.array([u['ppu'] for u in niv['nodos']], dtype=np.float64)
        self.ocultas = set(meta['ocultas'] or [])
        self.fam_ocultas = set(meta['fam_ocultas'] or [])
        T = self.codes[:, 0]
        self.oculta_t = np.isin(T, list(self.ocultas))
        self.oculta_f = np.isin(self.codes[:, 2], list(self.fam_ocultas))
        self.visible = ~self.oculta_t & ~self.oculta_f                                    # filas(), app.js l. 287-288
        # año anterior (decisión #99 (2)): todas las tiendas que vendieron, también las que no están en el pronóstico
        # (las ocultas, cerradas); su venta pasada ya viene en r/rs/rw/rws. Las familias ocultas siguen fuera.
        self.en_aa = ~self.oculta_f
        # unidad que cubre cada serie (app.js l. 143-148)
        universo = np.isin(T, niv['universo'])
        lin_idx = {int(c): j for j, c in enumerate(self.lin_c)}
        nod_idx = {tuple(int(x) for x in c): j for j, c in enumerate(self.nod_c)}
        self.UL = np.full(self.NB, -1, dtype=np.int64)
        self.UN = np.full(self.NB, -1, dtype=np.int64)
        for i in np.nonzero(universo)[0]:
            c = self.codes[i]
            self.UL[i] = lin_idx.get(int(c[1]), -1)
            self.UN[i] = nod_idx.get((int(c[1]), int(c[2]), int(c[3]), int(c[4])), -1)
        self.lin_idx, self.nod_idx = lin_idx, nod_idx
        # solo suma bottom desde una fecha (SOLO_BOTTOM_DESDE): FIN_S = último día de fp en que el modelo de línea / nodo
        # cubre la serie (NIV_FIN, o el día antes de la fecha); los modelos de esa línea quedan en 0 desde la fecha.
        self.solo_bottom = solo_bottom_desde(meta)
        self.FIN_S = np.full(self.NB, self.NIV_FIN, dtype=np.int64)
        nombres_l = list(self.cat['linea'])
        validar_solo_bottom(self.solo_bottom, nombres_l)
        for nombre_l, desde in self.solo_bottom.items():
            c = nombres_l.index(nombre_l)
            f = min(self.NIV_FIN, sum(1 for x in self.fp if x < desde) - 1)
            self.FIN_S[self.codes[:, 1] == c] = f
            LV[self.lin_c == c, f + 1:] = 0
            if len(self.nod_c):
                NV[self.nod_c[:, 0] == c, f + 1:] = 0
        self.solo_suma = {tuple(c) for c in niv.get('solo_suma') or []}
        self.con_bottom = set(niv.get('con_bottom') or [])
        # días de cada mes (app.js l. 273-282)
        self.dias_mes = {k: self._dias(k) for k in self.meses}
        # stock (app.js l. 86-89)
        stk = meta['stk']
        self.stk_d = stk['d']
        self.iSD = {k: j for j, k in enumerate(self.stk_d)}
        self.stk_v = arrays['stk_v'].astype(np.int64)
        self.stk_pos = np.full(self.NB, -1, dtype=np.int64)
        self.stk_pos[np.array(stk['i'], dtype=np.int64)] = np.arange(len(stk['i']))
        self.stk_por_tienda = stk.get('por_tienda') is True
        ntd = len(self.cat['T'])
        self.stk_foto = np.zeros((ntd, len(self.stk_d)), dtype=bool)   # STK.t[tienda] = '1' día con foto
        self.stk_tiene = np.zeros(ntd, dtype=bool)
        for t, f in (stk.get('t') or {}).items():
            if f:
                self.stk_tiene[int(t)] = True
                self.stk_foto[int(t)] = np.frombuffer(f.encode('ascii'), dtype=np.uint8) == 49
        self._cache_series = {}

    def _dias(self, k: str) -> dict:
        y, m = map(int, k.split('-'))
        d0 = dt.date(y, m, 1)
        nd = ((dt.date(y + m // 12, m % 12 + 1, 1)) - d0).days
        fechas = [d0 + dt.timedelta(days=j) for j in range(nd)]
        keys = [f.isoformat() for f in fechas]
        return {
            'fecha': fechas, 'key': keys,
            'cerr': np.array([x[5:] in FERIADOS_CIERRE for x in keys]),
            'ir': np.array([self.iDR[x] if (x <= self.corte and x in self.iDR) else -1 for x in keys], dtype=np.int64),
            'ip': np.array([self.iFP.get(x, -1) for x in keys], dtype=np.int64),
            'ia': np.array([self.iDR.get(fecha_aa(f).isoformat(), -1) for f in fechas], dtype=np.int64),
        }


_lock = threading.Lock()
_estado = {'firma': None, 'almacen': None}


def _firma(ruta: Path):
    st = ruta.stat()
    return (st.st_mtime_ns, st.st_size)


def cargar(carpeta) -> Almacen:
    arrays, meta = formato.leer_version(carpeta)
    return Almacen(arrays, meta)


def obtener() -> Almacen:
    raiz = raiz_publicado()
    ruta = raiz / formato.NOMBRE_VIGENTE
    firma = _firma(ruta)
    if firma != _estado['firma']:
        with _lock:
            if firma != _estado['firma']:
                nombre = formato.leer_vigente(raiz)
                actual = _estado['almacen']
                if actual is None or actual.version != nombre:
                    _estado['almacen'] = cargar(raiz / nombre)
                _estado['firma'] = firma
    return _estado['almacen']


def version_actual() -> str:
    return obtener().version


def reiniciar() -> None:
    """Solo pruebas: olvida la versión cargada."""
    with _lock:
        _estado.update(firma=None, almacen=None)
