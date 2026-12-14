"""Configuración inicial de tiendas desde los CSV del tablero (presupuesto_tiendas.csv, objetivo_cadena.csv,
cierres_tiendas.csv), con la misma lectura que la celda 3d (L54-63) y leer_cierres_tiendas (3d L22-41).
El espejo que el tablero base eligió solo (D.proy) se guarda como el de la tienda, con su criterio, para que el motor
reproduzca el tablero (la elección automática del cuaderno usa datos que el HTML no trae)."""
import csv
import io
from pathlib import Path

import pandas as pd

from .base import norm_codigo


def leer_presupuesto(ruta: Path, meses):
    texto = Path(ruta).read_text(encoding='utf-8-sig')
    filas = list(csv.DictReader(io.StringIO(texto)))
    out = []
    for f in filas:
        cod = norm_codigo(f['codigo'])
        plan = pd.to_datetime(f['apertura'], dayfirst=True, errors='coerce')        # 'APERTURADO' → sin fecha (3d L164)
        montos = {}
        for m in meses:
            v = pd.to_numeric(str(f.get(m, '')).replace(',', '').strip(), errors='coerce')   # 3d L61: vacío → 0
            montos[m] = 0.0 if pd.isna(v) else float(v)
        out.append({'codigo': cod, 'nombre': f['tienda'].strip(), 'apertura': None if pd.isna(plan) else f'{plan:%Y-%m-%d}',
                    'montos': montos, 'espejo': str(f.get('espejo', '')).strip(), 'espejo_criterio': '',
                    'departamento': f.get('departamento', '').strip(), 'provincia': f.get('provincia', '').strip(),
                    'formato': f.get('formato', '').strip(), 'nota': f.get('nota', '').strip(), 'estado': 'configurada'})
    cods = [x['codigo'] for x in out]
    assert len(set(cods)) == len(cods), 'códigos repetidos en el presupuesto'
    return out


def leer_objetivo(ruta: Path) -> dict:
    o = pd.read_csv(ruta, dtype={'mes': str})
    return {r.mes: float(r.objetivo) for r in o.itertuples()}


def leer_cierres(ruta: Path):
    if not Path(ruta).exists():
        return []
    c = pd.read_csv(ruta, dtype=str, keep_default_na=False, encoding='utf-8-sig')
    out = []
    for r in c.itertuples():
        if not r.codigo.strip():
            continue
        ultimo = pd.to_datetime(r.ultimo_dia.strip(), format='%Y-%m-%d')
        out.append({'codigo': norm_codigo(r.codigo), 'tienda': r.tienda.strip(), 'ultimo_dia': f'{ultimo:%Y-%m-%d}',
                    'nota': getattr(r, 'nota', '').strip()})
    return out


def con_espejos_de_la_base(config, meta):
    """Pone en cada tienda proyectada el espejo que usó el tablero base (D.proy), si la columna espejo venía vacía."""
    proy = {i['cod']: i for i in meta['proy']}
    for c in config:
        i = proy.get(c['codigo'])
        if i and i.get('fuente') == 'proyectada' and not c['espejo']:
            c['espejo'] = i['espejo']
            c['espejo_criterio'] = i['criterio'].split(' · Bisutería')[0]
        elif c['espejo']:
            c['espejo_criterio'] = 'elegida a mano'
    return config


def con_nombres_del_catalogo(config, meta):
    """Nombre de cada tienda = el del catálogo de tiendas (D.cat.T), una sola fuente; el del presupuesto solo si la tienda no
    está en el catálogo. Ej.: 107 «OPEN PLAZA HUANUCO» (presupuesto) → «MALL PLAZA HUANUCO» (catálogo)."""
    cat = {norm_codigo(e.split(' · ')[0]): e.split(' · ', 1)[1].strip() for e in meta['cat']['T'] if ' · ' in e}
    for c in config:
        c['nombre'] = cat.get(c['codigo']) or c['nombre']
    return config
