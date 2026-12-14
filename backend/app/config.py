"""Configuración del dashboard. Todo sale del .env (dashboard/.env o la ruta de APP_ENV_ARCHIVO) o de variables de entorno.

Entra: un diccionario de variables.  Sale: un objeto Configuracion con los valores ya convertidos.
Base: servidor_tablero/app/configuracion.py (copiada y adaptada; el original no se toca).
"""
import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path

CARPETA_BACKEND = Path(__file__).resolve().parent.parent          # dashboard/backend
CARPETA_DASHBOARD = CARPETA_BACKEND.parent                          # dashboard

# Sin estas variables nadie puede ingresar (las entrega TI)
OBLIGATORIAS = (
    'APP_ENTRA_TENANT_ID',
    'APP_ENTRA_CLIENT_ID',
    'APP_ENTRA_CLIENT_SECRET',
    'APP_URL_PUBLICA',
    'APP_DOMINIO',
)


@dataclass(frozen=True)
class Configuracion:
    tenant_id: str
    client_id: str
    client_secret: str
    url_publica: str                # sin «/» final, p. ej. https://pronostico.sifrah.com
    dominio: str                    # sifrah.com (minúsculas)
    https: bool                     # True = cookies Secure y __Host-, HSTS
    admins: frozenset               # correos con rol admin (minúsculas)
    inactividad_seg: int            # la sesión vence si no se usa en este tiempo
    tope_seg: int                   # la sesión vence siempre a este tiempo desde el ingreso
    max_intentos: int               # fallos de ingreso permitidos POR CUENTA en la ventana
    tope_ip: int                    # técnico: fallos permitidos por IP en la ventana (solo contra ataques automatizados)
    ventana_seg: int                # ventana en la que se cuentan los fallos
    bloqueo_seg: int                # duración del bloqueo
    proxies_confiables: tuple       # redes (ipaddress) desde las que se acepta X-Forwarded-For
    ip_real_iis: bool               # IIS reescribe X-Forwarded-For con la IP de la conexión (URL Rewrite; lo pone web.config)
    ruta_db: Path                   # datos/app.sqlite
    carpeta_dist: Path              # frontend/dist
    max_cuerpo: int                 # bytes máximos de una petición
    max_plantilla: int              # bytes máximos al subir la plantilla del admin
    ultimo_pronostico: str          # fecha de control (la leen otras piezas)


def _texto(env: dict, nombre: str, defecto: str = '') -> str:
    valor = env.get(nombre)
    return defecto if valor is None or str(valor).strip() == '' else str(valor).strip()


def _entero(env: dict, nombre: str, defecto: int) -> int:
    texto = _texto(env, nombre)
    if texto == '':
        return defecto
    try:
        valor = int(texto)
    except ValueError as error:
        raise ValueError(f'{nombre} debe ser un número entero (es {texto!r})') from error
    if valor <= 0:
        raise ValueError(f'{nombre} debe ser mayor que 0 (es {valor})')
    return valor


def _ruta(env: dict, nombre: str, defecto: Path) -> Path:
    texto = _texto(env, nombre)
    return Path(texto) if texto else defecto


def _redes(texto: str) -> tuple:
    redes = []
    for parte in [p.strip() for p in texto.split(',') if p.strip()]:
        try:
            redes.append(ipaddress.ip_network(parte, strict=False))
        except ValueError as error:
            raise ValueError(f'APP_PROXIES_CONFIABLES tiene un valor inválido: {parte!r}') from error
    return tuple(redes)


