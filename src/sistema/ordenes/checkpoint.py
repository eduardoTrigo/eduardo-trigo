"""Estado de ejecución versionado e independiente del agregado de negocio."""

from typing import Annotated, Literal

from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, Field, JsonValue, model_validator

from sistema.ordenes.estados import Autoridad
from sistema.ordenes.modelos import ContratoOrden, Identificador, Revision, TextoNoVacio
from sistema.plant_tool_models import Sha256
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, bloquear, desde_jsonb, documento, huella, json_canonico


VERSION_WORKFLOW = "e2-04.v1"


class SolicitudRecuperacion(ContratoOrden):
    revision_esperada: Revision
    huella_esperada: Sha256
    motivo: TextoNoVacio


class RegistroRecuperacionPresupuesto(ContratoOrden):
    solicitud: SolicitudRecuperacion
    autoridad: Autoridad
    instante: AwareDatetime
    checkpoint_anterior: dict[str, JsonValue]

    @model_validator(mode="after")
    def auditoria_coherente(self):
        anterior = self.checkpoint_anterior
        if (self.autoridad.rol != "planificador" or not self.autoridad.vigente(self.instante)
                or anterior.get("revision") != self.solicitud.revision_esperada
                or huella(anterior) != self.solicitud.huella_esperada
                or anterior.get("nodo") != "bloqueado" or anterior.get("recuperacion") is not None):
            raise ValueError("Registro de recuperación incompatible")
        return self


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
    aportes_procesados: Sha256 | None = Field(default=None, exclude_if=lambda v: v is None)
    aportes_inspeccion: Annotated[tuple[dict[str, JsonValue], ...], Field(max_length=20, exclude_if=lambda v: not v)] = ()
    comandos_confirmados: Annotated[tuple[Identificador, ...], Field(max_length=100)] = ()
    recuperacion: RegistroRecuperacionPresupuesto | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def identidad_estable(self):
        if self.thread_id != self.correlation_id:
            raise ValueError("El thread_id debe ser el identificador estable del incidente")
        if self.recuperacion is not None:
            anterior = self.recuperacion.checkpoint_anterior
            if ((anterior.get("thread_id"), anterior.get("correlation_id"), anterior.get("version_workflow"))
                    != (self.thread_id, self.correlation_id, self.version_workflow)
                    or self.revision <= self.recuperacion.solicitud.revision_esperada):
                raise ValueError("La recuperación debe conservar la identidad y avanzar revisión")
        return self


class RepositorioCheckpoints:
    def __init__(self, repositorio: RepositorioOrdenes):
        self.repositorio = repositorio

    def obtener(self, thread_id: str) -> CheckpointOrdenes | None:
        with self.repositorio.transaccion() as db:
            return self._obtener(db, thread_id)

    def esperas_comerciales(self):
        with self.repositorio.transaccion() as db:
            return db.execute("""
                SELECT thread_id, documento #>> '{estado,id_acreditacion}',
                  documento #>> '{estado,revision_fuente}', documento #> '{estado,diagnostico,propuesta}'
                FROM ordenes.checkpoint
                WHERE documento #>> '{estado,id_acreditacion}' IS NOT NULL
                  AND (documento->>'nodo' = 'pendiente' OR documento->>'nodo' = 'espera_evidencia'
                       AND documento #>> '{estado,motivo}' = 'hechos_operativos_ausentes')
                ORDER BY thread_id
            """).fetchall()

    def aportes(self, trabajo_id):
        with self.repositorio.transaccion() as db:
            filas = db.execute("""
                SELECT documento->'aportes_inspeccion' FROM ordenes.checkpoint
                WHERE documento #>> '{estado,id_acreditacion}' = %s
            """, (trabajo_id,)).fetchall()
        return filas[0][0] if len(filas) == 1 and filas[0][0] else ()

    def consultar_orden(self, orden_id):
        with self.repositorio.transaccion() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            orden = self.repositorio._obtener(db, orden_id)
            return orden, self._obtener(db, orden.identidad.correlation_id) if orden is not None else None

    @staticmethod
    def _obtener(db, thread_id):
        fila = db.execute("SELECT documento FROM ordenes.checkpoint WHERE thread_id = %s", (thread_id,)).fetchone()
        return desde_jsonb(CheckpointOrdenes, fila[0]) if fila else None

    def guardar(self, checkpoint: CheckpointOrdenes) -> None:
        with self.repositorio.transaccion() as db:
            bloquear(db, f"checkpoint:{checkpoint.thread_id}")
            self._guardar(db, checkpoint, self._obtener(db, checkpoint.thread_id))

    @staticmethod
    def _guardar(db, checkpoint, anterior):
        captura = documento(CheckpointOrdenes.model_validate(checkpoint))
        if len(json_canonico(captura).encode()) > 128 * 1024:
            raise ValueError("El checkpoint excede el tamaño permitido")
        if anterior is not None and documento(anterior) == captura:
            return
        if anterior is not None and anterior.recuperacion is not None:
            if checkpoint.recuperacion != anterior.recuperacion:
                raise ConflictoOrden("No se puede cambiar ni quitar la recuperación registrada")
        elif checkpoint.recuperacion is not None and (
            anterior is None or checkpoint.recuperacion.checkpoint_anterior != documento(anterior)
        ):
            raise ConflictoOrden("La recuperación debe archivar el checkpoint anterior exacto")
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

    def espera_planificador(self, db, orden, *, aprobar):
        identidad = orden.identidad
        bloquear(db, f"checkpoint:{identidad.correlation_id}")
        previo = self._obtener(db, identidad.correlation_id)
        asociado = (previo is not None and previo.version_workflow == VERSION_WORKFLOW
                    and previo.estado.get("orden_id") == identidad.id)
        if aprobar and not (
            asociado and previo.nodo == "pendiente" and previo.espera == "planificador"
            and orden.ultima_transicion is not None
            and orden.ultima_transicion.comando.id in previo.comandos_confirmados
            and (not previo.aportes_inspeccion or previo.aportes_procesados == huella(previo.aportes_inspeccion))
            and isinstance(previo.estado.get("caso"), dict) and "recibidas" in previo.estado["caso"]
        ):
            raise ConflictoOrden("La revisión no tiene un corte de evidencia acreditado")
        return previo if asociado else None

    def resolver_planificador(self, db, previo, comando_id, *, aprobada):
        nodo = "aprobada" if aprobada else "rechazada"
        siguiente = previo.model_copy(update={
            "revision": previo.revision + 1, "nodo": nodo, "espera": None, "intentos": 0,
            "estado": previo.estado | {"motivo": f"{nodo}_por_planificador", "preparacion": None, "solicitud": None},
            "comandos_confirmados": (*previo.comandos_confirmados, comando_id),
        })
        self._guardar(db, siguiente, previo)
