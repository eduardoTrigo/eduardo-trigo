"""Una transición durable por paso del caso. Las escrituras usan los servicios de E2-03."""

import logging
from datetime import datetime, timedelta, timezone
from math import ceil
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from planta_contrato import EstadoOrden
from pydantic import ValidationError

from sistema.context_builder import ErrorContexto
from sistema.execution_budget import AisladorLecturas, ConsumoEjecucion, ControlEjecucion, CorteEjecucion, PresupuestoEjecucion
from sistema.ordenes.catalogo import consolidar_repuestos
from sistema.ordenes.checkpoint import CheckpointOrdenes, RepositorioCheckpoints
from sistema.ordenes.estados import ComandoTransicion, TransicionInvalida
from sistema.ordenes.inbox import InboxOrdenes
from sistema.ordenes.modelos import IdentidadOrden
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, desde_jsonb, documento, huella, json_canonico
from sistema.ordenes.servicio import ServicioOrdenes, SolicitudComando
from sistema.ordenes.workflow_modelos import (
    MAX_EVIDENCIAS, AdaptadoresWorkflow, CasoOrdenes, ContextoCaso, Diagnostico, EstadoWorkflow,
    LimitesWorkflow, Preparacion, ReferenciaEvidencia, RevisionCandidato, clasificar_diagnostico,
)
from sistema.postgres import conectar_postgres


VERSION_WORKFLOW = "e2-04.v1"
_QUIETOS = frozenset(("aprobada", "sin_orden", "pendiente", "bloqueado", "espera_evidencia"))
_ESPERAS = {"pendiente": "planificador", "espera_evidencia": "evidencia"}
logger = logging.getLogger(__name__)


def id_orden(correlation_id: str) -> str:
    return f"OT-{uuid5(NAMESPACE_URL, f'pia3:e2-04:{correlation_id}').hex}"


def preparar_solicitud(preparacion: Preparacion, accion: str) -> SolicitudComando:
    entrada = preparacion.evaluacion
    cmd = ComandoTransicion(id="pendiente-huella", orden_id=entrada.identidad.id,
                            revision_esperada=entrada.identidad.revision, accion=accion, ts=entrada.instante)
    solicitud = SolicitudComando(comando=cmd, autoridad=preparacion.autoridad, evaluacion=entrada)
    return solicitud.model_copy(update={"comando": cmd.model_copy(update={"id": f"CMD-{huella(documento(solicitud))}"})})


