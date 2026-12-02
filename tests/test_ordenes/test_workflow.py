import pytest
from pydantic import ValidationError

from sistema.ordenes.modelos import PropuestaOrden
from sistema.ordenes.workflow_modelos import (
    ContextoCaso, Diagnostico, Hallazgo, ReferenciaEvidencia, clasificar_diagnostico,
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


def test_entrypoint_e1_por_defecto_y_laboratorio_explicito(monkeypatch):
    from unittest.mock import Mock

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
