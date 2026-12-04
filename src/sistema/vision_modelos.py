"""Contratos de evidencia visual y frontera para el trabajo externo E2-08."""

from datetime import timezone
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from sistema.b1_events import ruta_foto_valida
from sistema.ordenes.modelos import ContratoOrden, Identificador, Revision
from sistema.part_photos import identidad_foto
from sistema.plant_tool_models import Codigo, Sha256


MODELO_NVIDIA = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
ENDPOINT_NVIDIA = "https://integrate.api.nvidia.com/v1/chat/completions"
PROXY_NVIDIA = "http://enlace:3128"
TextoVisual = Annotated[str, Field(pattern=r"\S", max_length=180)]


class ConfiguracionVision(ContratoOrden):
    proveedor: Literal["nvidia"] = "nvidia"
    modelo: Literal[MODELO_NVIDIA] = MODELO_NVIDIA
    revision: Literal["e2-07.v1"] = "e2-07.v1"
    autorizacion_envio: Identificador | None = None


class PresupuestoVision(ContratoOrden):
    tiempo_ms: Annotated[int, Field(ge=1, le=15_000)] = 15_000
    entrada: Annotated[int, Field(ge=1, le=8192)] = 8192
    salida: Annotated[int, Field(ge=1, le=384)] = 384


class TrabajoVision(ContratoOrden):
    correlation_id: Identificador
    evento_id: Identificador
    revision: Revision
    huella_b1: Sha256
    equipo: Codigo
    nota_id: Identificador
    revision_parte: Revision
    foto_id: Sha256
    ruta: Annotated[str, Field(max_length=240)]
    capturada_en: AwareDatetime
    corte: AwareDatetime
    sha256: Sha256
    asociacion: Literal["verificada", "indeterminada"]
    mime: Literal["image/jpeg", "image/png"]
    configuracion: ConfiguracionVision = ConfiguracionVision()
    presupuesto: PresupuestoVision = PresupuestoVision()

    @model_validator(mode="after")
    def procedencia(self):
        if (not ruta_foto_valida(self.ruta) or self.foto_id != identidad_foto(self.nota_id, self.ruta)
                or self.capturada_en.astimezone(timezone.utc) > self.corte.astimezone(timezone.utc)):
            raise ValueError("Procedencia visual incompatible")
        return self

    @property
    def id(self) -> str:
        trabajo = self.model_copy(update={
            "capturada_en": self.capturada_en.astimezone(timezone.utc),
            "corte": self.corte.astimezone(timezone.utc),
        })
        return sha256(trabajo.model_dump_json().encode()).hexdigest()


class HallazgoVisual(ContratoOrden):
    pieza: Literal["empaquetadura", "correas", "acople", "manometro", "filtro", "estructura", "otra"]
    tipo: Literal["fractura", "fisura", "deformacion", "desprendimiento", "desgaste", "fuga",
                  "obstruccion", "lectura_visible", "otro"]
    localizacion: TextoVisual | None
    severidad: Literal["leve", "moderada", "grave", "indeterminada"]
    certeza: Literal["observada", "sospechada"]
    lectura: TextoVisual | None = None

    @model_validator(mode="after")
    def lectura_no_es_danio(self):
        if self.tipo == "lectura_visible":
            if self.pieza != "manometro" or self.severidad != "indeterminada" or self.lectura is None:
                raise ValueError("Una lectura visual requiere manómetro y severidad indeterminada")
        elif self.lectura is not None:
            raise ValueError("Lectura incompatible con el hallazgo")
        return self


class ObservacionVisual(ContratoOrden):
    trabajo_id: Sha256
    equipo: Codigo
    calidad: Literal["suficiente", "insuficiente", "indeterminada"]
    pertinencia: Literal["pertinente", "ajena", "indeterminada"]
    hallazgos: Annotated[tuple[HallazgoVisual, ...], Field(max_length=6)]
    incertidumbres: Annotated[tuple[TextoVisual, ...], Field(max_length=4)]
    contradicciones: Annotated[tuple[TextoVisual, ...], Field(max_length=4)]
    abstencion: TextoVisual | None

    @model_validator(mode="after")
    def abstencion_declarada(self):
        if (self.calidad != "suficiente" or self.pertinencia != "pertinente") and self.abstencion is None:
            raise ValueError("La evidencia insuficiente o ajena exige abstención")
        return self


class ConsumoVision(ContratoOrden):
    latencia_ms: Revision
    entrada: Revision | None = None
    salida: Revision | None = None
    id_proveedor: Identificador | None = None
    version_proveedor: Identificador | None = None


class FalloVision(ContratoOrden):
    codigo: Literal["envio_no_habilitado", "credencial_ausente", "asociacion_indeterminada", "imagen_invalida",
                    "revision_obsoleta", "ocupado", "tiempo_agotado", "red", "http_transitorio",
                    "http_definitivo", "respuesta_invalida", "presupuesto_excedido"]

    @property
    def recuperable(self) -> bool:
        return self.codigo in {"ocupado", "tiempo_agotado", "red", "http_transitorio"}


class ResultadoVision(ContratoOrden):
    trabajo: TrabajoVision
    observacion: ObservacionVisual | None = None
    fallo: FalloVision | None = None
    consumo: ConsumoVision

    @model_validator(mode="after")
    def resultado_vinculado(self):
        o = self.observacion
        if (o is None) == (self.fallo is None) or o and (
            self.trabajo.asociacion != "verificada" or (o.trabajo_id, o.equipo) != (self.trabajo.id, self.trabajo.equipo)
        ):
            raise ValueError("Resultado visual ajeno o incoherente")
        return self

    @property
    def estado_visual(self):
        o = self.observacion
        if o is None:
            return "no_evaluable"
        if o.pertinencia == "ajena":
            return "ajena"
        if o.pertinencia == "pertinente" and any(h.severidad == "grave" for h in o.hallazgos):
            return "grave"
        if o.contradicciones:
            return "contradictoria"
        if o.abstencion or o.incertidumbres or any(h.severidad == "indeterminada" and h.tipo != "lectura_visible"
                                                   for h in o.hallazgos):
            return "no_evaluable"
        return "sin_grave_visible"

    @property
    def revision_humana(self) -> bool:
        return self.estado_visual != "sin_grave_visible"
