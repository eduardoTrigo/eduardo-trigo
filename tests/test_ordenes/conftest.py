from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from sistema.ordenes.catalogo import cargar_catalogo_ordenes
from sistema.ordenes.modelos import (
    ContinuidadVerificada,
    Ejecutor,
    Fuente,
    Hecho,
    IdentidadOrden,
    Intervalo,
    MaterialNecesario,
    PlanOrden,
    RequisitosMaterialesTarea,
    ReservaOperativa,
    SaldoMaterial,
)
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion, InventarioMaterial, RiesgoEstructural


@pytest.fixture(scope="module")
def catalogo():
    return cargar_catalogo_ordenes()


@pytest.fixture
def instante():
    return datetime(2026, 11, 4, 12, tzinfo=timezone.utc)


@pytest.fixture
def fuente(instante):
    def crear(origen, **cambios):
        datos = {
            "origen": origen, "referencia": f"fuente-{origen}", "revision": "13",
            "observada_en": instante - timedelta(minutes=1), "vence_en": instante + timedelta(minutes=5),
        }
        return Fuente(**(datos | cambios))
    return crear


@pytest.fixture
def requisito_materiales(fuente):
    def crear(tarea, repuestos, *, equipo="B-102", origen="planificacion", **vigencia):
        return RequisitosMaterialesTarea(
            equipo=equipo, tarea=tarea, repuestos={"valor": repuestos, "fuente": fuente(origen, **vigencia)},
        )
    return crear


@pytest.fixture
def identidad():
    return IdentidadOrden(
        id="OT-001", revision=0, correlation_id="INC-001", evento_ids=("EV-01", "EV-02"),
        equipo_observado="B-102",
    )


@pytest.fixture
def kit():
    return MaterialNecesario(codigo="TX-VAL-KIT", unidad="kit", cantidad=Decimal(1))


@pytest.fixture
def plan_valvulas(kit):
    return PlanOrden(equipo="B-102", tareas=("T-B-VAL",), materiales=(kit,), citas=("TX350-D §8",))


@pytest.fixture
def continuidad_valvulas(instante, fuente):
    intervencion = Intervalo(desde=instante, hasta=instante + timedelta(hours=6))
    return Hecho[ContinuidadVerificada](
        valor=ContinuidadVerificada(
            equipo="B-102", tareas=("T-B-VAL",), detiene_equipo=True, reduce_inyeccion=False,
            estado_bomba="marcha", intervencion=intervencion,
            reserva=ReservaOperativa(equipo="B-103", apta=True, comprometida=False, disponibilidad=intervencion),
        ),
        fuente=fuente("planta"),
    )


@pytest.fixture
def saldo_kit(kit, fuente):
    return Hecho[SaldoMaterial](
        valor=SaldoMaterial(codigo=kit.codigo, unidad=kit.unidad, yacimiento=Decimal(1),
                            comprometido=Decimal(0), central=Decimal(4), reservable=True),
        fuente=fuente("inventario"),
    )


@pytest.fixture
def propio(fuente):
    return Hecho[Ejecutor](valor=Ejecutor(tipo="propio", nombre="propio"), fuente=fuente("planificacion"))


@pytest.fixture
def entrada(catalogo, identidad, plan_valvulas, instante, continuidad_valvulas, saldo_kit, propio, fuente):
    return EvaluacionAprobacion(
        catalogo=catalogo, identidad=identidad, plan=plan_valvulas, instante=instante,
        continuidad=continuidad_valvulas, inventario=(InventarioMaterial(codigo="TX-VAL-KIT", saldo=saldo_kit),),
        ejecutor=propio, riesgo=Hecho[RiesgoEstructural](
            valor=RiesgoEstructural(equipo="B-102", resultado="descartado"), fuente=fuente("inspeccion"),
        ),
    )
