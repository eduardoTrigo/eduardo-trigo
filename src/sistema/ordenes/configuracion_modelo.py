"""Identidad y política de ejecución del diagnóstico local y su reviewer."""

import json
import re
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from sistema.ollama_contratos import DIGEST, MODELO, VENTANA_OPERATIVA, VERSION, objeto_sin_duplicados
from sistema.ordenes.diagnostico_modelos import EtiquetaModeloLocal, NombreModeloLocal, PresupuestoInferencia
from sistema.ordenes.modelos import ContratoOrden, Identificador
from sistema.ordenes.persistencia import huella
from sistema.plant_tool_models import Sha256


_LOOPBACK = re.compile(r"http://(?:127\.0\.0\.1|\[::1\])(?::[1-9][0-9]{0,4})?/?")


def normalizar_endpoint_ollama(url: str) -> str:
    if not _LOOPBACK.fullmatch(url) or (urlsplit(url).port or 80) > 65_535:
        raise ValueError("El laboratorio requiere un endpoint HTTP en loopback, sin credenciales")
    return url.rstrip("/")


class ConfiguracionModeloLocal(ContratoOrden):
    esquema: Literal["modelo-local.v1"] = "modelo-local.v1"
    proveedor: Literal["ollama"] = "ollama"
    modelo: NombreModeloLocal
    etiqueta: EtiquetaModeloLocal
    digest: Sha256
    revision: Identificador
    formato: Literal["gguf"] = "gguf"
    cuantizacion: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{1,31}$")]
    runtime: Literal["ollama"] = "ollama"
    version_runtime: Annotated[str, Field(pattern=r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")]
    capacidades: tuple[Literal["completion", "thinking"], ...] = ("completion", "thinking")
    runner: Literal["llamacpp"] = "llamacpp"
    ventana: Annotated[int, Field(ge=512, le=8192)] = 8192
    cuotas: PresupuestoInferencia = PresupuestoInferencia()
    tiempo_activo_ms: Annotated[int, Field(ge=1, le=180_000)] = 180_000
    razonamiento: bool = False
    temperatura: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] = 0.0
    hilos: Annotated[int, Field(ge=1, le=4)] = 1
    dispositivo: Literal["cpu"] = "cpu"
    gpu: Annotated[int, Field(ge=0, le=0)] = 0
    proyector: Sha256 | None = None

    @field_validator("capacidades")
    @classmethod
    def capacidades_compatibles(cls, valor):
        if "completion" not in valor or len(valor) != len(set(valor)):
            raise ValueError("El contrato requiere capacidad de chat sin capacidades duplicadas")
        return tuple(sorted(valor))

    @model_validator(mode="after")
    def opciones_compatibles(self):
        modelo, _, tag = self.etiqueta.partition(":")
        if modelo != self.modelo or not tag:
            raise ValueError("Se requiere una etiqueta explícita de un modelo local")
        for etapa in ("diagnostico", "correccion", "revisor"):
            _, entrada, salida = self.cuotas.cuota(etapa)
            if entrada + salida > self.ventana:
                raise ValueError("La entrada y salida exceden la ventana del modelo")
        if self.razonamiento or self.cuotas.entrada_total > 27_200 or self.cuotas.salida_total > 864:
            raise ValueError("La configuración excede las guardas de inferencia del laboratorio")
        return self

    @property
    def huella(self) -> str:
        return huella(self.model_dump(mode="json"))

    @property
    def referencia_ollama(self) -> str:
        return f"sha256-{self.digest}"


CONTROL_HISTORICO = ConfiguracionModeloLocal(
    modelo="qwen3.5", etiqueta=MODELO, revision="e1-qwen3.5-2b-q8_0", digest=DIGEST,
    version_runtime=VERSION, cuantizacion="Q8_0",
    proyector="5ddf560e34046fd958b2576324f2a9b57d70f297afe6526958d60a23f3bfc20b",
)


CONTROL_COMPACTO = ConfiguracionModeloLocal.model_validate(CONTROL_HISTORICO.model_dump() | {
    "ventana": VENTANA_OPERATIVA,
    "cuotas": CONTROL_HISTORICO.cuotas.model_dump() | {"entrada_por_llamada": 3600},
})


def cargar_configuracion(selector: str = "historico") -> ConfiguracionModeloLocal:
    if selector == "historico":
        return CONTROL_HISTORICO
    if selector == "historico-compacto":
        return CONTROL_COMPACTO
    with Path(selector).open("rb") as archivo:
        datos = archivo.read(16_385)
    if len(datos) > 16_384:
        raise ValueError("Configuración de modelo demasiado grande")
    json.loads(datos, object_pairs_hook=objeto_sin_duplicados)
    return ConfiguracionModeloLocal.model_validate_json(datos)
