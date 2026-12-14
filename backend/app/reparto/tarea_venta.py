"""Tarea diaria de la venta real DENTRO del servicio (reemplaza al Programador de tareas de Windows) y botón de respaldo del admin.

- Horario (hora local del servidor; APP_VENTA_HORAS, por defecto 08:30,09:00,10:00): la primera hora es la corrida automática;
  las demás son reintentos y solo corren si ninguna corrida del día terminó bien desde la primera hora. Cada hora se intenta una
  sola vez por día (índice único dia × turno). Si el servicio arranca tarde (p. ej. 08:50), corre la hora que ya pasó.
- Varios workers (y el reciclaje solapado de IIS): todos revisan el horario, pero la corrida se toma en una transacción
  BEGIN IMMEDIATE de SQLite (una sola a la vez en todo el servidor). La corrida en curso tiene un vencimiento (lease) que su
  worker renueva cada LATIDO_SEG; si el worker muere, al vencer la corrida queda como fallida y se puede lanzar otra.
- La corrida es un subproceso (mismo python, -I -X utf8, mismo entorno: APP_ENV_ARCHIVO, APP_DATOS, SIFRAH_SQL_*...) de
  jobs/actualizar_venta.py, con tope de tiempo (APP_VENTA_TIMEOUT_MIN, 30). La salida se guarda recortada y sin credenciales.
- Botón del admin: como máximo un lanzamiento cada ESPERA_BOTON_SEG; si ya hay una corrida en curso → EnCurso (409).
- El job corre en un Job Object de Windows (KILL_ON_JOB_CLOSE): el tope de tiempo y la muerte del worker matan también a
  sus nietos. Su entorno no lleva APP_ENTRA_* ni otros secretos de la app (sí SIFRAH_SQL_*).
- APP_TAREA_VENTA=0/false/no/off/falso apaga el horario interno (el botón sigue disponible). Sin versión publicada, el horario no hace nada.
"""
import json
import logging
import os
import re
import secrets
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus

from app.datos import formato
from app.reparto.rutas import carpeta_publicado, ruta_sqlite

registro = logging.getLogger('dashboard')

CARPETA_JOBS = Path(__file__).resolve().parents[2] / 'jobs'
SCRIPT = CARPETA_JOBS / 'actualizar_venta.py'
HORAS_DEFECTO = ('08:30', '09:00', '10:00')
TIMEOUT_MIN_DEFECTO = 30
ESPERA_BOTON_SEG = 120          # máximo un lanzamiento del botón cada 2 minutos
LATIDO_SEG = 15                 # cada cuánto el worker renueva la corrida en curso
LEASE_SEG = 90                  # sin renovar en este tiempo = el worker murió
REVISAR_SEG = 30                # cada cuánto cada worker mira el horario
MAX_SALIDA = 4000               # caracteres guardados de la salida
MAX_DETALLE = 1500
INTENTOS_WAL = 20               # PRAGMA journal_mode=WAL ante «database is locked»: intentos y espera base (s, creciente)
ESPERA_WAL = 0.05

ESQUEMA = (
    """CREATE TABLE IF NOT EXISTS corridas_venta (
        id INTEGER PRIMARY KEY AUTOINCREMENT, dia TEXT NOT NULL, turno TEXT NOT NULL DEFAULT '', origen TEXT NOT NULL,
        quien TEXT NOT NULL DEFAULT '', inicio TEXT NOT NULL, inicio_ts REAL NOT NULL, fin TEXT, resultado TEXT NOT NULL,
        mensaje TEXT NOT NULL DEFAULT '', detalle TEXT NOT NULL DEFAULT '', salida TEXT NOT NULL DEFAULT '',
        venta_hasta TEXT, version TEXT, vence REAL NOT NULL, token TEXT NOT NULL DEFAULT '')""",
    "CREATE UNIQUE INDEX IF NOT EXISTS corridas_venta_turno ON corridas_venta (dia, turno) WHERE turno != ''",
)


def esquema(tabla: str) -> tuple:
    """El mismo esquema de corridas con otro nombre de tabla (la subida al DWH usa corridas_subida_dwh)."""
    return tuple(x.replace('corridas_venta', tabla) for x in ESQUEMA)

