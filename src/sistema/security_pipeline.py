
"""Flujo local de análisis de notas de voz PIA-3."""

from dataclasses import dataclass

from sistema.audio_service import descargar_audio
from sistema.note_latency import medir
from sistema.transcription_service import (
    MotorTranscripcion,
    transcribir_audio,
)
from sistema.security_detector import (
    CondicionInsegura,
    detectar_condiciones_inseguras,
)


@dataclass(frozen=True)
class ResultadoAnalisis:
    texto: str
    condiciones: list[CondicionInsegura]


def analizar_nota(
    audio_url: str,
    motor: MotorTranscripcion,
    *,
    nota_id: str | None = None,
) -> ResultadoAnalisis:
    """Descarga, transcribe y analiza una nota."""

    with medir(nota_id, "descarga_http"):
        audio = descargar_audio(audio_url)
    identidad = getattr(motor, "identidad_auditoria", None)
    with medir(nota_id, "stt", clase="inferencia", **(identidad if isinstance(identidad, dict) else {})):
        texto = transcribir_audio(audio, motor)

    with medir(nota_id, "detectar_seguridad", clase="determinista"):
        condiciones = detectar_condiciones_inseguras(texto)

    return ResultadoAnalisis(
        texto=texto,
        condiciones=condiciones,
    )
