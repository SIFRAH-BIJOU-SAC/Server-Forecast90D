"""Candado de archivo entre procesos (Windows y Linux): un solo recálculo/publicación a la vez."""
import os
import time
from contextlib import contextmanager
from pathlib import Path


class Ocupado(RuntimeError):
    pass


@contextmanager
def candado(ruta: Path, espera_seg: float = 120.0):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    f = open(ruta, 'a+b')
    try:
        inicio = time.monotonic()
        while True:
            try:
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() - inicio > espera_seg:
                    raise Ocupado('Otra actualización está en curso. Intenta de nuevo en un momento.')
                time.sleep(0.2)
        yield
    finally:
        try:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        f.close()
