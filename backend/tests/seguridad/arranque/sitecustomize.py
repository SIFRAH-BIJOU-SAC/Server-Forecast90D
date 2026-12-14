"""Solo para pruebas: Python lo carga al iniciar cada proceso (también los workers de uvicorn) cuando esta carpeta
está en PYTHONPATH, y así el audit hook E-16 (candado) vigila también al arranque real `uvicorn app.main:app --workers N`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import candado  # noqa: E402,F401
