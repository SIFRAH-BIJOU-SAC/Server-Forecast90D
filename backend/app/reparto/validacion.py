"""Validación estricta de los cambios del admin: fechas válidas, cierre ≥ apertura, montos numéricos ≥ 0 en meses del tablero,
espejo dentro de los elegibles, códigos únicos, código del DWH libre. Sale: (tienda limpia, cierre o None); Invalido con la lista
de errores, cada uno en español claro para el usuario («la apertura no es una fecha válida (dd-mm-aaaa)»)."""
import math
import re

import pandas as pd

from .base import norm_codigo

COD = re.compile(r'^[A-Za-z]?\d{1,4}$')
COD_DWH = re.compile(r'^\d{1,4}$')
MONTO_MAX = 1e9                 # tope técnico (evita 1e300 y similares); el objetivo de la cadena por mes es del orden de 1e7
MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre',
         'diciembre']


class Invalido(ValueError):
    def __init__(self, errores):
        super().__init__('; '.join(errores))
        self.errores = errores


def nombre_mes(m: str) -> str:
    """'2026-12' → 'diciembre 2026'."""
    try:
        a, n = str(m).split('-')[:2]
        return f'{MESES[int(n) - 1]} {int(a)}'
    except (ValueError, IndexError):
        return str(m)


def fecha_txt(iso) -> str:
    """'2026-12-31' → '31-12-2026'; None → '—'."""
    if not iso:
        return '—'
    try:
        return f'{pd.Timestamp(iso):%d-%m-%Y}'
    except ValueError:
        return str(iso)


def codigo_txt(c) -> str:
    """Código para mostrar: '4' → '004'; 'N09' igual."""
    c = norm_codigo(c)
    return f'{int(c):03d}' if c.isdigit() else c


def frase(errores) -> str:
    """Lista de errores → una frase: primera letra en mayúscula, separados por «;» y con punto final."""
    t = '; '.join(errores)
    return (t[:1].upper() + t[1:] + ('' if t.endswith('.') else '.')) if t else ''


def fecha(v, campo, errores):
    """Acepta aaaa-mm-dd (API) o dd-mm-aaaa (plantilla). campo: 'la apertura', 'el cierre'."""
    if v in (None, ''):
        return None
    s = str(v).strip()
    d = None
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
            d = pd.Timestamp(s)
        elif re.fullmatch(r'\d{2}[-/]\d{2}[-/]\d{4}', s):
            d = pd.Timestamp(year=int(s[6:]), month=int(s[3:5]), day=int(s[:2]))
    except ValueError:
        d = None
    if d is None:
        errores.append(f'{campo} no es una fecha válida (dd-mm-aaaa)')
        return None
    return f'{d:%Y-%m-%d}'


def monto(v, campo, errores):
    """campo: 'el presupuesto de diciembre 2026'."""
    if v in (None, ''):
        return 0.0
    if isinstance(v, bool):
        errores.append(f'{campo} no es un número')
        return 0.0
    try:
        x = float(str(v).replace(',', '').strip()) if isinstance(v, str) else float(v)
    except (TypeError, ValueError, OverflowError):
        errores.append(f'{campo} no es un número')
        return 0.0
    if math.isnan(x) or math.isinf(x):
        errores.append(f'{campo} no es un número')
        return 0.0
    if x < 0:
        errores.append(f'{campo} no puede ser negativo')
        return 0.0
    if x > MONTO_MAX:
        errores.append(f'{campo} es demasiado grande')
        return 0.0
    return x