MSG_INTERRUMPIDA = 'La actualización se interrumpió porque el servicio se reinició.'
MSG_CONEXION = 'No se pudo conectar con la base de datos.'
MSG_CREDENCIALES = 'Falta configurar el acceso a la base de datos en el servidor.'
MSG_DUPLICADA = 'La venta llegó duplicada desde la base de datos; no se publicó nada.'
MSG_OCUPADO = 'Otra actualización de datos estaba en curso. Intenta de nuevo en unos minutos.'
MSG_GENERICO = 'No se pudo actualizar la venta.'
MSG_RECHAZADO = 'Usuario o contraseña de la base de datos rechazados.'
# solo señales de ODBC/SQL Server (red, driver, login); nada genérico como «OperationalError» (sqlite: «database is locked»)
SENALES_LOGIN = ('Login failed', "'28000'", '[28000]', '(18456)')
SENALES_CONEXION = ('pyodbc.OperationalError', 'pyodbc.InterfaceError', 'HYT00', '08001', '08S01', 'IM002',
                    'TCP Provider', 'Named Pipes Provider', 'Data source name not found', 'Communication link failure',
                    'Login timeout expired', 'network-related', 'getaddrinfo')


class EnCurso(RuntimeError):
    def __init__(self, corrida: dict):
        super().__init__('Ya hay una actualización de la venta en curso.')
        self.corrida = corrida


class Espera(RuntimeError):
    def __init__(self, segundos: int):
        super().__init__(f'Espera {segundos} s antes de volver a actualizar.')
        self.segundos = segundos


# ── saneo y mensajes ──
_PATRONES = (
    (re.compile(r'(?i)odbc_connect=[^\s\'"]+'), 'odbc_connect=***'),
    # lo mismo URL-codificado sin «odbc_connect=» delante («PWD%3D...»), también con espacio codificado delante
    # («%3B%20PWD%3D», «%3B+PWD%3D») y doble codificación («PWD%253D», «%253B»): el valor hasta «%3B», «;», «&», espacio o
    # fin; si empieza con llave codificada («%7B»), hasta la llave de cierre («%7D»; «%7D%7D» = «}» dentro del valor)
    (re.compile(r'(?i)(?:(?<=%3B)|(?<=%253B)|(?<=%20)|(?<=%2520)|(?<=\+)|(?<![A-Za-z0-9]))'
                r'(PWD|PASSWORD|UID|USER(?:\+|%(?:25)*20)ID|USER|SERVER|DATABASE|ADDRESS|ADDR)'
                r'(%(?:25)*3D)(?:%(?:25)*7B(?:%(?:25)*7D%(?:25)*7D|(?!%(?:25)*7D)[^\r\n])*(?:%(?:25)*7D)?'
                r'|(?:(?!%(?:25)*3B)[^;&\s\'"])*)'), r'\1\2***'),
    # clave=valor de una cadena de conexión: el valor completo hasta «;» o fin de línea, o entre llaves {...} («}}» = «}»)
    (re.compile(r'(?i)\b(PWD|PASSWORD|UID|USER ID|USER|SERVER|DATABASE|ADDRESS|ADDR)\s*=\s*(?:\{(?:[^}]|\}\})*\}?|[^;\r\n]*)'),
     r'\1=***'),
    (re.compile(r'([a-z][a-z0-9+.\-]*://)[^\s/@\'"]+@'), r'\1***@'),
    (re.compile(r'(?i)\b(password|secret|token|contraseña)(\s*[:=]\s*)([^\s,;\'")]+)'), r'\1\2***'),
)
# ruta absoluta (C:\..., \\servidor\..., /home/...) → solo el último nombre. Las carpetas pueden tener espacios (una carpeta
# termina en el separador); el nombre final termina en espacio, comilla o «;». Entre comillas, la ruta acaba en la comilla.
_INICIO_RUTA = (r'(?:(?<![\w+.\-])[A-Za-z]:[\\/]+|(?<![\w:/\\])\\\\+'
                r'|(?<![\w:/.\\])/(?=[^\s/"\'<>|*?\\:;][^/"\'<>|*?\\:;\r\n]*/))')
