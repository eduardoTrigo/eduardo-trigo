"""Una recuperación autorizada y acotada del presupuesto, sin efectos de negocio."""

from datetime import datetime, timezone

from planta_contrato import EventoSistema

from sistema.contexto_diagnostico import seleccionar_evidencia
from sistema.ordenes.checkpoint import (
    VERSION_WORKFLOW, CheckpointOrdenes, RegistroRecuperacionPresupuesto, RepositorioCheckpoints,
)
from sistema.ordenes.configuracion_modelo import CONTROL_COMPACTO
from sistema.ordenes.diagnostico_parte import es_parte_rodamiento
from sistema.ordenes.inbox import CapturaEscalado, InboxOrdenes
from sistema.ordenes.persistencia import ConflictoOrden, bloquear, desde_jsonb, documento, huella, json_canonico
from sistema.ordenes.workflow_modelos import MAX_EVIDENCIAS, EstadoWorkflow
from sistema.postgres import conectar_postgres


def _autorizar(autoridad, ahora):
    if autoridad.rol != "planificador" or not autoridad.vigente(ahora):
        raise ConflictoOrden("La recuperación requiere planificación autenticada vigente")


def _repetida(previo, solicitud, autoridad):
    registro = previo.recuperacion
    if registro is None:
        return False
    if registro.solicitud == solicitud and registro.autoridad.actor_id == autoridad.actor_id:
        return True
    raise ConflictoOrden("El incidente ya tiene una recuperación autorizada")


