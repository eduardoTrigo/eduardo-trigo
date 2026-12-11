"""Una transición durable por paso del caso. Las escrituras usan los servicios de E2-03."""

import logging
from datetime import datetime, timedelta, timezone
from math import ceil
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from planta_contrato import EstadoOrden
from pydantic import ValidationError

from sistema.auditoria import correlacionar, estado_error, registrar_paso
from sistema.context_builder import ErrorContexto
from sistema.contexto_diagnostico import seleccionar_evidencia
from sistema.execution_budget import AisladorLecturas, ConsumoEjecucion, ControlEjecucion, CorteEjecucion, PresupuestoEjecucion
from sistema.ordenes.acreditacion import AcreditacionObsoleta, AcreditadorOperativo, ResultadoAcreditacion, TrabajoAcreditacion
from sistema.ordenes.catalogo import consolidar_repuestos
from sistema.ordenes.checkpoint import VERSION_WORKFLOW, CheckpointOrdenes, RepositorioCheckpoints
from sistema.ordenes.configuracion_modelo import CONTROL_HISTORICO, ConfiguracionModeloLocal
from sistema.ordenes.diagnostico import (
    PROMPT_INSPECCION, PROMPT_REVISOR_BREVE, PROMPT_REVISOR_COMPACTO, AdaptadorDiagnostico,
)
from sistema.ordenes.diagnostico_modelos import ErrorInferencia
from sistema.ordenes.estados import ComandoTransicion, TransicionInvalida
from sistema.ordenes.inbox import InboxOrdenes
from sistema.ordenes.modelos import IdentidadOrden
from sistema.ordenes.persistencia import (
    ConflictoOrden, InspeccionYaPendiente, RepositorioOrdenes, desde_jsonb, documento, huella, json_canonico,
)
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion, RevisionInspeccion
from sistema.ordenes.servicio import LiberacionVencida, ServicioOrdenes, SolicitudComando
from sistema.ordenes.workflow_modelos import (
    MAX_EVIDENCIAS, AdaptadoresWorkflow, CasoOrdenes, ContextoCaso, Diagnostico, EstadoWorkflow,
    LimitesWorkflow, Preparacion, ReferenciaEvidencia, RevisionCandidato, clasificar_diagnostico,
    enrutar_diagnostico, huella_diagnostico,
)
from sistema.postgres import conectar_postgres
from sistema.vision_evidencia import aplicar_riesgo_visual, estado_riesgo_visual, seleccionar_visuales
from sistema.vision_ollama import PRESUPUESTO_COMPACTO


