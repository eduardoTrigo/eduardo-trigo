import pytest
from pydantic import ValidationError

from sistema.ordenes.estados import Autoridad, ComandoTransicion
from sistema.ordenes.recursos import SaldoApertura
from sistema.ordenes.servicio import SolicitudComando


def test_frontera_de_servicio_no_acepta_liberacion_cliente(entrada, fuente):
    cmd = ComandoTransicion(id="CMD", orden_id=entrada.identidad.id, revision_esperada=0, ts=entrada.instante,
                            accion="aprobar_automaticamente")
    actor = Autoridad(actor_id="sistema", rol="sistema", acreditacion=fuente("identidad"))
    with pytest.raises(ValidationError, match="liberacion"):
        SolicitudComando(comando=cmd, autoridad=actor, evaluacion=entrada, liberacion={"aprobada": True})


def test_stock_de_referencia_no_es_apertura_de_inventario(kit, fuente):
    with pytest.raises(ValidationError, match="inventario"):
        SaldoApertura(codigo=kit.codigo, almacen="yacimiento", unidad=kit.unidad, cantidad=kit.cantidad,
                      fuente=fuente("referencia"), autorizacion="LAB-49")
