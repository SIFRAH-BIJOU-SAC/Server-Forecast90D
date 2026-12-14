"""Servicio del admin: lee la configuración, aplica cambios y publica, todo bajo un candado de archivo (dos admins a la vez
no se pisan: el segundo espera, lee lo que dejó el primero y recién aplica lo suyo)."""
import os
import threading

from . import config as cfgdb
from .base import cargar_base
from .candado import candado
from .motor import elegibles_espejo
from .publicar import armar_version, publicar_version, ruta_candado
from .rutas import carpeta_base, carpeta_publicado, ruta_sqlite

_base = None
_lock = threading.Lock()


_firma = None


def _firma_base():
    """Fecha y tamaño de los archivos de la base: si jobs/cargar_pronostico_linea.py la cambia, el proceso la vuelve a leer
    (sin esto, un recálculo del admin publicaría con la base vieja que tiene en memoria)."""
    c = carpeta_base()
    out = []
    for n in ('meta.json', 'pronostico_base.npz', 'modelo_proyectadas.parquet', 'propia_extra.json'):
        try:
            s = (c / n).stat()
            out.append((n, s.st_mtime_ns, s.st_size))
        except FileNotFoundError:
            out.append((n, None, None))
    return tuple(out)


def base():
    global _base, _firma
    with _lock:
        f = _firma_base()
        if _base is None or f != _firma:
            _base = cargar_base(carpeta_base())
            _firma = f
        return _base


def reiniciar():
    global _base, _firma
    _base = None
    _firma = None


def conexion():
    return cfgdb.conectar(ruta_sqlite())


def elegibles():
    return set(elegibles_espejo(base()).index)


def borrar_cierre(con, codigo):
    con.execute('DELETE FROM cierres WHERE codigo = ?', (codigo,))


def aplicar(cambios, quien):
    """cambios: [{'codigo','que','antes','despues', 'tienda'?, 'cierre'?}]. Guarda, recalcula y publica; si el recálculo
    falla, no queda nada guardado (la transacción se deshace). Sale: versión nueva."""
    b = base()
    raiz = carpeta_publicado()
    with candado(ruta_candado(raiz)):
        con = conexion()
        try:
            con.execute('BEGIN IMMEDIATE')
            try:
                for c in cambios:
                    if c.get('tienda') is not None:
                        t = c['tienda']
                        if t.get('codigo_dwh'):                 # el código del DWH deja de ser una «nueva detectada»
                            r = cfgdb.leer_tienda(con, t['codigo_dwh'])
                            if r and r['estado'] == 'nueva' and r['codigo'] != t['codigo']:
                                cfgdb.borrar_tienda(con, r['codigo'])
                        cfgdb.guardar_tienda(con, t)
                    if c['que'] == 'cierre':
                        if c.get('cierre'):
                            cfgdb.guardar_cierre(con, c['cierre'])
                        else:
                            borrar_cierre(con, c['codigo'])
                    if c['que'] == 'objetivo':
                        cfgdb.guardar_objetivo(con, c['mes'], c['despues'])
                tiendas, cierres = cfgdb.leer_tiendas(con), cfgdb.leer_cierres(con)
                arrays, meta, _ = armar_version(b, tiendas, cierres, raiz, os.environ.get('APP_ULTIMO_PRONOSTICO'),
                                                cfgdb.leer_objetivos(con))
                version = publicar_version(arrays, meta, raiz)
                for c in cambios:
                    if c['que'] == 'objetivo':
                        antes, despues = {'mes': c['mes'], 'objetivo': c['antes']}, {'mes': c['mes'], 'objetivo': c['despues']}
                    else:
                        antes, despues = c.get('antes'), c.get('despues')
                    cfgdb.registrar_cambio(con, quien, c['que'], c['codigo'], antes, despues, version)
                con.execute('COMMIT')
            except BaseException:
                con.execute('ROLLBACK')
                raise
        finally:
            con.close()
    return version
