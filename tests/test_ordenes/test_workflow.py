from contextlib import nullcontext
from datetime import timedelta
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from test_vision import salida, trabajo
from test_vision_evidencia import caso_visual, contexto_visual

from sistema.auditoria import diario_desde_entorno
from sistema.auditoria_postgres import leer_diario
from sistema.ordenes.checkpoint import CheckpointOrdenes, VERSION_WORKFLOW
from sistema.ordenes.configuracion_modelo import CONTROL_COMPACTO
from sistema.ordenes.modelos import PropuestaOrden
from sistema.ordenes.persistencia import desde_jsonb, documento
from sistema.ordenes.reglas_aprobacion import evaluar_aprobacion
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.ordenes.workflow_modelos import (
    CasoOrdenes, ContextoCaso, Diagnostico, EstadoWorkflow, Hallazgo, LimitesWorkflow, ReferenciaEvidencia,
    clasificar_diagnostico,
)
from sistema.vision_evidencia import aplicar_riesgo_visual, estado_riesgo_visual
from sistema.vision_modelos import ConfiguracionVisionLocal, ConsumoVision, ObservacionVisualLocal, ResultadoVision


@pytest.mark.parametrize(("ruta", "equipo", "hallazgos", "esperado"), [
    ("candidato", "B-102", (), "revisar"),
    ("candidato", "B-101", (), "espera_evidencia"),
    ("f09", "B-101", (("f09", "B-101"),), "revisar"),
    ("f09", "B-101", (), "espera_evidencia"),
    ("f10", None, (("f10", "B-102"),), "sin_orden"),
    ("f10", None, (("f10", "B-102"), ("anomalia", "B-101")), "espera_evidencia"),
    ("f10", None, (), "espera_evidencia"),
    ("inspeccion", "B-102", (("inspeccion", "B-102"),), "revisar"),
    ("inspeccion", "B-102", (), "espera_evidencia"),
    ("insuficiente", None, (), "espera_evidencia"),
])
def test_routing_exige_corroborrar_etiquetas(ruta, equipo, hallazgos, esperado):
    ref = ReferenciaEvidencia(evento_id="EV-1", revision=0)
    contexto = ContextoCaso(referencias=(ref,), hallazgos=tuple(
        Hallazgo(tipo=tipo, equipo=tag, referencia=ref) for tipo, tag in hallazgos
    ))
    propuesta = Diagnostico(
        ruta=ruta, observado="B-102", raiz=equipo, motivo="Hipótesis controlada", referencias=(ref,),
        propuesta=PropuestaOrden(equipo=equipo, tareas=("T-B-VAL",)) if equipo else None,
    )
    assert clasificar_diagnostico("B-102", contexto, propuesta)[0] == esperado


@pytest.mark.parametrize("campo", ["autoridad", "liberacion", "inventario", "riesgo", "aprobada"])
def test_diagnostico_carece_de_campos_de_autoridad(campo):
    with pytest.raises(ValidationError, match="Extra inputs"):
        Diagnostico(ruta="insuficiente", observado="B-102", motivo="Falta evidencia", **{campo: True})


def test_contexto_operativo_espera_un_diagnostico_acreditado(instante, monkeypatch):
    flujo = WorkflowOrdenes(Mock(), Mock(), solo_contexto=True)
    ref = ReferenciaEvidencia(evento_id="EV-1", revision=0)
    caso = CasoOrdenes(correlation_id="INC-1", evento_id=ref.evento_id, observado="B-102",
                       origen="sensor", instante_evento=instante, recibidas=1, referencias=(ref,))
    estado = EstadoWorkflow(caso=caso, limites=LimitesWorkflow())
    contexto = ContextoCaso(referencias=(ref,))
    cerrar = Mock()
    monkeypatch.setattr(flujo, "_cerrar", cerrar)
    flujo._despues_contexto(Mock(), estado, contexto)
    _, guardado, nodo, motivo = cerrar.call_args.args
    assert (nodo, motivo) == ("espera_evidencia", "diagnostico_operativo_no_acreditado")
    assert guardado.contexto == contexto and guardado.diagnostico is None and guardado.orden_id is None


def test_avance_audita_resultados_y_omite_orden_preparada(instante, monkeypatch, tmp_path):
    flujo = WorkflowOrdenes(Mock(), Mock(), solo_contexto=True)
    db = Mock()
    db.execute.return_value.fetchone.return_value = (True,)
    monkeypatch.setattr("sistema.ordenes.workflow.conectar_postgres", lambda *_a, **_k: nullcontext(db))
    diario = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(diario))
    variantes = (
        ("borrador", None, (), "ok", None),
        ("pendiente", "revision_humana_confirmada", ("CMD-1",), "ok", "OT-1"),
        ("aprobada", "aprobacion_confirmada", ("CMD-1",), "ok", "OT-1"),
        ("espera_evidencia", "inferencia_timeout", (), "timeout", None),
        ("espera_evidencia", "evidencia_insuficiente", (), "abstencion", None),
    )
    with diario_desde_entorno():
        for nodo, motivo, comandos, _, _ in variantes:
            avance = CheckpointOrdenes(
                thread_id="INC-1", correlation_id="INC-1", revision=0, version_workflow=VERSION_WORKFLOW, nodo=nodo,
                estado={"motivo": motivo, "orden_id": "OT-1", "caso": {"evento_id": "EV-1"}},
                comandos_confirmados=comandos, deadline=instante,
            )
            monkeypatch.setattr(flujo, "_avanzar", Mock(return_value=avance))
            assert flujo.avanzar("INC-1") is avance
    pasos = list(leer_diario(diario, [0]))
    assert [(p.etapa, p.estado, p.orden_id) for p in pasos] == [
        (nodo, estado, orden_id) for nodo, _, _, estado, orden_id in variantes
    ]
    assert all((p.correlation_id, p.evento_id, p.nota_id) == ("INC-1", "EV-1", None) for p in pasos)


