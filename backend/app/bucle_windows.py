"""Bucle de eventos para varios workers de uvicorn en Windows (iis/iniciar_servidor.py lo usa; solo Windows).

Problema (medido 10-12-2026 con uvicorn 0.54, Python 3.14, --workers 2, bucle por defecto): los workers comparten el
socket que escucha. Cuando llega una conexión nueva se despiertan los dos; uno la toma y el otro queda detenido dentro
de accept() hasta que llega otra conexión nueva. Mientras tanto ese worker no atiende las conexiones que ya tenía
abiertas (IIS las mantiene abiertas): pedidos colgados de segundos o más, según el tráfico. Volver a fijar el modo no
bloqueante antes de accept() no lo evita, y el bucle Proactor (IOCP) tampoco sirve (el segundo worker falla al aceptar).

Solución: un solo worker acepta a la vez (candado de archivo entre procesos, sin espera) y solo si el socket tiene una
conexión pendiente en ese momento; acepta una por turno. Así accept() nunca espera. El que no obtiene el candado sigue
atendiendo lo suyo; si quedó otra conexión pendiente, el socket sigue «listo» y se intenta en la vuelta siguiente.
"""
import asyncio
import msvcrt
import os
import select
from pathlib import Path

_CARPETA = Path(__file__).resolve().parents[2] / 'datos'           # dashboard/datos (o APP_DATOS)
_fd = None


def _candado() -> int:
    global _fd
    if _fd is None:
        carpeta = Path(os.environ.get('APP_DATOS') or _CARPETA)
        carpeta.mkdir(parents=True, exist_ok=True)
        _fd = os.open(carpeta / 'aceptar.lock', os.O_RDWR | os.O_CREAT)
    return _fd


class BucleWindows(asyncio.SelectorEventLoop):
    def _accept_connection(self, protocol_factory, sock, *args, **kwargs):
        fd = _candado()
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return                                    # otro worker está aceptando en este instante
        try:
            if not select.select([sock], [], [], 0)[0]:
                return                                # la conexión ya la tomó otro worker
            args = list(args)
            if len(args) >= 3:
                args[2] = 0                           # backlog = 0 → un solo accept() por turno
            else:
                kwargs['backlog'] = 0
            return super()._accept_connection(protocol_factory, sock, *args, **kwargs)
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
