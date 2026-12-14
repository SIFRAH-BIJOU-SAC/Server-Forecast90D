"""IP real de la persona detrás de IIS.

Solo si la conexión viene de un proxy confiable (APP_PROXIES_CONFIABLES; por defecto 127.0.0.1 y ::1, es decir IIS en
la misma máquina) se lee X-Forwarded-For, y solo su ÚLTIMO valor: es el único que escribe el proxy (hay un solo salto,
IIS; con URL Rewrite IIS reemplaza la cabecera entera por la IP de la conexión). Todo lo demás lo puede escribir el
cliente y nunca se usa. Si ese último valor no es una IP, o es la del propio proxy (pedido desde el servidor), se
devuelve la IP del proxy: la persona no se identifica por IP y sus intentos se cuentan solo por cuenta.
main.crear_app pasa redes vacías si la configuración no es coherente (config.errores_proxies): X-Forwarded-For se ignora.
"""
import ipaddress


def _ip(texto: str):
    """'1.2.3.4', '1.2.3.4:5678', '[::1]:80' o '::1' → ip_address; None si no es una IP."""
    texto = texto.strip().strip('"')
    if texto.startswith('['):
        texto = texto[1:].split(']', 1)[0]
    elif texto.count(':') == 1:
        texto = texto.split(':', 1)[0]
    try:
        return ipaddress.ip_address(texto)
    except ValueError:
        return None


def _confiable(ip, redes) -> bool:
    return ip is not None and any(ip in red for red in redes)


def es_proxy(texto: str, redes) -> bool:
    """True si la IP es la de un proxy confiable: la IP real de la persona no se conoce (IIS no mandó X-Forwarded-For)."""
    return _confiable(_ip(texto), redes)


def ip_cliente(request, redes) -> str:
    directa_texto = request.client.host if request.client else ''
    directa = _ip(directa_texto)
    if not _confiable(directa, redes):
        return directa_texto
    cab = request.headers
    lineas = cab.getlist('x-forwarded-for') if hasattr(cab, 'getlist') else [cab.get('x-forwarded-for', '')]
    valores = [v for v in ','.join(lineas).split(',') if v.strip()]       # varias cabeceras: vale la última
    if not valores:
        return directa_texto
    ip = _ip(valores[-1])               # solo el valor que agrega el proxy confiable
    if ip is None or _confiable(ip, redes):
        return directa_texto
    return str(ip)
