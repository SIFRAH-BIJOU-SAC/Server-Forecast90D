"""Configuración de tiendas en datos/app.sqlite: tiendas_config, cierres, cambios_admin (CONTRATO § 4).
SQL solo con parámetros enlazados. Escrituras en una transacción BEGIN IMMEDIATE (un solo escritor a la vez) y, alrededor del
recálculo y la publicación, un candado de archivo (candado.py)."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ESQUEMA = (
    """CREATE TABLE IF NOT EXISTS tiendas_config (
        codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL, apertura TEXT, montos TEXT NOT NULL, espejo TEXT NOT NULL DEFAULT '',
        espejo_criterio TEXT NOT NULL DEFAULT '', departamento TEXT NOT NULL DEFAULT '', provincia TEXT NOT NULL DEFAULT '',
        formato TEXT NOT NULL DEFAULT '', nota TEXT NOT NULL DEFAULT '', estado TEXT NOT NULL DEFAULT 'configurada',
        primera_venta TEXT, actualizado_en TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS cierres (
        codigo TEXT PRIMARY KEY, tienda TEXT NOT NULL DEFAULT '', ultimo_dia TEXT NOT NULL, nota TEXT NOT NULL DEFAULT '',
        actualizado_en TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS cambios_admin (
        id INTEGER PRIMARY KEY AUTOINCREMENT, quien TEXT NOT NULL, cuando TEXT NOT NULL, que TEXT NOT NULL,
        codigo TEXT, antes TEXT, despues TEXT, version TEXT)""",
    # objetivo de la cadena por mes corregido por el admin (plantilla); sin fila = el del tablero base (proy_info.objetivo)
    """CREATE TABLE IF NOT EXISTS objetivos (mes TEXT PRIMARY KEY, objetivo REAL NOT NULL, actualizado_en TEXT NOT NULL)""",
    # venta del DWH que la tarea diaria no pudo cargar (tienda sin configurar o producto sin serie posible): queda registrada
    # para informarla al admin y se incorpora cuando su tienda se configura (incorporada_en = versión que la incorporó)
    """CREATE TABLE IF NOT EXISTS venta_fuera (
        fecha TEXT NOT NULL, tienda_dwh TEXT NOT NULL, linea TEXT NOT NULL, familia TEXT NOT NULL, subfamilia TEXT NOT NULL,
        personalidad TEXT NOT NULL, unidades REAL NOT NULL, soles REAL NOT NULL, motivo TEXT NOT NULL, registrada_en TEXT NOT NULL,
        incorporada_en TEXT, PRIMARY KEY (fecha, tienda_dwh, linea, familia, subfamilia, personalidad))""",
)
CAMPOS = ['codigo', 'nombre', 'apertura', 'montos', 'espejo', 'espejo_criterio', 'departamento', 'provincia', 'formato', 'nota',
          'estado', 'primera_venta', 'codigo_dwh']


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def conectar(ruta: Path) -> sqlite3.Connection:
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(ruta), timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA busy_timeout=30000')
    for s in ESQUEMA:
        con.execute(s)
    # código del DWH de una tienda proyectada (N-xx): su venta real se carga a nombre de la N-xx
    if 'codigo_dwh' not in {r[1] for r in con.execute('PRAGMA table_info(tiendas_config)')}:
        try:
            con.execute("ALTER TABLE tiendas_config ADD COLUMN codigo_dwh TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:                     # otro proceso la agregó a la vez
            pass
    return con


@contextmanager
def transaccion(con):
    con.execute('BEGIN IMMEDIATE')
    try:
        yield con
        con.execute('COMMIT')
    except BaseException:
        con.execute('ROLLBACK')
        raise


def _fila(r):
    d = dict(r)
    d['montos'] = json.loads(d['montos'])
    return d


def leer_tiendas(con):
    return [_fila(r) for r in con.execute('SELECT * FROM tiendas_config ORDER BY codigo')]


def leer_tienda(con, codigo):
    r = con.execute('SELECT * FROM tiendas_config WHERE codigo = ?', (codigo,)).fetchone()
    return _fila(r) if r else None


def leer_cierres(con):
    return [dict(r) for r in con.execute('SELECT codigo, tienda, ultimo_dia, nota FROM cierres ORDER BY codigo')]


def guardar_tienda(con, t: dict):
    v = {c: t.get(c) for c in CAMPOS}
    v['montos'] = json.dumps(t.get('montos') or {}, sort_keys=True)
    for c in ['espejo', 'espejo_criterio', 'departamento', 'provincia', 'formato', 'nota', 'codigo_dwh']:
        v[c] = v[c] or ''
    v['estado'] = v['estado'] or 'configurada'
    con.execute('INSERT INTO tiendas_config (codigo, nombre, apertura, montos, espejo, espejo_criterio, departamento, provincia, '
                'formato, nota, estado, primera_venta, codigo_dwh, actualizado_en) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) '
                'ON CONFLICT(codigo) DO UPDATE SET nombre=excluded.nombre, apertura=excluded.apertura, montos=excluded.montos, '
                'espejo=excluded.espejo, espejo_criterio=excluded.espejo_criterio, departamento=excluded.departamento, '
                'provincia=excluded.provincia, formato=excluded.formato, nota=excluded.nota, estado=excluded.estado, '
                'primera_venta=excluded.primera_venta, codigo_dwh=excluded.codigo_dwh, actualizado_en=excluded.actualizado_en',
                (*[v[c] for c in CAMPOS], ahora()))


def borrar_tienda(con, codigo):
    con.execute('DELETE FROM tiendas_config WHERE codigo = ?', (codigo,))


def mapa_dwh(con) -> dict:
    """{código del DWH: código de la tienda proyectada} de las tiendas con código del DWH asignado."""
    return {r['codigo_dwh']: r['codigo'] for r in con.execute("SELECT codigo, codigo_dwh FROM tiendas_config WHERE codigo_dwh <> ''")}


def leer_objetivos(con) -> dict:
    return {r['mes']: float(r['objetivo']) for r in con.execute('SELECT mes, objetivo FROM objetivos')}


def guardar_objetivo(con, mes, objetivo):
    con.execute('INSERT INTO objetivos (mes, objetivo, actualizado_en) VALUES (?,?,?) ON CONFLICT(mes) DO UPDATE SET '
                'objetivo=excluded.objetivo, actualizado_en=excluded.actualizado_en', (mes, float(objetivo), ahora()))


def guardar_venta_fuera(con, filas):
    """filas: [(fecha, tienda_dwh, linea, familia, subfamilia, personalidad, unidades, soles, motivo)]. Idempotente por clave."""
    t = ahora()
    con.executemany('INSERT INTO venta_fuera (fecha, tienda_dwh, linea, familia, subfamilia, personalidad, unidades, soles, motivo, '
                    'registrada_en, incorporada_en) VALUES (?,?,?,?,?,?,?,?,?,?,NULL) ON CONFLICT(fecha, tienda_dwh, linea, familia, '
                    'subfamilia, personalidad) DO UPDATE SET unidades=excluded.unidades, soles=excluded.soles, motivo=excluded.motivo, '
                    'registrada_en=excluded.registrada_en, incorporada_en=NULL', [(*f, t) for f in filas])


def leer_venta_fuera(con, pendiente=True):
    q = 'SELECT * FROM venta_fuera' + (' WHERE incorporada_en IS NULL' if pendiente else '') + ' ORDER BY fecha, tienda_dwh'
    return [dict(r) for r in con.execute(q)]


def marcar_incorporada(con, claves, version):
    con.executemany('UPDATE venta_fuera SET incorporada_en = ? WHERE fecha = ? AND tienda_dwh = ? AND linea = ? AND familia = ? '
                    'AND subfamilia = ? AND personalidad = ?', [(version, *k) for k in claves])


def guardar_cierre(con, c: dict):
    con.execute('INSERT INTO cierres (codigo, tienda, ultimo_dia, nota, actualizado_en) VALUES (?,?,?,?,?) '
                'ON CONFLICT(codigo) DO UPDATE SET tienda=excluded.tienda, ultimo_dia=excluded.ultimo_dia, nota=excluded.nota, '
                'actualizado_en=excluded.actualizado_en',
                (c['codigo'], c.get('tienda', ''), c['ultimo_dia'], c.get('nota', ''), ahora()))


def registrar_cambio(con, quien, que, codigo, antes, despues, version=None):
    con.execute('INSERT INTO cambios_admin (quien, cuando, que, codigo, antes, despues, version) VALUES (?,?,?,?,?,?,?)',
                (quien, ahora(), que, codigo, json.dumps(antes, ensure_ascii=False, default=str),
                 json.dumps(despues, ensure_ascii=False, default=str), version))


def leer_cambios(con, limite=500):
    filas = con.execute('SELECT id, quien, cuando, que, codigo, antes, despues, version FROM cambios_admin ORDER BY id DESC LIMIT ?',
                        (int(limite),))
    return [{**dict(r), 'antes': json.loads(r['antes'] or 'null'), 'despues': json.loads(r['despues'] or 'null')} for r in filas]


def cargar_si_vacia(con, tiendas, cierres, quien='carga inicial'):
    """Carga inicial (una sola vez): si tiendas_config está vacía, guarda las tiendas y los cierres de los CSV."""
    with transaccion(con):
        if con.execute('SELECT COUNT(*) FROM tiendas_config').fetchone()[0]:
            return False
        for t in tiendas:
            guardar_tienda(con, t)
        for c in cierres:
            guardar_cierre(con, c)
        registrar_cambio(con, quien, 'carga inicial', None, None, {'tiendas': len(tiendas), 'cierres': len(cierres)})
    return True
