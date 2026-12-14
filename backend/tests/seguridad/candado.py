"""Control E-16 para las pruebas de seguridad: audit hook que DETIENE toda escritura fuera de la carpeta temporal
(PRUEBAS_SCRATCH) y toda conexión de red que no sea a la propia máquina (nunca se llama a Microsoft).
Se importa ANTES que cualquier módulo del proyecto. Base: servidor_tablero/pruebas/candado.py (copiada y adaptada).
"""
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True                         # sin __pycache__ dentro de dashboard/

SCRATCH = Path(os.environ['PRUEBAS_SCRATCH']).resolve()
BACKEND = Path(__file__).resolve().parents[2]          # dashboard/backend
LOCALES = {None, 'localhost', '127.0.0.1', '::1', 'testserver', 'testclient', ''}
_ESCRITURA = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_EVENTOS_RUTA = {'os.mkdir': (0,), 'os.remove': (0,), 'os.rmdir': (0,), 'shutil.rmtree': (0,), 'os.truncate': (0,),
                 'os.chmod': (0,), 'os.utime': (0,), 'os.rename': (0, 1), 'os.replace': (0, 1), 'os.link': (0, 1),
                 'os.symlink': (0, 1), 'shutil.copyfile': (1,), 'shutil.copytree': (1,), 'shutil.move': (1,)}
bloqueadas = []


def _permitida(ruta) -> bool:
    if ruta is None or isinstance(ruta, int):
        return True
    try:
        absoluta = Path(os.fsdecode(ruta)).resolve()
    except (TypeError, ValueError, OSError):
        return False
    return absoluta == SCRATCH or SCRATCH in absoluta.parents


def _gancho(evento, args):
    if evento == 'open':
        ruta, _modo, banderas = (tuple(args) + (None, None, None))[:3]
        if isinstance(banderas, int) and banderas & _ESCRITURA and not _permitida(ruta):
            bloqueadas.append((evento, str(ruta)))
            raise PermissionError(f'E-16: escritura fuera de la carpeta de pruebas: {ruta}')
    elif evento == 'sqlite3.connect':
        ruta = args[0] if args else None
        if ruta not in (':memory:', '') and not _permitida(ruta):
            bloqueadas.append((evento, str(ruta)))
            raise PermissionError(f'E-16: base fuera de la carpeta de pruebas: {ruta}')
    elif evento in _EVENTOS_RUTA:
        for i in _EVENTOS_RUTA[evento]:
            if i < len(args) and not _permitida(args[i]):
                bloqueadas.append((evento, str(args[i])))
                raise PermissionError(f'E-16: {evento} fuera de la carpeta de pruebas: {args[i]}')
    elif evento == 'socket.getaddrinfo':
        if args and args[0] not in LOCALES:
            bloqueadas.append((evento, str(args[0])))
            raise PermissionError(f'Prueba sin red: no se consulta {args[0]}')
    elif evento == 'socket.connect':
        direccion = args[1] if len(args) > 1 else None
        if isinstance(direccion, tuple) and direccion and direccion[0] not in LOCALES:
            bloqueadas.append((evento, str(direccion)))
            raise PermissionError(f'Prueba sin red: no se conecta a {direccion}')


sys.addaudithook(_gancho)
sys.path.insert(0, str(BACKEND))


class Resultado:
    def __init__(self, nombre):
        self.nombre, self.ok, self.fallas = nombre, 0, []

    def caso(self, codigo, descripcion, condicion, detalle=''):
        if condicion:
            self.ok += 1
            print(f'  OK    {codigo} {descripcion}')
        else:
            self.fallas.append(codigo)
            print(f'  FALLA {codigo} {descripcion} {detalle}')

    def cerrar(self) -> int:
        total = self.ok + len(self.fallas)
        if bloqueadas:
            print(f'  FALLA E-16 el audit hook detuvo {len(bloqueadas)} escrituras o conexiones: {bloqueadas[:5]}')
            self.fallas.append('E-16')
        print(f'{self.nombre}: {self.ok}/{total + (1 if bloqueadas else 0)} OK')
        return 1 if self.fallas else 0
