"""Rutas del admin (CONTRATO § 5). Todas con requiere_admin; las que cambian, con verificar_csrf. Errores: {detalle} en español
claro para el usuario. Cambios estructurados (vista previa e historial): {tienda_codigo, tienda_nombre, campo, tipo, antes, despues}
con valores crudos (fechas ISO, montos sin redondear); el frontend los formatea."""
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response

from app.datos import almacen as alm
from app.datos import calculos as calc
from app.reparto import config as cfgdb
from app.reparto import plantilla, servicio
from app.reparto import tarea_subida_dwh as tsd
from app.reparto import tarea_venta as tv
from app.reparto.base import cod_tienda, norm_codigo
from app.reparto.candado import Ocupado
from app.reparto.motor import _norm
from app.reparto.publicar import objetivo_vigente
from app.reparto.validacion import Invalido, codigo_txt, fecha_txt, frase, nombre_mes, validar

from app.seguridad.dependencias import requiere_admin, verificar_csrf
from app.seguridad.red import ip_cliente

router = APIRouter(dependencies=[Depends(requiere_admin)])
_cambia = [Depends(verificar_csrf)]
GUARDADO = 'Cambios guardados y publicados.'
MOTIVO_FUERA = {'tienda': 'Tienda sin configurar', 'producto': 'Producto sin serie en el pronóstico'}


def _estado():
    con = servicio.conexion()
    try:
        return cfgdb.leer_tiendas(con), cfgdb.leer_cierres(con)
    finally:
        con.close()


def _objetivos(b):
    con = servicio.conexion()
    try:
        return objetivo_vigente(b, cfgdb.leer_objetivos(con))
    finally:
        con.close()


def _aplicar(cambios, usuario):
    try:
        return {'version': servicio.aplicar(cambios, usuario.correo), 'mensaje': GUARDADO}
    except Ocupado as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, frase([str(e)[:300]]))


def _invalido(e: Invalido):
    return HTTPException(400, frase(e.errores))


def _tiendas_dwh(b):
    return set(b.dim.Codigo_Tienda.astype(int).astype(str))


def _ocupados(tiendas):
    o = {t['codigo_dwh']: t['codigo'] for t in tiendas if t.get('codigo_dwh')}
    o.update({t['codigo']: t['codigo'] for t in tiendas if t['codigo'].isdigit() and t['estado'] == 'configurada'})
    return o


def _cierres_base(b):
    return {norm_codigo(c['cod']) for c in b.meta.get('cierres_tienda') or []}


def _nombres_catalogo(b):
    """Nombre de cada tienda por código con la misma fuente que /api/catalogo (catálogo de tiendas de la versión publicada, o
    de la base si aún no hay versión): «004» → «Larco», «066» → «Mall del Sur 2»."""
    try:
        cat = alm.obtener().cat['T']
    except (FileNotFoundError, ValueError):
        cat = b.meta['cat']['T']
    return {cod_tienda(e): calc.titulo(e.split(' · ', 1)[1] if ' · ' in e else e) for e in cat}


def _nombre(nombres, cod, defecto=''):
    """Nombre del catálogo; si la tienda no está (código provisional sin venta), el registrado, sin «SIFRAH»."""
    return nombres.get(norm_codigo(cod)) or calc.titulo(str(defecto or '').replace('SIFRAH ', '').strip())


def _cierre_vista(c, b, hoy=None, nombres=None):
    hoy = (hoy or date.today()).isoformat()
    nombres = _nombres_catalogo(b) if nombres is None else nombres
    en_base = c['codigo'] in _cierres_base(b)
    programado = c['ultimo_dia'] >= hoy
    if en_base:
        motivo = 'Este cierre ya está incluido en el pronóstico; no se puede anular desde aquí.'
    elif not programado:
        motivo = 'Este cierre ya ocurrió.'
    else:
        motivo = None
    return {'codigo': codigo_txt(c['codigo']) if c['codigo'].isdigit() else c['codigo'],
            'tienda': _nombre(nombres, c['codigo'], c.get('tienda', '')), 'ultimo_dia': c['ultimo_dia'], 'nota': c.get('nota', ''),
            'programado': programado, 'anulable': motivo is None, 'motivo_no_anulable': motivo}


