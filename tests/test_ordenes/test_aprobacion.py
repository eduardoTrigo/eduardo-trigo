from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import product
from zoneinfo import ZoneInfo

import pytest
from planta_contrato import EstadoOrden
from test_vision import ejecutar, respuesta, trabajo
from test_vision_evidencia import caso_visual, contexto_visual
from test_vision_ollama import observacion

from sistema.ordenes.configuracion_modelo import CONTROL_HISTORICO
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
from sistema.ordenes.persistencia import desde_jsonb, documento
from sistema.ordenes.reglas_aprobacion import (
    InventarioMaterial,
    RiesgoEstructural,
    evaluar_aprobacion,
    riesgo_resuelto,
)
from sistema.ordenes.workflow_modelos import CasoOrdenes, ContextoCaso, EstadoWorkflow, LimitesWorkflow, ReferenciaEvidencia
from sistema.vision_evidencia import aplicar_riesgo_visual
from sistema.vision_modelos import ConfiguracionVisionLocal, ConsumoVision, ObservacionVisualLocal, ResultadoVision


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
def test_tareas_no_estandar_y_stock_central(entrada, fuente, requisito_materiales, codigo, contratista, repuestos):
    materiales = tuple(MaterialNecesario(codigo=c, unidad=u, cantidad=Decimal(1)) for c, u in repuestos)
    tipo, nombre = ("contratista", "Servipat") if contratista else ("propio", "propio")
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": PlanOrden(
            equipo="B-102", tareas=(codigo,), materiales=materiales,
            requisitos_materiales=(requisito_materiales(codigo, materiales),),
            aplicabilidad=Hecho[AplicabilidadTareas](
                valor=AplicabilidadTareas(equipo="B-102", tareas=(codigo,)), fuente=fuente("planificacion"),
            ),
        ),
        "ejecutor": Hecho[Ejecutor](
            valor=Ejecutor(tipo=tipo, nombre=nombre), fuente=fuente("planificacion"),
        ),
        "continuidad": ventana(
            actualizar_hecho(entrada.continuidad, tareas=(codigo,), detiene_equipo=codigo != "I-VIB"),
            timedelta(hours=int(entrada.catalogo.resolver("B-102", codigo).horas)),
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
    else:
        assert d.tareas_verificadas[0].repuestos == ()
        assert d.costo_repuestos_usd == 0


@pytest.mark.parametrize(("valor", "motivo"), [
    ("grave", "danio_estructural_grave"), (None, "riesgo_estructural_no_verificado"),
    ("descartado", "riesgo_estructural_no_verificado"),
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


def test_danio_visual_vigente_impide_aprobar_y_no_traslada_acreditacion(entrada, instante, fuente):
    t = trabajo(correlation_id=entrada.identidad.correlation_id, evento_id=entrada.identidad.evento_ids[0],
                equipo=entrada.identidad.equipo_observado, capturada_en=instante - timedelta(minutes=2), corte=instante)
    res = ejecutar(t, lambda _: respuesta(t))
    contexto = contexto_visual(caso_visual(t), res)
    sin_inspeccion = entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural]()})
    con_grave = aplicar_riesgo_visual(sin_inspeccion, contexto)
    decision = evaluar_aprobacion(con_grave)
    assert estados(decision) == ("cumple",) * 5
    assert decision.estado_propuesto == EstadoOrden.pendiente and motivos(decision) == ("danio_estructural_grave",)
    assert con_grave.riesgo.fuente.referencia == t.id

    descarte_visual = actualizar_hecho(entrada.riesgo, resultado="descartado").model_copy(
        update={"fuente": fuente("vision_validada")},
    )
    reevaluada = entrada.model_copy(update={"riesgo": descarte_visual})
    assert not riesgo_resuelto(con_grave, reevaluada, evaluar_aprobacion(reevaluada))
    assert riesgo_resuelto(con_grave, entrada, evaluar_aprobacion(entrada))
    vencida = entrada.model_copy(update={"instante": t.capturada_en + timedelta(hours=3)})
    assert aplicar_riesgo_visual(vencida, contexto) == vencida

    otra_identidad = entrada.identidad.model_copy(update={"equipo_observado": "B-103"})
    otra_orden = entrada.model_copy(update={"identidad": otra_identidad, "riesgo": Hecho[RiesgoEstructural]()})
    assert aplicar_riesgo_visual(otra_orden, contexto) == otra_orden
    assert motivos(evaluar_aprobacion(otra_orden)) == ("riesgo_estructural_no_verificado",)


