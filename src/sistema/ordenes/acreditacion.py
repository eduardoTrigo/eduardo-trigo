"""Frontera tipada de lectura de hechos para un intento del cursor."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from sistema.ordenes.catalogo import CatalogoOrdenes
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.modelos import (
    AplicabilidadTareas, ContinuidadVerificada, ContratoOrden, Ejecutor, Hecho, IdentidadOrden, PlanOrden,
    Identificador, PropuestaOrden, RequisitosMaterialesTarea, Revision, TextoNoVacio,
)
from sistema.ordenes.persistencia import documento, huella
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion, RiesgoEstructural
from sistema.ordenes.workflow_modelos import Preparacion
from sistema.plant_tool_models import Sha256


class TrabajoAcreditacion(ContratoOrden):
    identidad: IdentidadOrden
    propuesta: PropuestaOrden
    huella_entrada: Sha256
    revision_intento: Revision
    vence_en: AwareDatetime
    corte_evidencia: AwareDatetime | None = None
    id_previo: Sha256 | None = None

    @property
    def id(self) -> str:
        return self.id_previo or huella({"identidad": documento(self.identidad), "entrada": self.huella_entrada})


class HechosOperativos(ContratoOrden):
    continuidad: Hecho[ContinuidadVerificada] = Hecho[ContinuidadVerificada]()
    impacto_inspeccion: Hecho[ContinuidadVerificada] | None = Field(default=None, exclude_if=lambda valor: valor is None)
    ejecutor: Hecho[Ejecutor] = Hecho[Ejecutor]()
    riesgo: Hecho[RiesgoEstructural] = Hecho[RiesgoEstructural]()
    aplicabilidad: Hecho[AplicabilidadTareas] = Hecho[AplicabilidadTareas]()
    requisitos_materiales: Annotated[tuple[RequisitosMaterialesTarea, ...], Field(max_length=30)] = ()


class AporteInspeccion(ContratoOrden):
    id: Identificador
    revision_esperada: Revision
    referencia: TextoNoVacio
    ejecutor: Ejecutor | None = None
    confirma_sin_repuestos: Literal[True] | None = None
    riesgo: Literal["grave", "descartado"] | None = None

    @model_validator(mode="after")
    def alcance(self):
        if self.riesgo is not None:
            if self.ejecutor is not None or self.confirma_sin_repuestos is not None:
                raise ValueError("La inspección estructural y la planificación son decisiones separadas")
        elif self.ejecutor is None or self.confirma_sin_repuestos is None:
            raise ValueError("La planificación confirma ejecutor y alcance sin repuestos")
        return self


class AporteRegistrado(ContratoOrden):
    aporte: AporteInspeccion
    autoridad: Autoridad
    instante: AwareDatetime


class ResultadoAcreditacion(ContratoOrden):
    trabajo_id: Sha256
    revision_intento: Revision
    hechos: HechosOperativos | None = None


class AcreditacionObsoleta(RuntimeError):
    """El resultado o el snapshot perdió elegibilidad para producir efectos."""


@dataclass(frozen=True)
class AcreditadorOperativo:
    consultar: Callable[[TrabajoAcreditacion, float], ResultadoAcreditacion]
    autoridad: Autoridad | None
    catalogo: CatalogoOrdenes
    revision_fuente: Callable[[str], str | None] | None = None

    def preparar(self, trabajo: TrabajoAcreditacion, resultado: ResultadoAcreditacion,
                 instante: datetime) -> Preparacion | None:
        if (resultado.trabajo_id != trabajo.id or resultado.revision_intento != trabajo.revision_intento
                or instante >= trabajo.vence_en):
            raise AcreditacionObsoleta("resultado_acreditacion_obsoleto")
        hechos = resultado.hechos
        if hechos is None or self.autoridad is None or not self.autoridad.vigente(instante):
            return None
        propuesta = trabajo.propuesta
        materiales = propuesta.materiales
        if propuesta.tareas in (("I-VIB",), ("I-VAL",)) and materiales in (None, ()):
            requisitos = [r for r in hechos.requisitos_materiales if (r.equipo, r.tarea) == (
                propuesta.equipo, propuesta.tareas[0],
            )]
            if len(requisitos) == 1:
                acreditados = requisitos[0].repuestos.leer(instante, "planificacion")
                if acreditados is not None and (propuesta.tareas == ("I-VAL",) or not acreditados):
                    materiales = acreditados
        plan = PlanOrden(equipo=propuesta.equipo, tareas=propuesta.tareas, materiales=materiales,
                         citas=propuesta.citas, aplicabilidad=hechos.aplicabilidad,
                         requisitos_materiales=hechos.requisitos_materiales)
        entrada = EvaluacionAprobacion(
            identidad=trabajo.identidad, instante=instante, plan=plan, catalogo=self.catalogo,
            continuidad=hechos.continuidad, impacto_inspeccion=hechos.impacto_inspeccion,
            ejecutor=hechos.ejecutor, riesgo=hechos.riesgo,
        )
        return Preparacion(evaluacion=entrada, autoridad=self.autoridad)
