"""Frontera transaccional de los comandos y la liberación de recursos de una orden."""

import logging
from datetime import datetime, timezone
from typing import Literal

from planta_contrato import EstadoOrden
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import model_validator

from sistema.ordenes.checkpoint import RepositorioCheckpoints
from sistema.ordenes.estados import (
    Autoridad, CierreVerificado, ComandoTransicion, HabilitaVerificada, LiberacionEjecucion,
    OrdenTrabajo, TransicionInvalida, aplicar_transicion, rol_accion,
)
from sistema.ordenes.inbox import InboxOrdenes
from sistema.ordenes.modelos import ContratoOrden, Fuente, Identificador, Revision, TextoNoVacio
from sistema.ordenes.persistencia import (
    ConflictoOrden, RepositorioOrdenes, VerificarOperacion, bloquear, desde_jsonb, documento, huella,
)
from sistema.ordenes.recursos import Almacen, capturar_recursos
from sistema.ordenes.reglas_aprobacion import DecisionAutomatica, EvaluacionAprobacion, evaluar_aprobacion, riesgo_resuelto


logger = logging.getLogger(__name__)
_APROBACIONES = ("aprobar", "aprobar_automaticamente")


class LiberacionVencida(RuntimeError):
    """Una fuente de la liberación venció antes de confirmar el comando."""


class SolicitudComando(ContratoOrden):
    """Entrada del adaptador acreditado. La liberación se construye dentro de la transacción."""

    comando: ComandoTransicion
    autoridad: Autoridad
    evaluacion: EvaluacionAprobacion | None = None
    almacen: Almacen = "yacimiento"
    coordinacion: Fuente | None = None
    cierre: CierreVerificado | None = None
    habilita: HabilitaVerificada | None = None


class DecisionHumana(ContratoOrden):
    comando_id: Identificador
    correlation_id: Identificador
    revision_esperada: Revision
    accion: Literal["aprobar", "rechazar", "cerrar", "observar"]
    motivo: TextoNoVacio | None = None


class ResultadoComando(ContratoOrden):
    orden: OrdenTrabajo
    evaluacion: DecisionAutomatica | None = None
    bloqueo: Literal[
        "plan_cambio", "evaluacion_pendiente", "recursos_no_confirmados", "coordinacion_no_acreditada",
        "precio_no_acreditado", "riesgo_estructural_no_resuelto", "catalogo_incompatible",
    ] | None = None
    recursos_faltantes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def aprobacion_coherente(self):
        if self.orden.estado == EstadoOrden.aprobada and self.evaluacion != self.orden.evaluacion_aprobacion:
            raise ValueError("El resultado debe conservar la evaluación utilizada para autorizar la ejecución")
        return self


