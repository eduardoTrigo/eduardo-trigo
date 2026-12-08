
"""Recepción y validación de notas de recorrida PIA-3."""

import logging
from collections.abc import Callable

from pydantic import ValidationError
from planta_contrato import NotaRecorrida, Topicos

from sistema.note_latency import marca, registrar

logger = logging.getLogger(__name__)


def recibir_nota_mqtt(
    topico: str,
    payload: bytes,
    encolar: Callable[[NotaRecorrida], bool],
    *, descartar_invalidas: bool = False,
) -> bool:
    """Valida una nota MQTT y solicita su ingreso a la cola."""

    if topico != Topicos.RECORRIDAS:
        return False
    recepcion = marca()

    try:
        nota = NotaRecorrida.model_validate_json(payload)

    except (ValidationError, ValueError):
        logger.warning(
            "Mensaje MQTT inválido en %s",
            topico,
        )
        return descartar_invalidas

    registrar(nota.id, "recepcion_mqtt", fin=recepcion, ts_nota=nota.ts.isoformat())
    if not nota.audio_url and not nota.id.startswith("VIVO-"):
        logger.warning(
            "Nota %s sin audio: requiere tratamiento separado",
            nota.id,
        )
        return descartar_invalidas

    try:
        aceptada = encolar(nota)

    except Exception:
        logger.exception(
            "Error al encolar nota %s",
            nota.id,
        )
        return False

    if not aceptada:
        logger.error(
            "No se pudo encolar nota %s",
            nota.id,
        )
        return False

    logger.info(
        "Nota %s entregada a la cola",
        nota.id,
    )

    return True