def _sugerida(nueva, asignables):
    """N-xx que mejor coincide por nombre (palabras poco repetidas entre los candidatos) y provincia; None si no hay una sola."""
    pal = lambda s: {w for w in _norm(s).replace('-', ' ').split() if len(w) >= 4 and w != 'SIFRAH'}
    pn = pal(nueva['nombre'])
    frecuencia = {}
    for a in asignables:
        for w in pal(a['nombre']):
            frecuencia[w] = frecuencia.get(w, 0) + 1
    puntos = []
    for a in asignables:
        p = sum(1 / frecuencia[w] for w in pn & pal(a['nombre']))
        if p and nueva.get('provincia') and _norm(nueva['provincia']) == _norm(a.get('provincia')):
            p += 0.5
        puntos.append((p, a['codigo']))
    puntos.sort(reverse=True)
    if not puntos or puntos[0][0] == 0 or (len(puntos) > 1 and puntos[1][0] == puntos[0][0]):
        return None
    return puntos[0][1]


def _venta_sin_asignar(con, tiendas, b):
    """Venta del DWH que la tarea diaria no pudo cargar, por tienda y motivo: cuánto (u y S/) y de qué días."""
    nombres = {t['codigo']: t['nombre'] for t in tiendas}
    dim = b.dim.assign(cod=b.dim.Codigo_Tienda.astype(int).astype(str)).set_index('cod').Nombre_Tienda
    grupos = {}
    for f in cfgdb.leer_venta_fuera(con):
        g = grupos.setdefault((f['tienda_dwh'], f['motivo']), {'unidades': 0.0, 'soles': 0.0, 'desde': f['fecha'], 'hasta': f['fecha']})
        g['unidades'] += f['unidades']
        g['soles'] += f['soles']
        g['desde'], g['hasta'] = min(g['desde'], f['fecha']), max(g['hasta'], f['fecha'])
    return [{'tienda_codigo': codigo_txt(t) if t.isdigit() else t,
             'tienda_nombre': nombres.get(t) or str(dim.get(t, '')).replace('SIFRAH ', '').strip() or None,
             'motivo': MOTIVO_FUERA.get(m, m), **g} for (t, m), g in sorted(grupos.items())]


@router.get('/admin/tiendas')
def admin_tiendas():
    b = servicio.base()
    con = servicio.conexion()
    try:
        tiendas, cierres = cfgdb.leer_tiendas(con), cfgdb.leer_cierres(con)
        fuera = _venta_sin_asignar(con, tiendas, b)
        objetivo = objetivo_vigente(b, cfgdb.leer_objetivos(con))
    finally:
        con.close()
    ult = {c['codigo']: c['ultimo_dia'] for c in cierres}
    eleg = servicio.elegibles()
    dim = b.dim.assign(cod=b.dim.Codigo_Tienda.astype(int).astype(str)).set_index('cod')
    nombres = _nombres_catalogo(b)

    def conf(t):
        return {'codigo': t['codigo'], 'nombre': _nombre(nombres, t['codigo'], t['nombre']), 'espejo': t['espejo'] or None, 'montos': t['montos'],
                'apertura': t['apertura'], 'cierre': ult.get(t['codigo']), 'codigo_dwh': t.get('codigo_dwh') or None}
    asignables = [{'codigo': t['codigo'], 'nombre': t['nombre'], 'provincia': t.get('provincia', '')} for t in tiendas
                  if t['estado'] == 'configurada' and not t['codigo'].isdigit() and not t.get('codigo_dwh')]
    nuevas = [t for t in tiendas if t['estado'] == 'nueva']
    return {'proyectadas': [conf(t) for t in tiendas if t['estado'] == 'configurada'],
            'nuevas_detectadas': [{'codigo': t['codigo'], 'nombre': t['nombre'], 'primera_venta': t.get('primera_venta'),
                                   'sugerida': _sugerida(t, asignables)} for t in nuevas],
            'asignables_dwh': [{'codigo': a['codigo'], 'nombre': a['nombre']} for a in asignables],
            'elegibles_espejo': [{'codigo': c, 'nombre': str(dim.Nombre_Tienda.get(c, c)).replace('SIFRAH ', '').strip()}
                                 for c in sorted(eleg, key=int)],
            'cierres': [_cierre_vista(c, b, nombres=nombres) for c in cierres], 'meses': b.meses, 'objetivos': objetivo,
            'venta_sin_asignar': fuera}