def planificar_recuperacion(previo, solicitud, autoridad, capturas, ahora):
    """Validación pura. Mantiene contadores y plazo; agrega una sola cuota de contexto y diagnóstico."""
    _autorizar(autoridad, ahora)
    if _repetida(previo, solicitud, autoridad):
        return previo
    if (previo.version_workflow != VERSION_WORKFLOW or previo.nodo != "bloqueado"
            or previo.revision != solicitud.revision_esperada or huella(documento(previo)) != solicitud.huella_esperada
            or previo.deadline is None or previo.comandos_confirmados or previo.aportes_inspeccion):
        raise ConflictoOrden("El checkpoint no coincide con la recuperación solicitada")
    estado = desde_jsonb(EstadoWorkflow, previo.estado)
    limites = estado.limites
    perfil = CONTROL_COMPACTO
    if (estado.motivo != "presupuesto_agotado" or estado.activo_ms != limites.tiempo_activo_ms
            or not estado.acreditacion_operativa or estado.huella_modelo != huella({
                "configuracion": perfil.huella, "inspeccion_breve": False,
            }) or limites.inferencia != perfil.cuotas
            or any(x is not None for x in (estado.orden_id, estado.diagnostico, estado.primera_huella,
                                           estado.correccion, estado.preparacion, estado.solicitud,
                                           estado.revision_agente, estado.revision_agente_inicial,
                                           estado.id_acreditacion, estado.revision_fuente))
            or estado.resultados_visuales or estado.antecedentes_visuales):
        raise ConflictoOrden("El bloqueo no corresponde a un diagnóstico inicial recuperable")
    caso = estado.caso
    referencias = {(r.evento_id, r.revision) for r in caso.referencias}
    presentes = {(c.evento.id, c.revision) for c in capturas}
    if len(capturas) != caso.recibidas or len(capturas) != len(referencias) or presentes != referencias:
        raise ConflictoOrden("La revisión de evidencias cambió; requiere evaluación nueva")
    entrada = seleccionar_evidencia(caso, capturas)
    if (len(entrada.evidencias) != 1 or entrada.incertidumbres or not es_parte_rodamiento(entrada)
            or any(e.fotos or e.omisiones or e.estado != "registrado" for e in entrada.evidencias)):
        raise ConflictoOrden("La recuperación inicial solo admite el parte cualitativo representable")
    ms, entrada_max, salida_max = perfil.cuotas.cuota("diagnostico")
    adicional = limites.cuota_paso_ms + ms
    nuevo_max = estado.activo_ms + adicional
    if (nuevo_max > perfil.tiempo_activo_ms or estado.pasos + 2 > limites.pasos
            or estado.tokens_entrada + min(entrada_max, 400) > perfil.cuotas.entrada_total
            or estado.tokens_salida + min(salida_max, 8) > perfil.cuotas.salida_total
            or (previo.deadline - ahora).total_seconds() * 1000 <= adicional):
        raise ConflictoOrden("No queda presupuesto o vigencia para una recuperación acotada")
    anterior = documento(previo)
    if len(json_canonico(anterior).encode()) > min(32768, limites.checkpoint_bytes // 3):
        raise ConflictoOrden("No cabe el historial original en el checkpoint durable")
    nuevos_limites = limites.model_copy(update={"tiempo_activo_ms": nuevo_max, "intentos_nodo": 1})
    nuevo_estado = EstadoWorkflow.model_validate(estado.model_copy(update={
        "limites": nuevos_limites, "contexto": None, "motivo": None,
    }))
    registro = RegistroRecuperacionPresupuesto(solicitud=solicitud, autoridad=autoridad, instante=ahora,
                                              checkpoint_anterior=anterior)
    siguiente = CheckpointOrdenes.model_validate(previo.model_copy(update={
        "revision": previo.revision + 1, "nodo": "contexto", "estado": documento(nuevo_estado),
        "intentos": 0, "espera": None, "recuperacion": registro,
    }))
    if len(json_canonico(documento(siguiente)).encode()) > limites.checkpoint_bytes:
        raise ConflictoOrden("La recuperación excede el límite durable")
    return siguiente


def recuperar_presupuesto(repo, incidente, solicitud, autoridad, *, reloj=None):
    """El lock del workflow y una única transacción protegen historia, evidencias y cursor."""
    reloj = reloj or (lambda: datetime.now(timezone.utc))
    with conectar_postgres(repo.config, timeout_sentencia_ms=5000) as lock:
        lock.autocommit = True
        tomado, = lock.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 51))", (incidente,)).fetchone()
        if not tomado:
            raise ConflictoOrden("El incidente se está procesando")
        with repo.transaccion() as db:
            bloquear(db, f"checkpoint:{incidente}")
            previo = RepositorioCheckpoints._obtener(db, incidente)
            if previo is None:
                raise ConflictoOrden("Checkpoint inexistente")
            ahora = reloj()
            _autorizar(autoridad, ahora)
            if _repetida(previo, solicitud, autoridad):
                return previo
            total = InboxOrdenes.fijar_revision(db, incidente)
            if not 1 <= total <= MAX_EVIDENCIAS:
                raise ConflictoOrden("Cantidad de evidencias fuera de alcance")
            if db.execute("""
                SELECT 1 FROM ordenes.orden WHERE correlation_id = %s
                UNION ALL SELECT 1 FROM ordenes.comando WHERE correlation_id = %s LIMIT 1
            """, (incidente, incidente)).fetchone() is not None:
                raise ConflictoOrden("Existen efectos de negocio; recuperación no admitida")
            filas = db.execute("""
                SELECT e.payload, i.revision, i.evidencia
                FROM ordenes.evento e JOIN ordenes.inbox i ON i.evento_id = e.id
                WHERE e.correlation_id = %s ORDER BY i.recibido_en, e.id, i.revision
            """, (incidente,)).fetchall()
            capturas = tuple(CapturaEscalado(evento=desde_jsonb(EventoSistema, evento), revision=revision,
                                            evidencia=evidencia, correlation_id=incidente)
                             for evento, revision, evidencia in filas)
            siguiente = planificar_recuperacion(previo, solicitud, autoridad, capturas, reloj())
            RepositorioCheckpoints._guardar(db, siguiente, previo)
            return siguiente
