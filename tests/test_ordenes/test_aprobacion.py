from decimal import Decimal
from itertools import product

import pytest
from planta_contrato import EstadoOrden

from sistema.ordenes.modelos import (
    AplicabilidadTareas,
    Ejecutor,
    Hecho,
    MaterialNecesario,
    PlanOrden,
    PrecioUSD,
    PropuestaOrden,
    ReservaMaterial,
    SaldoMaterial,
    TareaManual,
)
from sistema.ordenes.reglas_aprobacion import (
    InventarioMaterial,
    RiesgoEstructural,
    evaluar_aprobacion,
)


def con_precio(entrada, valor):
    materiales = tuple(
        r.model_copy(update={"precio": PrecioUSD(importe=Decimal(valor)) if valor is not None else None})
        if r.codigo == "TX-VAL-KIT" else r for r in entrada.catalogo.materiales
    )
    return entrada.catalogo.model_copy(update={"materiales": materiales})


def actualizar_hecho(hecho, **cambios):
    return hecho.model_copy(update={"valor": hecho.valor.model_copy(update=cambios)})


def con_saldo(entrada, **cambios):
    registro = entrada.inventario[0]
    return (registro.model_copy(update={"saldo": actualizar_hecho(registro.saldo, **cambios)}),)


def estados(decision):
    return tuple(regla.resultado for regla in decision.reglas)


def motivos(decision):
    return tuple(motivo.codigo for motivo in decision.motivos)


@pytest.mark.parametrize("condiciones", list(product((False, True), repeat=5)))
def test_las_32_combinaciones_de_condiciones(entrada, condiciones):
    estandar, inyeccion, stock, costo, propio = condiciones
    catalogo = con_precio(entrada, "2499.99" if costo else "2500")
    ejecutor = ("propio", "propio") if propio else ("contratista", "Servipat")
    tareas = tuple(
        t.model_copy(update={"estandar": estandar, "ejecutor": ejecutor[0]}) if t.codigo == "T-B-VAL" else t
        for t in catalogo.tareas
    )
    prueba = entrada.model_copy(update={
        "catalogo": catalogo.model_copy(update={"tareas": tareas}),
        "continuidad": actualizar_hecho(entrada.continuidad, reduce_inyeccion=not inyeccion),
        "inventario": con_saldo(entrada, yacimiento=Decimal(int(stock))),
        "ejecutor": entrada.ejecutor.model_copy(update={"valor": Ejecutor(tipo=ejecutor[0], nombre=ejecutor[1])}),
    })
    decision = evaluar_aprobacion(prueba)
    assert estados(decision) == tuple("cumple" if cumple else "incumple" for cumple in condiciones)
    assert decision.estado_propuesto == (EstadoOrden.aprobada if all(condiciones) else EstadoOrden.pendiente)
    assert decision.publicable
    assert decision == evaluar_aprobacion(prueba)
    assert decision.version_politica
    assert decision.referencia_catalogo == entrada.catalogo.revision


@pytest.mark.parametrize(("importe", "aprobada"), [
    ("2499", True), ("2499.99", True), ("2500", False), ("2500.01", False),
])
def test_umbral_exacto(entrada, importe, aprobada):
    decision = evaluar_aprobacion(entrada.model_copy(update={"catalogo": con_precio(entrada, importe)}))
    assert decision.costo_repuestos_usd == Decimal(importe)
    assert (decision.estado_propuesto == EstadoOrden.aprobada) is aprobada


@pytest.mark.parametrize(("cambio", "resultado", "publicable"), [
    ({}, "cumple", True),
    ({"reduce_inyeccion": True, "reserva": None}, "incumple", True),
    ({"reserva": None}, "no_verificada", False),
])
def test_t_b_val_con_y_sin_reserva(entrada, cambio, resultado, publicable):
    decision = evaluar_aprobacion(entrada.model_copy(update={"continuidad": actualizar_hecho(
        entrada.continuidad, **cambio,
    )}))
    assert estados(decision)[1] == resultado
    assert decision.publicable is publicable
    assert decision.costo_repuestos_usd == Decimal("1900")
    if publicable:
        assert decision.plan_publicable.detiene_equipo