@router.put('/admin/tiendas/{codigo}', dependencies=_cambia)
def admin_guardar_tienda(codigo: str, cuerpo: dict, usuario=Depends(requiere_admin)):
    b = servicio.base()
    codigo = norm_codigo(codigo)
    tiendas, cierres = _estado()
    actual = next((t for t in tiendas if t['codigo'] == codigo), None)
    if actual is None:
        raise HTTPException(404, 'La tienda no existe.')
    permitido = {'espejo', 'montos', 'apertura', 'cierre', 'codigo_dwh'}
    if set(cuerpo) - permitido:
        raise HTTPException(400, 'La solicitud trae campos que no se pueden cambiar.')
    try:
        t, cierre = validar(cuerpo, b.meses, servicio.elegibles(), actual, codigo, tiendas_dwh=_tiendas_dwh(b),
                            dwh_ocupados=_ocupados(tiendas), en_modelo=b.con_modelo)
    except Invalido as e:
        raise _invalido(e)
    ult = {c['codigo']: c['ultimo_dia'] for c in cierres}
    nuevo_ult = (cierre or {}).get('ultimo_dia')
    if 'cierre' in cuerpo and codigo in _cierres_base(b) and nuevo_ult != ult.get(codigo):
        raise HTTPException(400, 'Este cierre ya está incluido en el pronóstico; no se puede anular ni postergar.')
    claves = ('apertura', 'montos', 'espejo', 'codigo_dwh')
    antes = {k: actual.get(k) or ('' if k == 'codigo_dwh' else actual.get(k)) for k in claves}
    cambios = [{'codigo': codigo, 'que': 'tienda', 'antes': antes, 'despues': {k: t.get(k) for k in claves}, 'tienda': t}]
    if 'cierre' in cuerpo and nuevo_ult != ult.get(codigo):
        cambios.append({'codigo': codigo, 'que': 'cierre', 'antes': ult.get(codigo), 'despues': nuevo_ult, 'cierre': cierre,
                        'nombre': actual['nombre']})
    return _aplicar(cambios, usuario)


@router.post('/admin/tiendas', dependencies=_cambia)
def admin_tienda_nueva(cuerpo: dict, usuario=Depends(requiere_admin)):
    b = servicio.base()
    tiendas, _ = _estado()
    cod = norm_codigo(cuerpo.get('codigo', ''))
    previa = next((t for t in tiendas if t['codigo'] == cod and t['estado'] == 'nueva'), None)
    existentes = [t['codigo'] for t in tiendas if t is not previa] + sorted(b.con_modelo) + list(_ocupados(tiendas))
    try:
        t, cierre = validar(cuerpo, b.meses, servicio.elegibles(), previa or {}, cod, nueva=True, existentes=existentes,
                            tiendas_dwh=_tiendas_dwh(b), dwh_ocupados=_ocupados(tiendas), en_modelo=b.con_modelo)
    except Invalido as e:
        raise _invalido(e)
    cambios = [{'codigo': t['codigo'], 'que': 'tienda nueva', 'antes': previa, 'despues': t, 'tienda': t}]
    if cierre:
        cambios.append({'codigo': t['codigo'], 'que': 'cierre', 'antes': None, 'despues': cierre['ultimo_dia'], 'cierre': cierre,
                        'nombre': t['nombre']})
    return _aplicar(cambios, usuario)


@router.get('/admin/cierres')
def admin_cierres():
    """Cierres registrados, con «programado» (aún no ocurre) y si se pueden anular."""
    b = servicio.base()
    _, cierres = _estado()
    nombres = _nombres_catalogo(b)
    return {'cierres': [_cierre_vista(c, b, nombres=nombres) for c in cierres]}


