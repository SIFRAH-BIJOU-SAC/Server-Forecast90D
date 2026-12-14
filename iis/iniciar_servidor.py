"""Lo arranca IIS (HttpPlatformHandler). Abre APP_PROCESOS workers de uvicorn en el puerto que da IIS.

- Escucha solo en 127.0.0.1: nadie llega a uvicorn sin pasar por IIS.
- Sin cabecera Server; X-Forwarded-For lo interpreta la app (APP_PROXIES_CONFIABLES), no uvicorn.
- Prueba local sin IIS:  python iis\\iniciar_servidor.py   (usa el puerto 8000).
"""
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / 'backend'
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from app.config import leer_env  # noqa: E402

if __name__ == '__main__':
    import uvicorn
    env = leer_env()
    procesos = int(env.get('APP_PROCESOS') or 2)
    puerto = int(os.environ.get('HTTP_PLATFORM_PORT') or 8000)
    # En Windows con varios workers, el bucle por defecto deja pedidos colgados (ver app/bucle_windows.py)
    bucle = 'app.bucle_windows:BucleWindows' if sys.platform == 'win32' and procesos > 1 else 'auto'
    uvicorn.run('app.main:app', host='127.0.0.1', port=puerto, workers=procesos, server_header=False,
                proxy_headers=False, timeout_graceful_shutdown=20, log_level='info', loop=bucle)
