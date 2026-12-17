"""Formato de una versión publicada: `datos/publicado/<version>/` (lo fija DATOS; lo escribe REPARTO, lo lee el almacén).

Una versión es una carpeta inmutable con:

| Archivo | Forma | Tipo | Qué es (mismo significado que el objeto `D` del HTML del tablero) |
|---|---|---|---|
| `p.npy` | NB × H | int32 | Pronóstico final por serie y día de `fp`, en **unidades × 10 redondeadas** (como `D.p`), con reparto y cierres ya aplicados y **sin** el promedio del 04-11 (PROMEDIAR lo aplica el almacén al cargar, como el JS) |
| `r.npy` | NB × NR | int32 | Venta real en unidades por serie y día de `dr` (`D.r`) |
| `rs.npy` | NB × NR | float64 | Venta real en soles, monto registrado (`D.rs`) |
| `rf.npy` / `rfs.npy` | NB × NR | int32 / float64 | Par opcional de TK-FACTURA en unidades y soles por serie y día de `dr` |
| `rw.npy` / `rws.npy` | NB × NWR | int32 / float64 | Real semanal u / S/ por serie y semana de `wk[:nwr]` (`D.rw`, `D.rws`) |
| `codes.npy` | NB × 5 | int32 | Índices en `cat` de tienda, línea, familia, subfamilia, personalidad (`D.codes`) |
| `ppu.npy` | NB | float64 | Precio promedio por unidad de la serie (`D.ppu`) |
| `niv_lineas_v.npy` | L × H | int32 | Modelos de línea, unidades × 10 (`D.niv.lineas[j].v`) |
| `niv_nodos_v.npy` | N × H | int32 | Modelos por nodo (medium), unidades × 10 (`D.niv.nodos[j].v`) |
| `stk_v.npy` | NS × NSD | int32 | Stock por serie con foto y día de `stk.d` (`D.stk.v`); NS = len(`stk.i`) |
| `meta.json` | — | JSON | Todo lo demás (ver `CLAVES_META`) |
| `MANIFIESTO.json` | — | JSON | MD5 y forma de cada archivo; lo escribe `escribir_version` y lo valida `leer_version` |

`meta.json` lleva las claves de `D` (mismo contenido): `corte`, `fp`, `dr`, `wk`, `nwr`, `fpw`, `cd0`, `meses`, `cat`, `ev`,
`proy`, `proy_info`, `cierres_tienda`, `ocultas`, `fam_ocultas`, `tiendas`, `entrena_hasta`, `stk` (sin `v`: `d`, `i`, `t`,
`por_tienda`), `niv` (sin los `v`: `universo`, `hasta`, `solo_suma`, `con_bottom`, `lineas`/`nodos` con `c`, `ppu`, `txt`),
y además: `formato` (= FORMATO), `version` (nombre de la carpeta), `actualizado_en` (ISO, hora de publicación),
`venta_hasta` (último día con real; por defecto `corte`) y `ultimo_pronostico` (fecha de control, ISO o null).

Escribir: `escribir_version(carpeta, arrays, meta)` escribe en `<carpeta>.tmp-<pid>` y renombra (atómico en el mismo disco);
falla si `carpeta` ya existe. Después, `fijar_vigente(raiz_publicado, nombre)` reemplaza `publicado/VERSION` de forma atómica.
Leer: `leer_version(carpeta)` → (arrays, meta), con validación de formas y MD5.
"""
import hashlib
import json
import os
from pathlib import Path

import numpy as np

FORMATO = 1