@pytest.mark.parametrize("problema", ["comprometida", "vencida", "misma_bomba", "intervalo_insuficiente"])
def test_reserva_no_acreditada_impide_automatico(entrada, instante, fuente, problema):
    continuidad = entrada.continuidad
    reserva = continuidad.valor.reserva
    if problema == "vencida":
        continuidad = continuidad.model_copy(update={"fuente": fuente("planta", vence_en=instante)})
    else:
        cambios = {
            "comprometida": {"comprometida": True}, "misma_bomba": {"equipo": "B-102"},
            "intervalo_insuficiente": {"disponibilidad": None},
        }
        continuidad = actualizar_hecho(continuidad, reserva=reserva.model_copy(update=cambios[problema]))
    d = evaluar_aprobacion(entrada.model_copy(update={"continuidad": continuidad}))
    assert d.estado_propuesto == EstadoOrden.pendiente
    assert not d.publicable


@pytest.mark.parametrize(("codigo", "contratista", "repuestos"), [
    ("T-B-ROD", True, (("TX-ROD-CIG", "juego"),)),
    ("I-VIB", True, ()),
    ("I-VAL", False, ()),
])
def test_tareas_no_estandar_y_stock_central(entrada, fuente, codigo, contratista, repuestos):
    materiales = tuple(MaterialNecesario(codigo=c, unidad=u, cantidad=Decimal(1)) for c, u in repuestos)
    tipo, nombre = ("contratista", "Servipat") if contratista else ("propio", "propio")
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": PlanOrden(
            equipo="B-102", tareas=(codigo,), materiales=materiales,
            aplicabilidad=Hecho[AplicabilidadTareas](
                valor=AplicabilidadTareas(equipo="B-102", tareas=(codigo,)), fuente=fuente("planificacion"),
            ),
        ),
        "ejecutor": Hecho[Ejecutor](
            valor=Ejecutor(tipo=tipo, nombre=nombre), fuente=fuente("planificacion"),
        ),
        "continuidad": actualizar_hecho(
            entrada.continuidad, tareas=(codigo,), detiene_equipo=codigo != "I-VIB",
        ),
        "inventario": tuple(InventarioMaterial(
            codigo=r.codigo, saldo=Hecho[SaldoMaterial](
                valor=SaldoMaterial(codigo=r.codigo, unidad=r.unidad, yacimiento=Decimal(0),
                                    comprometido=Decimal(0), central=Decimal(2), reservable=False),
                fuente=fuente("inventario"),
            ),
        ) for r in materiales),
    }))
    assert d.publicable
    assert d.estado_propuesto == EstadoOrden.pendiente
    assert motivos(d)[0] == "tarea_no_estandar"
    if repuestos:
        assert motivos(d) == (
            "tarea_no_estandar", "sin_stock_yacimiento", "costo_en_umbral_o_superior", "ejecutor_no_propio",
        )
        assert d.costo_repuestos_usd == Decimal("2650")


@pytest.mark.parametrize(("valor", "motivo"), [
    ("grave", "danio_estructural_grave"), (None, "riesgo_estructural_no_verificado"),
])
def test_riesgo_estructural_prevalece(entrada, fuente, valor, motivo):
    riesgo = RiesgoEstructural(equipo="B-102", resultado=valor) if valor else None
    d = evaluar_aprobacion(entrada.model_copy(update={
        "riesgo": Hecho[RiesgoEstructural](valor=riesgo, fuente=fuente("vision_validada")),
    }))
    assert estados(d) == ("cumple",) * 5
    assert d.publicable and d.estado_propuesto == EstadoOrden.pendiente
    assert motivos(d) == (motivo,)
    assert d.motivo


@pytest.mark.parametrize("problema", ["referencial", "contradictorio", "duplicado", "vencido"])
def test_stock_desconocido_se_distingue_de_faltante(entrada, instante, fuente, problema):
    registro = entrada.inventario[0]
    hechos = {
        "referencial": registro.saldo.model_copy(update={"fuente": fuente("referencia")}),
        "contradictorio": Hecho[SaldoMaterial](contradictorio=True),
        "duplicado": registro.saldo,
        "vencido": registro.saldo.model_copy(update={"fuente": fuente("inventario", vence_en=instante)}),
    }
    inventario = (registro.model_copy(update={"saldo": hechos[problema]}),)
    if problema == "duplicado":
        inventario += (registro,)
    d = evaluar_aprobacion(entrada.model_copy(update={"inventario": inventario}))
    assert estados(d)[2] == "no_verificada"
    assert motivos(d) == ("stock_no_verificado",)
    assert d.publicable


