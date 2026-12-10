"""Revisiones durables del dominio de órdenes sobre Psycopg."""

import hashlib
import json
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import TypeVar

from planta_contrato import EstadoOrden, Topicos
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from sistema.ordenes.estados import OrdenTrabajo, crear_borrador
from sistema.ordenes.proyeccion import proyectar_orden
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion
from sistema.postgres import ConfiguracionPostgres, conectar_postgres


VERSION_PERSISTENCIA = 1
Modelo = TypeVar("Modelo", bound=BaseModel)
VerificarOperacion = Callable[[Connection], datetime]


class ConflictoOrden(RuntimeError):
    """La identidad, revisión o evidencia no coincide con la guardada."""


class InspeccionYaPendiente(ConflictoOrden):
    """La inspección no invasiva equivalente ya está pendiente de decisión humana."""


def _misma_inspeccion_pendiente(orden, previa):
    # No confundir una repetición operativa con nueva evidencia visual o un cambio de riesgo.
    return bool(orden.plan is not None and previa.plan is not None
                and orden.plan.tareas == previa.plan.tareas == ("I-VIB",)
                and orden.plan.equipo == previa.plan.equipo
                and not orden.plan.detiene_equipo and not previa.plan.detiene_equipo
                and not orden.plan.reduce_inyeccion and not previa.plan.reduce_inyeccion
                and orden.plan.ejecutor == previa.plan.ejecutor
                and orden.plan.repuestos == previa.plan.repuestos == ()
                and previa.estado in (EstadoOrden.borrador, EstadoOrden.pendiente)
                and previa.evaluacion is not None
                and previa.evaluacion.estado_propuesto == EstadoOrden.pendiente
                and orden.evaluacion is not None
                and orden.evaluacion.estado_propuesto == EstadoOrden.pendiente
                and orden.evaluacion.estado_riesgo_visual == "sin_fotos"
                and (previa.reevaluacion_pendiente or previa.evaluacion).estado_riesgo_visual == "sin_fotos")


def documento(modelo: BaseModel) -> dict:
    return modelo.model_dump(mode="json")


def json_canonico(valor) -> str:
    return json.dumps(valor, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def desde_jsonb(modelo: type[Modelo], valor: dict) -> Modelo:
    # La validación JSON estricta recupera Decimal, fechas, enums y tuplas de sus formas de transporte.
    return modelo.model_validate_json(json_canonico(valor), strict=True)


def huella(valor) -> str:
    return hashlib.sha256(json_canonico(valor).encode()).hexdigest()


def bloquear(db, clave: str) -> None:
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 49))", (clave,))


