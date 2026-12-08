
"""Transacción atómica entre notas y alertas PIA-3."""

import sqlite3
import time
from contextlib import closing

from planta_contrato import EventoSistema, MensajeTablet, Topicos

from sistema.note_store import AlmacenNotas


def completar_con_alertas(
    almacen: AlmacenNotas,
    nota_id: str,
    eventos: list[EventoSistema],
    tablet: MensajeTablet | None,
    *,
    transcripcion: str | None = None,
) -> bool:
    """Guarda alertas, la transcripción opcional y el cierre en un solo commit.

    Requiere que notas y outbox estén en el mismo archivo SQLite.
    """

    if eventos and tablet is None:
        raise ValueError("Una alerta requiere aviso de tablet")

    if tablet is not None and not eventos:
        raise ValueError("Aviso de tablet sin eventos")

    publicaciones = [
        (evento.id, Topicos.EVENTOS, evento.model_dump_json())
        for evento in eventos
    ]

    if tablet is not None:
        publicaciones.append(
            (
                tablet.id,
                Topicos.TABLET,
                tablet.model_dump_json(),
            )
        )

    try:
        return _guardar(almacen, nota_id, transcripcion, publicaciones)
    except sqlite3.OperationalError as error:
        if (getattr(error, "sqlite_errorcode", 0) & 0xff) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise
        time.sleep(0.05)
        return _guardar(almacen, nota_id, transcripcion, publicaciones, timeout=0.25)


def _guardar(almacen, nota_id, transcripcion, publicaciones, *, timeout=5.0):
    with closing(sqlite3.connect(almacen.ruta, timeout=timeout)) as db, db:
        cambio = db.execute("""
            UPDATE notas SET estado = 'completada', transcripcion = ?, ultimo_error = NULL,
                actualizado = CURRENT_TIMESTAMP WHERE id = ? AND estado = 'procesando'
            """, (transcripcion, nota_id))
        if cambio.rowcount != 1:
            return False

        for identificador, topico, payload in publicaciones:
            existente = db.execute(
                """
                SELECT topico, payload
                FROM outbox
                WHERE id = ?
                """,
                (identificador,),
            ).fetchone()

            if existente is not None:
                if existente != (topico, payload):
                    raise ValueError(
                        f"Conflicto de contenido: {identificador}"
                    )
                continue

            db.execute(
                """
                INSERT INTO outbox (id, topico, payload)
                VALUES (?, ?, ?)
                """,
                (identificador, topico, payload),
            )

        return True
