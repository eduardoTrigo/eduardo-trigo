"""Propuestas del modelo y registros de inferencia sin autoridad de dominio."""

from typing import Annotated, Literal

from pydantic import Field

from sistema.execution_budget import CorteEjecucion
from sistema.ordenes.modelos import ContratoOrden, Identificador, PropuestaOrden, Revision
from sistema.plant_tool_models import Codigo, Sha256


Motivo = Annotated[str, Field(pattern=r"\S", max_length=512)]
RutaDiagnostico = Literal["candidato", "f09", "f10", "inspeccion", "insuficiente"]
Cita = Annotated[str, Field(min_length=1, max_length=160)]


class ReferenciaEvidencia(ContratoOrden):
    evento_id: Identificador
    revision: Revision


class CausaProbable(ContratoOrden):
    equipo: Codigo
    descripcion: Motivo
    respaldo: Literal["hipotesis", "respaldada"]
    evidencias: Annotated[tuple[ReferenciaEvidencia, ...], Field(min_length=1, max_length=6)]
    citas: Annotated[tuple[Cita, ...], Field(max_length=4)] = ()
    antecedentes: Annotated[tuple[Codigo, ...], Field(max_length=3)] = ()


class AnalisisMantenimiento(ContratoOrden):
    """Esquema que recibe Ollama. Ni el caso durable ni la autoridad forman parte de la salida."""

    ruta: RutaDiagnostico
    observado: Codigo
    motivo: Motivo
    raiz: Codigo | None = None
    causas: Annotated[tuple[CausaProbable, ...], Field(max_length=3)] = ()
    referencias: Annotated[tuple[ReferenciaEvidencia, ...], Field(max_length=12)] = ()
    contradicciones: Annotated[tuple[ReferenciaEvidencia, ...], Field(max_length=8)] = ()
    faltantes: Annotated[tuple[Motivo, ...], Field(max_length=5)] = ()
    propuesta: PropuestaOrden | None = None


class JuicioSemantico(ContratoOrden):
    veredicto: Literal["favorable", "desfavorable", "incierto"]
    motivo: Motivo


TextoBreve = Annotated[str, Field(min_length=1, max_length=96)]


class HipotesisBreve(ContratoOrden):
    """Contrato acotado para un caso de una sola evidencia con inspección corroborada."""

    causa: TextoBreve | None
    usar_extracto: bool
    motivo: TextoBreve


class JuicioBreve(JuicioSemantico):
    motivo: TextoBreve


class TrazaInferencia(ContratoOrden):
    etapa: Literal["diagnostico", "correccion", "revisor"]
    modelo: Identificador
    version: Identificador
    artefacto: Sha256
    prompt: Identificador
    huella_prompt: Sha256
    tokens_estimados: Revision
    entrada_real: Revision | None = None
    salida_real: Revision | None = None
    duracion_ms: Revision = 0


class ErrorInferencia(CorteEjecucion):
    def __init__(self, motivo, traza):
        super().__init__(motivo)
        self.traza = traza


class PresupuestoInferencia(ContratoOrden):
    """Cuotas experimentales. La máquina de estados las reserva antes de abrir HTTP."""

    diagnostico_ms: Annotated[int, Field(ge=1, le=60_000)] = 60_000
    correccion_ms: Annotated[int, Field(ge=1, le=60_000)] = 45_000
    revisor_ms: Annotated[int, Field(ge=1, le=60_000)] = 35_000
    entrada_por_llamada: Literal[6800] = 6800
    salida_diagnostico: Literal[320] = 320
    salida_revisor: Literal[112] = 112
    entrada_total: Annotated[int, Field(ge=6800, le=60_000)] = 27_200
    salida_total: Annotated[int, Field(ge=320, le=5000)] = 864