def desde_dict(env: dict) -> Configuracion:
    """Arma la configuración. Las obligatorias vacías no detienen el arranque: el ingreso responde 503 (faltantes())."""
    return Configuracion(
        tenant_id=_texto(env, 'APP_ENTRA_TENANT_ID'),
        client_id=_texto(env, 'APP_ENTRA_CLIENT_ID'),
        client_secret=_texto(env, 'APP_ENTRA_CLIENT_SECRET'),
        url_publica=_texto(env, 'APP_URL_PUBLICA').rstrip('/'),
        dominio=_texto(env, 'APP_DOMINIO', 'sifrah.com').lower().lstrip('@'),
        https=_texto(env, 'APP_HTTPS', '1') != '0',
        admins=frozenset(c.strip().lower() for c in _texto(env, 'APP_ADMINS').split(',') if c.strip()),
        inactividad_seg=60 * _entero(env, 'APP_SESION_INACTIVIDAD_MIN', 30),
        tope_seg=3600 * _entero(env, 'APP_SESION_TOPE_HORAS', 8),
        max_intentos=_entero(env, 'APP_INGRESO_MAX_INTENTOS', 5),
        tope_ip=_entero(env, 'APP_INGRESO_TOPE_IP', 50),
        ventana_seg=60 * _entero(env, 'APP_INGRESO_VENTANA_MIN', 15),
        bloqueo_seg=60 * _entero(env, 'APP_INGRESO_BLOQUEO_MIN', 15),
        proxies_confiables=_redes(_texto(env, 'APP_PROXIES_CONFIABLES', '127.0.0.1,::1')),
        ip_real_iis=_texto(env, 'APP_IP_REAL_IIS', '0') == '1',
        ruta_db=_ruta(env, 'APP_SQLITE', _ruta(env, 'APP_DATOS', CARPETA_DASHBOARD / 'datos') / 'app.sqlite'),
        carpeta_dist=_ruta(env, 'APP_FRONTEND_DIST', CARPETA_DASHBOARD / 'frontend' / 'dist'),
        max_cuerpo=_entero(env, 'APP_MAX_CUERPO_BYTES', 1_048_576),
        max_plantilla=_entero(env, 'APP_MAX_PLANTILLA_BYTES', 10_485_760),
        ultimo_pronostico=_texto(env, 'APP_ULTIMO_PRONOSTICO'),
    )


def faltantes(config: Configuracion) -> list:
    """Nombres de las variables obligatorias vacías (lista vacía = completo). Nunca devuelve valores."""
    valores = {
        'APP_ENTRA_TENANT_ID': config.tenant_id,
        'APP_ENTRA_CLIENT_ID': config.client_id,
        'APP_ENTRA_CLIENT_SECRET': config.client_secret,
        'APP_URL_PUBLICA': config.url_publica,
        'APP_DOMINIO': config.dominio,
    }
    return [nombre for nombre in OBLIGATORIAS if not valores[nombre]]


def avisos(config: Configuracion) -> list:
    """Problemas de configuración que no impiden arrancar, para mostrarlos al iniciar."""
    lista = []
    if not config.admins:
        lista.append('APP_ADMINS está vacío: nadie tendrá rol de administrador.')
    for correo in sorted(config.admins):
        if not correo.endswith('@' + config.dominio):
            lista.append(f'APP_ADMINS: un correo no es @{config.dominio} y nunca podrá ingresar.')
    if config.url_publica and config.https != config.url_publica.lower().startswith('https://'):
        lista.append('APP_HTTPS no coincide con el esquema de APP_URL_PUBLICA.')
    return lista


def errores_proxies(config: Configuracion) -> list:
    """Coherencia de la IP real. uvicorn escucha solo en 127.0.0.1 (iis/iniciar_servidor.py): el único proxy posible es
    IIS en la misma máquina, y su X-Forwarded-For solo vale si la regla de URL Rewrite lo reescribe con la IP de la
    conexión (APP_IP_REAL_IIS=1, lo pone el web.config que genera instalar.ps1). Lista vacía = coherente.
    Si no es coherente, la app ignora X-Forwarded-For y cuenta los intentos solo por cuenta."""
    if not config.proxies_confiables:
        return []
    lista = []
    if not config.ip_real_iis:
        lista.append('APP_PROXIES_CONFIABLES está configurado, pero el web.config no declara la regla de IP real de '
                     'URL Rewrite (APP_IP_REAL_IIS=1): se ignora X-Forwarded-For y los intentos se cuentan solo por '
                     'cuenta. Reinstale con instalar.ps1 (exige URL Rewrite).')
    ajenas = [str(r) for r in config.proxies_confiables if not r.is_loopback]
    if ajenas:
        lista.append('APP_PROXIES_CONFIABLES incluye redes que no son la propia máquina (' + ', '.join(ajenas) + '), '
                     'pero uvicorn solo escucha en 127.0.0.1: se ignora X-Forwarded-For y los intentos se cuentan solo '
                     'por cuenta. Deje APP_PROXIES_CONFIABLES=127.0.0.1,::1.')
    return lista


def leer_env(ruta_env: Path = None) -> dict:
    """Carga el .env en el entorno del proceso (override=True, como la app base) y devuelve todas las variables."""
    from dotenv import load_dotenv
    ruta = Path(ruta_env or os.environ.get('APP_ENV_ARCHIVO') or CARPETA_DASHBOARD / '.env')
    if ruta.exists():
        load_dotenv(ruta, override=True)
    return dict(os.environ)