def test_incertidumbre_local_y_revision_estrictamente_posterior(entrada, instante, fuente):
    configuracion = ConfiguracionVisionLocal(proveedor="ollama", endpoint="http://127.0.0.1:11434",
                                             motor=CONTROL_HISTORICO, pesos="b" * 64)
    t = trabajo(correlation_id=entrada.identidad.correlation_id, evento_id=entrada.identidad.evento_ids[0],
                equipo=entrada.identidad.equipo_observado, capturada_en=instante - timedelta(minutes=1),
                corte=instante, configuracion=configuracion)
    valores = observacion(t, abstencion="Guarda parcialmente ocluida", calidad="insuficiente", evaluacion_estructural={
        "estado": "indeterminada", "componente": "acople", "zona": None, "evidencia": None,
    })
    obs = ObservacionVisualLocal.model_validate(valores | {"hallazgos": (), "incertidumbres": (), "contradicciones": ()})
    resultado = ResultadoVision(trabajo=t, observacion=obs, consumo=ConsumoVision(latencia_ms=1))
    contexto = contexto_visual(caso_visual(t), resultado)
    empate = aplicar_riesgo_visual(entrada, contexto)
    decision = evaluar_aprobacion(empate)
    assert estados(decision) == ("cumple",) * 5
    assert motivos(decision) == ("riesgo_estructural_no_verificado",)
    assert decision.estado_propuesto == EstadoOrden.pendiente

    posterior = entrada.model_copy(update={"riesgo": entrada.riesgo.model_copy(update={"fuente": fuente(
        "inspeccion", observada_en=t.capturada_en + timedelta(microseconds=1),
    )})})
    assert aplicar_riesgo_visual(posterior, contexto) == posterior
    grave = posterior.model_copy(update={"riesgo": actualizar_hecho(posterior.riesgo, resultado="grave")})
    assert aplicar_riesgo_visual(grave, contexto) == grave


def _trabajo_riesgo(entrada, capturada_en, *, evento=0, equipo=None, corte=None, ruta="/media/fotos/danio.png"):
    return trabajo(correlation_id=entrada.identidad.correlation_id, evento_id=entrada.identidad.evento_ids[evento],
                   equipo=equipo or entrada.identidad.equipo_observado, capturada_en=capturada_en,
                   corte=corte or max(entrada.instante, capturada_en), ruta=ruta)


def _contexto_riesgo(*trabajos):
    resultados = [ejecutar(t, lambda _: respuesta(t)) for t in trabajos]
    return contexto_visual(caso_visual(*trabajos), *resultados)


@pytest.mark.parametrize(("condicion", "motivo"), [
    ("sin_inspeccion", "danio_estructural_grave"), ("posterior", None), ("anterior", "danio_estructural_grave"),
    ("simultanea", "danio_estructural_grave"), ("vencida", "danio_estructural_grave"),
    ("futura", "danio_estructural_grave"), ("otro_equipo", "danio_estructural_grave"),
    ("vision", "danio_estructural_grave"), ("otro_origen", "danio_estructural_grave"),
    ("posterior_otro_offset", None), ("simultanea_otro_offset", "danio_estructural_grave"),
])
def test_precedencia_inspeccion_y_foto(entrada, instante, fuente, condicion, motivo):
    foto = instante - timedelta(minutes=2)
    hora = {
        "futura": instante + timedelta(seconds=1), "anterior": foto - timedelta(seconds=1),
        "simultanea": foto, "simultanea_otro_offset": foto, "vencida": foto + timedelta(seconds=1),
    }.get(condicion, instante - timedelta(minutes=1))
    if condicion.endswith("otro_offset"):
        hora = hora.astimezone(timezone(timedelta(hours=-3)))
    origen = {"vision": "vision_validada", "otro_origen": "planta"}.get(condicion, "inspeccion")
    vence = instante if condicion == "vencida" else instante + timedelta(minutes=5)
    equipo = "B-103" if condicion == "otro_equipo" else entrada.plan.equipo
    inspeccion = Hecho[RiesgoEstructural](valor=RiesgoEstructural(equipo=equipo, resultado="descartado"),
                                        fuente=fuente(origen, observada_en=hora, vence_en=vence))
    if condicion == "sin_inspeccion":
        inspeccion = Hecho[RiesgoEstructural]()
    captura = entrada.model_copy(update={"riesgo": inspeccion})
    t = _trabajo_riesgo(entrada, foto)
    contexto = _contexto_riesgo(t)
    actual = aplicar_riesgo_visual(captura, contexto)
    decision = evaluar_aprobacion(actual)
    assert estados(decision) == ("cumple",) * 5
    if motivo is None:
        assert actual == captura and decision.estado_propuesto == EstadoOrden.aprobada
        grave = aplicar_riesgo_visual(entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural]()}), contexto)
        assert riesgo_resuelto(grave, actual, decision)
        sin_stock = evaluar_aprobacion(actual.model_copy(update={"inventario": ()}))
        assert sin_stock.estado_propuesto == EstadoOrden.pendiente and motivos(sin_stock) == ("stock_no_verificado",)
    else:
        assert actual.riesgo.fuente.referencia == t.id
        assert decision.estado_propuesto == EstadoOrden.pendiente and motivos(decision) == (motivo,)
    assert aplicar_riesgo_visual(actual, contexto) == actual