_RUTA = re.compile(_INICIO_RUTA + r'(?:[^"\'<>|*?\\/:;\r\n]+[\\/]+)*([^\s"\'<>|*?\\/:;]*)')
_RUTA_COMILLAS = re.compile(r'(["\'])' + _INICIO_RUTA + r'(?:[^"\'<>|*?\r\n]*[\\/]+)?([^"\'<>|*?\\/\r\n]*)\1')
_SECRETAS = ('SIFRAH_SQL_PASSWORD', 'SIFRAH_SQL_USER', 'SIFRAH_SQL_SERVER', 'SIFRAH_SQL_DATABASE', 'APP_ENTRA_CLIENT_SECRET',
             'APP_ENTRA_CLIENT_ID', 'APP_ENTRA_TENANT_ID')


def _formas(v: str) -> set:
    """Cómo puede aparecer un valor en un mensaje: tal cual, URL, repr/ascii (con cualquier comilla), JSON y bytes."""
    q = v + '\'"'                    # con ambas comillas, repr() usa '...' y escapa la simple: [1:-4] es el valor escapado
    formas = {v, v.strip(), quote_plus(v), quote_plus(v, safe=''), repr(v)[1:-1], ascii(v)[1:-1], repr(q)[1:-4],
              ascii(q)[1:-4], json.dumps(v)[1:-1], json.dumps(v, ensure_ascii=False)[1:-1]}
    for cod in ('utf-8', 'latin-1', 'cp1252'):
        try:
            b = v.encode(cod)
        except UnicodeEncodeError:
            continue
        formas |= {str(b)[2:-1], str(b + b'\'"')[2:-4]}
    return formas


def sanear(texto: str, env: dict = None) -> str:
    """Quita del texto credenciales, cadenas de conexión y rutas de archivo (queda solo el nombre del archivo)."""
    env = os.environ if env is None else env
    valores = {str(env.get(k) or '') for k in _SECRETAS}
    valores |= {str(v) for k, v in env.items() if re.search(r'(?i)password|secret|token|pwd', k) and v}
    formas = set()
    for v in (v for v in valores if len(v.strip()) >= 4):
        for f in _formas(v):                         # dos niveles: p. ej. el repr de una cadena que ya trae el repr
            formas |= {f} | _formas(f)
    for forma in sorted((f for f in formas if len(f.strip()) >= 4), key=len, reverse=True):
        texto = texto.replace(forma, '***')
    for patron, cambio in _PATRONES:
        texto = patron.sub(cambio, texto)
    texto = _RUTA_COMILLAS.sub(lambda m: m.group(1) + m.group(2) + m.group(1), texto)
    return _RUTA.sub(r'\1', texto)


def mensaje_de(texto: str, tiempo_agotado: bool = False, timeout_min: float = 0) -> str:
    """Mensaje claro para el admin a partir de la salida de error del job (nunca la copia: los textos son fijos)."""
    if tiempo_agotado:
        return f'La actualización tardó más de {timeout_min:g} minutos y se detuvo.'
    if 'VentaDuplicada' in texto:
        return MSG_DUPLICADA
    if 'faltan variables en el .env' in texto:
        return MSG_CREDENCIALES
    if any(s.lower() in texto.lower() for s in SENALES_LOGIN):
        return MSG_RECHAZADO
    if any(s.lower() in texto.lower() for s in SENALES_CONEXION):
        return MSG_CONEXION
    if 'Ocupado' in texto or 'Otra actualización está en curso' in texto:
        return MSG_OCUPADO
    return MSG_GENERICO


def _cola(texto: str, n: int) -> str:
    """Últimos n caracteres. Si recorta, descarta además el pedazo cortado del inicio (hasta el primer espacio, «;», «,»
    o «&»), para no dejar a la vista el final de una credencial que quedó partida. Sanear ANTES de llamar a esta función."""
    texto = texto.strip()
    if len(texto) <= n:
        return texto
    cola = texto[-n:]
    if re.match(r'[\s;,&]', texto[-n - 1]):          # el corte cayó justo después de un separador: nada quedó partido
        return '…' + cola
    m = re.search(r'[\s;,&]', cola)
    return '…' + (cola[m.end():] if m else '')


