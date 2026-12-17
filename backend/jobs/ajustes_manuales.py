"""Gestiona ajustes persistentes del pronóstico sin editar las series de la base."""
import argparse
import hashlib
import json
import math
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.reparto import config, motor
from app.reparto.base import cargar_base, cod_tienda, norm_codigo
from app.reparto.candado import candado
from app.reparto.publicar import armar_version, publicar_version, ruta_candado
from app.reparto.rutas import carpeta_datos


def seleccion(valores, normalizar, validos, campo=None):
    if not valores:
        return None
    lista = sorted({normalizar(x.strip()) for v in valores for x in v.split(',')})
    faltan = set(lista) - set(validos)
    if faltan:
        mensaje = f'{campo} fuera del catálogo' if campo else 'Fuera del catálogo'
        raise ValueError(f'{mensaje}: {sorted(faltan)}')
    return lista


def nueva_regla(a, base, tiendas):
    if not (a.desde and a.hasta and a.motivo and a.motivo.strip() and a.factor is not None):
        raise ValueError('Indique --desde, --hasta, --motivo y --factor')
    if not math.isfinite(a.factor) or a.factor < 0:
        raise ValueError('Factor negativo o no finito')
    desde, hasta = date.fromisoformat(a.desde), date.fromisoformat(a.hasta)
    if not base.fp[0].date() <= desde <= hasta <= base.fp[-1].date():
        raise ValueError('Fechas invertidas o fuera del horizonte')
    cat = base.meta['cat']
    codigos = {cod_tienda(t) for t in cat['T']} | {norm_codigo(t['codigo']) for t in tiendas}
    regla = dict(tiendas=seleccion(a.tiendas, norm_codigo, codigos),
                 lineas=seleccion(a.lineas, str.upper, cat['linea']),
                 desde=desde.isoformat(), hasta=hasta.isoformat(), factor=a.factor or 0.0)
    # Omitir la clave conserva el ID de las reglas anteriores.
    if a.familias:
        familias = seleccion(a.familias, str.upper, cat['familia'], 'Familias')
        if regla['lineas']:
            lineas = [cat['linea'].index(l) for l in regla['lineas']]
            codes = base.a['codes']
            presentes = np.unique(codes[np.isin(codes[:, 1], lineas), 2])
            faltan = set(familias) - {cat['familia'][i] for i in presentes}
            if faltan:
                raise ValueError(f"Familias ausentes en las líneas {regla['lineas']}: {sorted(faltan)}")
        regla['familias'] = familias
    clave = hashlib.sha256(json.dumps(regla, sort_keys=True).encode()).hexdigest()[:16]
    return dict(id=clave, **regla, motivo=a.motivo.strip())


def resumen(p, cat, ocultas, familias, fp, meses):
    t, l, f = p['codes'][:, :3].T
    visible = ~np.isin(t, ocultas) & ~np.isin(f, familias)
    salida = {}
    for mes in meses:
        u = p['p'][:, fp.strftime('%Y-%m') == mes].sum(axis=1) / 10
        soles = u * p['ppu']
        grupos = {cod_tienda(nombre): t == i for i, nombre in enumerate(cat['T'])}
        if 'ROPA' in cat['linea']:
            grupos['ROPA'] = l == cat['linea'].index('ROPA')
        grupos['CADENA'] = visible
        for nombre, mascara in grupos.items():
            filas = visible & mascara
            salida[mes, nombre] = (u[filas].sum(), soles[filas].sum())
    return salida


def ejecutar(a):
    datos = a.datos or carpeta_datos()
    raiz = datos / 'publicado'
    ruta = datos / 'base' / 'meta.json'
    with candado(ruta_candado(raiz)):
        if a.listar:
            reglas = json.loads(ruta.read_text(encoding='utf-8'))['reparto'].get('ajustes_manuales', [])
            print(json.dumps(reglas, ensure_ascii=False, indent=2))
            return
        base = cargar_base(ruta.parent)
        reglas = base.meta['reparto'].get('ajustes_manuales', [])
        db = datos / 'app.sqlite' if a.datos else Path(os.getenv('APP_SQLITE') or datos / 'app.sqlite')
        if not db.is_file():
            raise ValueError(f'Falta {db}')
        con = config.conectar(db)
        try:
            tiendas, cierres = config.leer_tiendas(con), config.leer_cierres(con)
            objetivos = config.leer_objetivos(con)
        finally:
            con.close()
        if not tiendas:
            raise ValueError('Sin configuración de tiendas')
        if a.agregar:
            regla = nueva_regla(a, base, tiendas)
            duplicado = any(x['id'] == regla['id'] for x in reglas)
            nuevas = reglas if duplicado else [*reglas, regla]
            print('Ya existe' if duplicado else 'Agregar', regla['id'])
        else:
            regla = next((x for x in reglas if x['id'] == a.quitar), None)
            if regla is None:
                raise ValueError('ID inexistente')
            nuevas = [x for x in reglas if x['id'] != a.quitar]
            print('Quitar', a.quitar)

        meses = sorted({d[:7] for d in base.meta['fp'] if regla['desde'] <= d <= regla['hasta']})
        fam = base.meta.get('fam_ocultas', [])
        previo = motor.armar_pronostico(base, motor.calcular(tiendas, base, cierres), cierres)
        cat = dict(base.meta['cat'], T=previo['cat_T'])
        antes = resumen(previo, cat, previo['ocultas'], fam, base.fp, meses)
        del previo
        base.meta['reparto']['ajustes_manuales'] = nuevas
        arrays, meta, _ = armar_version(base, tiendas, cierres, raiz, os.getenv('APP_ULTIMO_PRONOSTICO'), objetivos)
        despues = resumen(arrays, meta['cat'], meta['ocultas'], fam, base.fp, meses)
        print('Mes grupo | antes u / S/ | después u / S/')
        for (mes, grupo), (u, s) in antes.items():
            v, z = despues[mes, grupo]
            if (u, s) != (v, z) or grupo in ('ROPA', 'CADENA') or grupo in (regla['tiendas'] or []):
                print(f'{mes} {grupo:>6} | {u:,.1f} / {s:,.2f} | {v:,.1f} / {z:,.2f}')
        if nuevas != reglas:
            tmp = ruta.with_suffix('.tmp.json')
            tmp.write_text(json.dumps(base.meta, ensure_ascii=False), encoding='utf-8')
            tmp.replace(ruta)
        if not a.sin_publicar:
            print('Versión publicada', publicar_version(arrays, meta, raiz))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    acciones = ap.add_mutually_exclusive_group(required=True)
    acciones.add_argument('--agregar', action='store_true')
    acciones.add_argument('--listar', action='store_true')
    acciones.add_argument('--quitar', metavar='ID')
    ap.add_argument('--tiendas', nargs='+')
    ap.add_argument('--lineas', nargs='+')
    ap.add_argument('--familias', nargs='+')
    ap.add_argument('--desde')
    ap.add_argument('--hasta')
    ap.add_argument('--motivo')
    ap.add_argument('--factor', type=float)
    ap.add_argument('--datos', type=Path)
    ap.add_argument('--sin-publicar', action='store_true')
    try:
        ejecutar(ap.parse_args(argv))
    except ValueError as e:
        ap.error(str(e))


if __name__ == '__main__':
    main()
