from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest

from sistema.contexto_diagnostico import seleccionar_evidencia
from sistema.ordenes.catalogo import cargar_catalogo_ordenes
from sistema.ordenes.checkpoint import CheckpointOrdenes
from sistema.ordenes.configuracion_modelo import CONTROL_HISTORICO, ConfiguracionModeloLocal
from sistema.ordenes.diagnostico import AdaptadorDiagnostico
from sistema.ordenes.diagnostico_modelos import AnalisisMantenimiento, ErrorInferencia, PresupuestoInferencia, TrazaInferencia
from sistema.ordenes.modelos import MaterialNecesario, PropuestaOrden
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, desde_jsonb, documento
from sistema.ordenes.workflow import VERSION_WORKFLOW, WorkflowOrdenes
from sistema.ordenes.workflow_modelos import (
    CasoOrdenes, ContextoCaso, CorroboracionDiagnostico, Diagnostico, EstadoWorkflow, Hallazgo, LimitesWorkflow,
    ReferenciaEvidencia, RevisionCandidato, huella_diagnostico,
)

from test_contexto_diagnostico import captura
from test_diagnostico_llm import ContextoEnsayo, _caso, _documento, _propuesta, mock_ollama


HUELLA_C6300BB = "7598929ef03c1aff141f6b69d43312391915235f4e0bc5219e4822c4a4761105"
HUELLA_SIN_ANALISIS_C6300BB = "ff6102a3631922f8fbbfd79583ec0ef03738b826c8316e04779ed68ff2801111"