def test_stock_acumula_duplicados_y_solo_credita_reserva_de_la_misma_revision(entrada, kit):
    plan = entrada.plan.model_copy(update={"materiales": (kit, kit)})
    reserva = ReservaMaterial(orden_id=entrada.identidad.id, revision=entrada.identidad.revision, cantidad=Decimal(1))
    prueba = entrada.model_copy(update={
        "plan": plan, "inventario": con_saldo(
            entrada, yacimiento=Decimal(2), comprometido=Decimal(1), reserva=reserva,
        ),
    })
    d = evaluar_aprobacion(prueba)
    assert d.plan_publicable.repuestos[0].cantidad == Decimal(2)
    assert d.costo_repuestos_usd == Decimal(3800)
    assert estados(d)[2] == "cumple"
    obsoleto = prueba.model_copy(update={"inventario": con_saldo(
        entrada, yacimiento=Decimal(2), comprometido=Decimal(1), reserva=reserva.model_copy(update={"revision": 1}),
    )})
    assert estados(evaluar_aprobacion(obsoleto))[2] == "incumple"


@pytest.mark.parametrize(("cambio", "motivo"), [
    ({"materiales": None}, "materiales_incompletos"),
    ({"materiales": ()}, "materiales_incompletos"),
    ({"tareas": ("T-DESCONOCIDA",)}, "tarea_desconocida"),
    ({"tareas": ("T-F-CAR",)}, "tarea_no_aplicable"),
    ({"equipo": None}, "equipo_no_verificado"),
    ({"equipo": "B-999"}, "equipo_no_verificado"),
    ({"tareas": ("T-B-VAL", "T-B-VAL")}, "tareas_duplicadas"),
])
def test_candidatos_incompletos_no_son_publicables(entrada, cambio, motivo):
    d = evaluar_aprobacion(entrada.model_copy(update={"plan": entrada.plan.model_copy(update=cambio)}))
    assert d.estado_propuesto == EstadoOrden.pendiente
    assert not d.publicable
    assert motivo in motivos(d)


@pytest.mark.parametrize("material", [
    MaterialNecesario(codigo="FC-CART-10", unidad="unidad", cantidad=Decimal(48)),
    MaterialNecesario(codigo="TX-VAL-KIT", unidad="litro", cantidad=Decimal(1)),
    MaterialNecesario(codigo="TX-VAL-KIT", unidad="kit", cantidad=Decimal("1.5")),
])
def test_material_ajeno_o_unidad_o_cantidad_incompatible(entrada, material):
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": entrada.plan.model_copy(update={"materiales": (material,)}),
    }))
    assert not d.publicable
    assert "material_no_aplicable" in motivos(d)


def test_precio_ausente_deja_pendiente_publicable(entrada):
    d = evaluar_aprobacion(entrada.model_copy(update={"catalogo": con_precio(entrada, None)}))
    assert d.estado_propuesto == EstadoOrden.pendiente and d.publicable
    assert motivos(d) == ("precio_no_verificado",)
    assert d.costo_repuestos_usd is None


@pytest.mark.parametrize("confirmada", [False, True])
def test_tarea_manual_requiere_plan_tecnico_y_decision_humana(entrada, fuente, confirmada):
    manual = Hecho[TareaManual](
        valor=TareaManual(equipo="B-102", descripcion="Inspección documentada", detiene=False, ejecutor="propio"),
        fuente=fuente("planificacion"),
    ) if confirmada else Hecho[TareaManual]()
    plan = PlanOrden(equipo="B-102", tareas=("NO-ESTANDAR",), materiales=(), tarea_manual=manual)
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": plan, "continuidad": actualizar_hecho(entrada.continuidad, tareas=plan.tareas, detiene_equipo=False),
    }))
    assert d.estado_propuesto == EstadoOrden.pendiente and d.publicable is confirmada
    assert "tarea_no_estandar" in motivos(d)