class RepositorioOrdenes:
    def __init__(self, config: ConfiguracionPostgres):
        self.config = config

    @contextmanager
    def transaccion(self):
        with conectar_postgres(self.config, timeout_sentencia_ms=5000) as db:
            db.execute("SET LOCAL lock_timeout = '3s'")
            db.execute("SET LOCAL idle_in_transaction_session_timeout = '10s'")
            yield db

    def guardar_borrador(self, entrada: EvaluacionAprobacion,
                         *, verificar: VerificarOperacion | None = None) -> OrdenTrabajo:
        orden = crear_borrador(entrada)
        identidad = orden.identidad
        captura = documento(entrada)
        with self.transaccion() as db:
            bloquear(db, f"orden:{identidad.id}")
            previo = self._borrador_confirmado(db, orden, captura)
            if previo is not None:
                return previo
            if verificar is not None:
                verificar(db)

            asociados = db.execute("""
                SELECT id FROM ordenes.evento WHERE correlation_id = %s AND id = ANY(%s)
            """, (identidad.correlation_id, list(identidad.evento_ids))).fetchall()
            if {fila[0] for fila in asociados} != set(identidad.evento_ids):
                raise ConflictoOrden("La orden requiere eventos registrados para su incidente")
            actual = self._obtener(db, identidad.id)
            if actual is None:
                if (orden.plan is not None and orden.plan.tareas == ("I-VIB",)
                        and orden.evaluacion is not None and orden.evaluacion.estado_riesgo_visual == "sin_fotos"):
                    # Serializa la creación de inspecciones sobre el mismo equipo, sin modificar la orden previa.
                    bloquear(db, f"inspeccion-pendiente:{orden.plan.equipo}:I-VIB")
                    filas = db.execute("""
                        SELECT r.documento, r.version, r.costo_usd FROM ordenes.orden o
                        JOIN ordenes.revision r ON (r.orden_id, r.revision) = (o.id, o.revision)
                        WHERE o.id <> %s AND r.estado = ANY(%s) AND r.documento #>> '{plan,equipo}' = %s
                        AND r.documento #> '{plan,tareas}' = '["I-VIB"]'::jsonb
                        ORDER BY o.id
                    """, (identidad.id, [EstadoOrden.borrador.value, EstadoOrden.pendiente.value], orden.plan.equipo)).fetchall()
                    for fila in filas:
                        previa = self._decodificar(fila)
                        if _misma_inspeccion_pendiente(orden, previa):
                            raise InspeccionYaPendiente(f"inspeccion_equivalente_pendiente:{previa.identidad.id}")
                if identidad.revision != 0:
                    raise ConflictoOrden("La primera revisión del borrador debe ser cero")
                db.execute("""
                    INSERT INTO ordenes.orden (id, correlation_id, revision) VALUES (%s, %s, %s)
                """, (identidad.id, identidad.correlation_id, identidad.revision))
                self._insertar_revision(db, orden, captura)
            else:
                if (
                    actual.estado != EstadoOrden.borrador
                    or identidad != actual.identidad.model_copy(update={"revision": actual.identidad.revision + 1})
                    or orden.ts.astimezone(timezone.utc) < actual.ts.astimezone(timezone.utc)
                ):
                    raise ConflictoOrden("El borrador no continúa la identidad y revisión actuales")
                if not entrada.catalogo.compatible_con(self._snapshot(db, identidad.id, actual.identidad.revision).catalogo):
                    raise ConflictoOrden("El catálogo cambia la topología o reutiliza una revisión con otros datos")
                self._avanzar(db, actual, orden, captura)
            if orden.plan is not None:
                self._encolar(db, orden)
        return orden

    def recuperar_borrador(self, entrada: EvaluacionAprobacion) -> OrdenTrabajo | None:
        with self.transaccion() as db:
            return self._borrador_confirmado(db, crear_borrador(entrada), documento(entrada))

    @staticmethod
    def _borrador_confirmado(db, orden: OrdenTrabajo, captura: dict) -> OrdenTrabajo | None:
        identidad = orden.identidad
        anterior = db.execute("""
            SELECT documento, snapshot, version FROM ordenes.revision WHERE orden_id = %s AND revision = %s
        """, (identidad.id, identidad.revision)).fetchone()
        if anterior is None:
            return None
        previo, snapshot, version = anterior
        if version != VERSION_PERSISTENCIA or snapshot != captura or desde_jsonb(OrdenTrabajo, previo) != orden:
            raise ConflictoOrden("La revisión ya existe con otro contenido")
        return orden

    def obtener(self, orden_id: str, revision: int | None = None) -> OrdenTrabajo | None:
        with self.transaccion() as db:
            return self._obtener(db, orden_id, revision)

    def listar(self, despues_de: str = "", *, limite: int = 20) -> tuple[OrdenTrabajo, ...]:
        with self.transaccion() as db:
            filas = db.execute("""
                SELECT r.documento, r.version, r.costo_usd FROM ordenes.orden o
                JOIN ordenes.revision r ON (r.orden_id, r.revision) = (o.id, o.revision)
                WHERE o.id > %s ORDER BY o.id LIMIT %s
            """, (despues_de, limite)).fetchall()
            return tuple(self._decodificar(fila) for fila in filas)

    @staticmethod
    def _obtener(db, orden_id: str, revision: int | None = None) -> OrdenTrabajo | None:
        if revision is None:
            fila = db.execute("""
                SELECT r.documento, r.version, r.costo_usd FROM ordenes.orden o
                JOIN ordenes.revision r ON (r.orden_id, r.revision) = (o.id, o.revision)
                WHERE o.id = %s
            """, (orden_id,)).fetchone()
        else:
            fila = db.execute("""
                SELECT documento, version, costo_usd FROM ordenes.revision WHERE orden_id = %s AND revision = %s
            """, (orden_id, revision)).fetchone()
        return RepositorioOrdenes._decodificar(fila) if fila else None

    @staticmethod
    def _decodificar(fila) -> OrdenTrabajo:
        if fila[1] != VERSION_PERSISTENCIA:
            raise ConflictoOrden("Versión de persistencia de orden incompatible")
        orden = desde_jsonb(OrdenTrabajo, fila[0])
        if orden.costo_repuestos_usd != fila[2]:
            raise ConflictoOrden("El costo persistido no coincide con la evaluación de la revisión")
        return orden

    @staticmethod
    def _snapshot(db, orden_id: str, revision: int) -> EvaluacionAprobacion:
        fila = db.execute("""
            SELECT snapshot FROM ordenes.revision WHERE (orden_id, revision) = (%s, %s)
        """, (orden_id, revision)).fetchone()
        if not fila or fila[0] is None:
            raise ConflictoOrden("La revisión carece de su snapshot de evaluación")
        return desde_jsonb(EvaluacionAprobacion, fila[0])

    @staticmethod
    def _antecedentes_graves(db, orden_id: str, revision: int) -> tuple[EvaluacionAprobacion, ...]:
        filas = db.execute("""
            SELECT snapshot FROM ordenes.revision WHERE orden_id = %s AND revision <= %s
            AND snapshot IS NOT NULL
            AND COALESCE(documento #> '{reevaluacion_pendiente,motivos}', documento #> '{evaluacion,motivos}')
                @> '[{"codigo":"danio_estructural_grave"}]'::jsonb
            ORDER BY revision DESC
        """, (orden_id, revision)).fetchall()
        return tuple(desde_jsonb(EvaluacionAprobacion, snapshot) for (snapshot,) in filas)

    @staticmethod
    def _insertar_revision(db, orden: OrdenTrabajo, snapshot: dict | None) -> None:
        db.execute("""
            INSERT INTO ordenes.revision (orden_id, revision, estado, ts, documento, snapshot, version, costo_usd)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (orden.identidad.id, orden.identidad.revision, orden.estado.value, orden.ts, Jsonb(documento(orden)),
              Jsonb(snapshot) if snapshot is not None else None, VERSION_PERSISTENCIA, orden.costo_repuestos_usd))

    def _avanzar(self, db, actual: OrdenTrabajo, siguiente: OrdenTrabajo, snapshot: dict | None) -> None:
        cambio = db.execute("""
            UPDATE ordenes.orden SET revision = %s WHERE id = %s AND revision = %s
        """, (siguiente.identidad.revision, actual.identidad.id, actual.identidad.revision))
        if cambio.rowcount != 1:
            raise ConflictoOrden("La revisión esperada ya no es actual")
        self._insertar_revision(db, siguiente, snapshot)

    @staticmethod
    def _encolar(db, orden: OrdenTrabajo) -> None:
        mensaje = proyectar_orden(orden)
        aprobada = mensaje.estado == EstadoOrden.aprobada
        db.execute("""
            INSERT INTO ordenes.outbox (orden_id, revision, topico, payload, valido_desde, valido_hasta)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (orden.identidad.id, orden.identidad.revision, Topicos.ORDENES, Jsonb(documento(mensaje)),
              orden.ts if aprobada else None, orden.liberacion.fuente.vence_en if aprobada else None))