@pytest.fixture
def evaluador(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from scripts import evaluar_llm_diagnostico

    return evaluar_llm_diagnostico


def traza(etapa="diagnostico", **cambios):
    return TrazaInferencia(etapa=etapa, modelo="modelo-ensayo", artefacto="1" * 64, version="local",
                           prompt="prueba.v1", huella_prompt="2" * 64, tokens_estimados=60, **cambios)


def diagnostico(analisis, etapa="diagnostico"):
    return Diagnostico(ruta=analisis.ruta, observado=analisis.observado, raiz=analisis.raiz,
                        propuesta=analisis.propuesta, motivo=analisis.motivo, analisis=analisis,
                        referencias=tuple(dict.fromkeys((*analisis.referencias, *analisis.contradicciones,
                                                         *(r for c in analisis.causas for r in c.evidencias)))),
                        traza=traza(etapa))


def captura_evaluacion(caso, contexto, esperada="candidato"):
    return {"referencia": {"id": "ensayo", "grupo": "desarrollo", "esperada": esperada,
                          "causa_referencia": "Válvulas gastadas"},
            "caso": documento(caso), "contexto": documento(contexto)}


@pytest.fixture
def ensayo():
    evento = captura("EV-1", variable="caudal")
    caso = _caso(evento)
    contexto = AdaptadorDiagnostico(ContextoEnsayo((_documento("B-101"),)), None).contextualizar(caso, (evento,), 0)
    adaptador = Mock(spec=AdaptadorDiagnostico, catalogo=cargar_catalogo_ordenes())
    return adaptador, captura_evaluacion(caso, contexto), diagnostico(_propuesta(caso))


def test_workflow_rechaza_configuracion_que_supera_la_reserva_antes_de_http():
    adaptador = AdaptadorDiagnostico(None, mock_ollama([], []))
    with pytest.raises(ConflictoOrden, match="reserva del workflow"):
        WorkflowOrdenes(Mock(spec=RepositorioOrdenes), adaptador,
                        limites=LimitesWorkflow(inferencia=PresupuestoInferencia(salida_diagnostico=240)))


@pytest.mark.parametrize("historico", [True, False])
def test_checkpoint_sin_huella_solo_se_reanuda_con_perfil_historico(historico):
    instante = datetime(2026, 12, 5, tzinfo=timezone.utc)
    entrada = captura("EV-1", variable="caudal")
    caso = _caso(entrada)
    base = ContextoEnsayo((_documento("B-101"),))
    configuracion = CONTROL_HISTORICO if historico else ConfiguracionModeloLocal.model_validate(
        CONTROL_HISTORICO.model_dump() | {"digest": "6" * 64},
    )
    peticiones = []
    motor = mock_ollama([_propuesta(caso).model_dump_json()], peticiones, configuracion=configuracion,
                        digest=configuracion.digest)
    adaptador = AdaptadorDiagnostico(base, motor)
    contexto = adaptador.contextualizar(caso, (entrada,), 0)
    estado = EstadoWorkflow(caso=caso, contexto=contexto, limites=LimitesWorkflow(inferencia=PresupuestoInferencia()))
    guardado = CheckpointOrdenes(thread_id=caso.correlation_id, correlation_id=caso.correlation_id, revision=5,
                                version_workflow=VERSION_WORKFLOW, nodo="diagnostico", estado=documento(estado),
                                deadline=instante + timedelta(seconds=4))
    flujo = WorkflowOrdenes(Mock(spec=RepositorioOrdenes), adaptador, utc=lambda: instante)
    flujo.checkpoints = Mock()
    flujo.checkpoints.obtener.return_value = desde_jsonb(CheckpointOrdenes, documento(guardado))
    if not historico:
        with pytest.raises(ConflictoOrden, match="checkpoint"):
            flujo._avanzar(caso.correlation_id)
        assert not peticiones
        flujo.checkpoints.guardar.assert_not_called()
        return
    final = flujo._avanzar(caso.correlation_id)
    reservado = flujo.checkpoints.guardar.call_args_list[0].args[0]
    assert len(peticiones) == 1 and reservado.estado["huella_modelo"] == flujo.huella_modelo
    assert reservado.estado["tokens_salida"] == 320
    assert final.estado["ultima_inferencia"]["limite_ms"] <= 4000


def test_cambiar_el_motivo_interno_no_genera_otra_revision(evaluador, ensayo):
    adaptador, fuente, primera = ensayo
    repetida = primera.model_copy(update={
        "analisis": primera.analisis.model_copy(update={"motivo": "Otra redacción"}),
        "traza": traza("correccion"),
    })
    adaptador.diagnosticar.side_effect = [primera, repetida]
    adaptador.revisar.side_effect = [
        RevisionCandidato(favorable=False, motivo="Revisar la evidencia", capa="semantica", traza=traza("revisor")),
        RevisionCandidato(favorable=True, motivo="Compatible", capa="semantica", traza=traza("revisor")),
    ]
    informe = evaluador.evaluar_caso(adaptador, fuente)
    assert (adaptador.revisar.call_count, informe["correccion_efectiva"]) == (1, False)


def test_correccion_sin_traza_puede_terminar_en_espera(evaluador, ensayo):
    adaptador, fuente, primera = ensayo
    adaptador.diagnosticar.side_effect = [
        primera, Diagnostico(ruta="insuficiente", observado="B-101", motivo="contexto_fuera_del_caso"),
    ]
    adaptador.revisar.return_value = RevisionCandidato(favorable=False, motivo="Falta una medida", capa="determinista")
    informe = evaluador.evaluar_caso(adaptador, fuente)
    assert informe["nodo_final"] == "espera_evidencia"
    assert not informe["correccion_efectiva"]
    assert [t["etapa"] for t in informe["trazas"]] == ["diagnostico"]


def test_aceptacion_contra_criterio_considera_la_ruta_corregida(evaluador, ensayo):
    adaptador, fuente, primera = ensayo
    inspeccion = primera.analisis.model_copy(update={
        "ruta": "inspeccion", "propuesta": PropuestaOrden(equipo="B-101", tareas=("I-VAL",)),
    })
    adaptador.diagnosticar.side_effect = [primera, diagnostico(inspeccion, "correccion")]
    adaptador.revisar.side_effect = [
        RevisionCandidato(favorable=False, motivo="Reparación sin respaldo", capa="semantica", traza=traza("revisor")),
        RevisionCandidato(favorable=True, motivo="Inspección justificada", capa="semantica", traza=traza("revisor")),
    ]
    informe = evaluador.evaluar_caso(adaptador, fuente)
    assert informe["correccion_efectiva"] and informe["aceptacion_contra_criterio"]
    assert informe["ruta_esperada"] and informe["ruta_final"] == "inspeccion"
    assert informe["reviewer_acepta"] and informe["nodo_final"] == "acreditar"


@pytest.mark.parametrize("cambio", ["identico", "motivo_exterior", "traza", "detalle_propuesta"])
def test_ignora_cambios_no_tecnicos_en_la_huella_y_en_el_evaluador(evaluador, ensayo, cambio):
    adaptador, fuente, primera = ensayo
    propuesta = primera.propuesta.model_copy(update={"justificacion": "Texto distinto", "citas": ("Referencia",)})
    cambios = {
        "identico": {},
        "motivo_exterior": {"motivo": "Una redacción distinta"},
        "traza": {"traza": traza("correccion", duracion_ms=250)},
        "detalle_propuesta": {"propuesta": propuesta, "analisis": primera.analisis.model_copy(update={"propuesta": propuesta})},
    }
    corregida = primera.model_copy(update=cambios[cambio])
    adaptador.diagnosticar.side_effect = [primera, corregida]
    adaptador.revisar.return_value = RevisionCandidato(favorable=False, motivo="Revisar evidencia", capa="determinista")
    informe = evaluador.evaluar_caso(adaptador, fuente)
    assert huella_diagnostico(corregida) == HUELLA_C6300BB
    assert informe["motivo_final"] == "diagnostico_repetido"
    assert not informe["correccion_efectiva"] and adaptador.revisar.call_count == 1


def test_huella_usa_json_canonico_y_solo_ordena_referencias_exteriores(ensayo):
    _, _, primera = ensayo
    assert huella_diagnostico(primera) == HUELLA_C6300BB
    antiguo = primera.model_copy(update={"analisis": None, "traza": None})
    assert huella_diagnostico(antiguo) == HUELLA_SIN_ANALISIS_C6300BB
    otra = ReferenciaEvidencia(evento_id="EV-0", revision=2)
    refs = (*primera.referencias, otra)
    una = primera.model_copy(update={"referencias": refs})
    otra_vez = primera.model_copy(update={"referencias": refs[::-1]})
    antes = documento(una)
    assert huella_diagnostico(una) == huella_diagnostico(otra_vez)
    assert documento(una) == antes
    analisis = primera.analisis.model_copy(update={"referencias": refs})
    reordenar_internas = analisis.model_copy(update={"referencias": refs[::-1]})
    assert huella_diagnostico(primera.model_copy(update={"analisis": analisis})) != huella_diagnostico(
        primera.model_copy(update={"analisis": reordenar_internas}),
    )


@pytest.mark.parametrize("cambio", ["causa", "evidencia", "ruta", "tarea", "cantidad"])
def test_cambios_tecnicos_alteran_la_huella(ensayo, cambio):
    _, _, primera = ensayo
    causa = primera.analisis.causas[0]
    cambios = {
        "causa": {"analisis": primera.analisis.model_copy(update={"causas": (causa.model_copy(
            update={"descripcion": "Otra causa"},
        ),)})},
        "evidencia": {"analisis": primera.analisis.model_copy(update={"causas": (causa.model_copy(
            update={"evidencias": (ReferenciaEvidencia(evento_id="EV-1", revision=2),)},
        ),)})},
        "ruta": {"ruta": "inspeccion"},
        "tarea": {"propuesta": primera.propuesta.model_copy(update={"tareas": ("I-VAL",)})},
        "cantidad": {"propuesta": primera.propuesta.model_copy(update={
            "materiales": (MaterialNecesario(codigo="TX-VAL-KIT", unidad="kit", cantidad=Decimal(2)),),
        })},
    }
    assert huella_diagnostico(primera.model_copy(update=cambios[cambio])) != HUELLA_C6300BB


@pytest.mark.parametrize("favorable", [True, False])
def test_correccion_tecnica_conserva_el_veredicto_y_se_limita_a_una(evaluador, ensayo, favorable):
    adaptador, fuente, primera = ensayo
    segunda = diagnostico(primera.analisis.model_copy(update={"faltantes": ("Medición adicional",)}), "correccion")
    adaptador.diagnosticar.side_effect = [primera, segunda]
    adaptador.revisar.side_effect = [
        RevisionCandidato(favorable=False, motivo="Revisar evidencia", capa="semantica", traza=traza("revisor")),
        RevisionCandidato(favorable=favorable, motivo="Revisión final", capa="semantica", traza=traza("revisor")),
    ]
    informe = evaluador.evaluar_caso(adaptador, fuente)
    assert informe["correccion_efectiva"] is favorable
    assert informe["reviewer_acepta"] is favorable
    assert informe["nodo_final"] == ("acreditar" if favorable else "espera_evidencia")
    assert informe["motivo_final"] == (None if favorable else "revision_correctiva_agotada")
    assert adaptador.diagnosticar.call_count == adaptador.revisar.call_count == 2


def test_checkpoint_con_primera_huella_historica_reanuda_sin_rerevisar(ensayo):
    adaptador, fuente, primera = ensayo
    caso = desde_jsonb(CasoOrdenes, fuente["caso"])
    contexto = desde_jsonb(ContextoCaso, fuente["contexto"])
    reloj = datetime(2026, 12, 3, tzinfo=timezone.utc)
    estado = EstadoWorkflow(caso=caso, contexto=contexto, diagnostico=primera, primera_huella=HUELLA_C6300BB,
                            limites=LimitesWorkflow(tiempo_activo_ms=180_000, inferencia=PresupuestoInferencia()),
                            correccion="Revisar evidencia")
    previo = CheckpointOrdenes(thread_id=caso.correlation_id, correlation_id=caso.correlation_id, revision=6,
                               version_workflow=VERSION_WORKFLOW, nodo="diagnostico", estado=documento(estado),
                               deadline=reloj + timedelta(hours=1))
    flujo = WorkflowOrdenes(Mock(spec=RepositorioOrdenes), adaptador, utc=lambda: reloj)
    flujo.checkpoints = Mock()
    flujo.checkpoints.obtener.return_value = desde_jsonb(CheckpointOrdenes, documento(previo))
    adaptador.diagnosticar.return_value = diagnostico(
        primera.analisis.model_copy(update={"motivo": "Solo cambia la forma de explicarlo"}), "correccion",
    )
    final = flujo._avanzar(caso.correlation_id)
    assert final.version_esquema == previo.version_esquema == 1
    assert final.nodo == "espera_evidencia" and final.estado["motivo"] == "diagnostico_repetido"
    assert final.estado["primera_huella"] == HUELLA_C6300BB
    assert final.estado["diagnostico"] == previo.estado["diagnostico"]
    adaptador.revisar.assert_not_called()


@pytest.mark.parametrize(("ruta", "corroborada", "destino"), [
    ("f09", True, "acreditar"),
    ("f10", True, "sin_orden"),
    ("f09", False, "espera_evidencia"),
    ("f10", False, "espera_evidencia"),
])
def test_paridad_routing_y_revision_para_f09_y_f10(evaluador, ruta, corroborada, destino):
    observado = captura("EV-BOMBA", variable="presion_succion")
    if ruta == "f09":
        eventos = (observado, captura("EV-FILTRO", equipo="F-201B", variable="presion_diferencial"))
        equipo = "F-201B"
    else:
        eventos, equipo = (observado,), "B-101"
    caso = _caso(*eventos)
    evidencia = next(e for e in seleccionar_evidencia(caso, eventos).evidencias if e.equipo == equipo)
    referencia = ReferenciaEvidencia(evento_id=evidencia.evento_id, revision=evidencia.revision)
    pruebas = (CorroboracionDiagnostico(correlation_id=caso.correlation_id, fuente="fixture_laboratorio",
                                       huella_evidencia=evidencia.huella,
                                       hallazgo=Hallazgo(tipo=ruta, equipo=equipo, referencia=referencia)),) if corroborada else ()
    base = ContextoEnsayo((_documento(equipo),), raiz=equipo if ruta == "f09" else None)
    contexto = AdaptadorDiagnostico(base, None, corroboraciones=pruebas).contextualizar(caso, eventos, 0)
    if ruta == "f09":
        analisis = _propuesta(caso, ruta=ruta, equipo=equipo, ref=referencia,
                              codigo="T-F-CAR", material="FC-CART-10", cantidad=48, unidad="unidad")
    else:
        analisis = AnalisisMantenimiento(ruta=ruta, observado=caso.observado, motivo="Lectura inconsistente",
                                         referencias=(referencia,))
    adaptador = Mock(spec=AdaptadorDiagnostico, catalogo=cargar_catalogo_ordenes())
    adaptador.diagnosticar.return_value = diagnostico(analisis)
    adaptador.revisar.return_value = RevisionCandidato(favorable=True, motivo="Verificado", capa="semantica",
                                                       traza=traza("revisor"))
    informe = evaluador.evaluar_caso(adaptador, captura_evaluacion(caso, contexto, ruta))
    assert informe["nodo_final"] == destino
    assert informe["ruta_esperada"] is corroborada
    assert adaptador.revisar.call_count == int(corroborada)
    adaptador.preparar.assert_not_called()


def test_evaluador_descarta_resultado_del_reviewer_que_llega_tarde(evaluador, ensayo, monkeypatch):
    adaptador, fuente, primera = ensayo
    reloj = [100.0]
    monkeypatch.setattr(evaluador, "monotonic", lambda: reloj[0])
    adaptador.diagnosticar.return_value = primera

    def tarde(caso, contexto, diagnostico, plazo):
        assert plazo - reloj[0] == PresupuestoInferencia().revisor_ms / 1000
        reloj[0] = plazo
        return RevisionCandidato(favorable=True, motivo="Tardía", capa="semantica", traza=traza("revisor"))

    adaptador.revisar.side_effect = tarde
    informe = evaluador.evaluar_caso(adaptador, fuente)
    assert informe["error"] == "lectura_transitoria_agotada" and informe["nodo_final"] == "revisar"
    assert not informe["reviewer_acepta"] and not informe["correccion_efectiva"]
    assert [t["etapa"] for t in informe["trazas"]] == ["diagnostico"]
    assert adaptador.diagnosticar.call_count == 1


@pytest.mark.parametrize(("motivo", "destino"), [
    ("inferencia_timeout", "diagnostico"),
    ("inferencia_no_disponible", "diagnostico"),
    ("salida_invalida", "espera_evidencia"),
])
def test_error_del_motor_termina_la_muestra_sin_reintentos(evaluador, ensayo, motivo, destino):
    adaptador, fuente, _ = ensayo
    adaptador.diagnosticar.side_effect = ErrorInferencia(motivo, traza())
    informe = evaluador.evaluar_caso(adaptador, fuente)
    assert informe["error"] == informe["motivo_final"] == motivo
    assert informe["nodo_final"] == destino
    assert len(informe["trazas"]) == 1
    assert adaptador.diagnosticar.call_count == 1
    adaptador.revisar.assert_not_called()
