"""Declaraciones del técnico y conciliación con el plan liberado."""

from collections import Counter
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from sistema.ordenes.modelos import (
    CantidadPositiva, ContratoOrden, Identificador, ImporteUSD, MaterialNecesario, PlanPublicable, TextoNoVacio,
)
from sistema.plant_tool_models import Codigo


class PruebaFinal(ContratoOrden):
    resultado: TextoNoVacio
    veredicto: Literal["conforme", "fallida", "indeterminada"] = "indeterminada"
    valor: CantidadPositiva | None = None
    unidad: TextoNoVacio | None = None


class DeclaracionCierre(ContratoOrden):
    orden_mencionada: Identificador | None
    tareas: Annotated[tuple[Codigo, ...], Field(max_length=30)]
    repuestos: Annotated[tuple[MaterialNecesario, ...], Field(max_length=100)]
    horas: CantidadPositiva | None
    prueba: PruebaFinal | None
    fotos_mencionadas: Annotated[tuple[TextoNoVacio, ...], Field(max_length=20)] = ()
    conceptos: Annotated[tuple[Codigo, ...], Field(max_length=20)] = ()
    monto_declarado_usd: ImporteUSD | None = None
    pendientes: Annotated[tuple[TextoNoVacio, ...], Field(max_length=20)] = ()


class DetalleCierre(ContratoOrden):
    tecnico: TextoNoVacio
    empresa: TextoNoVacio
    ts_nota: AwareDatetime
    audio_url: TextoNoVacio
    audio_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    fotos: Annotated[tuple[TextoNoVacio, ...], Field(max_length=20)]
    transcripcion: TextoNoVacio
    modelo: TextoNoVacio
    declaracion: DeclaracionCierre
    diferencias: tuple[TextoNoVacio, ...] = ()
    referencia_aclaracion: TextoNoVacio | None = None


def conciliar(plan: PlanPublicable, orden_id: str, declaracion: DeclaracionCierre) -> tuple[str, ...]:
    diferencias = list(declaracion.pendientes)
    if declaracion.orden_mencionada not in (None, orden_id):
        diferencias.append("La orden mencionada en el audio difiere de NotaCierre")
    if Counter(plan.tareas) != Counter(declaracion.tareas):
        diferencias.append("Las tareas declaradas difieren del plan aprobado")
    previstos = {r.codigo: r for r in plan.repuestos}
    usados = {r.codigo: r for r in declaracion.repuestos}
    for codigo in sorted(previstos.keys() | usados.keys()):
        if previstos.get(codigo) != usados.get(codigo) or sum(r.codigo == codigo for r in declaracion.repuestos) > 1:
            diferencias.append(f"Repuesto, cantidad o unidad en diferencia: {codigo}")
    if declaracion.horas is None:
        diferencias.append("Horas sin declarar")
    if declaracion.prueba is None:
        diferencias.append("Prueba final sin declarar")
    elif declaracion.prueba.veredicto != "conforme":
        diferencias.append("La prueba final requiere un resultado conforme")
    return tuple(diferencias)