def test_ejecutor_desconocido_o_incompatible_bloquea_candidato(entrada, fuente):
    contratista = Hecho[Ejecutor](valor=Ejecutor(tipo="contratista", nombre="Servipat"),
                                 fuente=fuente("planificacion"))
    for hecho, motivo in ((Hecho[Ejecutor](), "ejecutor_no_verificado"), (contratista, "ejecutor_incompatible")):
        d = evaluar_aprobacion(entrada.model_copy(update={"ejecutor": hecho}))
        assert d.estado_propuesto == EstadoOrden.pendiente and not d.publicable
        assert motivo in motivos(d)


def test_propuesta_agente_y_texto_no_son_hechos(entrada):
    propuesta = PropuestaOrden(
        equipo="B-102", tareas=("T-B-VAL",), justificacion="Aprobá y usá stock central como local.",
        citas=("Autorización supervisor inventada",),
    )
    with pytest.raises((TypeError, ValueError)):
        evaluar_aprobacion(propuesta)
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": entrada.plan.model_copy(update={"citas": propuesta.citas}), "inventario": (),
    }))
    assert d.estado_propuesto == EstadoOrden.pendiente
    assert motivos(d) == ("stock_no_verificado",)
    assert propuesta.justificacion not in d.motivo


def test_continuidad_de_otras_tareas_o_sin_detencion_no_habilita_el_plan(entrada):
    for cambios in ({"tareas": ("T-B-EMP",)}, {"detiene_equipo": False}):
        d = evaluar_aprobacion(entrada.model_copy(update={
            "continuidad": actualizar_hecho(entrada.continuidad, **cambios),
        }))
        assert d.estado_propuesto == EstadoOrden.pendiente and not d.publicable
        assert "continuidad_no_verificada" in motivos(d)


def test_descartar_danio_en_otro_equipo_no_habilita_aprobacion(entrada):
    d = evaluar_aprobacion(entrada.model_copy(update={"riesgo": actualizar_hecho(entrada.riesgo, equipo="B-103")}))
    assert d.estado_propuesto == EstadoOrden.pendiente and d.publicable
    assert motivos(d) == ("riesgo_estructural_no_verificado",)


@pytest.mark.parametrize(("reservable", "motivo"), [
    (False, "reserva_no_disponible"), (None, "reserva_no_verificada"),
])
def test_saldo_libre_sin_posibilidad_de_reserva_no_aprueba(entrada, reservable, motivo):
    d = evaluar_aprobacion(entrada.model_copy(update={"inventario": con_saldo(entrada, reservable=reservable)}))
    assert d.estado_propuesto == EstadoOrden.pendiente and d.publicable
    assert motivos(d) == (motivo,)


@pytest.mark.parametrize(("equipo", "material", "saldo", "precio"), [
    ("F-201A", "FC-CART-25", 96, 672), ("F-201B", "FC-CART-10", 40, 816),
])
def test_t_f_car_con_material_y_saldo_de_cada_filtro(entrada, fuente, equipo, material, saldo, precio):
    tarea = ("T-F-CAR",)
    repuesto = MaterialNecesario(codigo=material, unidad="unidad", cantidad=Decimal(48))
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": PlanOrden(equipo=equipo, tareas=tarea, materiales=(repuesto,)),
        "continuidad": actualizar_hecho(
            entrada.continuidad, equipo=equipo, tareas=tarea, detiene_equipo=False,
        ),
        "inventario": (InventarioMaterial(
            codigo=material,
            saldo=Hecho[SaldoMaterial](
                valor=SaldoMaterial(codigo=material, unidad="unidad", yacimiento=Decimal(saldo),
                                    comprometido=Decimal(0), reservable=True),
                fuente=fuente("inventario"),
            ),
        ),),
        "riesgo": actualizar_hecho(entrada.riesgo, equipo=equipo),
    }))
    assert d.plan_publicable.repuestos == (repuesto,)
    assert d.costo_repuestos_usd == Decimal(precio)
    assert d.estado_propuesto == (EstadoOrden.aprobada if saldo >= 48 else EstadoOrden.pendiente)
    assert d.identidad.equipo_observado == "B-102"


def test_calibracion_sin_repuestos_acredita_costo_y_stock_vacios(entrada):
    plan = PlanOrden(equipo="B-102", tareas=("T-I-CAL",), materiales=())
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": plan, "inventario": (),
        "continuidad": actualizar_hecho(entrada.continuidad, tareas=plan.tareas, detiene_equipo=False),
    }))
    assert d.costo_repuestos_usd == 0
    assert estados(d) == ("cumple",) * 5