def validar(datos: dict, meses, elegibles: set, actual: dict = None, codigo=None, nueva=False, existentes=(), tiendas_dwh=None,
            dwh_ocupados=None, en_modelo=()):
    """tiendas_dwh: códigos de DIM_TIENDA (para decir «no existe»); dwh_ocupados: {código del DWH: tienda que lo tiene}."""
    errores = []
    actual = actual or {}
    cod = norm_codigo(codigo if codigo is not None else datos.get('codigo', ''))
    if not COD.match(cod):
        errores.append(f'el código {cod or "(vacío)"} no es válido')
    if nueva and cod in {norm_codigo(c) for c in existentes}:
        errores.append(f'el código {codigo_txt(cod) if cod.isdigit() else cod} ya existe')
    nombre = str(datos.get('nombre', actual.get('nombre', '')) or '').strip()[:80]
    if nueva and not nombre:
        errores.append('falta el nombre de la tienda')
    apertura = fecha(datos['apertura'], 'la apertura', errores) if 'apertura' in datos else actual.get('apertura')
    cierre = fecha(datos.get('cierre'), 'el cierre', errores)
    if cierre and apertura and cierre < apertura:
        errores.append('el cierre debe ser igual o posterior a la apertura')
    montos_in = datos.get('montos', actual.get('montos', {})) or {}
    if not isinstance(montos_in, dict):
        errores.append('el presupuesto no tiene la forma esperada')
        montos_in = {}
    for m in montos_in:
        if m not in meses:
            errores.append(f'el mes {nombre_mes(m)} no está en el pronóstico')
    montos = {m: monto(montos_in.get(m), f'el presupuesto de {nombre_mes(m)}', errores) for m in meses}
    espejo = str(datos.get('espejo', actual.get('espejo', '')) or '').strip()
    if espejo:
        espejo = 'propia' if espejo.lower() == 'propia' else norm_codigo(espejo)
        if espejo == 'propia' and cod != '1':
            errores.append('la tienda espejo «propia» solo vale para e-commerce')
        elif espejo != 'propia' and espejo not in elegibles:
            mostrar = codigo_txt(espejo) if espejo.isdigit() else espejo
            if tiendas_dwh is not None and espejo not in tiendas_dwh:
                errores.append(f'la tienda espejo {mostrar} no existe')
            else:
                errores.append(f'la tienda espejo {mostrar} no puede usarse como espejo')
    codigo_dwh = actual.get('codigo_dwh', '') or ''
    if 'codigo_dwh' in datos:
        codigo_dwh = norm_codigo(datos['codigo_dwh']) if datos['codigo_dwh'] not in (None, '') else ''
        if codigo_dwh:
            ocupado_por = (dwh_ocupados or {}).get(codigo_dwh)
            if cod.isdigit():
                errores.append('el código del DWH solo se asigna a tiendas con código provisional (como N09)')
            elif not COD_DWH.match(codigo_dwh):
                errores.append('el código del DWH debe ser un número de hasta 4 dígitos')
            elif codigo_dwh in set(en_modelo):
                errores.append(f'el código del DWH {codigo_txt(codigo_dwh)} ya es una tienda del pronóstico')
            elif ocupado_por and ocupado_por != cod:
                errores.append(f'el código del DWH {codigo_txt(codigo_dwh)} ya está asignado a {ocupado_por}')
    if errores:
        raise Invalido(errores)
    t = {**actual, 'codigo': cod, 'nombre': nombre or actual.get('nombre', cod), 'apertura': apertura, 'montos': montos,
         'espejo': espejo, 'codigo_dwh': codigo_dwh}
    if espejo != actual.get('espejo', ''):
        t['espejo_criterio'] = 'elegida a mano' if espejo else ''
    for c in ('departamento', 'provincia', 'formato'):
        if c in datos:
            t[c] = str(datos[c] or '').strip()[:40]
    # una tienda nueva queda configurada cuando tiene monto y espejo (o es e-commerce con «propia»)
    t['estado'] = 'configurada' if (espejo and any(v > 0 for v in montos.values())) or actual.get('estado') == 'configurada' else 'nueva'
    return t, ({'codigo': cod, 'ultimo_dia': cierre, 'tienda': t['nombre']} if cierre else None)


def validar_objetivo(v, mes, errores):
    return monto(v, f'el objetivo de la cadena de {nombre_mes(mes)}', errores)