class ServicioOrdenes:
    def __init__(self, repositorio: RepositorioOrdenes):
        self.repositorio = repositorio

    def recuperar(self, solicitud: SolicitudComando) -> ResultadoComando | None:
        """Consultar un efecto incierto por identidad y huella sin volver a ejecutarlo."""
        solicitud = SolicitudComando.model_validate(solicitud)
        with self.repositorio.transaccion() as db:
            return self._confirmado(db, solicitud.comando.id, huella(documento(solicitud)))

    def decidir(self, orden_id: str, decision: DecisionHumana, autoridad: Autoridad, *, reloj=None) -> ResultadoComando:
        """Aplica una decisión de la Central con hechos durables y hora del servidor."""
        decision = DecisionHumana.model_validate(decision)
        autoridad = Autoridad.model_validate(autoridad)
        reloj = reloj or (lambda: datetime.now(timezone.utc))
        if autoridad.rol != rol_accion(decision.accion) or not autoridad.vigente(reloj()):
            raise TransicionInvalida("La decisión requiere una autoridad vigente para la acción")
        comando_id = f"HITL-{huella(decision.comando_id)}"
        firma = huella({"orden_id": orden_id, "decision": documento(decision),
                        "actor": autoridad.actor_id, "rol": autoridad.rol})

        def verificar(_db):
            ahora = reloj()
            if not autoridad.vigente(ahora):
                raise TransicionInvalida("La acreditación de identidad venció durante la decisión")
            return ahora

        with self.repositorio.transaccion() as db:
            bloquear(db, f"comando:{comando_id}")
            verificar(db)
            anterior = self._confirmado(db, comando_id, firma)
            if anterior is not None:
                return anterior
            if autoridad.rol == "planificador":
                db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 51))", (decision.correlation_id,))
            actual = self._revisar_actual(db, orden_id, decision.revision_esperada)
            if actual.identidad.correlation_id != decision.correlation_id:
                raise ConflictoOrden("La correlación no coincide con la orden")
            checkpoints = RepositorioCheckpoints(self.repositorio)
            recibidas = None
            if decision.accion == "aprobar":
                recibidas = InboxOrdenes(self.repositorio).fijar_revision(db, decision.correlation_id)
            espera = checkpoints.espera_planificador(db, actual, aprobar=decision.accion == "aprobar") if (
                autoridad.rol == "planificador"
            ) else None
            if recibidas is not None and espera.estado["caso"]["recibidas"] != recibidas:
                raise ConflictoOrden("La evidencia del incidente cambió desde la revisión humana")
            instante = verificar(db)
            comando = ComandoTransicion(id=comando_id, orden_id=orden_id, ts=instante, accion=decision.accion,
                                        revision_esperada=decision.revision_esperada, motivo=decision.motivo)
            entrada = None
            if decision.accion == "aprobar":
                snapshot = self.repositorio._snapshot(db, orden_id, decision.revision_esperada)
                entrada = snapshot.model_copy(update={"identidad": actual.identidad, "instante": instante})
            solicitud = SolicitudComando(comando=comando, autoridad=autoridad, evaluacion=entrada)
            resultado = self._aplicar_y_registrar(db, actual, solicitud, firma, verificar)
            if resultado.bloqueo is None and espera is not None:
                checkpoints.resolver_planificador(db, espera, comando_id, aprobada=decision.accion == "aprobar")
                self._verificar_vigencia(resultado, comando, verificar(db))
        self._registrar_confirmacion(resultado)
        return resultado

    @staticmethod
    def _confirmado(db, comando_id: str, firma: str) -> ResultadoComando | None:
        anterior = db.execute("SELECT huella, resultado FROM ordenes.comando WHERE id = %s", (comando_id,)).fetchone()
        if anterior is None:
            return None
        if anterior[0] != firma:
            raise ConflictoOrden("El identificador de comando pertenece a otra solicitud")
        return desde_jsonb(ResultadoComando, anterior[1])

    def ejecutar(self, solicitud: SolicitudComando, *, verificar: VerificarOperacion | None = None) -> ResultadoComando:
        if not isinstance(solicitud, SolicitudComando):
            raise TypeError("Se requiere una solicitud del adaptador acreditado")
        solicitud = SolicitudComando.model_validate(solicitud)
        cmd, autoridad = solicitud.comando, solicitud.autoridad
        if not autoridad.vigente(cmd.ts):
            raise TransicionInvalida("Autoridad no acreditada para el instante del comando")
        if cmd.accion == "reevaluar_pendiente" and verificar is None:
            raise TransicionInvalida("La reevaluación requiere un corte de evidencia acreditado")
        firma = huella(documento(solicitud))
        with self.repositorio.transaccion() as db:
            bloquear(db, f"comando:{cmd.id}")
            anterior = self._confirmado(db, cmd.id, firma)
            if anterior is not None:
                return anterior

            actual = self._revisar_actual(db, cmd.orden_id, cmd.revision_esperada)
            resultado = self._aplicar_y_registrar(db, actual, solicitud, firma, verificar)
        self._registrar_confirmacion(resultado)
        return resultado

    def _revisar_actual(self, db, orden_id, revision_esperada):
        bloquear(db, f"orden:{orden_id}")
        actual = self.repositorio._obtener(db, orden_id)
        if actual is None or actual.identidad.revision != revision_esperada:
            raise ConflictoOrden("La orden o su revisión esperada ya no está disponible")
        return actual

    def _aplicar_y_registrar(self, db: Connection, actual: OrdenTrabajo, solicitud: SolicitudComando,
                             firma: str, verificar: VerificarOperacion | None) -> ResultadoComando:
        cmd = solicitud.comando
        if cmd.ts.astimezone(timezone.utc) < actual.ts.astimezone(timezone.utc):
            raise TransicionInvalida("El comando es anterior a la revisión actual")
        vigente_en = verificar(db) if verificar is not None else None
        resultado = self._ejecutar(db, actual, solicitud, vigente_en)
        db.execute("""
            INSERT INTO ordenes.comando
                (id, orden_id, revision_esperada, revision_resultado, accion, actor,
                 correlation_id, ts, huella, resultado)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (cmd.id, cmd.orden_id, cmd.revision_esperada, resultado.orden.identidad.revision,
              cmd.accion, solicitud.autoridad.actor_id, actual.identidad.correlation_id, cmd.ts, firma,
              Jsonb(documento(resultado))))
        if verificar is not None:
            self._verificar_vigencia(resultado, cmd, verificar(db))
        return resultado

    @staticmethod
    def _verificar_vigencia(resultado, cmd, ahora):
        liberacion = resultado.orden.liberacion
        if cmd.accion in _APROBACIONES and liberacion is not None and not liberacion.fuente.vigente(ahora):
            raise LiberacionVencida

    @staticmethod
    def _registrar_confirmacion(resultado):
        logger.info("Comando de orden confirmado", extra={"correlation_id": resultado.orden.identidad.correlation_id})

    def _ejecutar(self, db, actual: OrdenTrabajo, solicitud: SolicitudComando,
                  vigente_en: datetime | None = None) -> ResultadoComando:
        cmd = solicitud.comando
        entrada = solicitud.evaluacion
        aprobacion = cmd.accion in _APROBACIONES
        if aprobacion:
            esperado = (
                (EstadoOrden.borrador, "sistema", "yacimiento")
                if cmd.accion == "aprobar_automaticamente" else (EstadoOrden.pendiente, "planificador", solicitud.almacen)
            )
            if (actual.estado, solicitud.autoridad.rol, solicitud.almacen) != esperado:
                raise TransicionInvalida("Estado, almacén o autoridad de aprobación inválidos")
        reevaluar = cmd.accion == "reevaluar_pendiente"
        if aprobacion or cmd.accion == "enviar_revision" or reevaluar:
            if (
                entrada is None or entrada.identidad != actual.identidad
                or entrada.instante.astimezone(timezone.utc) != cmd.ts.astimezone(timezone.utc)
                or actual.plan is None
            ):
                raise TransicionInvalida("Se necesita una evaluación para el plan, revisión e instante actuales")
            anterior = self.repositorio._snapshot(db, cmd.orden_id, cmd.revision_esperada)
            if not entrada.catalogo.compatible_con(anterior.catalogo):
                return ResultadoComando(orden=actual, bloqueo="catalogo_incompatible")
            plan = actual.plan
            if reevaluar:
                if actual.estado != EstadoOrden.pendiente or solicitud.autoridad.rol != "sistema":
                    raise TransicionInvalida("La reevaluación requiere una orden pendiente y autoridad del sistema")
                preliminar = evaluar_aprobacion(entrada)
                plan = preliminar.plan_publicable
                if plan is None:
                    return ResultadoComando(orden=actual, evaluacion=preliminar, bloqueo="evaluacion_pendiente")
            recursos = capturar_recursos(db, entrada, plan, solicitud.almacen, vigente_en)
            entrada, decision = recursos.entrada, recursos.decision
            if reevaluar and decision.plan_publicable is None:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="evaluacion_pendiente")
        else:
            if entrada is not None:
                raise TransicionInvalida("Esta transición no admite reevaluación de aprobación")
            decision = None

        liberacion = None
        if aprobacion:
            if recursos.faltantes:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="recursos_no_confirmados",
                                        recursos_faltantes=recursos.faltantes)
            if decision.plan_publicable != actual.plan:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="plan_cambio")
            if cmd.accion == "aprobar_automaticamente" and decision.estado_propuesto != EstadoOrden.aprobada:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="evaluacion_pendiente")
            if decision.costo_repuestos_usd is None:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="precio_no_acreditado")
            antecedentes = self.repositorio._antecedentes_graves(db, cmd.orden_id, cmd.revision_esperada)
            if not riesgo_resuelto(antecedentes, entrada, decision, automatico=cmd.accion == "aprobar_automaticamente"):
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="riesgo_estructural_no_resuelto")
            if antecedentes and cmd.motivo is None:
                raise TransicionInvalida("La decisión requiere un motivo explícito por el antecedente estructural")
            fuentes = [entrada.continuidad.fuente, entrada.ejecutor.fuente, solicitud.autoridad.acreditacion,
                       *(saldo.fuente for saldo in recursos.materiales), *(f for f in decision.fuentes if f.vigente(cmd.ts))]
            if cmd.accion == "aprobar" and (actual.plan.reduce_inyeccion or solicitud.almacen == "central"):
                coordinacion = solicitud.coordinacion
                if coordinacion is None or coordinacion.origen != "planificacion" or not coordinacion.vigente(cmd.ts):
                    return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="coordinacion_no_acreditada")
                fuentes.append(coordinacion)

            vigente_hasta = min(f.vence_en.astimezone(timezone.utc) for f in fuentes if f is not None)
            liberacion = LiberacionEjecucion(
                identidad=actual.identidad, plan=actual.plan, fuente=Fuente(
                    origen="liberacion", referencia=cmd.id, revision=str(cmd.revision_esperada),
                    observada_en=cmd.ts, vence_en=vigente_hasta,
                ),
            )
        siguiente = aplicar_transicion(
            actual, cmd, solicitud.autoridad, evaluacion=entrada, liberacion=liberacion,
            cierre=solicitud.cierre, habilita=solicitud.habilita,
        )
        self.repositorio._avanzar(db, actual, siguiente, documento(entrada) if entrada is not None else None)
        if aprobacion:
            recursos.comprometer(db, siguiente.plan, cmd.orden_id, siguiente.identidad.revision)
        if cmd.accion == "registrar_ejecucion":
            envio = db.execute("""
                SELECT estado FROM ordenes.outbox
                WHERE orden_id = %s AND payload ->> 'estado' = 'Aprobada'
            """, (cmd.orden_id,)).fetchone()
            if envio != ("enviado",):
                raise ConflictoOrden("La publicación de la aprobación requiere conciliación antes del cierre")
            db.execute("""
                UPDATE ordenes.reserva_bomba SET liberada_en = %s WHERE orden_id = %s AND liberada_en IS NULL
            """, (cmd.ts, cmd.orden_id))
        self.repositorio._encolar(db, siguiente)
        return ResultadoComando(orden=siguiente, evaluacion=siguiente.evaluacion_aprobacion if aprobacion else decision)