@router.post('/admin/cierres', dependencies=_cambia)
def admin_cierre(cuerpo: dict, usuario=Depends(requiere_admin)):
    b = servicio.base()
    tiendas, cierres = _estado()
    cod = norm_codigo(cuerpo.get('codigo', ''))
    conocidas = {t['codigo']: t for t in tiendas}
    if cod not in conocidas and cod not in b.con_modelo:
        raise HTTPException(400, f'La tienda {codigo_txt(cod) if cod.isdigit() else cod} no está en el pronóstico.')
    t = conocidas.get(cod, {})
    try:
        _, cierre = validar({'cierre': cuerpo.get('ultimo_dia'), 'apertura': t.get('apertura')}, b.meses, servicio.elegibles(), t, cod)
    except Invalido as e:
        raise _invalido(e)
    if cierre is None:
        raise HTTPException(400, 'Falta el último día de operación.')
    antes = next((c['ultimo_dia'] for c in cierres if c['codigo'] == cod), None)
    if cod in _cierres_base(b) and cierre['ultimo_dia'] != antes:
        raise HTTPException(400, 'Este cierre ya está incluido en el pronóstico; no se puede anular ni postergar.')
    nombre = t.get('nombre') or next((e.split(' · ', 1)[-1] for e in b.meta['cat']['T'] if cod_tienda(e) == cod), cod)
    cierre['tienda'] = nombre
    return _aplicar([{'codigo': cod, 'que': 'cierre', 'antes': antes, 'despues': cierre['ultimo_dia'], 'cierre': cierre,
                      'nombre': nombre}], usuario)


@router.delete('/admin/cierres/{codigo}', dependencies=_cambia)
def admin_anular_cierre(codigo: str, usuario=Depends(requiere_admin)):
    """Anula un cierre programado (que aún no ocurre). Los cierres que ya trae el pronóstico no se anulan desde aquí."""
    b = servicio.base()
    cod = norm_codigo(codigo)
    _, cierres = _estado()
    c = next((c for c in cierres if c['codigo'] == cod), None)
    if c is None:
        raise HTTPException(404, 'La tienda no tiene un cierre registrado.')
    v = _cierre_vista(c, b)
    if not v['anulable']:
        raise HTTPException(400, v['motivo_no_anulable'])
    return _aplicar([{'codigo': cod, 'que': 'cierre', 'antes': c['ultimo_dia'], 'despues': None, 'cierre': None,
                      'nombre': c.get('tienda')}], usuario)


