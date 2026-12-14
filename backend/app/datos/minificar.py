"""Minificación ligera de la plantilla del tablero descargable: quita los comentarios sin tocar la lógica.

- `js(texto)`: quita `//…` y `/*…*/` fuera de cadenas, plantillas (`…${…}…`) y expresiones regulares; deja el salto de
  línea de cada comentario de línea (la inserción automática de «;» no cambia) y borra las líneas que quedan vacías.
- `css(texto)`: quita `/*…*/` fuera de cadenas.
- `html(texto, conservar)`: en el documento, quita `<!--…-->` fuera de <script>/<style>, pasa `css` a cada <style> y `js`
  a cada <script>, salvo los <script> para los que `conservar(contenido)` es verdadero (librerías de terceros, que llevan
  su aviso de licencia y se dejan intactas).
La equivalencia se prueba comparando el árbol sintáctico antes y después (tests/datos/test_tablero_html.py).
"""
import re

_PALABRAS_ANTES_DE_REGEX = {'return', 'typeof', 'instanceof', 'in', 'of', 'new', 'delete', 'void', 'throw', 'case',
                            'do', 'else', 'yield', 'await'}


def _fin_cadena(s: str, i: int, q: str) -> int:
    """i = posición de la comilla de apertura; devuelve la posición siguiente a la de cierre."""
    n, i = len(s), i + 1
    while i < n:
        c = s[i]
        if c == '\\':
            i += 2
            continue
        if c == q or c == '\n':
            return i + 1
        i += 1
    return n


def _fin_regex(s: str, i: int) -> int:
    n, i, clase = len(s), i + 1, False
    while i < n:
        c = s[i]
        if c == '\\':
            i += 2
            continue
        if c == '\n':
            return i
        if clase:
            if c == ']':
                clase = False
        elif c == '[':
            clase = True
        elif c == '/':
            i += 1
            while i < n and (s[i].isalnum() or s[i] in '_$'):
                i += 1
            return i
        i += 1
    return n


def _regex_permitida(salida: list) -> bool:
    """¿Un «/» aquí abre una expresión regular? Mira el último token significativo ya emitido."""
    k = len(salida) - 1
    while k >= 0 and salida[k].strip() == '':
        k -= 1
    if k < 0:
        return True
    tok = salida[k].rstrip()
    c = tok[-1]
    if c in ')]':
        return False
    if c.isalnum() or c in '_$':
        m = re.search(r'[A-Za-z_$][\w$]*$', tok)
        return bool(m) and m.group(0) in _PALABRAS_ANTES_DE_REGEX
    if c in '\'"`':
        return False
    return True                      # operador, «(», «,», «{», «}», «;», «:» …


def js(s: str) -> str:
    out = []                          # trozos emitidos
    pila = []                         # profundidad de llaves dentro de cada ${…} abierto
    n, i = len(s), 0

    def plantilla(i):
        """i = posición siguiente a «`» o a la «}» que cierra un ${…}; emite hasta «`» o «${»."""
        j = i
        while j < n:
            c = s[j]
            if c == '\\':
                j += 2
                continue
            if c == '`':
                out.append(s[i:j + 1])
                return j + 1
            if c == '$' and j + 1 < n and s[j + 1] == '{':
                out.append(s[i:j + 2])
                pila.append(0)
                return j + 2
            j += 1
        out.append(s[i:])
        return n

    def recortar():
        """Quita los espacios emitidos al final de la línea; True si la línea quedó vacía."""
        while out:
            t = out[-1].rstrip(' \t')
            if t:
                out[-1] = t
                return t.endswith('\n')
            out.pop()
        return True

    while i < n:
        c = s[i]
        if c == '/' and i + 1 < n and s[i + 1] in '/*':
            if s[i + 1] == '/':
                j = s.find('\n', i)
                j = n if j < 0 else j
                sep = ''
            else:
                j = s.find('*/', i + 2)
                j = n if j < 0 else j + 2
                sep = '\n' if '\n' in s[i:j] else ' '
            vacia = recortar()
            k = j
            while k < n and s[k] in ' \t':
                k += 1
            if vacia and (k >= n or s[k] == '\n'):      # la línea solo tenía el comentario: se borra entera
                i = k + 1
                continue
            if k >= n or s[k] == '\n':
                i = j if sep == '' else k            # el salto de línea que sigue se copia tal cual
            else:
                out.append(sep)
                i = k
            continue
        if c in '\'"':
            j = _fin_cadena(s, i, c)
            out.append(s[i:j])
            i = j
            continue
        if c == '`':
            out.append('`')
            i = plantilla(i + 1)
            continue
        if c == '/' and _regex_permitida(out):
            j = _fin_regex(s, i)
            out.append(s[i:j])
            i = j
            continue
        if pila:
            if c == '{':
                pila[-1] += 1
            elif c == '}':
                if pila[-1] == 0:
                    pila.pop()
                    out.append('}')
                    i = plantilla(i + 1)
                    continue
                pila[-1] -= 1
        # copia de corrido hasta el próximo carácter que puede abrir algo
        m = re.compile(r'[/\'"`{}]').search(s, i + 1)
        j = n if m is None else m.start()
        out.append(s[i:j])
        i = j
    return ''.join(out)


def css(s: str) -> str:
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c == '/' and i + 1 < n and s[i + 1] == '*':
            j = s.find('*/', i + 2)
            i = n if j < 0 else j + 2
            out.append(' ')
            continue
        if c in '\'"':
            j = _fin_cadena(s, i, c)
            out.append(s[i:j])
            i = j
            continue
        m = re.compile(r'[/\'"]').search(s, i + 1)
        j = n if m is None else m.start()
        out.append(s[i:j])
        i = j
    return '\n'.join(x.rstrip() for x in ''.join(out).split('\n') if x.strip())


_BLOQUE = re.compile(r'(<script\b[^>]*>)(.*?)(</script>)|(<style\b[^>]*>)(.*?)(</style>)|<!--.*?-->', re.S | re.I)


def _sin_lineas_vacias(s: str) -> str:
    return re.sub(r'\n[ \t]*(?=\n)', '', s)


def html(s: str, conservar=lambda contenido: False) -> str:
    """Las líneas vacías se borran solo fuera de <script> (dentro pueden ser parte de una cadena)."""
    bloques = []

    def apartar(m):
        if m.group(1):
            cont = m.group(2)
            bloques.append(m.group(1) + (cont if conservar(cont) else js(cont)) + m.group(3))
        elif m.group(4):
            bloques.append(m.group(4) + '\n' + css(m.group(5)) + '\n' + m.group(6))
        else:
            return ''
        return f'\x00{len(bloques) - 1}\x00'
    if '\x00' in s:
        raise ValueError('carácter nulo en la plantilla')
    texto = _sin_lineas_vacias(_BLOQUE.sub(apartar, s))
    return re.sub(r'\x00(\d+)\x00', lambda m: bloques[int(m.group(1))], texto)