class WorkflowOrdenes:
    def __init__(self, repositorio: RepositorioOrdenes, adaptadores: AdaptadoresWorkflow, *,
                 limites: LimitesWorkflow = LimitesWorkflow(), reloj=monotonic, utc=None):
        self.repo = repositorio
        self.inbox = InboxOrdenes(repositorio)
        self.checkpoints = RepositorioCheckpoints(repositorio)
        self.servicio = ServicioOrdenes(repositorio)
        self.adaptadores, self.limites, self.reloj = adaptadores, limites, reloj
        self.utc = utc or (lambda: datetime.now(timezone.utc))
        self.lecturas = AisladorLecturas()

    def procesar(self, *, limite: int = 20) -> None:
        for incidente in self.inbox.incidentes_listos(VERSION_WORKFLOW, limite=limite):
            while (actual := self.avanzar(incidente)) is not None and actual.nodo not in _QUIETOS and actual.intentos == 0:
                pass  # Cada paso durable consume presupuesto o alcanza una espera.

    def avanzar(self, correlation_id: str) -> CheckpointOrdenes | None:
        # El lock vive en otra sesión. Un corte no deja un reclamo persistente y cada efecto conserva su commit propio.
        with conectar_postgres(self.repo.config, timeout_sentencia_ms=5000) as lock:
            lock.autocommit = True
            tomado, = lock.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 51))", (correlation_id,)).fetchone()
            return self._avanzar(correlation_id) if tomado else None

    def _avanzar(self, correlation_id):
        previo = self.checkpoints.obtener(correlation_id)
        if previo is None:
            try:
                caso = self._caso(correlation_id)
            except ValidationError:
                inicial = CheckpointOrdenes(
                    thread_id=correlation_id, correlation_id=correlation_id, revision=0,
                    version_workflow=VERSION_WORKFLOW, nodo="bloqueado",
                    estado={"motivo": "entrada_invalida", "pasos": 0, "activo_ms": 0},
                )
                self.checkpoints.guardar(inicial)
                logger.info("workflow_ordenes correlation_id=%s nodo=bloqueado motivo=entrada_invalida", correlation_id)
                return inicial
            if caso is None:
                return None
            estado = EstadoWorkflow(caso=caso, limites=self.limites)
            inicial = CheckpointOrdenes(thread_id=correlation_id, correlation_id=correlation_id, revision=0,
                                        version_workflow=VERSION_WORKFLOW, nodo="contexto", estado=documento(estado),
                                        deadline=self.utc() + timedelta(seconds=self.limites.plazo_s))
            if caso.recibidas > MAX_EVIDENCIAS:
                inicial = inicial.model_copy(update={"nodo": "bloqueado", "estado": documento(
                    estado.model_copy(update={"motivo": "limite_de_evidencias"}))})
            inicial = self._acotar(inicial, estado)
            self.checkpoints.guardar(inicial)
            return inicial
        if previo.version_workflow != VERSION_WORKFLOW:
            raise ConflictoOrden("El incidente usa otra versión del workflow")
        nodo = previo.nodo
        if nodo == "bloqueado" and previo.estado.get("motivo") == "entrada_invalida" and "caso" not in previo.estado:
            return previo
        estado = desde_jsonb(EstadoWorkflow, previo.estado)
        if nodo in ("espera_evidencia", "sin_orden"):
            try:
                caso = self._caso(correlation_id)
            except ValidationError:
                return self._cerrar(previo, estado, "bloqueado", "entrada_invalida")
            if caso is None or caso.recibidas <= estado.caso.recibidas:
                return previo
            nuevo = EstadoWorkflow(caso=caso, limites=estado.limites, pasos=estado.pasos, activo_ms=estado.activo_ms,
                                   orden_id=estado.orden_id)
            if caso.recibidas > MAX_EVIDENCIAS:
                return self._cerrar(previo, nuevo, "bloqueado", "limite_de_evidencias")
            return self._guardar(previo, nuevo, "contexto")
        if nodo in _QUIETOS:
            return previo

        if previo.intentos and nodo == "borrador":
            confirmado = self.repo.recuperar_borrador(estado.preparacion.evaluacion)
            if confirmado is not None:
                return self._despues_borrador(previo, estado, confirmado)
        if previo.intentos and nodo in ("decidir", "revision"):
            confirmado = self.servicio.recuperar(estado.solicitud)
            if confirmado is not None:
                return self._despues_comando(previo, estado, confirmado)

        limites = estado.limites
        cuota = min(limites.cuota_paso_ms, limites.tiempo_activo_ms - estado.activo_ms)
        if previo.deadline <= self.utc() or estado.pasos >= limites.pasos or cuota <= 0:
            return self._cerrar(previo, estado, "bloqueado", "presupuesto_agotado")
        if previo.intentos >= limites.intentos_nodo:
            return self._cerrar(previo, estado, "bloqueado", "intentos_agotados")
        # Reservar el consumo antes de salir del checkpoint. Un corte cobra la cuota completa del intento.
        reservado = estado.model_copy(update={"pasos": estado.pasos + 1, "activo_ms": estado.activo_ms + cuota,
                                              "motivo": None})
        preparado = self._guardar(previo, reservado, nodo, intentos=previo.intentos + 1)
        if preparado.nodo == "bloqueado":
            return preparado
        inicio = self.reloj()
        try:
            funcion, operacion = self._ejecutar_nodo(nodo, reservado, inicio, cuota)
        except (TimeoutError, CorteEjecucion):
            agotada = reservado.model_copy(update={"motivo": "lectura_transitoria_agotada"})
            return self._guardar(preparado, agotada, nodo, intentos=preparado.intentos)
        except ErrorContexto as error:
            if nodo == "contexto":
                if error.codigo == "presupuesto_insuficiente":
                    return self._cerrar(preparado, reservado, "bloqueado", "contexto_presupuesto_insuficiente")
                if error.codigo in {"entrada_sensible", "memoria_invalida", "entrada_temporal_invalida"}:
                    return self._cerrar(preparado, reservado, "espera_evidencia", "entrada_invalida")
            raise
        except TransicionInvalida:
            if nodo != "revision":
                raise
            return self._cerrar(preparado, reservado, "espera_evidencia", "reevaluacion_no_autoriza_revision")
        except ValidationError:
            if nodo not in ("contexto", "diagnostico", "revisar", "acreditar"):
                raise
            return self._cerrar(preparado, reservado, "espera_evidencia", "entrada_invalida")
        consumido = ceil(max(0.0, self.reloj() - inicio) * 1000)
        medido = reservado.model_copy(update={"activo_ms": estado.activo_ms + consumido})
        return funcion(preparado, medido, operacion)

    def _caso(self, correlation_id):
        total, entradas = self.inbox.leer_incidente(correlation_id, limite=MAX_EVIDENCIAS)
        if not entradas:
            return None
        evento = entradas[0].evento
        return CasoOrdenes(correlation_id=correlation_id, evento_id=evento.id, observado=evento.equipo,
                           origen=evento.origen, instante_evento=evento.ts, recibidas=total,
                           referencias=tuple(ReferenciaEvidencia(evento_id=e.evento.id, revision=e.revision)
                                             for e in entradas))

    def _ejecutar_nodo(self, nodo, estado, inicio, cuota):
        caso = estado.caso
        plazo = inicio + cuota / 1000
        if nodo == "contexto":
            referencias = tuple((r.evento_id, r.revision) for r in caso.referencias)
            total, evidencia = self.inbox.leer_incidente(caso.correlation_id, limite=MAX_EVIDENCIAS, referencias=referencias)
            if total != len(referencias):
                raise ConflictoOrden("Las referencias persistidas ya no están disponibles")
            contexto = self._leer(estado, plazo, lambda: self.adaptadores.contextualizar(caso, evidencia, plazo))
            return self._despues_contexto, ContextoCaso.model_validate(contexto)
        if nodo == "diagnostico":
            propuesta = self._leer(estado, plazo, lambda: self.adaptadores.diagnosticar(
                caso, estado.contexto, estado.correccion, plazo,
            ))
            return self._despues_diagnostico, Diagnostico.model_validate(propuesta)
        if nodo == "revisar":
            revision = self._leer(estado, plazo, lambda: self.adaptadores.revisar(
                caso, estado.contexto, estado.diagnostico, plazo,
            ))
            return self._despues_revisor, RevisionCandidato.model_validate(revision)
        if nodo == "acreditar":
            existente = self.repo.obtener(id_orden(caso.correlation_id))
            if existente is not None and existente.estado != EstadoOrden.borrador:
                raise ConflictoOrden("El caso ya tiene una orden decidida")
            identidad = existente.identidad.model_copy(update={"revision": existente.identidad.revision + 1}) if existente else (
                IdentidadOrden(id=id_orden(caso.correlation_id), revision=0, correlation_id=caso.correlation_id,
                               evento_ids=tuple(dict.fromkeys(r.evento_id for r in caso.referencias)),
                               equipo_observado=caso.observado)
            )
            if estado.contexto and estado.contexto.diagnostico is not None:
                return self._despues_acreditar, (identidad, None)
            datos = self._leer(estado, plazo, lambda: self.adaptadores.preparar(caso, estado.diagnostico, identidad, plazo))
            return self._despues_acreditar, (identidad, Preparacion.model_validate(datos) if datos is not None else None)
        if nodo == "borrador":
            return self._despues_borrador, self.repo.guardar_borrador(estado.preparacion.evaluacion)
        if nodo in ("decidir", "revision"):
            return self._despues_comando, self.servicio.ejecutar(estado.solicitud)
        raise ConflictoOrden("Cursor del workflow desconocido")

    def _leer(self, estado, plazo, operacion):
        inicio = self.reloj()
        restante = plazo - inicio
        if restante <= 0.001:
            raise TimeoutError("Plazo activo insuficiente")
        presupuesto = PresupuestoEjecucion(tiempo_s=restante, reserva_cierre_s=0.001)
        control = ControlEjecucion(estado.caso.correlation_id, VERSION_WORKFLOW, presupuesto, ConsumoEjecucion(),
                                   inicio=inicio, reloj=self.reloj, cancelada=lambda: False)
        return self.lecturas.invocar(operacion, control)

    def _despues_contexto(self, previo, estado, contexto):
        caso = estado.caso
        if not set(contexto.referencias) <= set(caso.referencias):
            return self._cerrar(previo, estado, "espera_evidencia", "contexto_fuera_del_caso")
        if contexto.diagnostico:
            entrada = contexto.diagnostico.contexto.entrada_actual.caso
            if (entrada.correlation_id, entrada.evento_id, entrada.equipo_observado) != (
                caso.correlation_id, caso.evento_id, caso.observado
            ) or entrada.corte != max((caso.instante_evento, *(e.ts for e in entrada.evidencias))):
                return self._cerrar(previo, estado, "espera_evidencia", "contexto_fuera_del_caso")
        return self._guardar(previo, estado.model_copy(update={"contexto": contexto}), "diagnostico")

    def _despues_diagnostico(self, previo, estado, diagnostico):
        datos = documento(diagnostico)
        propuesta = datos["propuesta"]
        if propuesta is not None:
            datos["propuesta"] = {k: propuesta[k] for k in ("equipo", "tareas", "materiales")}
        datos["referencias"] = sorted(datos["referencias"], key=lambda r: (r["evento_id"], r["revision"]))
        firma = huella(datos | {"motivo": None})
        if firma == estado.primera_huella:
            return self._cerrar(previo, estado, "espera_evidencia", "diagnostico_repetido")
        estado = estado.model_copy(update={"diagnostico": diagnostico, "primera_huella": estado.primera_huella or firma})
        nodo, motivo = clasificar_diagnostico(estado.caso.observado, estado.contexto, diagnostico)
        return self._cerrar(previo, estado, nodo, motivo) if motivo else self._guardar(previo, estado, nodo)

    def _despues_revisor(self, previo, estado, revision):
        if revision.favorable:
            return self._guardar(previo, estado, "acreditar")
        if estado.correccion is not None:
            return self._cerrar(previo, estado, "espera_evidencia", "revision_correctiva_agotada")
        return self._guardar(previo, estado.model_copy(update={"correccion": revision.motivo}), "diagnostico")

    def _despues_acreditar(self, previo, estado, resultado):
        identidad, datos = resultado
        if datos is None:
            return self._cerrar(previo, estado, "espera_evidencia", "hechos_operativos_ausentes")
        entrada, propuesta = datos.evaluacion, estado.diagnostico.propuesta
        try:
            materiales_compatibles = propuesta.materiales is None or entrada.plan.materiales is not None and (
                consolidar_repuestos(propuesta.materiales) == consolidar_repuestos(entrada.plan.materiales)
            )
        except ValueError:
            materiales_compatibles = False
        if (entrada.identidad != identidad or entrada.plan.equipo != propuesta.equipo or entrada.plan.tareas != propuesta.tareas
                or not materiales_compatibles or datos.autoridad.rol != "sistema" or not datos.autoridad.vigente(entrada.instante)):
            return self._cerrar(previo, estado, "espera_evidencia", "acreditacion_incompatible")
        return self._guardar(previo, estado.model_copy(update={"preparacion": datos, "orden_id": identidad.id}), "borrador")

    def _despues_borrador(self, previo, estado, orden):
        if orden.plan is None:
            estado = estado.model_copy(update={"motivos_dominio": self._motivos(orden.evaluacion)})
            return self._cerrar(previo, estado, "espera_evidencia", "borrador_no_publicable")
        solicitud = preparar_solicitud(estado.preparacion, "aprobar_automaticamente")
        return self._guardar(previo, estado.model_copy(update={"preparacion": None, "solicitud": solicitud}), "decidir")

    def _despues_comando(self, previo, estado, resultado):
        comando_id = estado.solicitud.comando.id
        comandos = (*previo.comandos_confirmados, comando_id)
        decision = resultado.evaluacion
        if decision is not None:
            estado = estado.model_copy(update={"motivos_dominio": self._motivos(decision)})
        actual = resultado.orden.estado
        if actual == EstadoOrden.aprobada:
            return self._cerrar(previo, estado, "aprobada", "aprobacion_confirmada", comandos)
        if actual == EstadoOrden.pendiente:
            return self._cerrar(previo, estado, "pendiente", "revision_humana_confirmada", comandos)
        if (previo.nodo == "decidir" and decision is not None and decision.estado_propuesto == EstadoOrden.pendiente
                and decision.plan_publicable == resultado.orden.plan):
            datos = Preparacion(evaluacion=estado.solicitud.evaluacion, autoridad=estado.solicitud.autoridad)
            solicitud = preparar_solicitud(datos, "enviar_revision")
            return self._guardar(previo, estado.model_copy(update={"solicitud": solicitud}), "revision", comandos=comandos)
        return self._cerrar(previo, estado, "espera_evidencia", resultado.bloqueo or "decisiones_no_confirmadas", comandos)

    @staticmethod
    def _motivos(decision):
        return tuple(dict.fromkeys(m.codigo for m in decision.motivos)) if decision is not None else ()

    def _cerrar(self, previo, estado, nodo, motivo, comandos=None):
        return self._guardar(previo, estado.model_copy(update={"preparacion": None, "solicitud": None, "motivo": motivo}),
                             nodo, comandos=comandos)

    def _guardar(self, previo, estado, nodo, *, intentos=0, comandos=None):
        siguiente = previo.model_copy(update={
            "revision": previo.revision + 1, "nodo": nodo, "estado": documento(estado), "espera": _ESPERAS.get(nodo),
            "intentos": intentos, "comandos_confirmados": previo.comandos_confirmados if comandos is None else comandos,
        })
        siguiente = self._acotar(siguiente, estado)
        self.checkpoints.guardar(siguiente)
        logger.info("workflow_ordenes correlation_id=%s nodo=%s revision=%d",
                    siguiente.correlation_id, siguiente.nodo, siguiente.revision)
        return siguiente

    @staticmethod
    def _acotar(checkpoint, estado):
        if len(json_canonico(documento(checkpoint)).encode()) <= estado.limites.checkpoint_bytes:
            return checkpoint
        compacto = EstadoWorkflow(caso=estado.caso.model_copy(update={"referencias": ()}), limites=estado.limites,
                                  pasos=estado.pasos, activo_ms=estado.activo_ms, orden_id=estado.orden_id,
                                  motivo="checkpoint_excede_limite")
        return checkpoint.model_copy(update={"nodo": "bloqueado", "estado": documento(compacto), "espera": None})
