
"""Adaptador experimental de STT local para PIA-3.

Motor: faster-whisper.
Autorización oficial de Novit: no confirmada.
"""

import io
import logging
import os
from pathlib import Path
from time import monotonic

from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)
_PLAZO_RESPUESTA = 5.0
_TOKENS_RESPUESTA = 48
VOCABULARIO_RECORRIDA = (
    "Manómetro, bombeo, caudal, descarga, succión, diferencial, empaquetadura, rodamiento, "
    "válvula, presión, agua, gas, humo, fuego, lesión, operador, grados, psi, bar, kilogramos."
)
VOCABULARIO_CIERRE = (
    "vibraciones, colector, sellos de cárter, rodamientos, empaquetadura, válvulas, correas, "
    "cartuchos, repuestos, prueba, horas, kilogramos"
)
_DIRECTORIOS_STT = {"small": "small-536b066", "base": "base-ebe41f7"}


def ruta_modelo_operativo(raiz: Path = Path("/modelos-stt")) -> Path:
    """Selecciona un solo artefacto preparado en el montaje de STT."""
    nombre = os.getenv("PIA3_STT_MODELO", "small")
    if nombre not in _DIRECTORIOS_STT:
        raise ValueError(f"PIA3_STT_MODELO inválido: {nombre!r}. Seleccione small o base.")
    return raiz / _DIRECTORIOS_STT[nombre]


class WhisperLocal:
    """Motor de transcripción ejecutado en CPU."""

    def __init__(self, modelo: str = "base", *, solo_local: bool = False, hilos: int = 4):
        if solo_local:
            ruta = Path(modelo)
            requeridos = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
            faltantes = [nombre for nombre in requeridos if not (ruta / nombre).is_file()]
            if faltantes:
                raise FileNotFoundError(
                    f"Modelo STT local incompleto en {ruta}. Faltan {', '.join(faltantes)}. "
                    "Prepare los pesos antes de iniciar el agente."
                )
        logger.info("Cargando modelo STT: %s", modelo)

        self.modelo = WhisperModel(
            modelo,
            device="cpu",
            compute_type="int8",
            cpu_threads=hilos,
            num_workers=1,
            local_files_only=solo_local,
        )

        logger.info("Modelo STT cargado")

    def transcribir(self, audio: bytes) -> str:
        """Transcribe audio WAV recibido en memoria."""

        archivo = io.BytesIO(audio)

        segmentos, _ = self.modelo.transcribe(
            archivo,
            language="es",
            beam_size=1,
            vad_filter=False,
            hotwords=VOCABULARIO_RECORRIDA,
        )

        texto = " ".join(
            segmento.text.strip()
            for segmento in segmentos
        ).strip()

        logger.info(
            "Transcripción completada: %s",
            texto,
        )

        return texto

    def transcribir_respuesta(self, audio: bytes) -> str:
        """Transcribe un WAV corto de tablet con generación acotada."""
        vence = monotonic() + _PLAZO_RESPUESTA
        segmentos, _ = self.modelo.transcribe(
            io.BytesIO(audio), language="es", beam_size=1, vad_filter=False,
            temperature=0.0, condition_on_previous_text=False, max_new_tokens=_TOKENS_RESPUESTA,
        )
        texto = []
        tokens = 0
        for segmento in segmentos:
            if monotonic() >= vence:
                break
            tokens += len(segmento.tokens)
            if tokens >= _TOKENS_RESPUESTA:
                raise ValueError("La transcripción de tablet alcanzó el límite de generación")
            texto.append(segmento.text.strip())
        if monotonic() >= vence:
            raise TimeoutError("Se agotó el plazo de transcripción de tablet")
        return " ".join(texto).strip()

    def transcribir_cierre(self, audio: bytes) -> str:
        segmentos, _ = self.modelo.transcribe(
            io.BytesIO(audio), language="es", beam_size=3, vad_filter=False,
            temperature=0.0, condition_on_previous_text=False, max_new_tokens=160, hotwords=VOCABULARIO_CIERRE,
        )
        return " ".join(s.text.strip() for s in segmentos).strip()
