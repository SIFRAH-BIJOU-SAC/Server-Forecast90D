"""Los datos sintéticos no tienen las líneas de SOLO_BOTTOM_DESDE: desde el 12-12-2026 una línea que no está en el catálogo
detiene la carga (antes se ignoraba en silencio). Por defecto, sin la regla; las pruebas de la regla fijan su propio valor."""
import pytest


@pytest.fixture(autouse=True)
def _sin_solo_bottom(monkeypatch):
    monkeypatch.setenv('APP_SOLO_BOTTOM_DESDE', '-')
