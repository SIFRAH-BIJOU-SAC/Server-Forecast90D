"""Plantilla del admin: descarga del estado actual (hojas «Tiendas» y «Objetivos», xlsx) y subida (xlsx o csv, ≤ 1 MB, sin
fórmulas ni macros, con límites de tamaño descomprimido y de filas), validación fila por fila y vista previa de cambios.
Códigos de tienda como texto («004»); fechas como texto dd-mm-aaaa (se aceptan también aaaa-mm-dd y fechas de Excel)."""
import csv
import io
import re
import zipfile

from openpyxl import Workbook, load_workbook

from .base import norm_codigo
from .validacion import Invalido, codigo_txt, nombre_mes, validar, validar_objetivo

MAX_BYTES = 1_000_000                 # archivo subido
MAX_DESCOMPRIMIDO = 5_000_000         # suma de tamaños descomprimidos del xlsx (bomba zip)
MAX_PARTES = 200                      # archivos dentro del xlsx
MAX_FILAS = 2_000                     # filas por hoja
MAX_COLUMNAS = 60
NUMERO = re.compile(r'^[+-]?\d+(?:[.,]\d+)*$')
HOJA_TIENDAS, HOJA_OBJETIVOS = 'Tiendas', 'Objetivos'


def columnas(meses):
    return ['codigo', 'tienda', 'apertura', *meses, 'espejo', 'ultimo_dia', 'departamento', 'provincia', 'formato', 'codigo_dwh']


def _fecha(iso):
    return f'{iso[8:10]}-{iso[5:7]}-{iso[:4]}' if iso else ''


