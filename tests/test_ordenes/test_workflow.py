import pytest
from pydantic import ValidationError
from unittest.mock import Mock

from sistema.ordenes.modelos import PropuestaOrden
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.ordenes.workflow_modelos import (
    CasoOrdenes, ContextoCaso, Diagnostico, EstadoWorkflow, Hallazgo, LimitesWorkflow, ReferenciaEvidencia,
    clasificar_diagnostico,
)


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
