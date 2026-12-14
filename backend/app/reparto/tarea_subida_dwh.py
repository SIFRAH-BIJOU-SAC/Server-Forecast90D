"""Botón del admin «Subir pronóstico al DWH»: corre jobs/subir_pronostico_dwh.py (escribe) con la misma infraestructura de la
tarea de la venta real (tarea_venta.TareaVenta): corrida única tomada en SQLite con lease, subproceso en Job Object de Windows
con tope de tiempo, salida saneada y entorno sin secretos de Entra. Historial en la tabla corridas_subida_dwh.
- Sin horario: solo botón (iniciar/revisar no hacen nada).
- Excluyente con la venta real: si una corre, la otra no se lanza (EnCurso → 409).
- Tope de tiempo: APP_SUBIDA_DWH_TIMEOUT_MIN (30). Un lanzamiento cada ESPERA_BOTON_SEG (429 si antes).
- El resultado (filas borradas/insertadas, coincide) sale de la última línea «RESUMEN_JSON {...}» de la salida del job."""
import json
import os
import sys
import threading

from app.reparto import subida_dwh as sd
from app.reparto import tarea_venta as tv

SCRIPT = tv.CARPETA_JOBS / 'subir_pronostico_dwh.py'
TIMEOUT_MIN_DEFECTO = 30
MSG_GENERICO = 'No se pudo subir el pronóstico al DWH.'
MSG_DETENIDO = 'El pronóstico no pasó los controles; no se escribió nada en el DWH.'
MSG_NO_COINCIDE = 'Se escribió en el DWH, pero la tabla no quedó igual a lo calculado.'
MARCA = 'RESUMEN_JSON '


def resumen_de(salida: str):
    """Resumen del job (dict) a partir de su salida guardada, o None."""
    for linea in reversed((salida or '').splitlines()):
        if linea.startswith(MARCA):
            try:
                r = json.loads(linea[len(MARCA):])
            except ValueError:
                return None
            return r if isinstance(r, dict) else None
    return None


class TareaSubidaDwh(tv.TareaVenta):
    TABLA = 'corridas_subida_dwh'
    EXCLUYENTES = ('corridas_venta',)
    NOMBRE = 'subida dwh'
    MSG_GENERICO = MSG_GENERICO

    def __init__(self, comando=None, timeout_seg=TIMEOUT_MIN_DEFECTO * 60, **k):
        k.pop('horas', None)
        k['activa'] = False
        super().__init__(comando=comando or [sys.executable, '-I', '-X', 'utf8', str(SCRIPT)], timeout_seg=timeout_seg, **k)

    @classmethod
    def desde_env(cls, env: dict = None, **k):
        env = os.environ if env is None else env
        minutos = float(env.get('APP_SUBIDA_DWH_TIMEOUT_MIN') or TIMEOUT_MIN_DEFECTO)
        if minutos <= 0:
            raise ValueError('APP_SUBIDA_DWH_TIMEOUT_MIN debe ser mayor que 0')
        t = cls(timeout_seg=minutos * 60, **k)
        t.validar()
        return t

    def iniciar(self):                      # sin horario automático: solo botón
        return None

    def revisar(self):
        return None

    def mensaje_de(self, texto: str, tiempo_agotado: bool = False, timeout_min: float = 0) -> str:
        if tiempo_agotado:
            return f'La subida tardó más de {timeout_min:g} minutos y se detuvo.'
        if 'DETENIDO' in texto:
            return MSG_DETENIDO
        if 'NO_COINCIDE' in texto:
            return MSG_NO_COINCIDE
        m = tv.mensaje_de(texto)
        return m if m in (tv.MSG_CREDENCIALES, tv.MSG_RECHAZADO, tv.MSG_CONEXION) else MSG_GENERICO

    def lanzar_boton(self, quien: str):
        self.validar()
        id_ = self.tomar('boton', quien)
        threading.Thread(target=self._correr_seguro, args=(id_,), name=f'subida-dwh-{id_}', daemon=True).start()
        return id_

    def estado(self) -> dict:
        """{en_curso, ultima, version, espera_seg, vista_previa}; ultima lleva `resumen` (o None)."""
        base = super().estado()
        con = self.conectar()
        try:
            f = con.execute(f"SELECT id, salida FROM {self.TABLA} WHERE resultado != 'en_curso' ORDER BY id DESC LIMIT 1").fetchone()
        finally:
            con.close()
        ultima = base['ultima']
        if ultima is not None:
            ultima = {k: v for k, v in ultima.items() if k not in ('turno', 'venta_hasta')}
            ultima['resumen'] = resumen_de(f['salida']) if f is not None and f['id'] == ultima['id'] else None
        curso = base['en_curso']
        if curso is not None:
            curso = {k: v for k, v in curso.items() if k not in ('turno', 'venta_hasta')}
        hoy = self._ahora()[0].date()
        return {'en_curso': curso, 'ultima': ultima, 'version': base['version'], 'espera_seg': base['espera_seg'],
                'vista_previa': sd.vista_previa(self.raiz(), hoy)}


_tarea = None
_lock = threading.Lock()


def obtener() -> TareaSubidaDwh:
    global _tarea
    with _lock:
        if _tarea is None:
            _tarea = TareaSubidaDwh.desde_env()
        return _tarea