def _horas(texto: str) -> tuple:
    horas = []
    for parte in [p.strip() for p in (texto or '').split(',') if p.strip()]:
        if not re.fullmatch(r'\d{1,2}:\d{2}', parte):
            raise ValueError(f'APP_VENTA_HORAS: {parte!r} no es una hora HH:MM')
        h, m = map(int, parte.split(':'))
        if h > 23 or m > 59:
            raise ValueError(f'APP_VENTA_HORAS: {parte!r} no es una hora válida')
        horas.append(f'{h:02d}:{m:02d}')
    return tuple(sorted(set(horas))) or HORAS_DEFECTO


def _local(d: datetime) -> datetime:
    return d.astimezone()          # naive = hora local del servidor


def venta_publicada(raiz: Path = None):
    """(venta_hasta, versión) de la versión publicada, o (None, None) si aún no hay."""
    raiz = Path(raiz or carpeta_publicado())
    try:
        nombre = formato.leer_vigente(raiz)
        meta = json.loads((raiz / nombre / 'meta.json').read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError, OSError):
        return None, None
    return meta.get('venta_hasta') or meta.get('corte'), nombre


# ── entorno del subproceso: sin secretos de la app que el job no usa ──
_ENV_FUERA = re.compile(r'(?i)^APP_ENTRA_|secret|token|cookie|csrf|sesion|session|api_?key|clave|password|pwd')


def env_job(env: dict) -> dict:
    """Copia del entorno para el job: quita APP_ENTRA_* y cualquier variable con pinta de secreto, salvo SIFRAH_SQL_*
    (las credenciales de la base que el job sí necesita)."""
    return {k: v for k, v in env.items() if k.upper().startswith('SIFRAH_SQL_') or not _ENV_FUERA.search(k)}


# ── grupo de procesos del job: al terminar o al morir el worker, mueren el job y todos sus nietos ──
class _Grupo:
    """Windows: Job Object con JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; el job nace suspendido, entra al Job Object y recién
    entonces arranca (sus nietos nacen dentro). Solo este proceso tiene el handle: si el worker muere, Windows lo cierra y
    mata todo el grupo. Otros sistemas: grupo de procesos propio (start_new_session) y killpg."""
    WIN = os.name == 'nt'

    def __init__(self):
        self.job = None

    def kwargs(self) -> dict:
        if self.WIN:
            return {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0) | 0x4}      # 0x4 = CREATE_SUSPENDED
        return {'start_new_session': True}

    def entrar(self, proc):
        """Mete el proceso (suspendido) en el Job Object y lo reanuda. Si algo falla, mata el proceso y lanza OSError."""
        if not self.WIN:
            return
        import ctypes
        from ctypes import wintypes as w
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        ntdll = ctypes.WinDLL('ntdll')
        k32.CreateJobObjectW.restype = w.HANDLE
        k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, w.LPCWSTR)
        k32.SetInformationJobObject.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
        k32.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)
        ntdll.NtResumeProcess.argtypes = (w.HANDLE,)
        ntdll.NtResumeProcess.restype = ctypes.c_long

        class Basica(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', w.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', w.DWORD),
                        ('Affinity', ctypes.c_size_t), ('PriorityClass', w.DWORD), ('SchedulingClass', w.DWORD)]

        class Extendida(ctypes.Structure):
            _fields_ = [('BasicLimitInformation', Basica), ('IoInfo', ctypes.c_uint64 * 6),
                        ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                        ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]
        try:
            job = k32.CreateJobObjectW(None, None)
            if not job:
                raise ctypes.WinError(ctypes.get_last_error())
            self.job = job
            info = Extendida()
            info.BasicLimitInformation.LimitFlags = 0x2000                                  # KILL_ON_JOB_CLOSE
            if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):   # 9 = ExtendedLimit
                raise ctypes.WinError(ctypes.get_last_error())
            if not k32.AssignProcessToJobObject(job, int(proc._handle)):
                raise ctypes.WinError(ctypes.get_last_error())
            if ntdll.NtResumeProcess(int(proc._handle)) < 0:
                raise OSError('NtResumeProcess falló')
        except BaseException:
            proc.kill()
            proc.wait()
            self.cerrar()
            raise

    def matar(self, proc):
        """Termina el job y todos sus descendientes."""
        if self.WIN:
            if self.job:
                import ctypes
                k32 = ctypes.WinDLL('kernel32', use_last_error=True)
                k32.TerminateJobObject.argtypes = (ctypes.c_void_p, ctypes.c_uint)
                k32.TerminateJobObject(self.job, 1)
            proc.kill()
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                proc.kill()

    def cerrar(self, proc=None):
        """Cierra el Job Object (mata lo que quede vivo del grupo: nietos que sobrevivieron al job)."""
        if not self.WIN and proc is not None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        if self.WIN and self.job:
            import ctypes
            k32 = ctypes.WinDLL('kernel32', use_last_error=True)
            k32.CloseHandle.argtypes = (ctypes.c_void_p,)
            k32.CloseHandle(self.job)
            self.job = None


