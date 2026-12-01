from decimal import Decimal

import pytest
from planta_contrato import EstadoOrden, OrdenSistema, Repuesto
from pydantic import ValidationError

from sistema.ordenes.estados import (
    Autoridad,
    ComandoTransicion,
    LiberacionEjecucion,
    OrdenTrabajo,
    aplicar_transicion,
    crear_borrador,
)
from sistema.ordenes.modelos import Hecho, MaterialNecesario, PlanOrden
from sistema.ordenes.proyeccion import proyectar_orden
from sistema.ordenes.reglas_aprobacion import RiesgoEstructural, evaluar_aprobacion


def comando(orden, accion, id="CMD-01", motivo=None):
    return ComandoTransicion(
        id=id, orden_id=orden.identidad.id, revision_esperada=orden.identidad.revision, ts=orden.ts,
        accion=accion, motivo=motivo,
    )


@pytest.mark.parametrize("aprobada", [False, True])
def test_proyeccion_literal_y_round_trip_del_contrato_oficial(entrada, fuente, aprobada):
    if not aprobada:
        entrada = entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural]()})
    decision = evaluar_aprobacion(entrada)
    borrador = crear_borrador(entrada)
    rol = Autoridad(actor_id="motor-local", rol="sistema", acreditacion=fuente("identidad"))
    autorizacion = None
    accion = "enviar_revision"
    if aprobada:
        autorizacion = LiberacionEjecucion(identidad=borrador.identidad, plan=borrador.plan, fuente=fuente("liberacion"))
        accion = "aprobar_automaticamente"
    estado = aplicar_transicion(borrador, comando(borrador, accion), rol, evaluacion=entrada, liberacion=autorizacion)
    mensaje = proyectar_orden(estado)
    assert type(mensaje) is OrdenSistema
    assert type(mensaje.repuestos[0]) is Repuesto
    assert mensaje.estado == (EstadoOrden.aprobada if aprobada else EstadoOrden.pendiente)
    assert mensaje.id == "OT-001" and mensaje.ts == entrada.instante and mensaje.equipo == "B-102"
    assert mensaje.evento_ids == ["EV-01", "EV-02"]
    assert mensaje.tareas == ["T-B-VAL"]
    assert mensaje.detiene_equipo is True and mensaje.reduce_inyeccion is False
    assert mensaje.ejecutor == "propio"
    assert mensaje.repuestos[0].model_dump() == {"codigo": "TX-VAL-KIT", "cantidad": 1.0}
    assert mensaje.motivo == (None if aprobada else decision.motivo)
    serializado = mensaje.model_dump_json()
    assert OrdenSistema.model_validate_json(serializado) == mensaje
    assert OrdenTrabajo.model_validate_json(estado.model_dump_json()) == estado
    assert set(mensaje.model_dump()) == set(OrdenSistema.model_fields)
    for interno in ("correlation_id", "evaluacion", "revision", "fuentes", "costo_repuestos_usd", "TX350-D"):
        assert interno not in serializado


def test_borrador_completo_es_borrador_y_no_aprobacion(entrada):
    decision = evaluar_aprobacion(entrada)
    orden = crear_borrador(entrada)
    assert decision.estado_propuesto == EstadoOrden.aprobada
    assert proyectar_orden(orden).estado == EstadoOrden.borrador
    with pytest.raises(TypeError):
        proyectar_orden(decision)
    with pytest.raises(ValidationError):
        proyectar_orden(orden.model_copy(update={"estado": EstadoOrden.aprobada}))
    with pytest.raises(ValidationError):
        proyectar_orden(orden.model_copy(update={"evaluacion": None}))


def test_proyeccion_bloquea_borrador_incompleto(entrada):
    orden = OrdenTrabajo(identidad=entrada.identidad, ts=entrada.instante)
    with pytest.raises(ValueError, match="plan publicable"):
        proyectar_orden(orden)


def test_rechazada_mantiene_el_motivo_y_el_mismo_id(entrada, fuente):
    entrada = entrada.model_copy(update={"inventario": ()})
    borrador = crear_borrador(entrada)
    sistema = Autoridad(actor_id="motor-local", rol="sistema", acreditacion=fuente("identidad"))
    pendiente = aplicar_transicion(borrador, comando(borrador, "enviar_revision"), sistema, evaluacion=entrada)
    planificador = Autoridad(actor_id="persona-01", rol="planificador", acreditacion=fuente("identidad"))
    rechazada = aplicar_transicion(
        pendiente, comando(pendiente, "rechazar", "CMD-02", "Stock sin confirmar"), planificador,
    )
    mensaje = proyectar_orden(rechazada)
    assert mensaje.estado == EstadoOrden.rechazada
    assert mensaje.id == proyectar_orden(pendiente).id
    assert mensaje.motivo == "Stock sin confirmar"


def test_conversion_de_cantidad_fraccionaria_solo_en_el_contrato(entrada):
    tarea = "T-B-ACE"
    material = MaterialNecesario(codigo="ACE-ISO220", unidad="litro", cantidad=Decimal("8.123456"))
    continuidad = entrada.continuidad.model_copy(update={
        "valor": entrada.continuidad.valor.model_copy(update={"detiene_equipo": False, "tareas": (tarea,)}),
    })
    borrador = crear_borrador(entrada.model_copy(update={
        "plan": PlanOrden(equipo="B-102", tareas=(tarea,), materiales=(material,)), "continuidad": continuidad,
    }))
    mensaje = proyectar_orden(borrador)
    assert mensaje.repuestos[0].cantidad == 8.123456
    assert borrador.plan.repuestos[0].cantidad == Decimal("8.123456")


def test_borrador_con_codigo_desconocido_conserva_razon_sin_habilitar_mqtt(entrada):
    orden = crear_borrador(entrada.model_copy(update={
        "plan": PlanOrden(equipo="B-102", tareas=("T-DESCONOCIDA",), materiales=()),
    }))
    assert orden.estado == EstadoOrden.borrador
    assert any(m.codigo == "tarea_desconocida" for m in orden.evaluacion.motivos)
    with pytest.raises(ValueError, match="plan publicable"):
        proyectar_orden(orden)
