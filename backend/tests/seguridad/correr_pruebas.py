"""Corre las pruebas de seguridad en una carpeta temporal nueva (fuera del proyecto) y resume.
Uso, desde dashboard/backend:  python tests/seguridad/correr_pruebas.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PRUEBAS = ('prueba_seguridad.py', 'prueba_dos_procesos.py')

scratch = Path(tempfile.mkdtemp(prefix='pruebas_seguridad_'))
env = dict(os.environ, PRUEBAS_SCRATCH=str(scratch), PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
fallas = []
for prueba in PRUEBAS:
    print(f'── {prueba}')
    r = subprocess.run([sys.executable, '-X', 'utf8', str(AQUI / prueba)], cwd=AQUI, env=env,
                       capture_output=True, text=True, encoding='utf-8')
    print(r.stdout.rstrip())
    if r.returncode:
        fallas.append(prueba)
        print(r.stderr[-3000:])          # el log del servidor (trazas esperadas de /api/falla) solo si algo falla
print(f'\nCarpeta temporal: {scratch}')
print('RESULTADO:', 'TODO OK' if not fallas else f'FALLAS en {fallas}')
sys.exit(1 if fallas else 0)
