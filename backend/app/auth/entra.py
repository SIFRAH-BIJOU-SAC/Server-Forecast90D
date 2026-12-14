"""Ingreso con Microsoft Entra ID (msal, código de autorización con PKCE; msal genera y valida state y nonce).

Microsoft solo dice quién es la persona; la app decide si entra (validar_claims).
El token se usa una sola vez y se descarta (olvidar_cuenta); después rige la sesión propia de la app.
Base: servidor_tablero/app/entra.py (copiada y adaptada).
"""
import threading
from urllib.parse import quote

from ..config import Configuracion

RUTA_CALLBACK = '/api/auth/callback'


def url_autoridad(tenant_id: str) -> str:
    """Autoridad de inquilino único: solo cuentas de la organización."""
    return f'https://login.microsoftonline.com/{tenant_id}'


def url_redireccion(url_publica: str) -> str:
    """URI de redirección; debe estar registrada en Entra exactamente igual (si no: AADSTS50011)."""
    return url_publica.rstrip('/') + RUTA_CALLBACK


def url_salida(tenant_id: str, url_publica: str) -> str:
    """Cierre de sesión en Microsoft; al terminar vuelve al inicio de la app."""
    volver_a = quote(url_publica.rstrip('/') + '/', safe='')
    return f'https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/logout?post_logout_redirect_uri={volver_a}'


def correo_de(claims: dict) -> str:
    """Cuenta según el token: preferred_username o, si falta, upn. En minúsculas. Nunca el claim «email»: es un dato
    editable del perfil, no la cuenta con la que se ingresó (validar_claims exige @dominio y sin #EXT#)."""
    return str(claims.get('preferred_username') or claims.get('upn') or '').strip().lower()


def validar_claims(claims: dict, tenant_id: str, dominio: str):
    """Decide si la persona entra. Sale: (entra, motivo, correo); motivo = '' si entra.
    Reglas: mismo inquilino (tid), sin «#ext#» (invitados), correo @dominio y con oid."""
    claims = claims or {}
    correo = correo_de(claims)
    tid = str(claims.get('tid') or '').strip().lower()
    if not tid or tid != tenant_id.strip().lower():
        return False, 'otro inquilino', correo
    if '#ext#' in correo:
        return False, 'cuenta invitada', correo
    if not correo.endswith('@' + dominio.lower()) or correo.count('@') != 1:
        return False, 'correo fuera del dominio', correo
    if not str(claims.get('oid') or '').strip():
        return False, 'token sin oid', correo
    return True, '', correo


class ClienteEntra:
    """Envoltura de msal.ConfidentialClientApplication. Se crea la primera vez que se usa (la app arranca
    aunque Microsoft no responda). `fabrica` permite usar un msal falso en las pruebas."""

    def __init__(self, config: Configuracion, fabrica=None):
        self._config = config
        self._fabrica = fabrica
        self._cliente = None
        self._candado = threading.Lock()

    def _msal(self):
        with self._candado:
            if self._cliente is None:
                fabrica = self._fabrica
                if fabrica is None:
                    import msal
                    fabrica = msal.ConfidentialClientApplication
                self._cliente = fabrica(
                    self._config.client_id,
                    client_credential=self._config.client_secret,
                    authority=url_autoridad(self._config.tenant_id),
                )
            return self._cliente

    def iniciar_flujo(self) -> dict:
        """Prepara el ingreso (PKCE, state, nonce). flujo['auth_uri'] es la página de Microsoft."""
        return self._msal().initiate_auth_code_flow(
            scopes=[],
            redirect_uri=url_redireccion(self._config.url_publica),
            prompt='select_account',
            domain_hint=self._config.dominio,
            response_mode='form_post',
        )

    def canjear_codigo(self, flujo: dict, respuesta: dict) -> dict:
        """Cambia el código por el token. msal lanza ValueError si el state no corresponde."""
        return self._msal().acquire_token_by_auth_code_flow(flujo, respuesta)

    def olvidar_cuenta(self, claims: dict) -> int:
        """Borra del caché de msal la cuenta recién usada (el token no se guarda)."""
        cliente = self._msal()
        oid = str((claims or {}).get('oid') or '')
        borradas = 0
        for cuenta in cliente.get_accounts():
            if not oid or cuenta.get('local_account_id') == oid or str(cuenta.get('home_account_id', '')).startswith(oid + '.'):
                cliente.remove_account(cuenta)
                borradas += 1
        return borradas