def test_entrypoint_e1_por_defecto_y_laboratorio_explicito(monkeypatch):
    from sistema import security_integrated
    from sistema.ordenes import laboratorio

    main, cli = Mock(), Mock()
    monkeypatch.setattr(security_integrated, "main", main)
    monkeypatch.setattr(laboratorio, "cli", cli)
    security_integrated.ejecutar([])
    main.assert_called_once_with()
    cli.assert_not_called()
    security_integrated.ejecutar(["--laboratorio-ordenes", "--help"])
    cli.assert_called_once_with(["--help"])
    assert main.call_count == 1
    with pytest.raises(SystemExit, match="desconocido"):
        security_integrated.ejecutar(["--laboratorio"])


def test_revision_del_inbox_conserva_veto_de_foto_grave(entrada, instante, monkeypatch):
    configuracion = ConfiguracionVisionLocal(proveedor="ollama", endpoint="http://127.0.0.1:11434",
                                             motor=CONTROL_COMPACTO, pesos="a" * 64,
                                             prompt="vision-local.compacta.v1")
    caso_id = entrada.identidad.correlation_id
    evento_id = entrada.identidad.evento_ids[0]
    t = trabajo(configuracion=configuracion, equipo=entrada.identidad.equipo_observado, correlation_id=caso_id,
                evento_id=evento_id, capturada_en=instante, corte=instante)
    resultado = ResultadoVision(trabajo=t, consumo=ConsumoVision(latencia_ms=1),
                                observacion=ObservacionVisualLocal(**salida(
                                    t, hallazgos=(), incertidumbres=(), contradicciones=(), evaluacion_estructural={
                                    "estado": "indicios_graves", "componente": "acople",
                                    "zona": "Frente del acople", "evidencia": "Separación irregular en el centro",
                                })))
    fuente = caso_visual(t)
    ref = ReferenciaEvidencia(evento_id=evento_id, revision=t.revision)
    caso = CasoOrdenes(correlation_id=caso_id, evento_id=evento_id, observado=t.equipo, origen="sensor",
                      instante_evento=instante, recibidas=1, referencias=(ref,))
    estado = EstadoWorkflow(caso=caso, limites=LimitesWorkflow())
    previo = CheckpointOrdenes(thread_id=caso_id, correlation_id=caso_id, revision=0, nodo="vision",
                              version_workflow=VERSION_WORKFLOW, estado=documento(estado),
                              deadline=instante + timedelta(minutes=2))
    flujo = WorkflowOrdenes(Mock(), Mock(), utc=lambda: instante, visualizar=Mock(return_value=(resultado,)))
    flujo.checkpoints = Mock()
    flujo.checkpoints.obtener.return_value = previo
    monkeypatch.setattr(flujo, "_capturas", Mock())
    monkeypatch.setattr(flujo, "_caso", Mock(return_value=caso))
    monkeypatch.setattr("sistema.ordenes.workflow.seleccionar_evidencia", Mock(return_value=fuente))
    observado = flujo._avanzar_vision(previo, estado)
    guardado = desde_jsonb(EstadoWorkflow, observado.estado)
    assert (observado.nodo, observado.revision) == ("contexto", 2)
    assert guardado.resultados_visuales == (resultado,)
    assert guardado.antecedentes_visuales == (t,)

    contexto = contexto_visual(fuente, *guardado.resultados_visuales)
    acreditada = aplicar_riesgo_visual(entrada, contexto)
    assert {m.codigo for m in evaluar_aprobacion(acreditada).motivos} == {"danio_estructural_grave"}

    # La nueva revisión puede quedar sin fotografía elegible. El antecedente sigue en el checkpoint.
    contexto_caso = ContextoCaso(referencias=(ref,), diagnostico=contexto)
    espera = flujo._cerrar(observado, guardado.model_copy(update={"contexto": contexto_caso}),
                          "espera_evidencia", "hechos_operativos_ausentes")
    flujo.checkpoints.obtener.return_value = espera
    flujo._caso.return_value = caso.model_copy(update={"recibidas": 2})
    nuevo = flujo._avanzar(caso_id)
    recuperado = desde_jsonb(EstadoWorkflow, nuevo.estado)
    assert nuevo.nodo == "vision" and recuperado.resultados_visuales == ()
    assert recuperado.antecedentes_visuales == (t,)
    sin_foto = contexto_visual(fuente.model_copy(update={"evidencias": (
        fuente.evidencias[0].model_copy(update={"fotos": ()}),
    )}))
    vigente = aplicar_riesgo_visual(entrada, sin_foto, antecedentes=recuperado.antecedentes_visuales)
    assert estado_riesgo_visual(vigente, sin_foto) == "grave_confirmado"
    expirada = entrada.model_copy(update={"instante": instante + timedelta(hours=3)})
    pendiente = aplicar_riesgo_visual(expirada, sin_foto, antecedentes=recuperado.antecedentes_visuales)
    assert estado_riesgo_visual(pendiente, sin_foto, recuperado.antecedentes_visuales) == "indicios_danio"
    f10 = Diagnostico(ruta="f10", observado=t.equipo, motivo="Contraste instrumental", referencias=(ref,))
    decision = flujo._despues_diagnostico(nuevo, recuperado, f10)
    assert (decision.nodo, decision.estado["motivo"]) == ("espera_evidencia", "danio_estructural_grave")
