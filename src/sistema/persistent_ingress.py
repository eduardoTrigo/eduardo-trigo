
"""Entrada persistente de notas MQTT para PIA-3."""

import logging
from collections.abc import Callable

from planta_contrato import NotaRecorrida

from sistema.note_latency import marca, registrar
from sistema.note_store import AlmacenNotas

logger = logging.getLogger(__name__)


def crear_entrada_persistente(
    almacen: AlmacenNotas,
) -> Callable[[NotaRecorrida], bool]:
    """Crea un callback que guarda notas en SQLite."""

    def recibir_nota(nota: NotaRecorrida) -> bool:
        inicio = marca()
        try:
            nueva = almacen.guardar(nota, timeout=2.0)

            if nueva:
                registrar(nota.id, "ingreso_durable", inicio=inicio)
                logger.info(
                    "Nota %s guardada en SQLite",
                    nota.id,
                )
            else:
                logger.info(
                    "Nota %s ya registrada; duplicado ignorado",
                    nota.id,
                )

            # Una nota duplicada ya se encuentra almacenada.
            # Por eso también se considera aceptada.
            return True

        except Exception as error:
            motivo = type(error).__name__
            logger.warning("No se pudo persistir la nota %s (%s)", nota.id, motivo)
            registrar(nota.id, "ingreso_durable", inicio=inicio, resultado=motivo)
            return False

    return recibir_nota
