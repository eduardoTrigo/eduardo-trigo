"""Frontera tipada de lectura de hechos para un intento del cursor."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pydantic import AwareDatetime

from sistema.ordenes.catalogo import CatalogoOrdenes
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.modelos import (
    ContinuidadVerificada, ContratoOrden, Ejecutor, Hecho, IdentidadOrden, PlanOrden, PropuestaOrden, Revision,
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

    @property
    def id(self) -> str:
        return huella({"identidad": documento(self.identidad), "entrada": self.huella_entrada})


class HechosOperativos(ContratoOrden):
    continuidad: Hecho[ContinuidadVerificada] = Hecho[ContinuidadVerificada]()
    ejecutor: Hecho[Ejecutor] = Hecho[Ejecutor]()
    riesgo: Hecho[RiesgoEstructural] = Hecho[RiesgoEstructural]()


class ResultadoAcreditacion(ContratoOrden):
    trabajo_id: Sha256
    revision_intento: Revision
    hechos: HechosOperativos | None = None


class AcreditacionObsoleta(RuntimeError):
    """El resultado o el snapshot perdió elegibilidad para producir efectos."""


@dataclass(frozen=True)
class AcreditadorOperativo:
    consultar: Callable[[TrabajoAcreditacion, float], ResultadoAcreditacion]
    autoridad: Autoridad
    catalogo: CatalogoOrdenes

    def preparar(self, trabajo: TrabajoAcreditacion, resultado: ResultadoAcreditacion,
                 instante: datetime) -> Preparacion | None:
        if (resultado.trabajo_id != trabajo.id or resultado.revision_intento != trabajo.revision_intento
                or instante >= trabajo.vence_en):
            raise AcreditacionObsoleta("resultado_acreditacion_obsoleto")
        hechos = resultado.hechos
        if hechos is None:
            return None
        propuesta = trabajo.propuesta
        plan = PlanOrden(equipo=propuesta.equipo, tareas=propuesta.tareas, materiales=propuesta.materiales,
                         citas=propuesta.citas)
        entrada = EvaluacionAprobacion(
            identidad=trabajo.identidad, instante=instante, plan=plan, catalogo=self.catalogo,
            continuidad=hechos.continuidad, ejecutor=hechos.ejecutor, riesgo=hechos.riesgo,
        )
        return Preparacion(evaluacion=entrada, autoridad=self.autoridad)