# nombre → (tipo, forma simbólica). Símbolos: NB series, H días de pronóstico, NR días de real, NWR semanas de real,
# L modelos de línea, N nodos, NS series con stock, NSD días de stock.
ARRAYS = {
    'p': (np.int32, ('NB', 'H')),
    'r': (np.int32, ('NB', 'NR')),
    'rs': (np.float64, ('NB', 'NR')),
    'rw': (np.int32, ('NB', 'NWR')),
    'rws': (np.float64, ('NB', 'NWR')),
    'codes': (np.int32, ('NB', 5)),
    'ppu': (np.float64, ('NB',)),
    'niv_lineas_v': (np.int32, ('L', 'H')),
    'niv_nodos_v': (np.int32, ('N', 'H')),
    'stk_v': (np.int32, ('NS', 'NSD')),
}
CLAVES_META = ('corte', 'fp', 'dr', 'wk', 'nwr', 'fpw', 'cd0', 'meses', 'cat', 'ev', 'proy', 'proy_info',
               'cierres_tienda', 'ocultas', 'fam_ocultas', 'tiendas', 'entrena_hasta', 'stk', 'niv')
NOMBRE_VIGENTE = 'VERSION'


def _dimensiones(meta: dict, arrays: dict) -> dict:
    return {'NB': arrays['codes'].shape[0], 'H': len(meta['fp']), 'NR': len(meta['dr']), 'NWR': int(meta['nwr']),
            'L': len(meta['niv']['lineas']), 'N': len(meta['niv']['nodos']), 'NS': len(meta['stk']['i']),
            'NSD': len(meta['stk']['d'])}


FACTURA = {'rf': ARRAYS['r'], 'rfs': ARRAYS['rs']}


def _esquema(con_factura):
    return {**ARRAYS, **FACTURA} if con_factura else ARRAYS


def validar(arrays: dict, meta: dict) -> None:
    """ValueError si falta algo o una forma no cuadra con meta."""
    esquema = _esquema(FACTURA.keys() & arrays.keys())
    faltan = [k for k in esquema if k not in arrays] + [k for k in CLAVES_META if k not in meta]
    if faltan:
        raise ValueError(f'faltan: {faltan}')
    dim = _dimensiones(meta, arrays)
    for nombre, (_, forma) in esquema.items():
        esperada = tuple(dim[s] if isinstance(s, str) else s for s in forma)
        if arrays[nombre].shape != esperada:
            raise ValueError(f'{nombre}: forma {arrays[nombre].shape}, se esperaba {esperada}')
    if len(meta['fpw']) != dim['H'] or len(meta['wk']) < dim['NWR']:
        raise ValueError('fpw o wk no cuadran')
    if any('v' in u for u in meta['niv']['lineas'] + meta['niv']['nodos']) or 'v' in meta['stk']:
        raise ValueError('los v de niv y stk van en los .npy, no en meta.json')


