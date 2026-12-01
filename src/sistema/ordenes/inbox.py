"""Entrega de escalados B1 desde SQLite después de confirmar el inbox PostgreSQL."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from planta_contrato import EventoSistema, TipoEvento
from psycopg.types.json import Jsonb
from pydantic import JsonValue, model_validator

from sistema.ordenes.modelos import ContratoOrden, Identificador, Revision
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, bloquear, documento, huella


class CapturaEscalado(ContratoOrden):
    evento: EventoSistema
    revision: Revision
    evidencia: dict[str, JsonValue] | None = None
    correlation_id: Identificador | None = None

    @model_validator(mode="after")
    def alcance(self):
        if self.evento.tipo != TipoEvento.escalado or not self.evento.id or self.evento.ts.utcoffset() is None:
            raise ValueError("El inbox requiere un escalado identificado y fechado")
        if (self.revision == 0) != (self.evidencia is None):
            raise ValueError("La revisión inicial contiene el evento y las siguientes contienen evidencia")
        return self


def correlacion_de(evento_id: str) -> str:
    return f"INC-{uuid5(NAMESPACE_URL, f'pia3:escalado:{evento_id}').hex}"


class InboxOrdenes:
    def __init__(self, repositorio: RepositorioOrdenes):
        self.repositorio = repositorio

    def recibir(self, captura: CapturaEscalado) -> str:
        captura = CapturaEscalado.model_validate(captura)
        evento = documento(captura.evento)
        evento_id = captura.evento.id
        with self.repositorio.transaccion() as db:
            bloquear(db, f"evento:{evento_id}")
            previo = db.execute("""
                SELECT correlation_id, payload FROM ordenes.evento WHERE id = %s
            """, (evento_id,)).fetchone()
            correlation = captura.correlation_id or (previo[0] if previo else correlacion_de(evento_id))
            if previo is None:
                if captura.revision:
                    raise ConflictoOrden("La evidencia necesita el escalado inicial")
                db.execute("INSERT INTO ordenes.incidente VALUES (%s) ON CONFLICT DO NOTHING", (correlation,))
                db.execute("INSERT INTO ordenes.evento VALUES (%s, %s, %s)", (evento_id, correlation, Jsonb(evento)))
            elif previo != (correlation, evento):
                raise ConflictoOrden("El escalado ya existe con otro contenido o incidente")

            firma = huella({"evento": evento, "evidencia": captura.evidencia, "correlation_id": correlation})
            evidencia = Jsonb(captura.evidencia) if captura.evidencia is not None else None
            creado = db.execute("""
                INSERT INTO ordenes.inbox (evento_id, revision, evidencia, huella)
                VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING huella
            """, (evento_id, captura.revision, evidencia, firma)).fetchone()
            if not creado:
                guardado = db.execute("""
                    SELECT huella FROM ordenes.inbox WHERE evento_id = %s AND revision = %s
                """, (evento_id, captura.revision)).fetchone()
                if guardado != (firma,):
                    raise ConflictoOrden("La revisión de evidencia ya existe con otro contenido")
        return correlation


class TraspasoB1:
    def __init__(self, ruta: str | Path, recibir: Callable[[CapturaEscalado], object]):
        self.ruta = ruta
        self.recibir = recibir
        with closing(sqlite3.connect(ruta)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS entregas_ordenes_b1 (
                    evento_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    detalle TEXT,
                    contexto TEXT,
                    PRIMARY KEY (evento_id, revision)
                )
            """)

    def transferir_siguiente(self) -> bool:
        with closing(sqlite3.connect(self.ruta)) as db:
            fila = db.execute("""
                WITH candidatas AS (
                    SELECT e.rowid AS secuencia, o.id, o.payload, 0 AS revision,
                           NULL AS detalle, NULL AS contexto
                    FROM eventos_b1 e JOIN outbox o USING (id)
                    WHERE o.es_b1 = 1 AND json_extract(o.payload, '$.tipo') = 'Escalado'
                    UNION ALL
                    SELECT e.rowid, o.id, o.payload, e.intentos_contexto + 1, e.detalle, e.contexto
                    FROM eventos_b1 e JOIN outbox o USING (id)
                    WHERE o.es_b1 = 1 AND json_extract(o.payload, '$.tipo') = 'Escalado'
                )
                SELECT c.id, c.revision, c.payload, c.detalle, c.contexto
                FROM candidatas c LEFT JOIN entregas_ordenes_b1 a
                    ON a.evento_id = c.id AND a.revision = c.revision
                WHERE a.evento_id IS NULL OR a.payload IS NOT c.payload
                    OR a.detalle IS NOT c.detalle OR a.contexto IS NOT c.contexto
                ORDER BY c.secuencia, c.revision LIMIT 1
            """).fetchone()
        if fila is None:
            return False
        evento_id, revision, payload, detalle, contexto = fila
        evento = EventoSistema.model_validate_json(payload, strict=True)
        if evento_id != evento.id:
            raise ConflictoOrden("La identidad del escalado SQLite es inconsistente")
        evidencia = {"detalle": json.loads(detalle), "contexto": contexto} if revision else None
        self.recibir(CapturaEscalado(evento=evento, revision=revision, evidencia=evidencia))
        # El receptor devuelve control tras el commit remoto. Una caída deja esta revisión elegible para replay.
        with closing(sqlite3.connect(self.ruta)) as db, db:
            db.execute("""
                INSERT INTO entregas_ordenes_b1 VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
            """, fila)
        return True
