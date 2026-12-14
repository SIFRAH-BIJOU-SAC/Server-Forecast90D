"""Estado de seguridad compartido entre procesos, en datos/app.sqlite (modo WAL).

Tablas (todas de SEGURIDAD; REPARTO usa otras en el mismo archivo):
  sesiones  sesión propia de la app. Se guarda el SHA-256 del id, nunca el id.
  ingresos  ingresos a medio camino (flujo de msal con state, nonce y PKCE), 10 min, un solo uso. Clave = SHA-256.
  intentos  fallos de ingreso por clave ('ip:…' o 'cuenta:…') y bloqueos vigentes.
  bitacora  ingresos, rechazos, bloqueos, salidas y sesiones vencidas. Sin tokens ni cookies.

Cualquier proceso detrás del balanceador ve lo mismo: el ingreso puede empezar en uno y terminar en otro.
`reloj` da la hora en segundos (time.time); las pruebas lo reemplazan.
"""
import hashlib
import json
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

VIDA_INGRESO_SEG = 600
TOQUE_SEG = 30          # el último uso se escribe a lo más cada 30 s (menos escrituras; precisión de la inactividad ±30 s)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS sesiones (
    id_hash     TEXT PRIMARY KEY,
    correo      TEXT NOT NULL,
    nombre      TEXT NOT NULL,
    oid         TEXT NOT NULL,
    csrf        TEXT NOT NULL,
    creada      REAL NOT NULL,
    ultimo_uso  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ingresos (
    id_hash  TEXT PRIMARY KEY,
    flujo    TEXT NOT NULL,
    creado   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS intentos (
    clave    TEXT NOT NULL,
    tipo     TEXT NOT NULL CHECK (tipo IN ('fallo', 'bloqueo')),
    momento  REAL NOT NULL          -- fallo: cuándo ocurrió; bloqueo: hasta cuándo rige
);
CREATE INDEX IF NOT EXISTS intentos_clave ON intentos (clave, tipo, momento);
CREATE TABLE IF NOT EXISTS bitacora (
    momento  REAL NOT NULL,
    evento   TEXT NOT NULL,
    correo   TEXT NOT NULL DEFAULT '',
    oid      TEXT NOT NULL DEFAULT '',
    ip       TEXT NOT NULL DEFAULT '',
    motivo   TEXT NOT NULL DEFAULT '',
    ruta     TEXT NOT NULL DEFAULT ''
);
"""


def nuevo_id() -> str:
    """Identificador aleatorio de 256 bits, apto para cookie."""
    return secrets.token_urlsafe(32)


def huella(valor: str) -> str:
    """SHA-256 del id: es lo único que se guarda en la base."""
    return hashlib.sha256((valor or '').encode('utf-8')).hexdigest()


@dataclass
class Sesion:
    id_hash: str
    correo: str
    nombre: str
    oid: str
    csrf: str
    creada: float
    ultimo_uso: float


class Almacen:
    def __init__(self, ruta: Path, inactividad_seg: int, tope_seg: int, max_intentos: int, ventana_seg: int,
                 bloqueo_seg: int, reloj=time.time, tope_ip: int = None):
        """max_intentos rige para las claves 'cuenta:…'; tope_ip (técnico, alto) para las 'ip:…' (None = max_intentos)."""
        self.ruta = Path(ruta)
        self.inactividad, self.tope = inactividad_seg, tope_seg
        self.max_intentos, self.ventana, self.bloqueo = max_intentos, ventana_seg, bloqueo_seg
        self.tope_ip = tope_ip or max_intentos
        self.reloj = reloj
        self._local = threading.local()
        self._listo = False
        self._candado = threading.Lock()

    # ── conexión ──
    def _conexion(self) -> sqlite3.Connection:
        """Una conexión por hilo; la base se crea la primera vez que se usa (no al importar)."""
        if not self._listo:
            with self._candado:
                if not self._listo:
                    self.ruta.parent.mkdir(parents=True, exist_ok=True)
                    con = sqlite3.connect(self.ruta, timeout=15, isolation_level=None)
                    con.execute('PRAGMA journal_mode=WAL')
                    con.executescript(ESQUEMA)
                    con.close()
                    self._listo = True
        con = getattr(self._local, 'con', None)
        if con is None:
            con = sqlite3.connect(self.ruta, timeout=15, isolation_level=None, check_same_thread=False)
            con.execute('PRAGMA busy_timeout=15000')
            con.execute('PRAGMA synchronous=NORMAL')
            self._local.con = con
        return con

    def _transaccion(self, funcion):
        """Ejecuta funcion(con) dentro de BEGIN IMMEDIATE … COMMIT (atómico entre procesos)."""
        con = self._conexion()
        con.execute('BEGIN IMMEDIATE')
        try:
            resultado = funcion(con)
            con.execute('COMMIT')
            return resultado
        except BaseException:
            con.execute('ROLLBACK')
            raise

    def modo_diario(self) -> str:
        return self._conexion().execute('PRAGMA journal_mode').fetchone()[0]

    # ── ingresos a medio camino ──
    def guardar_ingreso(self, flujo: dict) -> str:
        """Sale: el id que va en la cookie de ingreso. En la base queda solo su hash."""
        clave = nuevo_id()
        ahora = self.reloj()

        def hacer(con):
            con.execute('DELETE FROM ingresos WHERE creado < ?', (ahora - VIDA_INGRESO_SEG,))
            con.execute('INSERT INTO ingresos VALUES (?, ?, ?)', (huella(clave), json.dumps(flujo), ahora))
        self._transaccion(hacer)
        return clave

    def sacar_ingreso(self, clave: str):
        """Saca el flujo (un solo uso). Sale: el flujo, o None si no existe o venció."""
        if not clave:
            return None
        ahora = self.reloj()

        def hacer(con):
            fila = con.execute('SELECT flujo, creado FROM ingresos WHERE id_hash = ?', (huella(clave),)).fetchone()
            if fila is None:
                return None
            con.execute('DELETE FROM ingresos WHERE id_hash = ?', (huella(clave),))
            return json.loads(fila[0]) if ahora - fila[1] <= VIDA_INGRESO_SEG else None
        return self._transaccion(hacer)

    # ── sesiones ──
    def motivo_vencida(self, creada: float, ultimo_uso: float, ahora: float) -> str:
        if ahora - creada > self.tope:
            return 'tope'
        if ahora - ultimo_uso > self.inactividad:
            return 'inactividad'
        return ''

    def crear_sesion(self, correo: str, nombre: str, oid: str, anterior: str = '') -> str:
        """Abre una sesión con id nuevo (rotación: la sesión anterior del navegador se borra). Sale: el id para la cookie."""
        clave = nuevo_id()
        ahora = self.reloj()

        def hacer(con):
            con.execute('DELETE FROM sesiones WHERE id_hash = ? OR creada < ? OR ultimo_uso < ?',
                        (huella(anterior), ahora - self.tope, ahora - self.inactividad))
            con.execute('INSERT INTO sesiones VALUES (?, ?, ?, ?, ?, ?, ?)',
                        (huella(clave), correo, nombre, oid, secrets.token_urlsafe(32), ahora, ahora))
        self._transaccion(hacer)
        return clave

    def usar_sesion(self, clave: str):
        """Sale: (Sesion, '') si está viva (renueva el último uso), (None, motivo) si venció (se borra),
        (None, '') si no existe."""
        if not clave:
            return None, ''
        con = self._conexion()
        fila = con.execute('SELECT * FROM sesiones WHERE id_hash = ?', (huella(clave),)).fetchone()
        if fila is None:
            return None, ''
        sesion = Sesion(*fila)
        ahora = self.reloj()
        motivo = self.motivo_vencida(sesion.creada, sesion.ultimo_uso, ahora)
        if motivo:
            self._transaccion(lambda c: c.execute('DELETE FROM sesiones WHERE id_hash = ?', (sesion.id_hash,)))
            return None, motivo
        if ahora - sesion.ultimo_uso >= TOQUE_SEG:
            self._transaccion(lambda c: c.execute('UPDATE sesiones SET ultimo_uso = ? WHERE id_hash = ?',
                                                  (ahora, sesion.id_hash)))
            sesion.ultimo_uso = ahora
        return sesion, ''

    def borrar_sesion(self, clave: str):
        """Cierra la sesión. Sale: la sesión borrada o None."""
        if not clave:
            return None

        def hacer(con):
            fila = con.execute('SELECT * FROM sesiones WHERE id_hash = ?', (huella(clave),)).fetchone()
            con.execute('DELETE FROM sesiones WHERE id_hash = ?', (huella(clave),))
            return Sesion(*fila) if fila else None
        return self._transaccion(hacer)

    # ── intentos y bloqueos ──
    def segundos_bloqueo(self, claves) -> int:
        """Segundos que faltan para que se levante el bloqueo más largo de esas claves (0 = sin bloqueo)."""
        claves = [c for c in claves if c]
        if not claves:
            return 0
        ahora = self.reloj()
        marcas = ','.join('?' * len(claves))
        fila = self._conexion().execute(
            f"SELECT MAX(momento) FROM intentos WHERE tipo = 'bloqueo' AND momento > ? AND clave IN ({marcas})",
            (ahora, *claves)).fetchone()
        return 0 if fila[0] is None else max(1, int(fila[0] - ahora + 0.999))

    def registrar_fallo(self, claves) -> list:
        """Suma un fallo a cada clave. Si una llega a su límite dentro de la ventana (tope_ip para 'ip:…', max_intentos
        para las demás), queda bloqueada bloqueo_seg y su conteo vuelve a 0. Sale: las claves que quedaron bloqueadas."""
        claves = [c for c in claves if c]
        ahora = self.reloj()

        def hacer(con):
            bloqueadas = []
            con.execute("DELETE FROM intentos WHERE (tipo = 'fallo' AND momento <= ?) OR (tipo = 'bloqueo' AND momento <= ?)",
                        (ahora - self.ventana, ahora))
            for clave in claves:
                con.execute("INSERT INTO intentos VALUES (?, 'fallo', ?)", (clave, ahora))
                n = con.execute("SELECT COUNT(*) FROM intentos WHERE clave = ? AND tipo = 'fallo' AND momento > ?",
                                (clave, ahora - self.ventana)).fetchone()[0]
                if n >= (self.tope_ip if clave.startswith('ip:') else self.max_intentos):
                    con.execute("DELETE FROM intentos WHERE clave = ? AND tipo = 'fallo'", (clave,))
                    con.execute("INSERT INTO intentos VALUES (?, 'bloqueo', ?)", (clave, ahora + self.bloqueo))
                    bloqueadas.append(clave)
            return bloqueadas
        return self._transaccion(hacer)

    def limpiar_fallos(self, claves):
        """Ingreso correcto: se olvidan los fallos de esas claves (no levanta bloqueos vigentes)."""
        claves = [c for c in claves if c]
        if claves:
            marcas = ','.join('?' * len(claves))
            self._transaccion(lambda c: c.execute(
                f"DELETE FROM intentos WHERE tipo = 'fallo' AND clave IN ({marcas})", tuple(claves)))

    # ── bitácora ──
    def registrar(self, evento: str, ip: str = '', correo: str = '', motivo: str = '', oid: str = '', ruta: str = ''):
        """Agrega un evento. Si no se puede escribir, no detiene la app."""
        try:
            self._transaccion(lambda c: c.execute('INSERT INTO bitacora VALUES (?, ?, ?, ?, ?, ?, ?)',
                                                  (self.reloj(), evento, correo[:320], oid[:64], ip[:64],
                                                   motivo[:200], ruta[:200])))
        except sqlite3.Error as error:
            print(f'AVISO: no se pudo escribir la bitácora: {type(error).__name__}')

    def eventos(self) -> list:
        con = self._conexion()
        return [dict(zip(('momento', 'evento', 'correo', 'oid', 'ip', 'motivo', 'ruta'), f))
                for f in con.execute('SELECT * FROM bitacora ORDER BY rowid')]
