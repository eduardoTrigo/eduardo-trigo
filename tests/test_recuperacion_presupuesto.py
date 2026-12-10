"""Recuperación acotada: pruebas puras y una integración PostgreSQL aislada optativa."""

import os
from datetime import timedelta
from time import monotonic
from uuid import uuid4

import pytest

from sistema.ordenes.checkpoint import VERSION_WORKFLOW, CheckpointOrdenes, RepositorioCheckpoints, SolicitudRecuperacion
from sistema.ordenes.configuracion_modelo import CONTROL_COMPACTO
from sistema.ordenes.diagnostico import AdaptadorDiagnostico
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.inbox import InboxOrdenes
from sistema.ordenes.modelos import Fuente
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, desde_jsonb, documento, huella
from sistema.ordenes.recuperacion import planificar_recuperacion, recuperar_presupuesto
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.ordenes.workflow_modelos import EstadoWorkflow, LimitesWorkflow
from sistema.postgres import ConfiguracionPostgres
from test_diagnostico_llm import CORTE, _caso, mock_ollama
from test_diagnostico_parte import _fixture


def _autoridad(rol="planificador"):
    return Autoridad(actor_id="plan-fixture", rol=rol, acreditacion=Fuente(
        origen="identidad", referencia="fixture", revision="1", observada_en=CORTE - timedelta(minutes=1),
        vence_en=CORTE + timedelta(hours=2),
    ))


def _bloqueado(caso, *, revision=7, **cambios):
    estado = EstadoWorkflow(caso=caso, limites=LimitesWorkflow(inferencia=CONTROL_COMPACTO.cuotas),
                            pasos=3, activo_ms=96000, tokens_entrada=7200, tokens_salida=640,
                            motivo="presupuesto_agotado", acreditacion_operativa=True,
                            huella_modelo=huella({"configuracion": CONTROL_COMPACTO.huella, "inspeccion_breve": False}))
    estado = EstadoWorkflow.model_validate(estado.model_copy(update=cambios))
    return CheckpointOrdenes(thread_id=caso.correlation_id, correlation_id=caso.correlation_id,
                             version_workflow=VERSION_WORKFLOW, revision=revision, nodo="bloqueado",
                             estado=documento(estado), deadline=CORTE + timedelta(hours=1))


def _solicitud(cp):
    return SolicitudRecuperacion(revision_esperada=cp.revision, huella_esperada=huella(documento(cp)),
                                 motivo="Recuperar diagnóstico inicial compacto")


def test_cuota_del_parte_compacto_y_ruta_general():
    caso, evento, lector = _fixture()
    adaptador = AdaptadorDiagnostico(lector, mock_ollama([], [], configuracion=CONTROL_COMPACTO),
                                    inspeccion_compacta=True)
    flujo = WorkflowOrdenes(RepositorioOrdenes(ConfiguracionPostgres("127.0.0.1", 1, "pia3", "prueba", "prueba")),
                          adaptador)
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 3)
    estado = EstadoWorkflow(caso=caso, limites=flujo.limites, contexto=contexto)
    assert flujo._cuota(estado, "diagnostico") == (60000, (400, 8))
    assert flujo._cuota(estado.model_copy(update={"correccion": "revisar"}), "diagnostico") == (45000, (3600, 320))
    assert flujo._cuota(estado, "contexto") == (3000, None)


def test_recuperacion_preserva_checkpoint_contadores_y_plazo():
    caso, evento, _ = _fixture()
    previo = _bloqueado(caso)
    solicitud = _solicitud(previo)
    siguiente = planificar_recuperacion(previo, solicitud, _autoridad(), (evento,), CORTE)
    estado = desde_jsonb(EstadoWorkflow, siguiente.estado)
    assert (siguiente.revision, siguiente.nodo, siguiente.deadline) == (8, "contexto", previo.deadline)
    assert (estado.pasos, estado.activo_ms, estado.tokens_entrada, estado.tokens_salida) == (3, 96000, 7200, 640)
    assert estado.limites.tiempo_activo_ms == 159000 and estado.limites.intentos_nodo == 1
    assert estado.caso == caso and estado.contexto is None and estado.diagnostico is None
    assert siguiente.recuperacion.checkpoint_anterior == documento(previo)
    assert siguiente.recuperacion.solicitud.huella_esperada == huella(documento(previo))
    assert desde_jsonb(CheckpointOrdenes, documento(siguiente)) == siguiente
    assert planificar_recuperacion(siguiente, solicitud, _autoridad(), (evento,), CORTE) == siguiente
    with pytest.raises(ConflictoOrden):
        planificar_recuperacion(siguiente, solicitud.model_copy(update={"motivo": "otro"}), _autoridad(), (evento,), CORTE)


@pytest.mark.parametrize("falla", ("rol", "vencida", "hash", "evidencia", "orden", "tokens", "plazo", "perfil"))
def test_recuperacion_rechaza_condiciones_incompatibles(falla):
    caso, evento, _ = _fixture()
    cambios = {"orden": {"orden_id": "OT-fixture"}, "tokens": {"tokens_salida": 860},
               "perfil": {"huella_modelo": "a" * 64}}.get(falla, {})
    previo = _bloqueado(caso, **cambios)
    solicitud = _solicitud(previo)
    autoridad = _autoridad("supervisor" if falla == "rol" else "planificador")
    ahora = CORTE + timedelta(hours=3) if falla == "vencida" else CORTE
    if falla == "plazo":
        ahora = CORTE + timedelta(minutes=59, seconds=30)
    if falla == "hash":
        solicitud = solicitud.model_copy(update={"huella_esperada": "0" * 64})
    capturas = () if falla == "evidencia" else (evento,)
    with pytest.raises(ConflictoOrden):
        planificar_recuperacion(previo, solicitud, autoridad, capturas, ahora)


def test_recuperacion_persistida_e_idempotente_postgres():
    if os.getenv("PIA3_DIAGNOSTICO_LLM_INTEGRATION") != "1":
        pytest.skip("Requiere PostgreSQL de pruebas aislado E2-06")
    cfg = ConfiguracionPostgres.desde_entorno()
    assert cfg.host in {"127.0.0.1", "::1"} and cfg.base.startswith("pia3_i55_")
    repo = RepositorioOrdenes(cfg)
    _, evento, _ = _fixture()
    incidente = f"REC-{uuid4().hex}"
    evento = evento.model_copy(update={"correlation_id": incidente,
                                      "evento": evento.evento.model_copy(update={"id": f"EV-{incidente}"})})
    inicial = evento.model_copy(update={"revision": 0, "evidencia": None})
    inbox = InboxOrdenes(repo)
    inbox.recibir(inicial)
    inbox.recibir(evento)
    caso = _caso(inicial, evento)
    previo = _bloqueado(caso, revision=0)
    checkpoints = RepositorioCheckpoints(repo)
    checkpoints.guardar(previo)
    solicitud = _solicitud(previo)
    siguiente = recuperar_presupuesto(repo, incidente, solicitud, _autoridad(), reloj=lambda: CORTE)
    assert checkpoints.obtener(incidente) == siguiente
    assert siguiente.recuperacion.checkpoint_anterior == documento(previo)
    assert recuperar_presupuesto(repo, incidente, solicitud, _autoridad(), reloj=lambda: CORTE) == siguiente
    with pytest.raises(ConflictoOrden):
        checkpoints.guardar(siguiente.model_copy(update={"revision": 2, "recuperacion": None}))
    assert checkpoints.obtener(incidente) == siguiente
