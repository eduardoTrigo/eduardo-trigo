"""Contratos del workflow y routing determinista de las propuestas."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal, Protocol

from pydantic import AwareDatetime, Field, model_validator

from sistema.context_builder_models import EntradaCasoDiagnostico, ResultadoContexto
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.modelos import ContratoOrden, IdentidadOrden, Identificador, PropuestaOrden, Revision
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion
from sistema.ordenes.servicio import SolicitudComando
from sistema.plant_tool_models import Codigo


MAX_EVIDENCIAS = 100
Motivo = Annotated[str, Field(pattern=r"\S", max_length=512)]

if TYPE_CHECKING:
    from sistema.ordenes.inbox import CapturaEscalado


class ReferenciaEvidencia(ContratoOrden):
    evento_id: Identificador
    revision: Revision


class CasoOrdenes(ContratoOrden):
    correlation_id: Identificador
    evento_id: Identificador
    observado: Codigo
    origen: Identificador
    instante_evento: AwareDatetime
    recibidas: Annotated[int, Field(gt=0)]
    referencias: Annotated[tuple[ReferenciaEvidencia, ...], Field(max_length=MAX_EVIDENCIAS)]


class Hallazgo(ContratoOrden):
    tipo: Literal["f09", "f10", "anomalia", "inspeccion"]
    equipo: Codigo
    referencia: ReferenciaEvidencia


class ContextoCaso(ContratoOrden):
    referencias: Annotated[tuple[ReferenciaEvidencia, ...], Field(max_length=MAX_EVIDENCIAS)]
    hallazgos: Annotated[tuple[Hallazgo, ...], Field(max_length=30)] = ()
    diagnostico: ResultadoContexto | None = Field(default=None, exclude_if=lambda valor: valor is None)

    @model_validator(mode="after")
    def hallazgos_con_referencia(self):
        referencias = set(self.referencias)
        if any(h.referencia not in referencias for h in self.hallazgos):
            raise ValueError("Un hallazgo debe remitir a una evidencia del contexto")
        if self.diagnostico:
            entrada = self.diagnostico.contexto.entrada_actual
            if not isinstance(entrada, EntradaCasoDiagnostico) or self.hallazgos:
                raise ValueError("El contexto de diagnóstico requiere su entrada B1 y carece de hallazgos acreditados")
            presentes = {ReferenciaEvidencia(evento_id=e.evento_id, revision=r)
                         for e in entrada.caso.evidencias for r in e.revisiones}
            if referencias != presentes:
                raise ValueError("Las referencias de diagnóstico deben coincidir con la evidencia del contexto")
        return self


class Diagnostico(ContratoOrden):
    ruta: Literal["candidato", "f09", "f10", "inspeccion", "insuficiente"]
    observado: Codigo
    raiz: Codigo | None = None
    propuesta: PropuestaOrden | None = None
    motivo: Motivo
    referencias: Annotated[tuple[ReferenciaEvidencia, ...], Field(max_length=30)] = ()


class RevisionCandidato(ContratoOrden):
    favorable: bool
    motivo: Motivo


class Preparacion(ContratoOrden):
    evaluacion: EvaluacionAprobacion
    autoridad: Autoridad


class LimitesWorkflow(ContratoOrden):
    pasos: Annotated[int, Field(ge=1, le=75)] = 32
    tiempo_activo_ms: Annotated[int, Field(ge=1, le=300_000)] = 96_000
    cuota_paso_ms: Annotated[int, Field(ge=1, le=10_000)] = 3_000
    intentos_nodo: Annotated[int, Field(ge=1, le=5)] = 3
    plazo_s: Annotated[int, Field(ge=1, le=604_800)] = 86_400
    checkpoint_bytes: Annotated[int, Field(ge=4096, le=128 * 1024)] = 120 * 1024


class EstadoWorkflow(ContratoOrden):
    caso: CasoOrdenes
    limites: LimitesWorkflow
    pasos: Revision = 0
    activo_ms: Revision = 0
    contexto: ContextoCaso | None = None
    diagnostico: Diagnostico | None = None
    primera_huella: Identificador | None = None
    correccion: Motivo | None = None
    preparacion: Preparacion | None = None
    solicitud: SolicitudComando | None = None
    orden_id: Identificador | None = None
    motivo: Motivo | None = None
    motivos_dominio: Annotated[tuple[Identificador, ...], Field(max_length=100)] = ()


class AdaptadoresWorkflow(Protocol):
    def contextualizar(self, caso: CasoOrdenes, evidencia: tuple[CapturaEscalado, ...], plazo: float) -> ContextoCaso: ...

    def diagnosticar(self, caso: CasoOrdenes, contexto: ContextoCaso, correccion: str | None,
                     plazo: float) -> Diagnostico: ...

    def revisar(self, caso: CasoOrdenes, contexto: ContextoCaso, diagnostico: Diagnostico,
                plazo: float) -> RevisionCandidato: ...

    def preparar(self, caso: CasoOrdenes, diagnostico: Diagnostico, identidad: IdentidadOrden,
                 plazo: float) -> Preparacion | None: ...


def clasificar_diagnostico(observado: str, contexto: ContextoCaso, diagnostico: Diagnostico) -> tuple[str, str | None]:
    if diagnostico.observado != observado or not set(diagnostico.referencias) <= set(contexto.referencias):
        return "espera_evidencia", "diagnostico_incompatible_con_evidencia"
    ruta, propuesta = diagnostico.ruta, diagnostico.propuesta
    if ruta == "insuficiente":
        return "espera_evidencia", "evidencia_insuficiente"
    respaldados = {(h.tipo, h.equipo) for h in contexto.hallazgos if h.referencia in diagnostico.referencias}
    if ruta == "f10":
        if propuesta is None and ("f10", observado) in respaldados and all(
            h.tipo == "f10" and h.equipo == observado for h in contexto.hallazgos
        ):
            return "sin_orden", "f10_corroborada"
        return "espera_evidencia", "f10_no_aislada_o_no_corroborada"
    if propuesta is None or not propuesta.tareas or not diagnostico.referencias:
        return "espera_evidencia", "candidato_incompleto"
    if ruta == "f09":
        valida = propuesta.equipo == diagnostico.raiz and propuesta.equipo != observado and ("f09", propuesta.equipo) in respaldados
    else:
        valida = propuesta.equipo == observado and diagnostico.raiz in (None, observado) and (
            ruta == "candidato" or ("inspeccion", observado) in respaldados
        )
    return ("revisar", None) if valida else ("espera_evidencia", "intervencion_no_corroborada")
