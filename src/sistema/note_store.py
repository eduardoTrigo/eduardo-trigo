
"""Almacenamiento persistente de notas PIA-3."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from planta_contrato import NotaRecorrida

from sistema.note_latency import registrar


class AlmacenNotas:
    """Persiste notas y controla sus reintentos."""

    MAX_INTENTOS = 3

    def __init__(self, ruta: str | Path):
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._crear_tabla()

    def _conectar(self, *, timeout: float = 5.0):
        db = sqlite3.connect(self.ruta, timeout=timeout)
        db.row_factory = sqlite3.Row
        return db

    def _crear_tabla(self):
        with closing(self._conectar()) as db, db:
            # El lector del relay comparte SQLite con varios productores y consumidores.
            # WAL permite leer el último commit mientras se confirma una escritura.
            db.execute("PRAGMA journal_mode = WAL").fetchone()
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS notas (
                    id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    estado TEXT NOT NULL DEFAULT 'pendiente'
                        CHECK (estado IN (
                            'pendiente',
                            'procesando',
                            'completada'
                        )),
                    intentos INTEGER NOT NULL DEFAULT 0,
                    ultimo_error TEXT,
                    actualizado TEXT NOT NULL
                        DEFAULT CURRENT_TIMESTAMP,
                    proximo_intento REAL NOT NULL DEFAULT 0,
                    transcripcion TEXT
                )
            """)

            columnas = {
                fila["name"]
                for fila in db.execute(
                    "PRAGMA table_info(notas)"
                )
            }

            if "proximo_intento" not in columnas:
                db.execute("""
                    ALTER TABLE notas
                    ADD COLUMN proximo_intento
                    REAL NOT NULL DEFAULT 0
                """)

            if "transcripcion" not in columnas:
                db.execute("ALTER TABLE notas ADD COLUMN transcripcion TEXT")

    def guardar(self, nota: NotaRecorrida, *, timeout: float = 5.0) -> bool:
        solo_evidencia = nota.id.startswith("VIVO-") and not nota.audio_url
        payload = nota.model_dump_json()
        with closing(self._conectar(timeout=timeout)) as db, db:
            if db.execute("SELECT 1 FROM notas WHERE id = ?", (nota.id,)).fetchone():
                return False
            cursor = db.execute(
                """
                INSERT OR IGNORE INTO notas (id, payload, estado)
                VALUES (?, ?, ?)
                """,
                (nota.id, payload, "completada" if solo_evidencia else "pendiente"),
            )
            return cursor.rowcount == 1

    def reclamar_siguiente(self) -> NotaRecorrida | None:
        """Reserva una nota elegible para procesamiento."""

        ahora = time.time()

        with closing(self._conectar()) as db, db:
            fila = db.execute(
                """
                SELECT id, payload, actualizado, intentos
                FROM notas
                WHERE estado = 'pendiente'
                  AND intentos < ?
                  AND proximo_intento <= ?
                ORDER BY proximo_intento, rowid
                LIMIT 1
                """,
                (self.MAX_INTENTOS, ahora),
            ).fetchone()

            if fila is None:
                return None

            nota = NotaRecorrida.model_validate_json(fila["payload"])
            # El UPDATE abre la transacci?n y arbitra el reclamo ante otros consumidores.
            cambio = db.execute("""
                UPDATE notas SET estado = 'procesando', intentos = intentos + 1,
                    actualizado = CURRENT_TIMESTAMP
                WHERE id = ? AND estado = 'pendiente' AND intentos = ? AND proximo_intento <= ?
                """, (fila["id"], fila["intentos"], ahora))
            if cambio.rowcount != 1:
                return None
        registrar(nota.id, "salida_cola_seguridad", intento=fila["intentos"] + 1, reintento=fila["intentos"] > 0,
                  desde_cola_sqlite_utc=fila["actualizado"])
        return nota

    def completar(self, nota_id: str) -> bool:
        with closing(self._conectar()) as db, db:
            cursor = db.execute(
                """
                UPDATE notas
                SET estado = 'completada',
                    ultimo_error = NULL,
                    proximo_intento = 0,
                    actualizado = CURRENT_TIMESTAMP
                WHERE id = ? AND estado = 'procesando'
                """,
                (nota_id,),
            )
            return cursor.rowcount == 1

    def reintentar(self, nota_id: str, error: str) -> bool:
        """Programa el próximo intento con espera progresiva."""

        with closing(self._conectar()) as db, db:
            cambio = db.execute("""
                UPDATE notas SET estado = 'pendiente', ultimo_error = ?,
                    proximo_intento = ? + MIN(1 << MIN(intentos, 6), 60), actualizado = CURRENT_TIMESTAMP
                WHERE id = ? AND estado = 'procesando'
                """, (error[:1000], time.time(), nota_id))
            return cambio.rowcount == 1

    def recuperar_interrumpidas(self) -> int:
        """Devuelve a pendientes las tareas interrumpidas."""

        with closing(self._conectar()) as db, db:
            cursor = db.execute(
                """
                UPDATE notas
                SET estado = 'pendiente',
                    actualizado = CURRENT_TIMESTAMP
                WHERE estado = 'procesando'
                """
            )
            return cursor.rowcount

    def obtener_estado(self, nota_id: str) -> str | None:
        with closing(self._conectar()) as db, db:
            fila = db.execute(
                "SELECT estado FROM notas WHERE id = ?",
                (nota_id,),
            ).fetchone()

            return fila["estado"] if fila else None

    def obtener_transcripcion(self, nota_id: str) -> str | None:
        """Lee el texto duradero de una nota completada, si lo tiene."""
        with closing(self._conectar()) as db, db:
            fila = db.execute(
                """
                SELECT transcripcion
                FROM notas
                WHERE id = ? AND estado = 'completada'
                """,
                (nota_id,),
            ).fetchone()

            return fila["transcripcion"] if fila else None

    def pendientes(self) -> int:
        """Cuenta notas pendientes, incluso las bloqueadas."""

        with closing(self._conectar()) as db, db:
            fila = db.execute("""
                SELECT COUNT(*) AS total
                FROM notas
                WHERE estado = 'pendiente'
            """).fetchone()

            return fila["total"]

    def hay_seguridad_lista(self) -> bool:
        """Detecta notas en ejecución o listas para reclamar sin esperar el bloqueo SQLite."""
        try:
            with closing(sqlite3.connect(self.ruta, timeout=0)) as db:
                return bool(db.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM notas WHERE estado = 'procesando'
                           OR (estado = 'pendiente' AND intentos < ? AND proximo_intento <= ?)
                    )
                """, (self.MAX_INTENTOS, time.time())).fetchone()[0])
        except sqlite3.OperationalError as error:
            # SQLite agrega el subtipo (por ejemplo BUSY_RECOVERY) en los bits altos.
            codigo_primario = getattr(error, "sqlite_errorcode", 0) & 0xff
            if codigo_primario in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                return True
            raise

    def agotadas(self) -> int:
        """Cuenta notas que requieren intervención manual."""

        with closing(self._conectar()) as db, db:
            fila = db.execute(
                """
                SELECT COUNT(*) AS total
                FROM notas
                WHERE estado = 'pendiente'
                  AND intentos >= ?
                """,
                (self.MAX_INTENTOS,),
            ).fetchone()

            return fila["total"]