@pytest.mark.parametrize("dato", ["inspeccion_vigente", "sin_hecho", "antecedente_vencido"])
@pytest.mark.parametrize("segundos", [0, 1])
def test_foto_vencida_no_sustituye_el_hecho(entrada, instante, fuente, dato, segundos):
    hora = instante - timedelta(hours=3, seconds=segundos)
    if dato == "sin_hecho":
        entrada = entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural]()})
    elif dato == "antecedente_vencido":
        entrada = entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural](
            valor=RiesgoEstructural(equipo=entrada.plan.equipo, resultado="grave"),
            fuente=fuente("vision_validada", observada_en=hora, vence_en=hora + timedelta(hours=3)),
        )})
    aplicado = aplicar_riesgo_visual(entrada, _contexto_riesgo(_trabajo_riesgo(entrada, hora)))
    assert aplicado == entrada
    decision = evaluar_aprobacion(aplicado)
    assert motivos(decision) == (() if dato == "inspeccion_vigente" else ("riesgo_estructural_no_verificado",))
    assert (decision.estado_propuesto == EstadoOrden.aprobada) is (dato == "inspeccion_vigente")


@pytest.mark.parametrize(("cambio", "veta"), [
    ("ultimo_segundo", True), ("futura", False), ("corte_futuro", False),
    ("otro_incidente", False), ("otra_revision", False),
])
def test_frontera_temporal_y_vinculo_del_resultado(entrada, instante, cambio, veta):
    delta = timedelta(hours=3) - timedelta(seconds=1) if veta else -timedelta(seconds=1)
    t = _trabajo_riesgo(entrada, instante - delta)
    if cambio == "otro_incidente":
        t = t.model_copy(update={"correlation_id": "INC-OTRO"})
    elif cambio == "corte_futuro":
        t = _trabajo_riesgo(entrada, instante - timedelta(minutes=1), corte=instante + timedelta(seconds=1))
    caso = caso_visual(t)
    if cambio == "otra_revision":
        e = caso.evidencias[0]
        caso = caso.model_copy(update={"evidencias": (e.model_copy(update={"revision": e.revision + 1}),)})
    entrada = entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural]()})
    contexto = contexto_visual(caso, ejecutar(t, lambda _: respuesta(t)))
    aplicado = aplicar_riesgo_visual(entrada, contexto)
    assert (aplicado != entrada) is veta
    assert motivos(evaluar_aprobacion(aplicado)) == (
        "danio_estructural_grave" if veta else "riesgo_estructural_no_verificado",
    )