def exportar(tiendas, cierres, meses, objetivo: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = HOJA_TIENDAS
    ws.append(columnas(meses))
    ult = {c['codigo']: c['ultimo_dia'] for c in cierres}
    texto = {1, 2, 3, len(meses) + 4, len(meses) + 5, len(meses) + 9}          # columnas de texto (código, fechas, espejo…)
    def fila(vals):
        ws.append([_seguro(v) for v in vals])
        for k in texto:
            ws.cell(ws.max_row, k).number_format = '@'
    for t in tiendas:
        fila([codigo_txt(t['codigo']), t['nombre'], _fecha(t.get('apertura')), *[t['montos'].get(m, 0) for m in meses],
              codigo_txt(t['espejo']) if (t.get('espejo') or '').isdigit() else (t.get('espejo') or ''),
              _fecha(ult.get(t['codigo'])), t.get('departamento', ''), t.get('provincia', ''), t.get('formato', ''),
              codigo_txt(t['codigo_dwh']) if t.get('codigo_dwh') else ''])
    conocidas = {t['codigo'] for t in tiendas}
    for c in cierres:                                       # cierres de tiendas que no están en la configuración (del modelo)
        if c['codigo'] not in conocidas:
            fila([codigo_txt(c['codigo']), c.get('tienda', ''), '', *[''] * len(meses), '', _fecha(c['ultimo_dia']), '', '', '', ''])
    o = wb.create_sheet(HOJA_OBJETIVOS)
    o.append(['mes', 'objetivo'])
    for m in meses:
        o.append([m, objetivo.get(m, 0)])
        o.cell(o.max_row, 1).number_format = '@'
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def peligroso(v) -> bool:
    """Texto que una hoja de cálculo interpretaría como fórmula: empieza con =, @, tab o CR (el xlsx guarda el CR como salto de
    línea: también se rechaza), o con + o - sin ser un número."""
    if not isinstance(v, str) or not v:
        return False
    for s in (v, v.lstrip(' ')):
        if s[:1] in ('=', '@', '\t', '\r', '\n'):
            return True
        if s[:1] in ('+', '-') and not NUMERO.fullmatch(s.strip()):
            return True
    return False


def _limpio(v) -> str:
    """El texto tal como lo usa la validación (_txt): sin espacios a los lados ni apóstrofos al inicio."""
    return str(v).strip().lstrip("'")


def con_formula(v) -> bool:
    """peligroso() sobre el valor crudo y sobre el valor limpio («'=HYPERLINK(…)» se guardaría como «=HYPERLINK(…)»)."""
    return peligroso(v) or (isinstance(v, str) and peligroso(_limpio(v)))


def _seguro(v):
    return "'" + v if peligroso(v) else v


def _filas_xlsx(ws, hoja):
    filas = []
    ws.reset_dimensions()             # modo lectura: sin esto, las filas fuera de <dimension> se ignoran sin error
    for fila in ws.iter_rows():
        if len(filas) >= MAX_FILAS:
            raise ValueError(f'La hoja {hoja} tiene más de {MAX_FILAS:,} filas.'.replace(',', '.'))
        if len(fila) > MAX_COLUMNAS:
            raise ValueError(f'La hoja {hoja} tiene más de {MAX_COLUMNAS} columnas.')
        vals = []
        for c in fila:
            if c.data_type == 'f' or con_formula(c.value):
                raise ValueError(f'La celda {c.coordinate} de la hoja {hoja} tiene una fórmula.')
            vals.append(c.value)
        filas.append(vals)
    return filas


def _como_dicts(filas):
    """[(número de fila del archivo, {columna: valor})]: la primera fila no vacía es la cabecera; las vacías se saltan."""
    filas = [(n, f) for n, f in enumerate(filas, 1) if any(v not in (None, '') for v in f)]
    if not filas:
        return []
    cab = [str(v or '').strip().lower() for v in filas[0][1]]
    return [(n, dict(zip(cab, f))) for n, f in filas[1:]]


def leer(contenido: bytes, nombre: str):
    """Sale: {'tiendas': [(n_fila, dict)], 'objetivos': [(n_fila, dict)] o None si el archivo no trae la hoja}.
    ValueError (mensaje para el usuario) si el archivo no se acepta."""
    if len(contenido) > MAX_BYTES:
        raise ValueError('El archivo supera 1 MB.')
    ext = nombre.lower().rsplit('.', 1)[-1] if '.' in nombre else ''
    if ext == 'xlsx':
        if not zipfile.is_zipfile(io.BytesIO(contenido)):
            raise ValueError('El archivo no es un xlsx válido.')
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            info = z.infolist()
            if len(info) > MAX_PARTES or sum(i.file_size for i in info) > MAX_DESCOMPRIMIDO:
                raise ValueError('El archivo es demasiado grande una vez abierto.')
            if any(i.filename.lower().endswith('vbaproject.bin') for i in info):
                raise ValueError('El archivo trae macros.')
        try:
            wb = load_workbook(io.BytesIO(contenido), read_only=True, data_only=False)
        except Exception:
            raise ValueError('El archivo no es un xlsx válido.')
        try:
            ws = wb[HOJA_TIENDAS] if HOJA_TIENDAS in wb.sheetnames else wb.worksheets[0]
            tiendas = _como_dicts(_filas_xlsx(ws, ws.title))
            objetivos = _como_dicts(_filas_xlsx(wb[HOJA_OBJETIVOS], HOJA_OBJETIVOS)) if HOJA_OBJETIVOS in wb.sheetnames else None
        finally:
            wb.close()
    elif ext == 'csv':
        try:
            texto = contenido.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise ValueError('El archivo csv debe estar en UTF-8.')
        filas = list(csv.reader(io.StringIO(texto)))
        if len(filas) > MAX_FILAS:
            raise ValueError(f'El archivo tiene más de {MAX_FILAS:,} filas.'.replace(',', '.'))
        for i, f in enumerate(filas, 1):
            if len(f) > MAX_COLUMNAS:
                raise ValueError(f'La fila {i} tiene más de {MAX_COLUMNAS} columnas.')
            if any(con_formula(v) for v in f):
                raise ValueError(f'La fila {i} tiene una fórmula.')
        tiendas, objetivos = _como_dicts(filas), None
    else:
        raise ValueError('Solo se aceptan archivos xlsx o csv.')
    if not tiendas and not objetivos:
        raise ValueError('El archivo está vacío.')
    return {'tiendas': tiendas, 'objetivos': objetivos}


def _txt(v):
    if v is None:
        return ''
    if hasattr(v, 'strftime'):
        return v.strftime('%Y-%m-%d')
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return _limpio(v)


def _mes(v):
    if hasattr(v, 'strftime'):
        return v.strftime('%Y-%m')
    return _txt(v)


def _titulo(nombre):
    return ' '.join(p.capitalize() for p in str(nombre or '').split())


def comparar(archivo, tiendas, cierres, meses, elegibles, en_modelo, objetivo_actual=None, tiendas_dwh=None):
    """Valida fila por fila. archivo: salida de leer(). Sale: {errores:[{hoja, fila, codigo, nombre, errores}],
    cambios:[{codigo, que, antes, despues, tienda?, cierre?, mes?}]}."""
    actuales = {t['codigo']: t for t in tiendas}
    ult = {c['codigo']: c['ultimo_dia'] for c in cierres}
    ocupados = {t['codigo_dwh']: t['codigo'] for t in tiendas if t.get('codigo_dwh')}
    ocupados.update({t['codigo']: t['codigo'] for t in tiendas if t['codigo'].isdigit() and t.get('estado') == 'configurada'})
    errores, cambios, vistos = [], [], set()
    for n, f in archivo.get('tiendas') or []:
        cod = norm_codigo(_txt(f.get('codigo')))
        actual = actuales.get(cod)
        nombre = _titulo(_txt(f.get('tienda')) or (actual or {}).get('nombre', ''))
        if cod in vistos:
            errores.append({'hoja': HOJA_TIENDAS, 'fila': n, 'codigo': cod, 'nombre': nombre,
                            'errores': ['el código está repetido en el archivo']})
            continue
        vistos.add(cod)
        datos = {'nombre': _txt(f.get('tienda')), 'apertura': _txt(f.get('apertura')) or None,
                 'montos': {m: _txt(f.get(m)) for m in meses}, 'espejo': _txt(f.get('espejo')),
                 'cierre': _txt(f.get('ultimo_dia')) or None,
                 **{c: _txt(f.get(c)) for c in ('departamento', 'provincia', 'formato')}}
        if 'codigo_dwh' in f:
            datos['codigo_dwh'] = _txt(f.get('codigo_dwh'))
        solo_cierre = actual is None and cod in en_modelo
        try:
            if solo_cierre:                                  # tienda del modelo: solo se acepta el cierre
                if any(datos['montos'][m] not in ('', '0') for m in meses) or datos['espejo'] or datos.get('codigo_dwh'):
                    raise Invalido(['es una tienda con pronóstico propio: solo se puede cargar su cierre'])
                t, cierre = None, ({'codigo': cod, 'ultimo_dia': validar({'cierre': datos['cierre'], 'apertura': None}, meses, elegibles,
                                                                         {}, cod)[1]['ultimo_dia'], 'tienda': datos['nombre']}
                                   if datos['cierre'] else None)
            else:
                t, cierre = validar(datos, meses, elegibles, actual or {}, cod, nueva=actual is None, tiendas_dwh=tiendas_dwh,
                                    dwh_ocupados=ocupados, en_modelo=en_modelo)
        except Invalido as e:
            errores.append({'hoja': HOJA_TIENDAS, 'fila': n, 'codigo': cod, 'nombre': nombre, 'errores': e.errores})
            continue
        if t is not None:
            claves = ('nombre', 'apertura', 'montos', 'espejo', 'codigo_dwh')
            antes = {k: actual.get(k) or ('' if k == 'codigo_dwh' else actual.get(k)) for k in claves} if actual else None
            despues = {k: t.get(k) for k in claves}
            if antes != despues:
                cambios.append({'codigo': cod, 'que': 'tienda' if actual else 'tienda nueva', 'antes': antes, 'despues': despues,
                                'tienda': t})
            if t.get('codigo_dwh'):
                ocupados[t['codigo_dwh']] = cod
        nuevo_ult = cierre['ultimo_dia'] if cierre else None
        if nuevo_ult != ult.get(cod):
            cambios.append({'codigo': cod, 'que': 'cierre', 'antes': ult.get(cod), 'despues': nuevo_ult, 'cierre': cierre,
                            'nombre': (actual or {}).get('nombre') or datos['nombre']})
    objetivo_actual = objetivo_actual or {}
    vistos_m = set()
    for n, f in archivo.get('objetivos') or []:
        mes = _mes(f.get('mes'))
        err = []
        if mes not in meses:
            err.append(f'el mes {nombre_mes(mes) if mes else "(vacío)"} no está en el pronóstico')
        elif mes in vistos_m:
            err.append('el mes está repetido en la hoja')
        else:
            v = validar_objetivo(_txt(f.get('objetivo')), mes, err)
            if not err and v <= 0:
                err.append(f'el objetivo de la cadena de {nombre_mes(mes)} debe ser mayor que 0')
        if err:
            errores.append({'hoja': HOJA_OBJETIVOS, 'fila': n, 'codigo': None, 'nombre': nombre_mes(mes) if mes in meses else mes,
                            'errores': err})
            continue
        vistos_m.add(mes)
        if objetivo_actual.get(mes) != v:
            cambios.append({'codigo': None, 'que': 'objetivo', 'mes': mes, 'antes': objetivo_actual.get(mes), 'despues': v})
    return {'errores': errores, 'cambios': cambios}


def texto_error(e) -> str:
    """{'hoja','fila','codigo','nombre','errores'} → «Fila 16 · N09 Real Plaza Sullana: …; ….»"""
    detalle = '; '.join(e['errores']) + '.'
    if e['hoja'] == HOJA_OBJETIVOS:
        return f"Hoja Objetivos, fila {e['fila']} · {e['nombre']}: {detalle}"
    cod = codigo_txt(e['codigo']) if e['codigo'] else '(sin código)'
    return f"Fila {e['fila']} · {cod}{' ' + e['nombre'] if e['nombre'] else ''}: {detalle}"
