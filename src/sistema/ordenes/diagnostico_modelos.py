"""Propuestas del modelo y registros de inferencia sin autoridad de dominio."""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field, RootModel, model_validator

from sistema.execution_budget import CorteEjecucion
from sistema.ordenes.modelos import ContratoOrden, Identificador, PropuestaOrden, Revision
from sistema.plant_tool_models import Codigo, Sha256


Motivo = Annotated[str, Field(pattern=r"\S", max_length=512)]
RutaDiagnostico = Literal["candidato", "f09", "f10", "inspeccion", "insuficiente"]
Cita = Annotated[str, Field(min_length=1, max_length=160)]
EtapaInferencia = Literal["diagnostico", "correccion", "revisor"]
VeredictoSemantico = Literal["favorable", "desfavorable", "incierto"]
MetricaOllama = Literal["total_duration", "load_duration", "prompt_eval_duration", "eval_duration"]

_PATRON_NOMBRE_MODELO = r"(?:[a-z][a-z0-9_.-]*/)?[a-z][a-z0-9_.-]*"
_MAX_NOMBRE_MODELO = 100
NombreModeloLocal = Annotated[str, Field(pattern=rf"^{_PATRON_NOMBRE_MODELO}$", max_length=_MAX_NOMBRE_MODELO)]


def _validar_etiqueta_local(etiqueta: str) -> str:
    nombre, _, tag = etiqueta.partition(":")
    if tag and (len(nombre) > _MAX_NOMBRE_MODELO or tag in {"cloud", "local"} or tag.endswith(("-cloud", "-local"))):
        raise ValueError("Se requiere una etiqueta de un modelo local")
    return etiqueta


# Las trazas previas también admitían nombres simples sin tag. La configuración exige el tag explícito.
EtiquetaModeloLocal = Annotated[
    str,
    Field(pattern=rf"^(?:{_PATRON_NOMBRE_MODELO}:[a-z0-9][a-z0-9_.-]*|[A-Za-z0-9][A-Za-z0-9_.-]*)$", max_length=128),
    AfterValidator(_validar_etiqueta_local),
]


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
    veredicto: VeredictoSemantico
    motivo: Motivo


TextoBreve = Annotated[str, Field(min_length=1, max_length=96)]


class HipotesisBreve(ContratoOrden):
    """Contrato acotado para un caso de una sola evidencia con inspección corroborada."""

    causa: TextoBreve | None
    usar_extracto: bool
    motivo: TextoBreve


class HipotesisCausal(ContratoOrden):
    hipotesis: Literal["restriccion", "instrumento", "indeterminada"]
    equipo: Codigo | None
    evidencias: Annotated[tuple[Annotated[int, Field(ge=1, le=5)], ...], Field(max_length=5)]
    citas: Annotated[tuple[Annotated[int, Field(ge=1, le=2)], ...], Field(max_length=2)]
    incertidumbre: Literal["compatible", "insuficiente"]


class JuicioBreve(JuicioSemantico):
    motivo: TextoBreve


class DecisionCompacta(RootModel[Annotated[int, Field(strict=True, ge=0, le=2)]]):
    """0 abstención, 1 inspección por medición, 2 inspección con la cita visible."""


class RevisionCompacta(RootModel[Annotated[int, Field(strict=True, ge=0, le=2)]]):
    """0 incierto, 1 favorable, 2 desfavorable."""


class TrazaInferencia(ContratoOrden):
    etapa: EtapaInferencia
    modelo: EtiquetaModeloLocal
    version: Identificador
    artefacto: Sha256
    prompt: Identificador
    huella_prompt: Sha256
    tokens_estimados: Revision
    entrada_real: Revision | None = None
    salida_real: Revision | None = None
    duracion_ms: Revision = 0
    huella_configuracion: Sha256 | None = Field(default=None, exclude_if=lambda valor: valor is None)
    runtime: Literal["ollama"] | None = Field(default=None, exclude_if=lambda valor: valor is None)
    cuantizacion: Identificador | None = Field(default=None, exclude_if=lambda valor: valor is None)
    modelo_verificado: Identificador | None = Field(default=None, exclude_if=lambda valor: valor is None)
    estado_verificacion: Literal["sin_verificar", "manifiesto_http"] | None = Field(
        default=None, exclude_if=lambda valor: valor is None,
    )
    huella_esquema: Sha256 | None = Field(default=None, exclude_if=lambda valor: valor is None)
    limite_ms: Revision | None = Field(default=None, exclude_if=lambda valor: valor is None)
    limite_entrada: Revision | None = Field(default=None, exclude_if=lambda valor: valor is None)
    limite_salida: Revision | None = Field(default=None, exclude_if=lambda valor: valor is None)
    resultado: Identificador | None = Field(default=None, exclude_if=lambda valor: valor is None)
    huella_solicitud: Sha256 | None = Field(default=None, exclude_if=lambda valor: valor is None)
    validacion_ms: Revision | None = Field(default=None, exclude_if=lambda valor: valor is None)
    metricas_ollama_ns: dict[MetricaOllama, Revision] = Field(default_factory=dict, exclude_if=lambda valor: not valor)


class ErrorInferencia(CorteEjecucion):
    def __init__(self, motivo, traza):
        super().__init__(motivo)
        self.traza = traza


class PresupuestoInferencia(ContratoOrden):
    """Cuotas experimentales. La máquina de estados las reserva antes de abrir HTTP."""

    diagnostico_ms: Annotated[int, Field(ge=1, le=60_000)] = 60_000
    correccion_ms: Annotated[int, Field(ge=1, le=60_000)] = 45_000
    revisor_ms: Annotated[int, Field(ge=1, le=60_000)] = 35_000
    entrada_por_llamada: Annotated[int, Field(ge=1, le=6800)] = 6800
    salida_diagnostico: Annotated[int, Field(ge=1, le=320)] = 320
    salida_revisor: Annotated[int, Field(ge=1, le=112)] = 112
    entrada_total: Annotated[int, Field(ge=1, le=60_000)] = 27_200
    salida_total: Annotated[int, Field(ge=1, le=5000)] = 864
    salida_correccion: Annotated[int, Field(ge=1, le=320)] | None = Field(
        default=None, exclude_if=lambda valor: valor is None,
    )
    salida_diagnostico_breve: Annotated[int, Field(ge=1, le=112)] = Field(default=112, exclude_if=lambda v: v == 112)
    salida_revisor_breve: Annotated[int, Field(ge=1, le=64)] = Field(default=64, exclude_if=lambda v: v == 64)

    def cuota(self, etapa: EtapaInferencia, *, breve: bool = False) -> tuple[int, int, int]:
        if etapa == "revisor":
            ms, salida = self.revisor_ms, self.salida_revisor
            if breve:
                salida = min(salida, self.salida_revisor_breve)
        else:
            ms, salida = self.diagnostico_ms, self.salida_diagnostico
            if etapa == "correccion":
                ms, salida = self.correccion_ms, self.salida_correccion or salida
            if breve:
                salida = min(salida, self.salida_diagnostico_breve)
        return ms, self.entrada_por_llamada, salida

    @model_validator(mode="after")
    def totales_compatibles(self):
        if self.entrada_total < self.entrada_por_llamada or self.salida_total < max(
            self.salida_diagnostico, self.salida_correccion or 0, self.salida_revisor,
        ):
            raise ValueError("El presupuesto acumulado debe admitir una llamada de cada etapa")
        return self
