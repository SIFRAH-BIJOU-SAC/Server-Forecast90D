"""Lectura de datos/base/ (lo que dejó jobs/extraer_base.py). Solo lectura; se carga una vez por proceso."""
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

NODO = ['linea', 'familia', 'subfamilia', 'personalidad']
LLAVE = ['tienda', *NODO]


def cod_tienda(etiqueta: str) -> str:
    c = str(etiqueta).split(' · ')[0].strip()
    return str(int(c)) if c.isdigit() else c.upper()


def norm_codigo(c) -> str:
    """'066' → '66' · 'n06' → 'N06' (como leer_cierres_tiendas y presupuesto de la celda 3d)."""
    c = str(c).strip()
    return str(int(c)) if c.isdigit() else c.upper()


@dataclass
class Base:
    meta: dict
    a: dict                                  # arreglos del npz
    modelo_proy: pd.DataFrame                # tienda, linea…, fecha, p10 (modelo de Bisutería fuera del modelo bottom)
    propia_extra: dict = field(default_factory=dict)   # {tienda: {fecha: [{linea…, u}]}}: días de la forma «propia» sin D.dr
    series: pd.MultiIndex = field(init=False)
    fp: pd.DatetimeIndex = field(init=False)
    forma: np.ndarray = field(init=False)    # p ×10 vigente (D.p) con los cierres de la base: forma de los espejos (#99)

    def __post_init__(self):
        cat = self.meta['cat']
        c = self.a['codes']
        self.series = pd.MultiIndex.from_arrays([[cod_tienda(cat['T'][k]) for k in c[:, 0]],
                                                 *[np.array(cat[x], dtype=object)[c[:, k]] for k, x in enumerate(NODO, 1)]],
                                                names=LLAVE)
        self.fp = pd.DatetimeIndex(self.meta['fp'])
        self.tienda_serie = np.asarray(self.series.get_level_values('tienda'))
        # #99 (1): la proyectada copia la forma diaria completa del pronóstico vigente de su espejo (D.p de la base, con el
        # modelo nuevo de Bisutería desde el 10-12). Espejo con cierre en la base (66, 95): 0 desde el día siguiente a su último
        # día, como la forma anterior (pronostico_niveles_antes_bisuteria_20261210.html, que ya traía esos días en 0).
        # forma_fila/forma_p (forma previa a Bisutería) quedan en la base sin uso.
        self.forma = self.a['p'].copy()
        fp = self.fp.to_numpy()
        for cie in self.meta.get('cierres_tienda') or []:
            f = self.tienda_serie == cod_tienda(cie['cod'])
            self.forma[np.ix_(f, fp > np.datetime64(pd.Timestamp(cie['ultimo'])))] = 0
        fam_ocultas = set(self.meta.get('fam_ocultas', []))
        self.oculta_fam = np.isin(c[:, 2], list(fam_ocultas))
        r = self.meta['reparto']
        self.hasta = pd.Timestamp(r['hasta'])
        self.corte = pd.Timestamp(r['corte'])
        self.meses = [m['k'] for m in self.meta['meses']]
        self.con_modelo = set(r['con_modelo'])
        self.dim = pd.DataFrame(r['dim_tienda'])
        # PPU por nodo (D.ppu es el PPU del nodo de la cadena: igual en todas las tiendas)
        nodos = self.series.droplevel('tienda')
        self.ppu_nodo = pd.Series(self.a['ppu'], index=nodos).groupby(level=list(range(4))).first()


def cargar_base(carpeta: Path) -> Base:
    carpeta = Path(carpeta)
    meta = json.loads((carpeta / 'meta.json').read_text(encoding='utf-8'))
    with np.load(carpeta / 'pronostico_base.npz') as z:
        a = {k: z[k] for k in z.files}
    mp = pd.read_parquet(carpeta / 'modelo_proyectadas.parquet')
    mp['fecha'] = pd.to_datetime(mp.fecha)
    extra = carpeta / 'propia_extra.json'                     # jobs/extraer_propia_extra.py (opcional)
    pe = json.loads(extra.read_text(encoding='utf-8'))['tiendas'] if extra.is_file() else {}
    return Base(meta, a, mp, pe)