_QUIETOS = frozenset(("aprobada", "rechazada", "sin_orden", "pendiente", "bloqueado", "espera_evidencia"))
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
                 limites: LimitesWorkflow = LimitesWorkflow(), reloj=monotonic, utc=None,
                 acreditador: AcreditadorOperativo | None = None, solo_contexto: bool = False,
                 modelo_acreditado: ConfiguracionModeloLocal | None = None, visualizar=None):
        self.repo = repositorio
        self.inbox = InboxOrdenes(repositorio)
        self.checkpoints = RepositorioCheckpoints(repositorio)
        self.servicio = ServicioOrdenes(repositorio)
        self.adaptadores, self.reloj = adaptadores, reloj
        self.configuracion_modelo = self._configuracion_activa()
        if solo_contexto and (acreditador is not None or self.configuracion_modelo is not None):
            raise ValueError("La preparación de contexto se ejecuta sin acreditador ni modelo")
        if modelo_acreditado is not None and (not isinstance(adaptadores, AdaptadorDiagnostico)
                or modelo_acreditado != self.configuracion_modelo or acreditador is None):
            raise ValueError("La composición operativa requiere el perfil acreditado y su lector de hechos")
        self.solo_contexto = solo_contexto
        self.modelo_acreditado = modelo_acreditado
        self.huella_modelo = self._huella_modelo(self.configuracion_modelo)
        if self.configuracion_modelo is not None and limites.inferencia is None:
            limites = limites.model_copy(update={
                "inferencia": self.configuracion_modelo.cuotas,
                "tiempo_activo_ms": min(limites.tiempo_activo_ms, self.configuracion_modelo.tiempo_activo_ms),
            })
        self.limites = limites
        self._verificar_reserva(limites)
        self.utc = utc or (lambda: datetime.now(timezone.utc))
        self.lecturas = AisladorLecturas()
        self.acreditador = acreditador
        self.visualizar = visualizar
        self.nodo_contexto = "vision" if visualizar is not None else "contexto"

    def _configuracion_activa(self):
        configuracion = getattr(self.adaptadores, "configuracion_modelo", None)
        return configuracion if isinstance(configuracion, ConfiguracionModeloLocal) else None

    def _huella_modelo(self, configuracion):
        if configuracion is None:
            return None
        return huella({"configuracion": configuracion.huella, "inspeccion_breve": self.adaptadores.inspeccion_breve})

    def _verificar_reserva(self, limites):
        if self.configuracion_modelo is None:
            return
        cuotas = self.configuracion_modelo.cuotas
        reserva = limites.inferencia
        if (reserva is None or reserva.entrada_total > cuotas.entrada_total or reserva.salida_total > cuotas.salida_total
                or limites.tiempo_activo_ms > self.configuracion_modelo.tiempo_activo_ms or any(
                    reserva.cuota(etapa, breve=breve) != cuotas.cuota(etapa, breve=breve)
                    for etapa in ("diagnostico", "correccion", "revisor") for breve in (False, True)
                )):
            raise ConflictoOrden("La configuración del modelo es incompatible con la reserva del workflow")

    def _restaurar_perfil(self, estado):
        if estado.huella_modelo == self.huella_modelo:
            self._verificar_reserva(estado.limites)
            return estado
        if estado.huella_modelo is None and self.configuracion_modelo == CONTROL_HISTORICO:
            trazas = (estado.ultima_inferencia, estado.diagnostico.traza if estado.diagnostico else None,
                      estado.revision_agente.traza if estado.revision_agente else None,
                      estado.revision_agente_inicial.traza if estado.revision_agente_inicial else None)
            breve = any(t and t.prompt in (PROMPT_INSPECCION, PROMPT_REVISOR_BREVE) for t in trazas)
            identidad_historica = (CONTROL_HISTORICO.etiqueta, CONTROL_HISTORICO.version_runtime, CONTROL_HISTORICO.digest)
            if breve == self.adaptadores.inspeccion_breve and all(
                t is None or (t.modelo, t.version, t.artefacto) == identidad_historica for t in trazas
            ):
                self._verificar_reserva(estado.limites)
                return estado.model_copy(update={"huella_modelo": self.huella_modelo})
        raise ConflictoOrden("La configuración del modelo no coincide con la del checkpoint")

    def procesar(self, *, limite: int = 20) -> None:
        observar = self._observar_cola if self.acreditador is not None else None
        nuevas = ()
        if self.acreditador is not None and self.acreditador.revision_fuente is not None:
            nuevas = tuple(hilo for hilo, trabajo, anterior, _ in self.checkpoints.esperas_comerciales()
                           if self._fuente_nueva(trabajo, anterior))
        for incidente in self.inbox.incidentes_listos(VERSION_WORKFLOW, limite=limite, observar=observar,
                                                     solo_contexto=self.solo_contexto, fuentes_nuevas=nuevas):
            while (actual := self.avanzar(incidente)) is not None and actual.nodo not in _QUIETOS and actual.intentos == 0:
                pass  # Cada paso durable consume presupuesto o alcanza una espera.

    def _fuente_nueva(self, trabajo, anterior):
        if trabajo and self.acreditador is not None and self.acreditador.revision_fuente is not None:
            actual = self.acreditador.revision_fuente(trabajo)
            return actual is not None and actual != anterior
        return False

    @staticmethod
    def _observar_cola(cantidad, edad_s):
        logger.info("workflow_ordenes incidentes_elegibles=%d antiguedad_maxima_s=%s", cantidad, edad_s)

    def avanzar(self, correlation_id: str, *, reanudar_acreditacion: bool = False) -> CheckpointOrdenes | None:
        # El lock vive en otra sesión. Un corte no deja un reclamo persistente y cada efecto conserva su commit propio.
        inicio = monotonic()
        try:
            with conectar_postgres(self.repo.config, timeout_sentencia_ms=5000) as lock:
                lock.autocommit = True
                tomado, = lock.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 51))",
                                        (correlation_id,)).fetchone()
                avance = self._avanzar(correlation_id, reanudar_acreditacion=reanudar_acreditacion) if tomado else None
        except Exception as error:
            resultado = type(error).__name__
            registrar_paso(correlation_id=correlation_id, etapa="avance_orden", clase="determinista",
                           resultado=resultado, estado=estado_error(resultado), duracion_ms=(monotonic() - inicio) * 1000)
            raise
        if avance is not None:
            nodo = avance.nodo
            motivo = avance.estado.get("motivo")
            orden_id = avance.estado.get("orden_id") if (
                avance.comandos_confirmados or avance.estado.get("solicitud")
            ) else None
            estado = "ok"
            if motivo and estado_error(motivo) == "timeout":
                estado = "timeout"
            elif nodo in {"bloqueado", "espera_evidencia", "sin_orden"} or (
                nodo == "pendiente" and motivo not in (None, "revision_humana_confirmada")
            ):
                estado = "abstencion"
            elif motivo and nodo not in {"aprobada", "rechazada", "pendiente"}:
                estado = "error"
            registrar_paso(correlation_id=correlation_id, orden_id=orden_id, etapa=nodo,
                           evento_id=avance.estado.get("caso", {}).get("evento_id"),
                           clase="determinista", resultado=motivo or nodo, estado=estado,
                           duracion_ms=(monotonic() - inicio) * 1000)
        return avance

    def _avanzar(self, correlation_id, *, reanudar_acreditacion=False):
        if self._huella_modelo(self._configuracion_activa()) != self.huella_modelo:
            raise ConflictoOrden("Cambió la configuración del modelo durante la ejecución")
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
            estado = EstadoWorkflow(caso=caso, limites=self.limites, acreditacion_operativa=self.acreditador is not None,
                                    huella_modelo=self.huella_modelo)
            inicial = CheckpointOrdenes(thread_id=correlation_id, correlation_id=correlation_id, revision=0,
                                        version_workflow=VERSION_WORKFLOW, nodo=self.nodo_contexto, estado=documento(estado),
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
        if self.solo_contexto and (nodo not in ("contexto", "espera_evidencia", "sin_orden")
                                  or previo.estado.get("huella_modelo") or previo.estado.get("acreditacion_operativa")):
            return None
        estado = self._restaurar_perfil(desde_jsonb(EstadoWorkflow, previo.estado))
        if estado.acreditacion_operativa != (self.acreditador is not None):
            raise ConflictoOrden("El modo de acreditación del checkpoint no coincide con el de ejecución")
        if nodo in ("espera_evidencia", "sin_orden", "pendiente"):
            try:
                caso = self._caso(correlation_id)
            except ValidationError:
                return self._cerrar(previo, estado, "bloqueado", "entrada_invalida")
            if caso is None or caso.recibidas <= estado.caso.recibidas:
                # Reanudación dirigida de una hipótesis ya persistida; no concede nuevo presupuesto.
                if (reanudar_acreditacion and nodo == "espera_evidencia" and estado.motivo == "evidencia_insuficiente"
                        and caso == estado.caso and not previo.comandos_confirmados
                        and self._admite_inspeccion_parte(estado)):
                    return self._guardar(previo, estado.model_copy(update={"motivo": None}), "inspeccion_parte")
                espera_hechos = nodo == "espera_evidencia" and estado.motivo in (
                    "hechos_operativos_ausentes", "hechos_operativos_vencidos", "plazo_operativo_agotado",
                )
                if (nodo == "pendiente" or espera_hechos) and (
                    self._fuente_nueva(estado.id_acreditacion, estado.revision_fuente)
                    or reanudar_acreditacion and estado.id_acreditacion is not None
                ):
                    reanudado = previo.model_copy(update={
                        "deadline": self.utc() + timedelta(seconds=estado.limites.plazo_s),
                    })
                    return self._guardar(reanudado, estado, "acreditar")
                return previo
            nuevo = EstadoWorkflow(caso=caso, limites=estado.limites, pasos=estado.pasos, activo_ms=estado.activo_ms,
                                   orden_id=estado.orden_id, tokens_entrada=estado.tokens_entrada,
                                   tokens_salida=estado.tokens_salida, ultima_inferencia=estado.ultima_inferencia,
                                   acreditacion_operativa=estado.acreditacion_operativa, huella_modelo=estado.huella_modelo,
                                   antecedentes_visuales=estado.antecedentes_visuales,
                                   diagnostico_previo_inspeccion=estado.diagnostico_previo_inspeccion)
            if caso.recibidas > MAX_EVIDENCIAS:
                return self._cerrar(previo, nuevo, "bloqueado", "limite_de_evidencias")
            return self._guardar(previo, nuevo, self.nodo_contexto)
        if nodo in _QUIETOS:
            return previo
        if nodo == "vision":
            return self._avanzar_vision(previo, estado)

        if previo.intentos and nodo == "borrador":
            confirmado = self.repo.recuperar_borrador(estado.preparacion.evaluacion)
            if confirmado is not None:
                return self._despues_borrador(previo, estado, confirmado)
        if previo.intentos and nodo in ("decidir", "revision", "renovar_pendiente"):
            confirmado = self.servicio.recuperar(estado.solicitud)
            if confirmado is not None:
                return self._despues_comando(previo, estado, confirmado)

        limites = estado.limites
        cuota_nodo, tokens = self._cuota(estado, nodo)
        cuota = min(cuota_nodo, limites.tiempo_activo_ms - estado.activo_ms)
        if previo.deadline <= self.utc() or estado.pasos >= limites.pasos or cuota <= 0:
            return self._cerrar(previo, estado, "bloqueado", "presupuesto_agotado")
        if previo.intentos >= limites.intentos_nodo:
            return self._cerrar(previo, estado, "bloqueado", "intentos_agotados")
        if tokens is not None and (estado.tokens_entrada + tokens[0] > limites.inferencia.entrada_total
                                  or estado.tokens_salida + tokens[1] > limites.inferencia.salida_total):
            return self._cerrar(previo, estado, "bloqueado", "tokens_inferencia_agotados")
        # Reservar el consumo antes de salir del checkpoint. Un corte cobra la cuota completa del intento.
        reservado = estado.model_copy(update={"pasos": estado.pasos + 1, "activo_ms": estado.activo_ms + cuota,
                                              "tokens_entrada": estado.tokens_entrada + (tokens[0] if tokens else 0),
                                              "tokens_salida": estado.tokens_salida + (tokens[1] if tokens else 0),
                                              "motivo": None})
        preparado = self._guardar(previo, reservado, nodo, intentos=previo.intentos + 1)
        if preparado.nodo == "bloqueado":
            return preparado
        inicio = self.reloj()
        try:
            if tokens is not None:
                cuota = min(cuota, int((preparado.deadline - self.utc()).total_seconds() * 1000))
                if cuota <= 0:
                    raise TimeoutError
            funcion, operacion = self._ejecutar_nodo(preparado, reservado, inicio, cuota)
            if tokens is not None and (self.utc() >= preparado.deadline or self.reloj() >= inicio + cuota / 1000):
                raise TimeoutError
        except InspeccionYaPendiente as error:
            # El incidente y sus evidencias permanecen durables, con referencia a la orden existente.
            logger.info("workflow_ordenes correlation_id=%s motivo=%s", reservado.caso.correlation_id, error)
            return self._cerrar(preparado, reservado.model_copy(update={"orden_id": None}),
                                "espera_evidencia", str(error))
        except AcreditacionObsoleta as error:
            return self._cerrar(preparado, reservado, "espera_evidencia", str(error))
        except LiberacionVencida:
            return self._cerrar(preparado, reservado, "espera_evidencia", "liberacion_vencida_antes_del_commit")
        except ErrorInferencia as error:
            fallido = reservado.model_copy(update={"motivo": error.motivo, "ultima_inferencia": error.traza})
            if error.motivo in {"inferencia_timeout", "inferencia_no_disponible"}:
                return self._guardar(preparado, fallido, nodo, intentos=preparado.intentos)
            return self._cerrar(preparado, fallido, "espera_evidencia", error.motivo)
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
            if nodo not in ("revision", "renovar_pendiente"):
                raise
            return self._cerrar(preparado, reservado, "espera_evidencia", "reevaluacion_no_autoriza_revision")
        except ValidationError:
            if nodo not in ("contexto", "diagnostico", "revisar", "acreditar"):
                raise
            return self._cerrar(preparado, reservado, "espera_evidencia", "entrada_invalida")
        consumido = ceil(max(0.0, self.reloj() - inicio) * 1000)
        medido = reservado.model_copy(update={"activo_ms": estado.activo_ms + consumido})
        if tokens is not None:
            traza = operacion.traza
            if traza is not None:
                medido = medido.model_copy(update={"ultima_inferencia": traza})
                if (traza.entrada_real is not None and traza.salida_real is not None
                        and traza.entrada_real <= tokens[0] and traza.salida_real <= tokens[1]):
                    medido = medido.model_copy(update={"tokens_entrada": estado.tokens_entrada + traza.entrada_real,
                                                       "tokens_salida": estado.tokens_salida + traza.salida_real})
            elif (isinstance(self.adaptadores, AdaptadorDiagnostico)
                  or (nodo == "revisar" and operacion.capa == "determinista")):
                medido = medido.model_copy(update={"tokens_entrada": estado.tokens_entrada,
                                                   "tokens_salida": estado.tokens_salida})
        return funcion(preparado, medido, operacion)

    def _cuota(self, estado, nodo):
        inferencia = estado.limites.inferencia
        if inferencia is None or nodo not in ("diagnostico", "revisar"):
            return estado.limites.cuota_paso_ms, None
        if (nodo == "diagnostico" and isinstance(self.adaptadores, AdaptadorDiagnostico)
                and self.adaptadores.usa_contraste_instrumental(estado.contexto)):
            return estado.limites.cuota_paso_ms, None
        if (nodo == "revisar" and isinstance(self.adaptadores, AdaptadorDiagnostico)
                and self.adaptadores.usa_revision_determinista(estado.diagnostico)):
            return estado.limites.cuota_paso_ms, None
        etapa = "revisor" if nodo == "revisar" else "correccion" if estado.correccion else "diagnostico"
        if (nodo == "diagnostico" and isinstance(self.adaptadores, AdaptadorDiagnostico)
                and self.adaptadores.usa_hipotesis_parte(estado.caso, estado.contexto, estado.correccion)):
            ms, entrada, salida = inferencia.cuota(etapa)
            # El motor aplica los mismos límites al contrato RevisionCompacta.
            return ms, (min(entrada, 400), min(salida, 8))
        breve = self.configuracion_modelo is not None and self.adaptadores.usa_contrato_breve(
            estado.caso, estado.contexto, estado.diagnostico if nodo == "revisar" else None,
        )
        ms, entrada, salida = inferencia.cuota(etapa, breve=breve)
        return ms, (entrada, salida)

    def _caso(self, correlation_id):
        total, entradas = self.inbox.leer_incidente(correlation_id, limite=MAX_EVIDENCIAS)
        if not entradas:
            return None
        evento = entradas[0].evento
        return CasoOrdenes(correlation_id=correlation_id, evento_id=evento.id, observado=evento.equipo,
                           origen=evento.origen, instante_evento=evento.ts, recibidas=total,
                           referencias=tuple(ReferenciaEvidencia(evento_id=e.evento.id, revision=e.revision)
                                             for e in entradas))

    def _capturas(self, caso):
        referencias = tuple((r.evento_id, r.revision) for r in caso.referencias)
        total, evidencia = self.inbox.leer_incidente(caso.correlation_id, limite=MAX_EVIDENCIAS, referencias=referencias)
        if total != len(referencias):
            raise ConflictoOrden("Las referencias persistidas ya no están disponibles")
        return evidencia

    def _avanzar_vision(self, previo, estado):
        # La visión tiene un plazo propio. Un fallo permite continuar el diagnóstico con riesgo sin verificar.
        ms = min(PRESUPUESTO_COMPACTO.tiempo_ms, (previo.deadline - self.utc()).total_seconds() * 1000)
        if self.visualizar is None or ms <= 0 or previo.intentos >= estado.limites.intentos_nodo:
            return self._guardar(previo, estado, "contexto")
        plazo = self.reloj() + ms / 1000
        caso = estado.caso
        try:
            entrada = seleccionar_evidencia(caso, self._capturas(caso))
        except ValidationError:
            return self._cerrar(previo, estado, "espera_evidencia", "entrada_invalida")
        if not any(foto.estado == "recuperada" for e in entrada.evidencias for foto in e.fotos):
            return self._guardar(previo, estado, "contexto")

        def vigente():
            return entrada if self._caso(caso.correlation_id) == caso else None

        reservado = self._guardar(previo, estado, "vision", intentos=previo.intentos + 1)
        if reservado.nodo == "bloqueado":
            return reservado
        resultados = self.visualizar(entrada, obtener_caso_vigente=vigente, plazo=plazo)
        resultados = seleccionar_visuales(entrada, resultados)
        graves = {t.equipo: t for t in estado.antecedentes_visuales}
        for r in resultados:
            t = r.trabajo
            if r.estado_visual == "grave" and (t.equipo not in graves or t.capturada_en >= graves[t.equipo].capturada_en):
                graves[t.equipo] = t
        actualizado = estado.model_copy(update={"antecedentes_visuales": tuple(graves.values())})
        if vigente() is None:
            return self._cerrar(reservado, actualizado, "espera_evidencia", "evidencia_visual_obsoleta")
        return self._guardar(reservado, actualizado.model_copy(update={"resultados_visuales": resultados}), "contexto")

    def _ejecutar_nodo(self, checkpoint, estado, inicio, cuota):
        nodo = checkpoint.nodo
        caso = estado.caso
        plazo = inicio + cuota / 1000
        if nodo == "contexto":
            evidencia = self._capturas(caso)
            opciones = {"resultados_visuales": estado.resultados_visuales} if estado.resultados_visuales else {}
            contexto = self._leer(estado, plazo, lambda: self.adaptadores.contextualizar(caso, evidencia, plazo, **opciones))
            return self._despues_contexto, ContextoCaso.model_validate(contexto)
        if nodo == "diagnostico":
            propuesta = self._leer(estado, plazo, lambda: self.adaptadores.diagnosticar(
                caso, estado.contexto, estado.correccion, plazo,
            ))
            return self._despues_diagnostico, Diagnostico.model_validate(propuesta)
        if nodo == "inspeccion_parte":
            resultado = self._leer(estado, plazo, lambda: self.adaptadores.preparar_inspeccion_parte(
                caso, estado.contexto, estado.diagnostico, plazo,
            )) if self._admite_inspeccion_parte(estado) else None
            return self._despues_inspeccion_parte, resultado
        if nodo == "revisar":
            revision = self._leer(estado, plazo, lambda: self.adaptadores.revisar(
                caso, estado.contexto, estado.diagnostico, plazo,
            ))
            return self._despues_revisor, RevisionCandidato.model_validate(revision)
        if nodo == "acreditar":
            existente = self.repo.obtener(id_orden(caso.correlation_id))
            renovar = (existente is not None and existente.estado == EstadoOrden.pendiente
                       and existente.identidad.id == estado.orden_id)
            if existente is not None and existente.estado != EstadoOrden.borrador and not renovar:
                raise ConflictoOrden("El caso ya tiene una orden decidida")
            if renovar:
                identidad = existente.identidad
            elif existente is not None:
                identidad = existente.identidad.model_copy(update={"revision": existente.identidad.revision + 1})
            else:
                identidad = IdentidadOrden(id=id_orden(caso.correlation_id), revision=0, correlation_id=caso.correlation_id,
                                           evento_ids=tuple(dict.fromkeys(r.evento_id for r in caso.referencias)),
                                           equipo_observado=caso.observado)
            contexto = estado.contexto.diagnostico if estado.contexto else None
            if contexto is not None and not self._diagnostico_acreditado(estado):
                return self._despues_acreditar, (identidad, None, renovar, None, None)
            trabajo_id = revision_fuente = None
            if self.acreditador is None:
                datos = self._leer(estado, plazo, lambda: self.adaptadores.preparar(
                    caso, estado.diagnostico, identidad, plazo,
                ))
            else:
                trabajo = TrabajoAcreditacion(
                    identidad=identidad, propuesta=estado.diagnostico.propuesta,
                    huella_entrada=huella({"caso": documento(caso), "diagnostico": huella_diagnostico(estado.diagnostico)}),
                    revision_intento=checkpoint.revision,
                    corte_evidencia=contexto.contexto.entrada_actual.caso.corte if contexto else None,
                    id_previo=estado.id_acreditacion,
                    vence_en=min(checkpoint.deadline, self.utc() + timedelta(seconds=max(0, plazo - self.reloj()))),
                )
                trabajo_id = trabajo.id
                if self.acreditador.revision_fuente is not None:
                    revision_fuente = self.acreditador.revision_fuente(trabajo_id)
                resultado = ResultadoAcreditacion.model_validate(self._leer(
                    estado, plazo, lambda: self.acreditador.consultar(trabajo, plazo),
                ))
                with self.repo.transaccion() as db:
                    self._confirmar_evidencia(db, caso)
                    datos = self.acreditador.preparar(trabajo, resultado, self.utc())
                    if datos is not None and contexto is not None:
                        antecedentes = estado.antecedentes_visuales
                        entrada = aplicar_riesgo_visual(datos.evaluacion, contexto, exigir_inspeccion_con_fotos=True,
                                                       antecedentes=antecedentes)
                        parte_documentada = (
                            isinstance(self.adaptadores, AdaptadorDiagnostico)
                            and self.adaptadores.usa_revision_parte(estado.diagnostico)
                            and bool(self._citas_revision_inspeccion(estado))
                        )
                        estado_visual = estado_riesgo_visual(
                            entrada, contexto, antecedentes, parte_documentada=parte_documentada,
                        )
                        if datos.evaluacion.riesgo.contradictorio and estado_visual != "grave_confirmado":
                            estado_visual = "evidencia_contradictoria"
                        entrada = entrada.model_copy(update={"estado_riesgo_visual": estado_visual})
                        datos = Preparacion(evaluacion=entrada, autoridad=datos.autoridad)
            preparacion = Preparacion.model_validate(datos) if datos is not None else None
            return self._despues_acreditar, (identidad, preparacion, renovar, trabajo_id, revision_fuente)
        return self._escribir_nodo(nodo, estado, checkpoint.deadline)

    def _diagnostico_acreditado(self, estado):
        perfil = self.modelo_acreditado
        revision = estado.revision_agente
        diagnostico = estado.diagnostico
        if (perfil is None or diagnostico is None or diagnostico.propuesta is None
                or diagnostico.analisis is None or revision is None):
            return False
        if not self._traza_acreditada(diagnostico.traza, ("diagnostico", "correccion")):
            return False
        if revision.alcance == "inspeccion_documentada":
            return bool(self._citas_revision_inspeccion(estado))
        favorable = revision.favorable and revision.veredicto == "favorable"
        return (revision.capa == "semantica" and self._traza_acreditada(revision.traza, ("revisor",))
                and (favorable or bool(self._citas_revision_inspeccion(estado))))

    def _traza_acreditada(self, traza, etapas):
        perfil = self.modelo_acreditado
        return (traza is not None and traza.etapa in etapas and traza.huella_configuracion == perfil.huella
                and traza.artefacto == perfil.digest and traza.modelo_verificado == perfil.referencia_ollama
                and traza.estado_verificacion == "manifiesto_http" and traza.resultado == "ok")

    def _citas_revision_inspeccion(self, estado):
        diagnostico, revision = estado.diagnostico, estado.revision_agente
        if not isinstance(self.adaptadores, AdaptadorDiagnostico) or revision is None or diagnostico is None:
            return ()
        documentada = (revision.alcance == "inspeccion_documentada" and revision.capa == "determinista"
                         and revision.favorable and revision.traza is None)
        pendiente_anterior = (revision.veredicto == "incierto" and not revision.favorable and revision.capa == "semantica"
                               and revision.traza is not None and revision.traza.prompt == PROMPT_REVISOR_COMPACTO)
        if not (documentada or pendiente_anterior):
            return ()
        return self.adaptadores.citas_inspeccion_revisable(estado.caso, estado.contexto, diagnostico)

    def _confirmar_evidencia(self, db, caso):
        if self.inbox.fijar_revision(db, caso.correlation_id) != caso.recibidas:
            raise AcreditacionObsoleta("evidencia_acreditacion_obsoleta")

    def _escribir_nodo(self, nodo, estado, deadline):
        if estado.contexto and estado.contexto.diagnostico is not None and not self._diagnostico_acreditado(estado):
            raise AcreditacionObsoleta("diagnostico_operativo_no_acreditado")
        datos = estado.preparacion if nodo == "borrador" else estado.solicitud

        def verificar(db):
            self._confirmar_evidencia(db, estado.caso)
            ahora = self.utc()
            if ahora >= deadline:
                raise AcreditacionObsoleta("plazo_operativo_agotado")
            entrada = datos.evaluacion
            fuentes = (entrada.continuidad.fuente, entrada.ejecutor.fuente, entrada.riesgo.fuente,
                       entrada.plan.aplicabilidad.fuente,
                       entrada.impacto_inspeccion.fuente if entrada.impacto_inspeccion is not None else None,
                       *(r.repuestos.fuente for r in entrada.plan.requisitos_materiales))
            if not datos.autoridad.vigente(ahora) or any(f and not f.vigente(ahora) for f in fuentes):
                raise AcreditacionObsoleta("hechos_operativos_vencidos")
            return ahora

        opciones = {"verificar": verificar} if estado.acreditacion_operativa or nodo == "renovar_pendiente" else {}
        if nodo == "borrador":
            return self._despues_borrador, self.repo.guardar_borrador(datos.evaluacion, **opciones)
        if nodo in ("decidir", "revision", "renovar_pendiente"):
            return self._despues_comando, self.servicio.ejecutar(datos, **opciones)
        raise ConflictoOrden("Cursor del workflow desconocido")

    def _leer(self, estado, plazo, operacion):
        inicio = self.reloj()
        restante = plazo - inicio
        if restante <= 0.001:
            raise TimeoutError("Plazo activo insuficiente")
        presupuesto = PresupuestoEjecucion(tiempo_s=restante, reserva_cierre_s=0.001)
        control = ControlEjecucion(estado.caso.correlation_id, VERSION_WORKFLOW, presupuesto, ConsumoEjecucion(),
                                   inicio=inicio, reloj=self.reloj, cancelada=lambda: False)
        orden_id = estado.orden_id if estado.solicitud is not None else None
        with correlacionar(estado.caso.correlation_id, orden_id=orden_id):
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
        estado = estado.model_copy(update={"contexto": contexto, "resultados_visuales": ()})
        if self.solo_contexto:
            return self._cerrar(previo, estado, "espera_evidencia", "diagnostico_operativo_no_acreditado")
        return self._guardar(previo, estado, "diagnostico")

    def _despues_diagnostico(self, previo, estado, diagnostico):
        firma = huella_diagnostico(diagnostico)
        if firma == estado.primera_huella:
            return self._cerrar(previo, estado, "espera_evidencia", "diagnostico_repetido")
        estado = estado.model_copy(update={"diagnostico": diagnostico, "primera_huella": estado.primera_huella or firma})
        if diagnostico.ruta == "f10" and any(t.equipo == estado.caso.observado for t in estado.antecedentes_visuales):
            return self._cerrar(previo, estado, "espera_evidencia", "danio_estructural_grave")
        if self._admite_inspeccion_parte(estado):
            return self._guardar(previo, estado, "inspeccion_parte")
        nodo, motivo = enrutar_diagnostico(estado.caso.observado, estado.contexto, diagnostico)
        return self._cerrar(previo, estado, nodo, motivo) if motivo else self._guardar(previo, estado, nodo)

    def _admite_inspeccion_parte(self, estado):
        return bool(isinstance(self.adaptadores, AdaptadorDiagnostico) and self.modelo_acreditado is not None
                    and estado.acreditacion_operativa and estado.orden_id is None
                    and estado.diagnostico_previo_inspeccion is None and estado.diagnostico is not None
                    and self._traza_acreditada(estado.diagnostico.traza, ("diagnostico",))
                    and self.adaptadores.admite_inspeccion_parte(estado.caso, estado.contexto, estado.diagnostico))

    def _despues_inspeccion_parte(self, previo, estado, resultado):
        if resultado is None:
            return self._cerrar(previo, estado, "espera_evidencia", "inspeccion_parte_no_acreditada")
        contexto, diagnostico = resultado
        if (self._caso(estado.caso.correlation_id) != estado.caso or diagnostico.traza != estado.diagnostico.traza
                or not self.adaptadores.citas_inspeccion_revisable(estado.caso, contexto, diagnostico)):
            return self._cerrar(previo, estado, "espera_evidencia", "inspeccion_parte_obsoleta_o_invalida")
        actualizado = estado.model_copy(update={"contexto": contexto, "diagnostico": diagnostico,
                                              "diagnostico_previo_inspeccion": estado.diagnostico})
        nodo, motivo = enrutar_diagnostico(estado.caso.observado, contexto, diagnostico)
        if (nodo, motivo) != ("revisar", None):
            return self._cerrar(previo, estado, "espera_evidencia", "inspeccion_parte_no_enrutable")
        siguiente = previo.model_copy(update={"revision": previo.revision + 1, "nodo": nodo,
                                              "estado": documento(actualizado), "espera": None, "intentos": 0})
        if len(json_canonico(documento(siguiente)).encode()) > estado.limites.checkpoint_bytes:
            return self._cerrar(previo, estado, "espera_evidencia", "inspeccion_parte_excede_checkpoint")
        return self._guardar(previo, actualizado, nodo)

    def _despues_revisor(self, previo, estado, revision):
        if revision.capa is not None:
            estado = estado.model_copy(update={"revision_agente": revision})
        if estado.diagnostico.ruta == "f09" and estado.diagnostico.propuesta is None:
            motivo = "hipotesis_causal_revisada" if revision.favorable else "hipotesis_causal_no_respaldada"
            return self._cerrar(previo, estado, "espera_evidencia", motivo)
        if revision.favorable:
            if estado.diagnostico.analisis is not None and estado.diagnostico.ruta == "f10":
                if any(t.equipo == estado.caso.observado for t in estado.antecedentes_visuales):
                    return self._cerrar(previo, estado, "espera_evidencia", "danio_estructural_grave")
                nodo, motivo = clasificar_diagnostico(estado.caso.observado, estado.contexto, estado.diagnostico)
                return self._cerrar(previo, estado, nodo, motivo)
            return self._guardar(previo, estado, "acreditar")
        if revision.veredicto == "incierto" and self._diagnostico_acreditado(estado):
            return self._guardar(previo, estado, "acreditar")
        if isinstance(self.adaptadores, AdaptadorDiagnostico) and self.adaptadores.usa_revision_parte(estado.diagnostico):
            return self._cerrar(previo, estado, "espera_evidencia", "inspeccion_parte_no_documentada")
        if estado.correccion is not None:
            return self._cerrar(previo, estado, "espera_evidencia", "revision_correctiva_agotada")
        return self._guardar(previo, estado.model_copy(update={
            "correccion": revision.motivo, "revision_agente_inicial": estado.revision_agente,
        }), "diagnostico")

    def _despues_acreditar(self, previo, estado, resultado):
        identidad, datos, renovar, trabajo_id, revision_fuente = resultado
        if datos is None:
            estado = estado.model_copy(update={"id_acreditacion": trabajo_id, "revision_fuente": revision_fuente})
            return self._cerrar(previo, estado, "espera_evidencia", "hechos_operativos_ausentes")
        entrada, propuesta = datos.evaluacion, estado.diagnostico.propuesta
        try:
            materiales_compatibles = propuesta.materiales is None or entrada.plan.materiales is not None and (
                consolidar_repuestos(propuesta.materiales) == consolidar_repuestos(entrada.plan.materiales)
            )
            if propuesta.tareas == ("I-VAL",) and propuesta.materiales == () and entrada.plan.materiales:
                materiales_compatibles = any(
                    (r.equipo, r.tarea) == (propuesta.equipo, "I-VAL")
                    and r.repuestos.leer(entrada.instante, "planificacion") == entrada.plan.materiales
                    for r in entrada.plan.requisitos_materiales
                )
        except ValueError:
            materiales_compatibles = False
        if (entrada.identidad != identidad or entrada.plan.equipo != propuesta.equipo or entrada.plan.tareas != propuesta.tareas
                or not materiales_compatibles or datos.autoridad.rol != "sistema" or not datos.autoridad.vigente(entrada.instante)):
            return self._cerrar(previo, estado, "espera_evidencia", "acreditacion_incompatible")
        citas = self._citas_revision_inspeccion(estado)
        estado = estado.model_copy(update={"id_acreditacion": trabajo_id, "revision_fuente": revision_fuente})
        if citas:
            if entrada.plan.materiales is None:
                return self._cerrar(previo, estado, "espera_evidencia", "hechos_operativos_ausentes")
            revision = RevisionInspeccion(
                motivo=estado.revision_agente.motivo,
                huella=huella({"caso": documento(estado.caso), "contexto": documento(estado.contexto),
                              "diagnostico": documento(estado.diagnostico), "revision": documento(estado.revision_agente)}),
            )
            entrada = EvaluacionAprobacion.model_validate(entrada.model_dump() | {
                "plan": entrada.plan.model_dump() | {"citas": citas}, "revision_inspeccion": revision,
            })
            datos = Preparacion(evaluacion=entrada, autoridad=datos.autoridad)
        if renovar:
            solicitud = preparar_solicitud(datos, "reevaluar_pendiente")
            return self._guardar(previo, estado.model_copy(update={"solicitud": solicitud}), "renovar_pendiente")
        return self._guardar(previo, estado.model_copy(update={"preparacion": datos, "orden_id": identidad.id}), "borrador")

    def _despues_borrador(self, previo, estado, orden):
        registrar_paso(correlation_id=orden.identidad.correlation_id, orden_id=orden.identidad.id,
                       etapa="borrador_persistido", clase="determinista", resultado=orden.estado.value)
        if orden.plan is None and not orden.evaluacion.inspeccion_pendiente_local:
            estado = estado.model_copy(update={"motivos_dominio": self._motivos(orden.evaluacion)})
            return self._cerrar(previo, estado, "espera_evidencia", "borrador_no_publicable")
        revision_humana = estado.preparacion.evaluacion.revision_inspeccion is not None
        solicitud = preparar_solicitud(estado.preparacion, "enviar_revision" if revision_humana else "aprobar_automaticamente")
        return self._guardar(previo, estado.model_copy(update={"preparacion": None, "solicitud": solicitud}),
                             "revision" if revision_humana else "decidir")

    def _despues_comando(self, previo, estado, resultado):
        comando_id = estado.solicitud.comando.id
        comandos = (*previo.comandos_confirmados, comando_id)
        decision = resultado.evaluacion
        if decision is not None:
            estado = estado.model_copy(update={"motivos_dominio": self._motivos(decision)})
        actual = resultado.orden.estado
        if actual == EstadoOrden.aprobada:
            return self._cerrar(previo, estado, "aprobada", "aprobacion_confirmada", comandos)
        if actual == EstadoOrden.pendiente and resultado.bloqueo is None:
            if previo.aportes_inspeccion:
                previo = previo.model_copy(update={"aportes_procesados": huella(previo.aportes_inspeccion)})
            return self._cerrar(previo, estado, "pendiente", "revision_humana_confirmada", comandos)
        if (previo.nodo == "decidir" and decision is not None and decision.estado_propuesto == EstadoOrden.pendiente
                and decision.plan_publicable == resultado.orden.plan):
            datos = Preparacion(evaluacion=estado.solicitud.evaluacion, autoridad=estado.solicitud.autoridad)
            solicitud = preparar_solicitud(datos, "enviar_revision")
            return self._guardar(previo, estado.model_copy(update={"solicitud": solicitud}), "revision", comandos=comandos)
        if previo.nodo == "renovar_pendiente" and actual == EstadoOrden.pendiente:
            return self._cerrar(previo, estado, "pendiente", resultado.bloqueo or "evaluacion_pendiente", comandos)
        return self._cerrar(previo, estado, "espera_evidencia", resultado.bloqueo or "decisiones_no_confirmadas", comandos)

    @staticmethod
    def _motivos(decision):
        return tuple(dict.fromkeys(m.codigo for m in decision.motivos)) if decision is not None else ()

    def _cerrar(self, previo, estado, nodo, motivo, comandos=None):
        return self._guardar(previo, estado.model_copy(update={"preparacion": None, "solicitud": None, "motivo": motivo}),
                             nodo, comandos=comandos)

    def _guardar(self, previo, estado, nodo, *, intentos=0, comandos=None):
        estado = EstadoWorkflow.model_validate(estado)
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
        compacto = EstadoWorkflow(caso=estado.caso, limites=estado.limites,
                                  pasos=estado.pasos, activo_ms=estado.activo_ms, orden_id=estado.orden_id,
                                  acreditacion_operativa=estado.acreditacion_operativa,
                                  tokens_entrada=estado.tokens_entrada, tokens_salida=estado.tokens_salida,
                                  ultima_inferencia=estado.ultima_inferencia,
                                  motivo="checkpoint_excede_limite")
        bloqueado = checkpoint.model_copy(update={"nodo": "bloqueado", "estado": documento(compacto), "espera": None})
        if len(json_canonico(documento(bloqueado)).encode()) <= estado.limites.checkpoint_bytes:
            return bloqueado
        # El inbox conserva las revisiones completas, indexadas por el incidente de este cursor.
        compacto = compacto.model_copy(update={"caso": estado.caso.model_copy(update={"referencias": ()})})
        return bloqueado.model_copy(update={"estado": documento(compacto)})
