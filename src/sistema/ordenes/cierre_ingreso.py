"""Ingreso QoS 1 y bandeja SQLite de cierres, separados de seguridad."""

import logging
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from time import time

from planta_contrato import NotaCierre
from pydantic import TypeAdapter, ValidationError

from sistema.note_latency import marca, registrar
from sistema.ordenes.cierre_modelos import DetalleCierre
from sistema.ordenes.modelos import Identificador


logger = logging.getLogger(__name__)
_ID = TypeAdapter(Identificador)
_AUDIO = re.compile(r"/media/audios/[A-Za-z0-9_.-]+\.wav")
_FOTO = re.compile(r"/media/fotos/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.(?i:jpe?g|png|webp)")


def validar_nota(payload: bytes) -> NotaCierre:
    if len(payload) > 32_768:
        raise ValueError("NotaCierre demasiado grande")
    nota = NotaCierre.model_validate_json(payload, strict=True)
    _ID.validate_python(nota.id)
    _ID.validate_python(nota.orden_id)
    if (not isinstance(nota.ts, datetime) or nota.ts.utcoffset() is None
            or any(not 0 < len(v.strip()) <= 150 for v in (nota.tecnico, nota.empresa))
            or len(nota.fotos) > 20
            or any(len(r) > 512 or ".." in r or not _FOTO.fullmatch(r) for r in nota.fotos)
            or nota.audio_url is not None and (
                len(nota.audio_url) > 512 or ".." in nota.audio_url or not _AUDIO.fullmatch(nota.audio_url)
            )):
        raise ValueError("Identidad, fecha o rutas inválidas para NotaCierre")
    return nota


class InboxCierres:
    def __init__(self, ruta):
        self.ruta = ruta
        with self._conexion() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS notas_cierre (
                    id TEXT PRIMARY KEY, orden_id TEXT NOT NULL, payload TEXT NOT NULL,
                    estado TEXT NOT NULL DEFAULT 'pendiente', detalle TEXT,
                    colision TEXT, reintentar REAL NOT NULL DEFAULT 0
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS notas_cierre_orden ON notas_cierre (orden_id)")

    @contextmanager
    def _conexion(self):
        with closing(sqlite3.connect(self.ruta, timeout=2)) as db, db:
            yield db

    @contextmanager
    def corte(self):
        """Mantiene el corte de ingreso mientras la Central confirma el comando."""
        with self._conexion() as db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def preparado(self, nota_id):
        with self._conexion() as db:
            fila = db.execute(
                "SELECT payload, detalle, estado FROM notas_cierre WHERE id = ?", (nota_id,),
            ).fetchone()
            if fila is None or fila[1] is None:
                return None
            return NotaCierre.model_validate_json(fila[0]), DetalleCierre.model_validate_json(fila[1]), fila[2]

    def confirmar_validacion(self, nota_id):
        with self._conexion() as db:
            db.execute("""
                UPDATE notas_cierre SET estado = 'completada'
                WHERE id = ? AND estado = 'espera_confirmacion'
            """, (nota_id,))

    def guardar(self, nota: NotaCierre) -> None:
        payload = nota.model_dump_json()
        with self._conexion() as db:
            db.execute("""
                INSERT INTO notas_cierre (id, orden_id, payload) VALUES (?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET estado = 'identificador_en_conflicto',
                    colision = COALESCE(notas_cierre.colision, excluded.payload)
                WHERE notas_cierre.payload <> excluded.payload
            """, (nota.id, nota.orden_id, payload))

    def pendientes(self, limite=10) -> tuple[NotaCierre, ...]:
        with self._conexion() as db:
            filas = db.execute("""
                SELECT payload FROM notas_cierre
                WHERE estado IN ('pendiente', 'espera_orden', 'espera_aprobacion_publicada')
                  AND reintentar <= ? ORDER BY rowid LIMIT ?
            """, (time(), limite)).fetchall()
        return tuple(NotaCierre.model_validate_json(fila[0]) for fila in filas)

    def detalle(self, nota_id):
        with self._conexion() as db:
            fila = db.execute("SELECT detalle FROM notas_cierre WHERE id = ?", (nota_id,)).fetchone()
        return DetalleCierre.model_validate_json(fila[0]) if fila and fila[0] is not None else None

    def actualizar(self, nota_id, estado, *, detalle=None, espera=0):
        with self._conexion() as db:
            cambio = db.execute("""
                UPDATE notas_cierre SET estado = ?, detalle = COALESCE(?, detalle), reintentar = ?
                WHERE id = ? AND (
                    estado IN ('pendiente', 'espera_orden', 'espera_aprobacion_publicada')
                    OR (estado = 'espera_confirmacion' AND ? = 'requiere_nuevo_cierre')
                )
            """, (estado, detalle.model_dump_json() if detalle else None, time() + espera, nota_id, estado))
            return cambio.rowcount == 1

    def estado(self, nota_id):
        with self._conexion() as db:
            fila = db.execute("SELECT estado FROM notas_cierre WHERE id = ?", (nota_id,)).fetchone()
        return fila[0] if fila else None

    def habilitar_pendientes_del_modelo(self):
        with self._conexion() as db:
            db.execute("UPDATE notas_cierre SET estado = 'pendiente' WHERE estado = 'modelo_no_configurado'")

    def estados_orden(self, orden_id):
        with self._conexion() as db:
            filas = db.execute("""
                SELECT id, estado FROM notas_cierre WHERE orden_id = ? ORDER BY rowid DESC LIMIT 20
            """, (orden_id,)).fetchall()
        return [{"nota_id": nota_id, "estado": estado} for nota_id, estado in filas]


def ingresar_cierre(inbox: InboxCierres, payload: bytes) -> bool:
    inicio = marca()
    try:
        nota = validar_nota(payload)
    except (ValidationError, ValueError):
        logger.warning("NotaCierre MQTT inválida")
        return True  # El mensaje inválido es terminal para el transporte.
    try:
        inbox.guardar(nota)
    except sqlite3.Error as error:
        motivo = type(error).__name__
        logger.warning("No se pudo confirmar el ingreso de NotaCierre (%s)", motivo)
        registrar(nota.id, "recepcion_cierre", inicio=inicio, orden_id=nota.orden_id, resultado=motivo)
        return False
    registrar(nota.id, "recepcion_cierre", inicio=inicio, orden_id=nota.orden_id)
    return True
