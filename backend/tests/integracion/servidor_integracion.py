"""SOLO PRUEBAS: la app real (routers de DATOS y REPARTO, build del frontend) con el Entra simulado de
tests/seguridad/falso_entra.py, para recorrerla en un navegador (capturas.mjs). No es un ingreso alternativo: vive en tests/.

Uso (desde dashboard/backend; carpeta temporal con datos/base copiado y jobs/inicializar_config.py ya corrido):
  set APP_ENV_ARCHIVO=<tmp>\\integ.env     (APP_ENTRA_TENANT_ID=inquilino-prueba-sifrah, APP_HTTPS=0, APP_ADMINS=admin@sifrah.com,
                                           APP_DATOS y APP_SQLITE en <tmp>, APP_URL_PUBLICA=http://127.0.0.1:8765)
  set PYTHONPATH=tests\\seguridad\\arranque;tests\\integracion;.;tests\\seguridad   y  PRUEBAS_SCRATCH=<tmp>
  python -m uvicorn servidor_integracion:app --port 8765 --workers 2 --loop app.bucle_windows:BucleWindows
"""
from app.config import desde_dict, leer_env
from app.main import crear_app
import falso_entra as fe

app = crear_app(desde_dict(leer_env()), fabrica_msal=fe.FalsoMsal)
