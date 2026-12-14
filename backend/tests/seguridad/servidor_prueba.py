"""Un proceso uvicorn real con la app de seguridad, Entra simulado y routers de prueba.
Uso (lo lanza prueba_dos_procesos.py):  python servidor_prueba.py <puerto>   (APP_ENV_ARCHIVO = .env de prueba)
"""
import candado                                          # noqa: F401  (primero: audit hook E-16)

import sys

import uvicorn

from app.config import desde_dict, leer_env
from app.main import crear_app
from app.seguridad.dependencias import requiere_admin, usuario_actual, verificar_csrf
import falso_entra as fe

app = crear_app(desde_dict(leer_env()), fabrica_msal=fe.FalsoMsal,
                routers=[(fe.vistas, (usuario_actual, verificar_csrf)), (fe.admin, (requiere_admin, verificar_csrf))])

if __name__ == '__main__':
    uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[1]), server_header=False, proxy_headers=False,
                log_level='warning')