def test_descarte_del_equipo_de_la_ultima_foto_no_oculta_el_otro(entrada, instante):
    identidad = entrada.identidad.model_copy(update={"equipo_observado": "B-103"})
    entrada = entrada.model_copy(update={"identidad": identidad})
    observada = _trabajo_riesgo(entrada, instante - timedelta(minutes=10))
    intervenida = _trabajo_riesgo(entrada, instante - timedelta(minutes=3), evento=1, equipo=entrada.plan.equipo)
    contexto = _contexto_riesgo(observada, intervenida)
    aplicado = aplicar_riesgo_visual(entrada, contexto)
    assert aplicado.riesgo.valor.equipo == identidad.equipo_observado
    assert aplicado.riesgo.fuente.referencia == observada.id
    assert motivos(evaluar_aprobacion(aplicado)) == ("danio_estructural_grave",)


def test_checkpoint_reaplica_fotos_ordenadas_y_conserva_la_mas_reciente(entrada, instante):
    primera = _trabajo_riesgo(entrada, instante - timedelta(minutes=5))
    ultima = _trabajo_riesgo(entrada, instante - timedelta(seconds=30), ruta="/media/fotos/otra.png")
    contexto = _contexto_riesgo(primera, ultima)
    ref = ReferenciaEvidencia(evento_id=primera.evento_id, revision=primera.revision)
    caso = CasoOrdenes(correlation_id=primera.correlation_id, evento_id=primera.evento_id, observado=primera.equipo,
                      origen="sensor", instante_evento=primera.corte, recibidas=1, referencias=(ref,))
    estado = EstadoWorkflow(caso=caso, limites=LimitesWorkflow(),
                            contexto=ContextoCaso(referencias=(ref,), diagnostico=contexto))
    vieja = aplicar_riesgo_visual(entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural]()}),
                                  _contexto_riesgo(primera))
    recuperado = desde_jsonb(EstadoWorkflow, documento(estado)).contexto.diagnostico
    nueva = aplicar_riesgo_visual(vieja, recuperado)
    assert nueva.riesgo.fuente.referencia == ultima.id
    assert aplicar_riesgo_visual(entrada, recuperado) == nueva
    assert aplicar_riesgo_visual(nueva, recuperado) == nueva
    assert not riesgo_resuelto(nueva, entrada, evaluar_aprobacion(entrada))


def test_vigencia_visual_mide_tres_horas_reales_en_cambio_de_hora(entrada):
    zona = ZoneInfo("America/New_York")
    foto = datetime(2026, 11, 1, 0, 45, tzinfo=zona)
    instante = datetime(2026, 11, 1, 2, 45, tzinfo=zona)
    entrada = entrada.model_copy(update={"instante": instante, "riesgo": Hecho[RiesgoEstructural]()})
    contexto = _contexto_riesgo(_trabajo_riesgo(entrada, foto))
    assert aplicar_riesgo_visual(entrada, contexto) == entrada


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
def test_tarea_manual_requiere_plan_tecnico_y_decision_humana(entrada, fuente, requisito_materiales, confirmada):
    manual = Hecho[TareaManual](
        valor=TareaManual(equipo="B-102", descripcion="Inspección documentada", detiene=False, ejecutor="propio"),
        fuente=fuente("planificacion"),
    ) if confirmada else Hecho[TareaManual]()
    plan = PlanOrden(
        equipo="B-102", tareas=("NO-ESTANDAR",), materiales=(), tarea_manual=manual,
        requisitos_materiales=(requisito_materiales("NO-ESTANDAR", ()),),
    )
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


def ventana(continuidad, duracion, cobertura=None):
    impacto = continuidad.valor
    intervalo = impacto.intervencion
    intervencion = intervalo.model_copy(update={"hasta": intervalo.desde + duracion})
    disponibilidad = intervalo.model_copy(update={
        "hasta": intervalo.desde + (duracion if cobertura is None else cobertura),
    })
    reserva = impacto.reserva.model_copy(update={"disponibilidad": disponibilidad})
    return actualizar_hecho(continuidad, intervencion=intervencion, reserva=reserva)


@pytest.mark.parametrize(("duracion", "cobertura", "aprobada"), [
    (timedelta(hours=1), timedelta(hours=1), False),
    (timedelta(hours=6), timedelta(hours=6), True),
    (timedelta(hours=6), timedelta(hours=6, microseconds=-1), False),
])
def test_t_b_val_exige_seis_horas_con_cobertura_completa(entrada, duracion, cobertura, aprobada):
    d = evaluar_aprobacion(entrada.model_copy(update={
        "continuidad": ventana(entrada.continuidad, duracion, cobertura),
    }))
    assert d.tareas_verificadas[0].horas == Decimal(6)
    assert d.estado_propuesto == (EstadoOrden.aprobada if aprobada else EstadoOrden.pendiente)
    assert d.publicable is aprobada
    assert (estados(d)[1] == "cumple") is aprobada
    if not aprobada:
        assert d.motivo


