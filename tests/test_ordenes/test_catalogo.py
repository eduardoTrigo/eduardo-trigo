from decimal import ROUND_DOWN, Decimal, localcontext

import pytest

from sistema.ordenes.catalogo import (
    cargar_catalogo_ordenes,
    consolidar_repuestos,
    costo_repuestos,
)
from sistema.ordenes.modelos import MaterialNecesario


@pytest.mark.parametrize(("equipo", "codigo"), [("F-201A", "FC-CART-25"), ("F-201B", "FC-CART-10")])
def test_resuelve_cartuchos_con_la_clave_equipo_tarea(equipo, codigo):
    catalogo = cargar_catalogo_ordenes()
    tarea = catalogo.resolver(equipo, "T-F-CAR")
    assert tarea.estandar
    assert tarea.repuestos == (MaterialNecesario(codigo=codigo, unidad="unidad", cantidad=Decimal(48)),)
    assert catalogo.resolver("B-102", "T-F-CAR") is None
    assert catalogo.resolver(equipo, "T-DESCONOCIDA") is None


def test_catalogo_conserva_detencion_aplicabilidad_precio_y_bom():
    catalogo = cargar_catalogo_ordenes()
    tarea = catalogo.resolver("B-102", "T-B-VAL")
    assert tarea.detiene and tarea.ejecutor == "propio"
    assert catalogo.material("TX-VAL-KIT").precio.importe == Decimal(1900)
    assert "F-201A" not in catalogo.material("TX-VAL-KIT").equipos
    assert not hasattr(catalogo.material("TX-VAL-KIT"), "stock")
    assert catalogo.resolver("B-102", "I-VAL").equipos is None


def test_consolidacion_y_costo_decimales_independientes_del_contexto():
    catalogo = cargar_catalogo_ordenes()
    repuestos = (
        MaterialNecesario(codigo="ACE-ISO220", unidad="litro", cantidad=Decimal("7.888881")),
        MaterialNecesario(codigo="TX-VAL-KIT", unidad="kit", cantidad=Decimal("1")),
        MaterialNecesario(codigo="ACE-ISO220", unidad="litro", cantidad=Decimal("0.111129")),
    )
    with localcontext(prec=2, rounding=ROUND_DOWN):
        agrupados = consolidar_repuestos(repuestos)
        assert costo_repuestos(agrupados, catalogo) == Decimal("1972.000090")
    assert agrupados[0].cantidad == Decimal("8.000010")


@pytest.mark.parametrize("otro", [
    MaterialNecesario(codigo="ACE-ISO220", unidad="kit", cantidad=Decimal(1)),
    MaterialNecesario(codigo="ACE-ISO220", unidad="litro", cantidad=Decimal(1_000_000)),
])
def test_no_consolida_unidades_incompatibles_o_cantidades_excesivas(otro):
    base = MaterialNecesario(codigo="ACE-ISO220", unidad="litro", cantidad=Decimal(1))
    with pytest.raises(ValueError):
        consolidar_repuestos((base, otro))


def test_costo_indeterminado_si_el_material_o_el_precio_falta():
    catalogo = cargar_catalogo_ordenes()
    kit = MaterialNecesario(codigo="TX-VAL-KIT", unidad="kit", cantidad=Decimal(1))
    sin_precio = tuple(
        r.model_copy(update={"precio": None}) if r.codigo == kit.codigo else r for r in catalogo.materiales
    )
    assert costo_repuestos((kit,), catalogo.model_copy(update={"materiales": sin_precio})) is None
    assert costo_repuestos((kit.model_copy(update={"codigo": "DESCONOCIDO"}),), catalogo) is None
    assert costo_repuestos((), catalogo) == Decimal(0)
