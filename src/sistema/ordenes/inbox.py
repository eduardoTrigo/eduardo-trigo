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

from sistema.auditoria import registrar_paso
from sistema.ordenes.modelos import ContratoOrden, Identificador, Revision
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, bloquear, desde_jsonb, documento, huella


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

    def incidentes_listos(self, version_workflow: str, *, limite: int,
                          observar: Callable[[int, float | None], None] | None = None,
                          solo_contexto: bool = False, fuentes_nuevas: tuple[str, ...] = ()) -> tuple[str, ...]:
        """Incluye commits de inbox sin checkpoint y esperas con evidencia nueva."""
        with self.repositorio.transaccion() as db:
            filas = db.execute("""
                WITH entradas AS (
                    SELECT e.correlation_id, min(i.recibido_en) AS primera, count(*) AS recibidas
                    FROM ordenes.evento e JOIN ordenes.inbox i ON i.evento_id = e.id GROUP BY e.correlation_id
                )
                SELECT e.correlation_id, count(*) OVER (),
                    GREATEST(0, EXTRACT(EPOCH FROM clock_timestamp() - min(e.primera) OVER ()))::float8
                FROM entradas e LEFT JOIN ordenes.checkpoint c ON c.thread_id = e.correlation_id
                WHERE (c.thread_id IS NULL OR (c.documento->>'version_workflow' = %s AND (
                    c.documento->>'espera' IS NULL AND c.documento->>'nodo' NOT IN ('aprobada', 'rechazada', 'sin_orden', 'bloqueado')
                    OR c.documento->>'nodo' IN ('espera_evidencia', 'sin_orden', 'pendiente')
                       AND e.recibidas > (c.documento #>> '{estado,caso,recibidas}')::bigint
                    OR c.documento->>'nodo' IN ('espera_evidencia', 'pendiente') AND c.thread_id = ANY(%s)
                ))) AND (NOT %s OR c.thread_id IS NULL OR (
                    c.documento->>'nodo' IN ('contexto', 'espera_evidencia', 'sin_orden')
                    AND c.documento #>> '{estado,huella_modelo}' IS NULL
                    AND c.documento #>> '{estado,acreditacion_operativa}' IS DISTINCT FROM 'true'
                )) ORDER BY e.primera, e.correlation_id LIMIT %s
            """, (version_workflow, list(fuentes_nuevas), solo_contexto, limite)).fetchall()
        if observar is not None:
            cantidad, edad = filas[0][1:] if filas else (0, None)
            observar(cantidad, edad)
        return tuple(correlation_id for correlation_id, _, _ in filas)

    def leer_incidente(self, correlation_id: str, *, limite: int,
                       referencias: tuple[tuple[str, int], ...] = ()) -> tuple[int, tuple[CapturaEscalado, ...]]:
        ids = [ref[0] for ref in referencias]
        revisiones = [ref[1] for ref in referencias]
        with self.repositorio.transaccion() as db:
            filas = db.execute("""
                SELECT e.payload, i.revision, i.evidencia, count(*) OVER ()
                FROM ordenes.evento e JOIN ordenes.inbox i ON i.evento_id = e.id
                WHERE e.correlation_id = %s AND (NOT %s OR (i.evento_id, i.revision) IN (
                    SELECT * FROM unnest(%s::text[], %s::bigint[])
                )) ORDER BY i.recibido_en, e.id, i.revision LIMIT %s
            """, (correlation_id, bool(referencias), ids, revisiones, limite)).fetchall()
        return (filas[0][3] if filas else 0), tuple(
            CapturaEscalado(evento=desde_jsonb(EventoSistema, evento), revision=revision, evidencia=evidencia,
                            correlation_id=correlation_id) for evento, revision, evidencia, _ in filas
        )

    @staticmethod
    def fijar_revision(db, correlation_id: str) -> int:
        """Mantener estable la evidencia hasta el commit de la transacción del llamador."""
        bloquear(db, f"evidencia:{correlation_id}")
        recibidas, = db.execute("""
            SELECT count(*) FROM ordenes.evento e JOIN ordenes.inbox i ON i.evento_id = e.id
            WHERE e.correlation_id = %s
        """, (correlation_id,)).fetchone()
        return recibidas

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
            bloquear(db, f"evidencia:{correlation}")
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
        if creado:
            notas = tuple(dict.fromkeys(captura.evento.nota_ids))
            registrar_paso(correlation_id=correlation, evento_id=evento_id, clase="determinista",
                           etapa="ingreso_incidente", resultado="evidencia" if captura.revision else "escalado",
                           nota_id=notas[0] if len(notas) == 1 else None,
                           notas_relacionadas=notas if len(notas) > 1 else None)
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

    def transferir_lote(self, limite: int) -> None:
        for _ in range(limite):
            if not self.transferir_siguiente():
                break

    def transferir_siguiente(self) -> bool:
        with closing(sqlite3.connect(self.ruta)) as db:
            # El fichero SQLite puede existir antes de que el agente termine su esquema B1.
            tablas = db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' "
                                "AND name IN ('eventos_b1', 'outbox')").fetchone()[0]
            if tablas != 2:
                return False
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
