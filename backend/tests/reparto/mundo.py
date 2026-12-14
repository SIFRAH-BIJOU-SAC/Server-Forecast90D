"""Mundo sintético minúsculo (R8): 1 línea, 2 nodos, 2 tiendas espejo (10, 20) y 1 proyectada (N01), 14 días.
Espejo 10: nodo A 1.0 u/día (PPU 10) y nodo B 0.5 u/día (PPU 20) → 20 S/ por día. Espejo 20: A 2.0 u/día, B 0 → 20 S/ por día."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

FP = list(pd.date_range('2026-12-10', '2026-12-19')) + list(pd.date_range('2027-01-01', '2027-01-04'))
H = len(FP)
CAT = {'T': ['010 · ESPEJO DIEZ', '020 · ESPEJO VEINTE', 'N01 · NUEVA UNO'], 'linea': ['L1'], 'familia': ['F1', 'F2', 'COLLAR'],
       'subfamilia': ['S'], 'personalidad': ['P']}
# filas: (tienda, familia) → A = F1, B = F2
CODES = np.array([[0, 0, 0, 0, 0], [0, 0, 1, 0, 0], [1, 0, 0, 0, 0], [1, 0, 1, 0, 0], [2, 0, 0, 0, 0], [2, 0, 1, 0, 0]], dtype=np.int32)
PPU = np.array([10.0, 20.0, 10.0, 20.0, 10.0, 20.0])
DR = list(pd.date_range('2025-12-10', '2025-12-19')) + list(pd.date_range('2026-12-01', '2026-12-12'))
WK = [f"{d:%d}-{['ene','feb','mar','abr','may','jun','jul','ago','set','oct','nov','dic'][d.month - 1]}-{d:%y}"
      for d in pd.date_range('2025-12-08', '2027-01-04', freq='W-MON')]


def crear(carpeta: Path, modelo_proy=None, hasta='2026-12-12', forma_fila=None, forma_p=None, cierres_tienda=(), proy=()):
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    P = np.zeros((6, H), dtype=np.int32)
    P[0], P[1], P[2], P[3] = 10, 5, 20, 0                 # tiendas del modelo (×10)
    P[4], P[5] = 999, 999                                # proyectada en la base: el motor la rehace
    nr = len(DR)
    nwr = int(np.searchsorted(pd.DatetimeIndex(pd.date_range('2025-12-08', '2027-01-04', freq='W-MON')), pd.Timestamp(hasta), 'right') - 1)
    stk_d = [f'{d:%Y-%m-%d}' for d in pd.date_range('2026-12-01', '2026-12-12')]
    a = dict(codes=CODES, p=P, ppu=PPU, r=np.ones((6, nr), dtype=np.int32), rs=np.full((6, nr), 10, dtype=np.int64),
             rw=np.ones((6, nwr), dtype=np.int32), rws=np.full((6, nwr), 7, dtype=np.int64),
             ici=np.zeros(0, dtype=np.int32), ics=np.zeros(0, dtype=np.int32),
             stk_i=np.array([0], dtype=np.int32), stk_v=np.full((1, len(stk_d)), 3, dtype=np.int32),
             forma_fila=np.zeros(0, dtype=np.int32) if forma_fila is None else np.asarray(forma_fila, dtype=np.int32),
             forma_p=np.zeros((0, H), dtype=np.int32) if forma_p is None else np.asarray(forma_p, dtype=np.int32))
    np.savez_compressed(carpeta / 'pronostico_base.npz', **a)
    mp = modelo_proy if modelo_proy is not None else pd.DataFrame(columns=['tienda', 'linea', 'familia', 'subfamilia', 'personalidad', 'fecha', 'p10'])
    mp.to_parquet(carpeta / 'modelo_proyectadas.parquet', index=False)
    dim = [{'Codigo_Tienda': c, 'Nombre_Tienda': n, 'Grupo_Tienda': 'C.COMERCIAL', 'Fecha_Apertura': '2020-01-01', 'Fecha_Cierre': None,
            'Metros_Venta': 100, 'Latitud': -12.0 - c / 1000, 'Longitud': -77.0, 'Region_Prov': 'LIMA', 'Departamento': 'LIMA',
            'Provincia': 'LIMA'} for c, n in [(10, 'SIFRAH ESPEJO DIEZ'), (20, 'SIFRAH ESPEJO VEINTE')]]
    meta = {'corte': hasta, 'fp': [f'{d:%Y-%m-%d}' for d in FP], 'dr': [f'{d:%Y-%m-%d}' for d in DR], 'wk': WK, 'nwr': nwr,
            'fpw': [0] * H, 'cd0': '2026-08-01', 'meses': [{'k': '2026-12', 't': 'dic-2026'}, {'k': '2027-01', 't': 'ene-2027'}],
            'cat': CAT, 'ev': {}, 'proy': list(proy), 'proy_info': {'objetivo': {'2026-12': 5000.0, '2027-01': 3000.0}},
            'cierres_tienda': list(cierres_tienda),'ocultas': [], 'fam_ocultas': [2], 'tiendas': [], 'entrena_hasta': '2026-09-30',
            'stk': {'d': stk_d, 't': {'0': '1' * len(stk_d)}, 'por_tienda': True},
            'niv': {'universo': [0, 1], 'lineas': [{'c': 0, 'v': [30 + 20] * H, 'ppu': 12.0, 'txt': 'x'}],
                    'nodos': [{'c': [0, 0, 0, 0], 'v': [30] * H, 'ppu': 10.0, 'txt': 'x'}], 'solo_suma': [], 'con_bottom': [], 'hasta': 9},
            'reparto': {'BASE_PROYECCION': 'presupuesto', 'ESPEJO_MIN_MESES': 12, 'MESES_SIN_REESCALAR': [], 'INICIO_PRON': '2026-10-01',
                        'FAMILIAS_OCULTAS': ['COLLAR'],
                        'modelo_bisuteria': {'linea': 'L1', 'desde': '2026-12-18', 'factor': 1.0, 'ventana_factor': ['2026-12-18', '2026-12-18']},
                        'hasta': hasta, 'corte': hasta, 'con_modelo': ['10', '20'], 'proyectadas_base': ['N01'], 'primera_venta': {},
                        'dim_tienda': dim}}
    (carpeta / 'meta.json').write_text(json.dumps(meta), encoding='utf-8')
    return carpeta


def tienda(**k):
    t = {'codigo': 'N01', 'nombre': 'NUEVA UNO', 'apertura': '2026-12-15', 'montos': {'2026-12': 1000.0, '2027-01': 400.0},
         'espejo': '10', 'estado': 'configurada'}
    t.update(k)
    return t
