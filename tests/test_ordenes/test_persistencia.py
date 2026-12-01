from datetime import timezone
from decimal import Decimal

from sistema.ordenes.estados import crear_borrador
from sistema.ordenes.persistencia import desde_jsonb, documento, huella
from sistema.ordenes.reglas_aprobacion import DecisionAutomatica, EvaluacionAprobacion


def test_jsonb_conserva_dominio_estricto_y_decimales(entrada):
    orden = crear_borrador(entrada)
    captura = documento(entrada)
    assert captura["inventario"][0]["saldo"]["valor"]["yacimiento"] == "1"
    recuperada = desde_jsonb(EvaluacionAprobacion, captura)
    assert recuperada == entrada
    assert recuperada.instante.utcoffset() == timezone.utc.utcoffset(None)
    assert isinstance(recuperada.identidad.evento_ids, tuple)
    assert desde_jsonb(DecisionAutomatica, documento(orden.evaluacion)).costo_repuestos_usd == Decimal(1900)
    assert desde_jsonb(type(orden), documento(orden)) == orden


def test_huella_no_depende_del_orden_de_claves():
    assert huella({"b": [2, 3], "a": 1}) == huella({"a": 1, "b": [2, 3]})
    assert huella({"b": [3, 2], "a": 1}) != huella({"a": 1, "b": [2, 3]})