@router.get('/admin/plantilla')
def admin_plantilla():
    b = servicio.base()
    tiendas, cierres = _estado()
    contenido = plantilla.exportar(tiendas, cierres, b.meses, _objetivos(b))
    return Response(contenido, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="tiendas.xlsx"', 'Cache-Control': 'no-store'})


@router.post('/admin/plantilla', dependencies=_cambia)
async def admin_subir_plantilla(archivo: UploadFile = File(...), confirmar: int = Query(0), usuario=Depends(requiere_admin)):
    contenido = await archivo.read(plantilla.MAX_BYTES + 1)
    try:
        filas = plantilla.leer(contenido, archivo.filename or '')
    except ValueError as e:
        raise HTTPException(400, str(e))
    b = servicio.base()
    tiendas, cierres = _estado()
    r = plantilla.comparar(filas, tiendas, cierres, b.meses, servicio.elegibles(), b.con_modelo, _objetivos(b), _tiendas_dwh(b))
    nombres = {t['codigo']: t['nombre'] for t in tiendas}
    errores = [plantilla.texto_error(e) for e in r['errores']]
    if errores:
        mensaje = (f'La plantilla tiene {len(errores)} fila{"s" if len(errores) > 1 else ""} con errores; '
                   'corrígela{} y vuelve a subirla.'.format('s' if len(errores) > 1 else ''))
    elif not r['cambios']:
        mensaje = 'La plantilla no trae cambios.'
    else:
        mensaje = None
    vista = {'errores': errores, 'cambios': _vista_cambios(r['cambios'], nombres), 'mensaje': mensaje}
    if not confirmar:
        return vista
    if errores:
        raise HTTPException(400, 'La plantilla tiene filas con errores; corrígelas antes de aplicar.')
    if not r['cambios']:
        return {**vista, 'version': None}
    return {**vista, **_aplicar(r['cambios'], usuario)}


def _rotulo_tipo(campo):
    return {'nombre': ('Nombre', 'texto'), 'apertura': ('Apertura', 'fecha'), 'cierre': ('Cierre', 'fecha'),
            'espejo': ('Tienda espejo', 'tienda'), 'codigo_dwh': ('Código del DWH', 'tienda')}[campo]


def _vista_cambios(cambios, nombres=None):
    """Una fila por campo que cambia: {tienda_codigo, tienda_nombre, campo, tipo, antes, despues}. tipo: texto, fecha (ISO),
    monto (S/), tienda (código). Valores crudos; None = sin valor."""
    nombres = nombres or {}
    out = []

    def fila(c, campo, tipo, a, d):
        cod = c.get('codigo')
        nombre = (c.get('tienda') or {}).get('nombre') or c.get('nombre') or (c.get('cierre') or {}).get('tienda') or nombres.get(cod)
        out.append({'tienda_codigo': (codigo_txt(cod) if cod and cod.isdigit() else cod), 'tienda_nombre': nombre,
                    'campo': campo, 'tipo': tipo, 'antes': a, 'despues': d})
    for c in cambios:
        if c['que'] == 'cierre':
            fila(c, 'Cierre', 'fecha', c['antes'], c['despues'])
            continue
        if c['que'] == 'objetivo':                           # vista previa: números; historial: {mes, objetivo}
            val = lambda x: x.get('objetivo') if isinstance(x, dict) else x
            mes = c.get('mes') or (c.get('despues') or {}).get('mes') or (c.get('antes') or {}).get('mes')
            fila(c, f'Objetivo de la cadena {nombre_mes(mes)}', 'monto', val(c['antes']), val(c['despues']))
            continue
        a, d = c.get('antes') or {}, c.get('despues') or {}
        if not isinstance(a, dict) or not isinstance(d, dict):
            continue
        for k in ('nombre', 'apertura', 'espejo', 'codigo_dwh'):
            va, vd = a.get(k) or None, d.get(k) or None
            if va != vd:
                rot, tipo = _rotulo_tipo(k)
                fila(c, rot, tipo, va, vd)
        ma, md = a.get('montos') or {}, d.get('montos') or {}
        for m in sorted(set(ma) | set(md)):
            if (ma.get(m) or 0) != (md.get(m) or 0) or (ma.get(m) is None and md.get(m)):
                fila(c, f'Presupuesto {nombre_mes(m)}', 'monto', ma.get(m), md.get(m))
    return out


ACCION = {'tienda': 'Cambio de tienda', 'tienda nueva': 'Tienda nueva', 'cierre': 'Cierre', 'objetivo': 'Objetivo de la cadena',
          'carga inicial': 'Carga inicial', 'tienda nueva detectada': 'Tienda nueva detectada',
          'venta incorporada': 'Venta incorporada'}


def _valor_txt(tipo, v):
    if v is None or v == '':
        return '—'
    if tipo == 'fecha':
        return fecha_txt(v)
    if tipo == 'monto':
        return f'S/ {float(v):,.0f}'.replace(',', '.')
    return str(v)


def _detalle(c, campos):
    if c['que'] == 'carga inicial':
        d = c['despues'] or {}
        return f"{d.get('tiendas', 0)} tiendas y {d.get('cierres', 0)} cierres"
    if c['que'] == 'tienda nueva detectada':
        d = c['despues'] or {}
        return f"{codigo_txt(c['codigo']) if (c['codigo'] or '').isdigit() else c['codigo']} {d.get('nombre', '')}".strip()
    if c['que'] == 'venta incorporada':
        d = c['despues'] or {}
        return f"{d.get('unidades', 0):,.0f} u de la tienda {d.get('tienda_dwh', '')} cargadas a {c['codigo']}".replace(',', '.')
    partes = [f"{v['campo']}: {_valor_txt(v['tipo'], v['antes'])} → {_valor_txt(v['tipo'], v['despues'])}" for v in campos]
    pre = (f"{campos[0]['tienda_codigo']} {campos[0]['tienda_nombre'] or ''}".strip() + ' · ') if campos and campos[0]['tienda_codigo'] else ''
    return pre + ('; '.join(partes) or 'Sin cambios')


@router.get('/admin/cambios')
def admin_cambios():
    b = servicio.base()
    con = servicio.conexion()
    try:
        nombres = {cod_tienda(e): e.split(' · ', 1)[-1] for e in b.meta['cat']['T']}
        nombres.update({t['codigo']: t['nombre'] for t in cfgdb.leer_tiendas(con)})
        out = []
        for c in cfgdb.leer_cambios(con):
            campos = _vista_cambios([c], nombres) if c['que'] in ('tienda', 'tienda nueva', 'cierre', 'objetivo') else []
            out.append({'fecha': c['cuando'], 'usuario': c['quien'], 'accion': ACCION.get(c['que'], c['que'].capitalize()),
                        'detalle': _detalle(c, campos), 'cambios': campos, 'version': c['version']})
        return {'cambios': out}
    finally:
        con.close()


# ── venta real: estado de la tarea diaria y botón «Actualizar ventas» (respaldo si falla la corrida automática) ──
def _tarea(request: Request) -> tv.TareaVenta:
    return getattr(request.app.state, 'tarea_venta', None) or tv.obtener()


@router.get('/admin/venta')
def admin_venta(request: Request):
    """{en_curso, ultima, venta_hasta, version, espera_seg, horas, horario_activo}; corridas: {origen, quien, turno, inicio,
    fin, resultado, mensaje, detalle, venta_hasta}. origen ∈ automatica, reintento, boton."""
    return _tarea(request).estado()


@router.post('/admin/venta', dependencies=_cambia)
def admin_actualizar_venta(request: Request, usuario=Depends(requiere_admin)):
    tarea = _tarea(request)
    seg = getattr(request.app.state, 'seguridad', None)
    try:
        tarea.lanzar_boton(usuario.correo)
    except tv.EnCurso as e:
        if e.corrida.get('tabla') == tsd.TareaSubidaDwh.TABLA:
            raise HTTPException(409, MSG_SUBIDA_EN_CURSO + ' Intenta cuando termine.')
        raise HTTPException(409, 'Ya hay una actualización de la venta en curso.')
    except tv.Espera as e:
        raise HTTPException(429, f'Espera {e.segundos} segundos antes de volver a actualizar.',
                            headers={'Retry-After': str(e.segundos)})
    if seg is not None:                                          # auditoría: quién presionó el botón
        seg.almacen.registrar('actualizar_venta', ip_cliente(request, seg.redes_xff), correo=usuario.correo,
                              ruta=request.url.path)
    return {'mensaje': 'Actualización iniciada.', **tarea.estado()}


# ── subida del pronóstico bottom al DWH (botón «Subir pronóstico al DWH»; solo botón, sin horario) ──
MSG_SUBIDA_EN_CURSO = 'Ya hay una subida del pronóstico al DWH en curso.'


def _subida(request: Request) -> tsd.TareaSubidaDwh:
    return getattr(request.app.state, 'tarea_subida_dwh', None) or tsd.obtener()


@router.get('/admin/subida-dwh')
def admin_subida_dwh(request: Request):
    """{en_curso, ultima, version, espera_seg, vista_previa}. vista_previa (calculada aquí, sin tocar la base): {version,
    desde, hasta, dias, tiendas, filas, unidades, por_linea, familias_ocultas} o {version, error}. ultima.resumen: {desde,
    hasta, tiendas, filas, unidades, borradas, insertadas, coincide, ...} o None."""
    return _subida(request).estado()


@router.post('/admin/subida-dwh', dependencies=_cambia)
def admin_subir_dwh(request: Request, usuario=Depends(requiere_admin)):
    tarea = _subida(request)
    seg = getattr(request.app.state, 'seguridad', None)
    try:
        tarea.lanzar_boton(usuario.correo)
    except tv.EnCurso as e:
        if e.corrida.get('tabla') == tv.TareaVenta.TABLA:
            raise HTTPException(409, 'Hay una actualización de la venta en curso. Intenta cuando termine.')
        raise HTTPException(409, MSG_SUBIDA_EN_CURSO)
    except tv.Espera as e:
        raise HTTPException(429, f'Espera {e.segundos} segundos antes de volver a subir.',
                            headers={'Retry-After': str(e.segundos)})
    if seg is not None:                                          # auditoría: quién lanzó la subida
        seg.almacen.registrar('subir_pronostico_dwh', ip_cliente(request, seg.redes_xff), correo=usuario.correo,
                              ruta=request.url.path)
    return {'mensaje': 'Subida iniciada.', **tarea.estado()}