@pytest.mark.parametrize(("minutos", "aprobada"), [(360, False), (390, True)])
def test_reserva_cubre_suma_de_tareas_incluida_duracion_fraccionaria(entrada, fuente, minutos, aprobada):
    tareas = ("T-B-VAL", "T-B-ACE")
    aceite = MaterialNecesario(codigo="ACE-ISO220", unidad="litro", cantidad=Decimal(8))
    inventario = InventarioMaterial(
        codigo=aceite.codigo,
        saldo=Hecho[SaldoMaterial](
            valor=SaldoMaterial(codigo=aceite.codigo, unidad=aceite.unidad, yacimiento=Decimal(8),
                                comprometido=Decimal(0), reservable=True),
            fuente=fuente("inventario"),
        ),
    )
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": entrada.plan.model_copy(update={"tareas": tareas, "materiales": (*entrada.plan.materiales, aceite)}),
        "continuidad": ventana(actualizar_hecho(entrada.continuidad, tareas=tareas), timedelta(minutes=minutos)),
        "inventario": (*entrada.inventario, inventario),
    }))
    assert tuple(t.horas for t in d.tareas_verificadas) == (Decimal(6), Decimal("0.5"))
    assert d.estado_propuesto == (EstadoOrden.aprobada if aprobada else EstadoOrden.pendiente)
    assert d.publicable is aprobada


@pytest.mark.parametrize(("estado_bomba", "aprobada"), [("marcha", False), ("parada", True)])
def test_duracion_desconocida_cuando_se_necesita_reserva(entrada, estado_bomba, aprobada):
    catalogo = entrada.catalogo.model_copy(update={"tareas": tuple(
        t.model_copy(update={"horas": None}) if t.codigo == "T-B-VAL" else t for t in entrada.catalogo.tareas
    )})
    d = evaluar_aprobacion(entrada.model_copy(update={
        "catalogo": catalogo,
        "continuidad": actualizar_hecho(entrada.continuidad, estado_bomba=estado_bomba),
    }))
    assert d.estado_propuesto == (EstadoOrden.aprobada if aprobada else EstadoOrden.pendiente)
    assert d.publicable is aprobada


@pytest.mark.parametrize("instante", [datetime(2026, 3, 8, 0, 30, tzinfo=ZoneInfo("America/New_York"))])
def test_reserva_mide_horas_transcurridas_en_cambio_de_hora_local(entrada, instante):
    continuidad = ventana(entrada.continuidad, timedelta(hours=6))
    assert continuidad.valor.intervencion.hasta.hour - instante.hour == 6
    assert continuidad.valor.intervencion.duracion == timedelta(hours=5)
    d = evaluar_aprobacion(entrada.model_copy(update={"continuidad": continuidad}))
    assert d.estado_propuesto == EstadoOrden.pendiente
    assert "duracion_intervencion_insuficiente" in motivos(d)


@pytest.mark.parametrize(("codigo", "materiales"), [
    ("I-VAL", ()), ("I-VAL", (MaterialNecesario(codigo="TX-VAL-KIT", unidad="kit", cantidad=Decimal(1)),)),
    ("NO-ESTANDAR", ()),
])
def test_lista_del_plan_no_acredita_materiales_desconocidos(entrada, fuente, codigo, materiales):
    plan = PlanOrden(
        equipo="B-102", tareas=(codigo,), materiales=materiales,
        aplicabilidad=Hecho[AplicabilidadTareas](
            valor=AplicabilidadTareas(equipo="B-102", tareas=(codigo,)), fuente=fuente("planificacion"),
        ),
        tarea_manual=Hecho[TareaManual](
            valor=TareaManual(equipo="B-102", descripcion="Inspección", detiene=False, ejecutor="propio"),
            fuente=fuente("planificacion"),
        ),
    )
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": plan,
        "continuidad": actualizar_hecho(entrada.continuidad, tareas=plan.tareas, detiene_equipo=codigo == "I-VAL"),
    }))
    assert d.estado_propuesto == EstadoOrden.pendiente
    assert not d.publicable
    assert d.costo_repuestos_usd is None
    assert estados(d)[2:4] == ("no_verificada", "no_verificada")
    assert "materiales_no_verificados" in motivos(d)


