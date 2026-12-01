"""Estado de ejecución versionado e independiente del agregado de negocio."""

from typing import Annotated, Literal

from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, Field, JsonValue, model_validator

from sistema.ordenes.modelos import ContratoOrden, Identificador, Revision, TextoNoVacio
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, bloquear, desde_jsonb, documento, json_canonico


class CheckpointOrdenes(ContratoOrden):
    thread_id: Identificador
    correlation_id: Identificador
    version_workflow: Identificador
    version_esquema: Literal[1] = 1
    revision: Revision
    nodo: Identificador
    estado: dict[str, JsonValue]
    espera: TextoNoVacio | None = None
    intentos: Annotated[int, Field(ge=0)] = 0
    deadline: AwareDatetime | None = None
    evidencias: Annotated[tuple[Identificador, ...], Field(max_length=100)] = ()
    comandos_confirmados: Annotated[tuple[Identificador, ...], Field(max_length=100)] = ()

    @model_validator(mode="after")
    def identidad_estable(self):
        if self.thread_id != self.correlation_id:
            raise ValueError("El thread_id debe ser el identificador estable del incidente")
        return self


class RepositorioCheckpoints:
    def __init__(self, repositorio: RepositorioOrdenes):
        self.repositorio = repositorio

    def obtener(self, thread_id: str) -> CheckpointOrdenes | None:
        with self.repositorio.transaccion() as db:
            fila = db.execute("SELECT documento FROM ordenes.checkpoint WHERE thread_id = %s", (thread_id,)).fetchone()
        return desde_jsonb(CheckpointOrdenes, fila[0]) if fila else None

    def guardar(self, checkpoint: CheckpointOrdenes) -> None:
        captura = documento(CheckpointOrdenes.model_validate(checkpoint))
        if len(json_canonico(captura).encode()) > 128 * 1024:
            raise ValueError("El checkpoint excede el tamaño permitido")
        with self.repositorio.transaccion() as db:
            bloquear(db, f"checkpoint:{checkpoint.thread_id}")
            fila = db.execute("SELECT documento FROM ordenes.checkpoint WHERE thread_id = %s",
                              (checkpoint.thread_id,)).fetchone()
            if fila == (captura,):
                return
            anterior = desde_jsonb(CheckpointOrdenes, fila[0]) if fila else None
            if (
                checkpoint.revision != (anterior.revision + 1 if anterior else 0)
                or anterior and anterior.version_workflow != checkpoint.version_workflow
            ):
                raise ConflictoOrden("Revisión o versión de workflow incompatible con el checkpoint")
            comandos = db.execute("""
                SELECT id FROM ordenes.comando WHERE correlation_id = %s AND id = ANY(%s)
            """, (checkpoint.correlation_id, list(checkpoint.comandos_confirmados))).fetchall()
            if {fila[0] for fila in comandos} != set(checkpoint.comandos_confirmados):
                raise ConflictoOrden("El checkpoint solo puede referenciar resultados confirmados de su incidente")
            db.execute("""
                INSERT INTO ordenes.checkpoint (thread_id, correlation_id, revision, documento)
                VALUES (%s, %s, %s, %s) ON CONFLICT (thread_id) DO UPDATE
                SET revision = excluded.revision, documento = excluded.documento
            """, (checkpoint.thread_id, checkpoint.correlation_id, checkpoint.revision, Jsonb(captura)))
