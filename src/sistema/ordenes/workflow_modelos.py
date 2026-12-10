"""Contratos del workflow y routing determinista de las propuestas."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal, Protocol

from pydantic import AwareDatetime, Field, model_validator

from sistema.context_builder_models import DocumentoContexto, EntradaCasoDiagnostico, ResultadoContexto
from sistema.ordenes.contraste_causal import ContrasteCausal
from sistema.ordenes.diagnostico_modelos import (
    AnalisisMantenimiento, Motivo, PresupuestoInferencia, ReferenciaEvidencia, RutaDiagnostico, TrazaInferencia,
    VeredictoSemantico,
)
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.modelos import ContratoOrden, IdentidadOrden, Identificador, PropuestaOrden, Revision
from sistema.ordenes.persistencia import documento, huella
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion
from sistema.ordenes.servicio import SolicitudComando
from sistema.plant_tool_models import Codigo, Sha256
from sistema.vision_evidencia import coincide_vision, resultados_visuales
from sistema.vision_modelos import ConfiguracionVisionLocal, ResultadoVision, TrabajoVision


MAX_EVIDENCIAS = 100

if TYPE_CHECKING:
    from sistema.ordenes.inbox import CapturaEscalado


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


class CorroboracionDiagnostico(ContratoOrden):
    correlation_id: Identificador
    hallazgo: Hallazgo
    huella_evidencia: Sha256
    fuente: Literal["fixture_laboratorio", "medicion_b1", "contraste_temporal", "parte_tendencia"]


class ContextoCaso(ContratoOrden):
    referencias: Annotated[tuple[ReferenciaEvidencia, ...], Field(max_length=MAX_EVIDENCIAS)]
    hallazgos: Annotated[tuple[Hallazgo, ...], Field(max_length=30)] = ()
    diagnostico: ResultadoContexto | None = Field(default=None, exclude_if=lambda valor: valor is None)
    contraste: ContrasteCausal | None = Field(default=None, exclude_if=lambda valor: valor is None)
    # Documentos del paso de inspección; no alteran el contexto original enviado al LLM.
    documentos_inspeccion_parte: Annotated[tuple[DocumentoContexto, ...], Field(max_length=3)] = Field(
        default=(), exclude_if=lambda valor: not valor,
    )
    corroboraciones: Annotated[tuple[CorroboracionDiagnostico, ...], Field(max_length=30)] = Field(
        default=(), exclude_if=lambda valor: not valor,
    )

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
            if any(not coincide_vision(entrada.caso, r.trabajo) for r in self.diagnostico.contexto.evidencia_visual):
                raise ValueError("Evidencia visual ajena al incidente o a la revisión seleccionada")
            firmas = {(e.evento_id, e.revision): (e.huella, e.equipo) for e in entrada.caso.evidencias}
            if self.contraste and self.contraste.referencia not in referencias:
                raise ValueError("El contraste debe remitir a una evidencia del contexto")
            for prueba in self.corroboraciones:
                ref = prueba.hallazgo.referencia
                equipo = prueba.hallazgo.equipo
                if prueba.fuente == "contraste_temporal":
                    contraste = self.contraste
                    tipo = "f09" if contraste and contraste.tipo == "succion" else "f10"
                    if (not contraste or (ref, equipo, prueba.hallazgo.tipo)
                            != (contraste.referencia, contraste.candidato, tipo)):
                        raise ValueError("Corroboración ajena al contraste temporal")
                    equipo = entrada.caso.equipo_observado
                if (prueba.correlation_id != entrada.caso.correlation_id
                        or firmas.get((ref.evento_id, ref.revision)) != (prueba.huella_evidencia, equipo)
                        or prueba.fuente in {"medicion_b1", "parte_tendencia"} and prueba.hallazgo.tipo != "inspeccion"):
                    raise ValueError("Corroboración ajena al incidente o a la revisión seleccionada")
                if prueba.fuente == "parte_tendencia" and not any(
                    (e.evento_id, e.revision, e.origen) == (ref.evento_id, ref.revision, "parte")
                    for e in entrada.caso.evidencias
                ):
                    raise ValueError("La inspección de parte requiere su evidencia cualitativa original")
        elif self.corroboraciones or self.contraste or self.documentos_inspeccion_parte:
            raise ValueError("Una corroboración requiere el contexto de diagnóstico")
        return self


class Diagnostico(ContratoOrden):
    ruta: RutaDiagnostico
    observado: Codigo
    raiz: Codigo | None = None
    propuesta: PropuestaOrden | None = None
    motivo: Motivo
    referencias: Annotated[tuple[ReferenciaEvidencia, ...], Field(max_length=30)] = ()
    analisis: AnalisisMantenimiento | None = Field(default=None, exclude_if=lambda valor: valor is None)
    traza: TrazaInferencia | None = Field(default=None, exclude_if=lambda valor: valor is None)


class RevisionCandidato(ContratoOrden):
    favorable: bool
    motivo: Motivo
    capa: Literal["determinista", "semantica"] | None = Field(default=None, exclude_if=lambda valor: valor is None)
    traza: TrazaInferencia | None = Field(default=None, exclude_if=lambda valor: valor is None)
    veredicto: VeredictoSemantico | None = Field(default=None, exclude_if=lambda valor: valor is None)
    alcance: Literal["inspeccion_documentada"] | None = Field(default=None, exclude_if=lambda valor: valor is None)

    @model_validator(mode="after")
    def veredicto_coherente(self):
        if self.veredicto is not None and (self.capa != "semantica" or self.favorable != (self.veredicto == "favorable")):
            raise ValueError("El veredicto debe corresponder a la decisión semántica")
        if self.alcance is not None and (self.capa != "determinista" or not self.favorable or self.traza is not None):
            raise ValueError("La inspección documentada requiere verificación determinista favorable")
        return self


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
    inferencia: PresupuestoInferencia | None = Field(default=None, exclude_if=lambda valor: valor is None)


class EstadoWorkflow(ContratoOrden):
    caso: CasoOrdenes
    limites: LimitesWorkflow
    acreditacion_operativa: bool = Field(default=False, exclude_if=lambda valor: not valor)
    huella_modelo: Sha256 | None = Field(default=None, exclude_if=lambda valor: valor is None)
    pasos: Revision = 0
    activo_ms: Revision = 0
    contexto: ContextoCaso | None = None
    resultados_visuales: Annotated[tuple[ResultadoVision, ...], Field(max_length=6)] = Field(
        default=(), exclude_if=lambda valor: not valor,
    )
    antecedentes_visuales: Annotated[tuple[TrabajoVision, ...], Field(max_length=MAX_EVIDENCIAS)] = Field(
        default=(), exclude_if=lambda valor: not valor,
    )
    diagnostico: Diagnostico | None = None
    diagnostico_previo_inspeccion: Diagnostico | None = Field(default=None, exclude_if=lambda valor: valor is None)
    primera_huella: Identificador | None = None
    correccion: Motivo | None = None
    preparacion: Preparacion | None = None
    solicitud: SolicitudComando | None = None
    orden_id: Identificador | None = None
    motivo: Motivo | None = None
    motivos_dominio: Annotated[tuple[Identificador, ...], Field(max_length=100)] = ()
    revision_agente: RevisionCandidato | None = Field(default=None, exclude_if=lambda valor: valor is None)
    revision_agente_inicial: RevisionCandidato | None = Field(default=None, exclude_if=lambda valor: valor is None)
    tokens_entrada: Revision = Field(default=0, exclude_if=lambda valor: not valor)
    tokens_salida: Revision = Field(default=0, exclude_if=lambda valor: not valor)
    ultima_inferencia: TrazaInferencia | None = Field(default=None, exclude_if=lambda valor: valor is None)
    id_acreditacion: Sha256 | None = Field(default=None, exclude_if=lambda valor: valor is None)
    revision_fuente: Sha256 | None = Field(default=None, exclude_if=lambda valor: valor is None)


class AdaptadoresWorkflow(Protocol):
    def contextualizar(self, caso: CasoOrdenes, evidencia: tuple[CapturaEscalado, ...], plazo: float, *,
                       resultados_visuales: tuple[ResultadoVision, ...] = ()) -> ContextoCaso: ...

    def diagnosticar(self, caso: CasoOrdenes, contexto: ContextoCaso, correccion: str | None,
                     plazo: float) -> Diagnostico: ...

    def revisar(self, caso: CasoOrdenes, contexto: ContextoCaso, diagnostico: Diagnostico,
                plazo: float) -> RevisionCandidato: ...

    def preparar(self, caso: CasoOrdenes, diagnostico: Diagnostico, identidad: IdentidadOrden,
                 plazo: float) -> Preparacion | None: ...


def huella_diagnostico(diagnostico: Diagnostico) -> str:
    """Identidad técnica compatible con primera_huella de los checkpoints existentes."""
    datos = documento(diagnostico)
    datos.pop("traza", None)
    if datos.get("analisis") is not None:
        datos["analisis"].pop("motivo")
        datos["analisis"].pop("propuesta")
    propuesta = datos["propuesta"]
    if propuesta is not None:
        datos["propuesta"] = {k: propuesta[k] for k in ("equipo", "tareas", "materiales")}
    datos["referencias"] = sorted(datos["referencias"], key=lambda r: (r["evento_id"], r["revision"]))
    return huella(datos | {"motivo": None})


def enrutar_diagnostico(observado: str, contexto: ContextoCaso, diagnostico: Diagnostico) -> tuple[str, str | None]:
    nodo, motivo = clasificar_diagnostico(observado, contexto, diagnostico)
    if nodo == "sin_orden" and diagnostico.analisis is not None:
        return "revisar", None
    return nodo, motivo


def clasificar_diagnostico(observado: str, contexto: ContextoCaso, diagnostico: Diagnostico) -> tuple[str, str | None]:
    if diagnostico.observado != observado or not set(diagnostico.referencias) <= set(contexto.referencias):
        return "espera_evidencia", "diagnostico_incompatible_con_evidencia"
    ruta, propuesta = diagnostico.ruta, diagnostico.propuesta
    if ruta == "insuficiente":
        return "espera_evidencia", "evidencia_insuficiente"
    hallazgos = (*contexto.hallazgos, *(p.hallazgo for p in contexto.corroboraciones))
    respaldados = {(h.tipo, h.equipo) for h in hallazgos if h.referencia in diagnostico.referencias}
    if ruta == "f10":
        if contexto.diagnostico:
            visuales = tuple(r for r in resultados_visuales(contexto.diagnostico) if r.trabajo.equipo == observado)
            if any(r.estado_visual == "grave" for r in visuales):
                return "espera_evidencia", "danio_estructural_grave"
            evidencias = contexto.diagnostico.contexto.entrada_actual.caso.evidencias
            fotos_resueltas = {(r.trabajo.evento_id, r.trabajo.ruta) for r in visuales
                               if r.observacion and not r.revision_humana}
            if (any(isinstance(r.trabajo.configuracion, ConfiguracionVisionLocal) and r.revision_humana for r in visuales)
                    or any(
                        any((e.evento_id, f.ruta) not in fotos_resueltas for f in e.fotos)
                        or (not e.fotos and e.detalle.get("estado_fotos") == "con_referencias")
                        for e in evidencias if e.equipo == observado
                    )):
                return "espera_evidencia", "riesgo_estructural_no_verificado"
        sensores = {h.referencia for h in hallazgos if h.tipo == "f10" and h.equipo == observado
                    and h.referencia in diagnostico.referencias}
        if contexto.diagnostico:
            # Una opción de inspección sobre la misma medición no constituye otra anomalía.
            otros = [p.hallazgo for p in contexto.corroboraciones if p.fuente != "medicion_b1"]
            evidencias = contexto.diagnostico.contexto.entrada_actual.caso.evidencias
            aislada = all(e.origen == "sensor" and e.variable and
                          ReferenciaEvidencia(evento_id=e.evento_id, revision=e.revision) in sensores
                          for e in evidencias)
        else:
            otros, aislada = hallazgos, True
        if propuesta is None and sensores and aislada and all(h.tipo == "f10" and h.equipo == observado for h in otros):
            return "sin_orden", "f10_corroborada"
        return "espera_evidencia", "f10_no_aislada_o_no_corroborada"
    if (ruta == "f09" and propuesta is None and contexto.contraste and diagnostico.analisis
            and diagnostico.analisis.causas and all(c.respaldo == "hipotesis" for c in diagnostico.analisis.causas)
            and diagnostico.raiz == contexto.contraste.candidato != observado
            and ("f09", diagnostico.raiz) in respaldados):
        return "revisar", None
    if propuesta is None or not propuesta.tareas or not diagnostico.referencias:
        return "espera_evidencia", "candidato_incompleto"
    if ruta == "f09":
        valida = propuesta.equipo == diagnostico.raiz and propuesta.equipo != observado and ("f09", propuesta.equipo) in respaldados
    else:
        valida = propuesta.equipo == observado and diagnostico.raiz in (None, observado) and (
            ruta == "candidato" or ("inspeccion", observado) in respaldados
        )
    return ("revisar", None) if valida else ("espera_evidencia", "intervencion_no_corroborada")
