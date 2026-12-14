"""Rutas de la carpeta de ejecución (CONTRATO § 4). APP_DATOS permite apuntar a otra carpeta (pruebas en un sandbox)."""
import os
from pathlib import Path

CARPETA_DASHBOARD = Path(__file__).resolve().parents[3]          # dashboard/


def carpeta_datos() -> Path:
    return Path(os.environ.get('APP_DATOS') or (CARPETA_DASHBOARD / 'datos'))


def carpeta_base() -> Path:
    return carpeta_datos() / 'base'


def carpeta_publicado() -> Path:
    return carpeta_datos() / 'publicado'


def ruta_sqlite() -> Path:
    return Path(os.environ.get('APP_SQLITE') or (carpeta_datos() / 'app.sqlite'))