@pytest.mark.parametrize("problema", ["vencido", "duplicado", "otro_equipo", "referencial"])
def test_solo_evidencia_vigente_y_aplicable_acredita_materiales(entrada, fuente, requisito_materiales, problema):
    codigo = "I-VAL"
    cambios = {
        "vencido": {"vence_en": entrada.instante}, "duplicado": {},
        "otro_equipo": {"equipo": "B-103"}, "referencial": {"origen": "referencia"},
    }
    requisito = requisito_materiales(codigo, (), **cambios[problema])
    plan = PlanOrden(
        equipo="B-102", tareas=(codigo,), materiales=(),
        requisitos_materiales=(requisito, requisito) if problema == "duplicado" else (requisito,),
        aplicabilidad=Hecho[AplicabilidadTareas](
            valor=AplicabilidadTareas(equipo="B-102", tareas=(codigo,)), fuente=fuente("planificacion"),
        ),
    )
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": plan, "continuidad": actualizar_hecho(entrada.continuidad, tareas=plan.tareas),
    }))
    assert not d.publicable
    assert d.costo_repuestos_usd is None
    assert "materiales_no_verificados" in motivos(d)


@pytest.mark.parametrize(("unidad", "cantidad"), [
    ("litro", Decimal(1)), ("kit", Decimal("0.5")), ("kit", Decimal(2)),
])
def test_requisitos_acreditados_deben_coincidir_con_bom_y_cantidad_del_plan(
    entrada, fuente, requisito_materiales, kit, unidad, cantidad,
):
    codigo = "I-VAL"
    requerido = MaterialNecesario(codigo=kit.codigo, unidad=unidad, cantidad=cantidad)
    plan = PlanOrden(
        equipo="B-102", tareas=(codigo,), materiales=(kit,),
        requisitos_materiales=(requisito_materiales(codigo, (requerido,)),),
        aplicabilidad=Hecho[AplicabilidadTareas](
            valor=AplicabilidadTareas(equipo="B-102", tareas=(codigo,)), fuente=fuente("planificacion"),
        ),
    )
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": plan, "continuidad": actualizar_hecho(entrada.continuidad, tareas=plan.tareas),
    }))
    assert not d.publicable
    assert d.costo_repuestos_usd is None
    esperado = "materiales_incompletos" if cantidad == 2 else "material_no_aplicable"
    assert esperado in motivos(d)


def test_plan_no_reemplaza_los_repuestos_obligatorios_del_catalogo(entrada, requisito_materiales):
    plan = entrada.plan.model_copy(update={
        "materiales": (), "requisitos_materiales": (requisito_materiales("T-B-VAL", ()),),
    })
    d = evaluar_aprobacion(entrada.model_copy(update={"plan": plan}))
    assert not d.publicable
    assert d.costo_repuestos_usd is None
    assert "materiales_incompletos" in motivos(d)


def test_tarea_manual_con_duracion_y_materiales_acreditados_puede_revisarse(entrada, fuente, requisito_materiales):
    codigo = "NO-ESTANDAR"
    plan = PlanOrden(
        equipo="B-102", tareas=(codigo,), materiales=(),
        requisitos_materiales=(requisito_materiales(codigo, ()),),
        tarea_manual=Hecho[TareaManual](
            valor=TareaManual(equipo="B-102", descripcion="Inspección", detiene=True, ejecutor="propio",
                              horas=Decimal("1.25")),
            fuente=fuente("planificacion"),
        ),
    )
    continuidad = actualizar_hecho(entrada.continuidad, tareas=plan.tareas)
    d = evaluar_aprobacion(entrada.model_copy(update={
        "plan": plan, "continuidad": ventana(continuidad, timedelta(minutes=75)),
    }))
    assert d.publicable and d.estado_propuesto == EstadoOrden.pendiente
    assert d.costo_repuestos_usd == 0
    assert motivos(d) == ("tarea_no_estandar",)
