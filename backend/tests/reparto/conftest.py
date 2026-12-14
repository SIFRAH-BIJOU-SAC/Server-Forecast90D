"""El mundo sintético (mundo.py) tiene la línea L1, no las líneas de SOLO_BOTTOM_DESDE: desde el 12-12-2026 una línea que no
está en el catálogo detiene la publicación (antes se ignoraba en silencio). Estas pruebas corren sin la regla."""
import pytest


@pytest.fixture(autouse=True)
def _sin_solo_bottom(monkeypatch):
    monkeypatch.setenv('APP_SOLO_BOTTOM_DESDE', '-')