def _md5(ruta: Path) -> str:
    h = hashlib.md5()
    with open(ruta, 'rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest().upper()


def escribir_version(carpeta, arrays: dict, meta: dict) -> Path:
    """Escribe la versión en `carpeta` (no debe existir). arrays: nombre → array (se convierte al tipo de ARRAYS)."""
    carpeta = Path(carpeta)
    if carpeta.exists():
        raise FileExistsError(str(carpeta))
    esquema = _esquema(FACTURA.keys() & arrays.keys())
    arrays = {k: np.ascontiguousarray(np.asarray(arrays[k], dtype=tipo)) for k, (tipo, _) in esquema.items() if k in arrays}
    meta = dict(meta, formato=FORMATO, version=carpeta.name)
    meta.setdefault('venta_hasta', meta.get('corte'))
    meta.setdefault('ultimo_pronostico', None)
    validar(arrays, meta)
    tmp = carpeta.with_name(f'{carpeta.name}.tmp-{os.getpid()}')
    tmp.mkdir(parents=True)
    manifiesto = {}
    for nombre, a in arrays.items():
        ruta = tmp / f'{nombre}.npy'
        np.save(ruta, a, allow_pickle=False)
        manifiesto[ruta.name] = {'md5': _md5(ruta), 'forma': list(a.shape)}
    ruta = tmp / 'meta.json'
    ruta.write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
    manifiesto['meta.json'] = {'md5': _md5(ruta)}
    (tmp / 'MANIFIESTO.json').write_text(json.dumps(manifiesto, indent=1), encoding='utf-8')
    os.replace(tmp, carpeta)
    return carpeta


def leer_version(carpeta, verificar_md5: bool = True):
    """Sale: (arrays, meta). ValueError si el manifiesto, el MD5 o las formas no cuadran."""
    carpeta = Path(carpeta)
    manifiesto = json.loads((carpeta / 'MANIFIESTO.json').read_text(encoding='utf-8'))
    if verificar_md5:
        for archivo, info in manifiesto.items():
            if _md5(carpeta / archivo) != info['md5']:
                raise ValueError(f'MD5 distinto en {archivo}')
    meta = json.loads((carpeta / 'meta.json').read_text(encoding='utf-8'))
    if meta.get('formato') != FORMATO:
        raise ValueError(f"formato {meta.get('formato')} no soportado")
    esquema = _esquema(any(f'{k}.npy' in manifiesto for k in FACTURA))
    if any(f'{k}.npy' not in manifiesto for k in esquema):
        raise ValueError('MANIFIESTO incompleto')
    arrays = {k: np.load(carpeta / f'{k}.npy', allow_pickle=False) for k in esquema}
    validar(arrays, meta)
    return arrays, meta


def fijar_vigente(raiz_publicado, nombre: str) -> None:
    """Escribe `raiz_publicado/VERSION` = nombre de forma atómica (la carpeta debe existir)."""
    raiz = Path(raiz_publicado)
    if not (raiz / nombre / 'MANIFIESTO.json').is_file():
        raise FileNotFoundError(str(raiz / nombre))
    tmp = raiz / f'{NOMBRE_VIGENTE}.tmp-{os.getpid()}'
    tmp.write_text(nombre, encoding='utf-8')
    os.replace(tmp, raiz / NOMBRE_VIGENTE)


def leer_vigente(raiz_publicado) -> str:
    return (Path(raiz_publicado) / NOMBRE_VIGENTE).read_text(encoding='utf-8').strip()


def desde_D(D: dict) -> tuple:
    """Convierte el objeto `D` del HTML (listas planas) en (arrays, meta) de este formato."""
    nb, h, nr, nwr = D['nb'], len(D['fp']), len(D['dr']), D['nwr']
    rs = D.get('rs')
    if not (isinstance(rs, list) and len(rs) == nb * nr and len(D.get('rws') or []) == nb * nwr):
        raise ValueError('D sin rs/rws completos')   # el JS caería a u × PPU (línea REAL_SOLES); aquí no se publica así
    stk = D.get('stk') or {'d': [], 'i': [], 'v': [], 't': {}, 'por_tienda': False}
    arrays = {
        'p': np.array(D['p']).reshape(nb, h), 'r': np.array(D['r']).reshape(nb, nr),
        'rs': np.array(rs, dtype=np.float64).reshape(nb, nr), 'rw': np.array(D['rw']).reshape(nb, nwr),
        'rws': np.array(D['rws'], dtype=np.float64).reshape(nb, nwr), 'codes': np.array(D['codes']).reshape(nb, 5),
        'ppu': np.array(D['ppu'], dtype=np.float64),
        'niv_lineas_v': np.array([u['v'] for u in D['niv']['lineas']]).reshape(-1, h),
        'niv_nodos_v': np.array([u['v'] for u in D['niv']['nodos']]).reshape(-1, h),
        'stk_v': np.array(stk['v']).reshape(len(stk['i']), len(stk['d'])),
    }
    niv = {k: v for k, v in D['niv'].items() if k not in ('lineas', 'nodos')}
    niv['lineas'] = [{k: v for k, v in u.items() if k != 'v'} for u in D['niv']['lineas']]
    niv['nodos'] = [{k: v for k, v in u.items() if k != 'v'} for u in D['niv']['nodos']]
    meta = {k: D.get(k) for k in CLAVES_META if k not in ('niv', 'stk')}
    meta.update(niv=niv, stk={k: v for k, v in stk.items() if k != 'v'})
    meta['tiendas'] = meta['tiendas'] or []
    meta['proy'] = meta['proy'] or []
    meta['cierres_tienda'] = meta['cierres_tienda'] or []
    return arrays, meta