_APAGADO = {'0', 'false', 'no', 'off', 'falso'}


class TareaVenta:
    TABLA = 'corridas_venta'                    # historial de corridas en SQLite
    EXCLUYENTES = ('corridas_subida_dwh',)      # tablas de otras tareas: si una corre (lease vigente), esta no se lanza
    NOMBRE = 'tarea venta'
    MSG_GENERICO = MSG_GENERICO

    def __init__(self, ruta_db=None, comando=None, horas=HORAS_DEFECTO, timeout_seg=TIMEOUT_MIN_DEFECTO * 60, reloj=None,
                 env=None, activa=True, raiz_publicado=None, latido_seg=LATIDO_SEG, lease_seg=LEASE_SEG,
                 espera_boton_seg=ESPERA_BOTON_SEG, revisar_seg=REVISAR_SEG):
        self._ruta_db = ruta_db
        self.comando = list(comando or [sys.executable, '-I', '-X', 'utf8', str(SCRIPT)])
        self.horas = tuple(horas)
        self.timeout_seg = timeout_seg
        self.reloj = reloj or datetime.now
        self._env = env
        self.activa = activa
        self._raiz = raiz_publicado
        self.latido_seg, self.lease_seg = latido_seg, lease_seg
        self.espera_boton_seg, self.revisar_seg = espera_boton_seg, revisar_seg
        self.parar = threading.Event()
        self._hilo = None
        self._tokens = {}                 # id de corrida → token de quien la tomó (solo ese dueño la renueva y la cierra)

    def validar(self):
        """Error de configuración claro si el latido no alcanza a renovar la corrida antes de que venza."""
        if not self.latido_seg < self.lease_seg:
            raise ValueError(f'tarea venta: el latido ({self.latido_seg:g} s) debe ser menor que el vencimiento de la corrida '
                             f'({self.lease_seg:g} s); si no, otra corrida podría lanzarse mientras esta sigue viva')

    @classmethod
    def desde_env(cls, env: dict = None, **k):
        env = os.environ if env is None else env
        minutos = float(env.get('APP_VENTA_TIMEOUT_MIN') or TIMEOUT_MIN_DEFECTO)
        if minutos <= 0:
            raise ValueError('APP_VENTA_TIMEOUT_MIN debe ser mayor que 0')
        t = cls(horas=_horas(env.get('APP_VENTA_HORAS') or ''), timeout_seg=minutos * 60,
                activa=str(env.get('APP_TAREA_VENTA') or '1').strip().lower() not in _APAGADO, **k)
        t.validar()
        return t

    # ── base ──
    def ruta_db(self) -> Path:
        return Path(self._ruta_db or ruta_sqlite())

    def raiz(self) -> Path:
        return Path(self._raiz or carpeta_publicado())

    def conectar(self) -> sqlite3.Connection:
        ruta = self.ruta_db()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(ruta), timeout=30, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA busy_timeout=30000')
        # cambiar a WAL pide un candado exclusivo que busy_timeout no siempre espera (dos workers abriendo a la vez):
        # se reintenta unas veces con una espera corta
        for intento in range(INTENTOS_WAL):
            try:
                con.execute('PRAGMA journal_mode=WAL')
                break
            except sqlite3.OperationalError as e:
                if 'locked' not in str(e).lower() or intento == INTENTOS_WAL - 1:
                    con.close()
                    raise
                time.sleep(ESPERA_WAL * (intento + 1))
        for tabla in (self.TABLA, *self.EXCLUYENTES):
            for s in esquema(tabla):
                con.execute(s)
        if 'token' not in {c[1] for c in con.execute(f'PRAGMA table_info({self.TABLA})')}:   # tabla de antes del token
            try:
                con.execute(f"ALTER TABLE {self.TABLA} ADD COLUMN token TEXT NOT NULL DEFAULT ''")
            except sqlite3.OperationalError as e:            # otro worker la agregó al mismo tiempo
                if 'duplicate column' not in str(e).lower():
                    raise
        return con

    def _ahora(self):
        a = _local(self.reloj())
        return a, a.timestamp()

    def _vencer(self, con, ts):
        con.execute(f"UPDATE {self.TABLA} SET resultado = 'falla', fin = ?, mensaje = ? WHERE resultado = 'en_curso' AND vence < ?",
                    (datetime.fromtimestamp(ts).astimezone().isoformat(timespec='seconds'), MSG_INTERRUMPIDA, ts))

    # ── tomar una corrida (una sola en todo el servidor) ──
    def tomar(self, origen: str, quien: str = '', turno: str = ''):
        """Registra una corrida en curso y devuelve su id. None si el turno del horario ya se intentó hoy.
        EnCurso si ya hay una en curso; Espera si el botón se presionó hace menos de espera_boton_seg."""
        ahora, ts = self._ahora()
        con = self.conectar()
        try:
            con.execute('BEGIN IMMEDIATE')
            try:
                self._vencer(con, ts)
                f = con.execute(f"SELECT * FROM {self.TABLA} WHERE resultado = 'en_curso' ORDER BY id DESC LIMIT 1").fetchone()
                if f is not None:
                    raise EnCurso(dict(f))
                for otra in self.EXCLUYENTES:            # otra tarea con corrida viva (no vencida) en el servidor
                    f = con.execute(f"SELECT * FROM {otra} WHERE resultado = 'en_curso' AND vence >= ? ORDER BY id DESC LIMIT 1",
                                    (ts,)).fetchone()
                    if f is not None:
                        raise EnCurso(dict(f, tabla=otra))
                dia = ahora.date().isoformat()
                if turno and con.execute(f'SELECT 1 FROM {self.TABLA} WHERE dia = ? AND turno = ?', (dia, turno)).fetchone():
                    con.execute('ROLLBACK')
                    return None
                if origen == 'boton':
                    u = con.execute(f"SELECT MAX(inicio_ts) FROM {self.TABLA} WHERE origen = 'boton'").fetchone()[0]
                    if u is not None and ts - u < self.espera_boton_seg:
                        raise Espera(int(self.espera_boton_seg - (ts - u)) + 1)
                token = secrets.token_hex(16)
                cur = con.execute(f"INSERT INTO {self.TABLA} (dia, turno, origen, quien, inicio, inicio_ts, resultado, vence, "
                                  "token) VALUES (?, ?, ?, ?, ?, ?, 'en_curso', ?, ?)",
                                  (dia, turno, origen, quien, ahora.isoformat(timespec='seconds'), ts, ts + self.lease_seg,
                                   token))
                con.execute('COMMIT')
                self._tokens[cur.lastrowid] = token
                return cur.lastrowid
            except BaseException:
                if con.in_transaction:
                    con.execute('ROLLBACK')
                raise
        finally:
            con.close()

    def _renovar(self, id_):
        _, ts = self._ahora()
        con = self.conectar()
        try:
            con.execute(f"UPDATE {self.TABLA} SET vence = ? WHERE id = ? AND resultado = 'en_curso' AND token = ?",
                        (ts + self.lease_seg, id_, self._tokens.get(id_)))
        finally:
            con.close()

    def _cerrar(self, id_, ok, mensaje='', detalle='', salida=''):
        """Cierra la corrida solo si sigue en curso y es de este dueño (una vencida ya quedó como falla y no se pisa).
        Sale: True si la cerró."""
        ahora, _ = self._ahora()
        venta_hasta, version = venta_publicada(self.raiz())
        con = self.conectar()
        try:
            cur = con.execute(f"UPDATE {self.TABLA} SET resultado = ?, fin = ?, mensaje = ?, detalle = ?, salida = ?, "
                              "venta_hasta = ?, version = ? WHERE id = ? AND resultado = 'en_curso' AND token = ?",
                              ('ok' if ok else 'falla', ahora.isoformat(timespec='seconds'), mensaje, detalle, salida,
                               venta_hasta, version, id_, self._tokens.get(id_)))
            cerrada = cur.rowcount == 1
        finally:
            con.close()
        if cerrada:
            self._tokens.pop(id_, None)
        else:
            registro.warning('%s: la corrida %s ya no estaba en curso a nombre de este worker; no se cambió', self.NOMBRE, id_)
        return cerrada

    # ── correr ──
    def correr(self, id_):
        """Corre el job en un subproceso (bloquea a quien llama) y registra el resultado. Sale: True si terminó bien."""
        env_todo = dict(self._env if self._env is not None else os.environ)
        env = env_job(env_todo)
        env.setdefault('PYTHONIOENCODING', 'utf-8')
        agotado = interrumpido = False
        rc = None
        grupo = _Grupo()
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            try:
                proc = subprocess.Popen(self.comando, cwd=str(CARPETA_JOBS), env=env, stdin=subprocess.DEVNULL, stdout=out,
                                        stderr=err, **grupo.kwargs())
                grupo.entrar(proc)
            except OSError as e:
                self._cerrar(id_, False, self.MSG_GENERICO, sanear(f'No se pudo iniciar: {type(e).__name__}: {e}', env_todo))
                return False
            try:
                limite = time.monotonic() + self.timeout_seg
                while True:
                    try:
                        rc = proc.wait(timeout=min(self.latido_seg, max(0.05, limite - time.monotonic())))
                        break
                    except subprocess.TimeoutExpired:
                        if self.parar.is_set() or time.monotonic() >= limite:
                            interrumpido, agotado = self.parar.is_set(), not self.parar.is_set()
                            grupo.matar(proc)
                            proc.wait()
                            break
                        try:
                            self._renovar(id_)
                        except sqlite3.Error as e:
                            registro.warning('%s: no se pudo renovar la corrida en curso (%s)', self.NOMBRE, type(e).__name__)
            finally:
                if proc.poll() is None:                    # error propio a mitad: no dejar el job vivo
                    grupo.matar(proc)
                    proc.wait()
                grupo.cerrar(proc)                         # y lo que quede del grupo (nietos) muere aquí
            out.seek(0)
            err.seek(0)
            t_out = out.read().decode('utf-8', errors='replace')
            t_err = err.read().decode('utf-8', errors='replace')
        # se sanea el texto COMPLETO y recién después se recorta (un corte dentro de «PWD=...» dejaría el final visible)
        salida = _cola(sanear(t_out + ('\n' + t_err if t_err.strip() else ''), env_todo), MAX_SALIDA)
        if rc == 0 and not (agotado or interrumpido):
            self._cerrar(id_, True, salida=salida)
            registro.info('%s: corrida %s terminó bien', self.NOMBRE, id_)
            return True
        if interrumpido:
            mensaje = MSG_INTERRUMPIDA
        else:
            mensaje = self.mensaje_de(t_err + '\n' + t_out, agotado, self.timeout_seg / 60)
        detalle = _cola(sanear(t_err or t_out, env_todo), MAX_DETALLE)
        self._cerrar(id_, False, mensaje, detalle, salida)
        registro.warning('%s: corrida %s falló: %s', self.NOMBRE, id_, mensaje)
        return False

    def mensaje_de(self, texto: str, tiempo_agotado: bool = False, timeout_min: float = 0) -> str:
        return mensaje_de(texto, tiempo_agotado, timeout_min)

    def lanzar_boton(self, quien: str):
        """Botón del admin: toma la corrida y la corre en un hilo aparte. Sale: id. EnCurso / Espera si no se puede."""
        self.validar()
        id_ = self.tomar('boton', quien)
        threading.Thread(target=self._correr_seguro, args=(id_,), name=f'venta-boton-{id_}', daemon=True).start()
        return id_

    def _correr_seguro(self, id_):
        try:
            self.correr(id_)
        except Exception as e:                                 # nunca deja una corrida en curso por un error propio
            registro.exception('%s: error inesperado', self.NOMBRE)
            try:
                self._cerrar(id_, False, self.MSG_GENERICO, sanear(f'{type(e).__name__}: {e}'))
            except sqlite3.Error:
                pass

    # ── horario ──
    def turno_pendiente(self, con, ahora: datetime):
        """(turno, origen) que toca correr ahora, o None. Toca la última hora ya pasada del día si no se intentó y si ninguna
        corrida del día terminó bien desde la primera hora."""
        pasados = [h for h in self.horas if h <= ahora.strftime('%H:%M')]
        if not pasados:
            return None
        dia = ahora.date().isoformat()
        h0, m0 = map(int, self.horas[0].split(':'))
        desde = ahora.replace(hour=h0, minute=m0, second=0, microsecond=0).timestamp()
        if con.execute(f"SELECT 1 FROM {self.TABLA} WHERE resultado = 'ok' AND inicio_ts >= ? AND dia = ?", (desde, dia)).fetchone():
            return None
        intentados = {r[0] for r in con.execute(f"SELECT turno FROM {self.TABLA} WHERE dia = ? AND turno != ''", (dia,))}
        turno = pasados[-1]
        if turno in intentados:
            return None
        return turno, ('automatica' if turno == self.horas[0] else 'reintento')

    def revisar(self):
        """Un paso del horario (lo llama cada worker cada revisar_seg). Si toca, toma la corrida y la corre aquí mismo.
        Sale: True/False si corrió (resultado), None si no tocaba o la tomó otro worker."""
        if not self.activa or not (self.raiz() / 'VERSION').exists():
            return None
        ahora, ts = self._ahora()
        con = self.conectar()
        try:
            self._vencer(con, ts)
            pendiente = self.turno_pendiente(con, ahora)
        finally:
            con.close()
        if pendiente is None:
            return None
        try:
            id_ = self.tomar(pendiente[1], turno=pendiente[0])
        except EnCurso:
            return None
        if id_ is None:
            return None
        registro.info('tarea venta: corrida %s (%s %s)', id_, pendiente[1], pendiente[0])
        return self.correr(id_)

    def iniciar(self):
        """Hilo del horario (uno por worker). Lo detiene detener()."""
        if not self.activa or self._hilo is not None:
            return
        self.validar()

        def bucle():
            while not self.parar.wait(self.revisar_seg):
                try:
                    self.revisar()
                except Exception:
                    registro.exception('tarea venta: error al revisar el horario')

        self._hilo = threading.Thread(target=bucle, name='venta-horario', daemon=True)
        self._hilo.start()
        registro.info('tarea venta: horario interno activo (%s)', ', '.join(self.horas))

    def detener(self):
        self.parar.set()

    # ── estado para el admin ──
    def estado(self) -> dict:
        ahora, ts = self._ahora()
        con = self.conectar()
        try:
            self._vencer(con, ts)
            curso = con.execute(f"SELECT * FROM {self.TABLA} WHERE resultado = 'en_curso' ORDER BY id DESC LIMIT 1").fetchone()
            ultima = con.execute(f"SELECT * FROM {self.TABLA} WHERE resultado != 'en_curso' ORDER BY id DESC LIMIT 1").fetchone()
            u_boton = con.execute(f"SELECT MAX(inicio_ts) FROM {self.TABLA} WHERE origen = 'boton'").fetchone()[0]
        finally:
            con.close()
        venta_hasta, version = venta_publicada(self.raiz())

        def vista(f):
            claves = ('id', 'origen', 'quien', 'turno', 'inicio', 'fin', 'resultado', 'mensaje', 'detalle', 'venta_hasta')
            return None if f is None else {k: f[k] for k in claves}

        espera = int(self.espera_boton_seg - (ts - u_boton)) + 1 if u_boton is not None and ts - u_boton < self.espera_boton_seg else 0
        return {'en_curso': vista(curso), 'ultima': vista(ultima), 'venta_hasta': venta_hasta, 'version': version,
                'espera_seg': espera, 'horas': list(self.horas), 'horario_activo': self.activa}


_tarea = None
_lock = threading.Lock()


def obtener() -> TareaVenta:
    """Instancia por proceso con la configuración del entorno (la usan las rutas si la app no puso otra)."""
    global _tarea
    with _lock:
        if _tarea is None:
            _tarea = TareaVenta.desde_env()
        return _tarea
