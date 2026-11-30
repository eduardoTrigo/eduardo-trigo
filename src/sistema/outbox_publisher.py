
"""Publicación MQTT de mensajes almacenados en la outbox."""

import json
import logging

import paho.mqtt.client as mqtt

from sistema.note_latency import marca, registrar
from sistema.security_outbox import OutboxSeguridad

logger = logging.getLogger(__name__)


def _notas_del_mensaje(payload):
    if not isinstance(payload, (str, bytes)) or len(payload) > 262_144:
        return ()
    try:
        mensaje = json.loads(payload)
    except (ValueError, TypeError, RecursionError):
        return ()
    notas = mensaje.get("nota_ids") if isinstance(mensaje, dict) else None
    return tuple(dict.fromkeys(n for n in notas if isinstance(n, str))) if isinstance(notas, list) else ()


def publicar_siguiente(
    outbox: OutboxSeguridad,
    cliente: mqtt.Client,
    timeout: float = 5.0,
) -> bool:
    """Intenta publicar un mensaje pendiente con QoS 1.

    Devuelve True solamente cuando MQTT confirma
    la publicación y SQLite registra su finalización.
    """

    if not cliente.conectado.is_set():
        logger.warning("MQTT desconectado; envío pospuesto")
        return False

    mensaje = outbox.reclamar()

    if mensaje is None:
        return False

    identificador = mensaje["id"]
    inicio = marca()
    envio = acuse = confirmacion = None

    try:
        resultado = cliente.publish(
            topic=mensaje["topico"],
            payload=mensaje["payload"],
            qos=1,
        )

        if resultado.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(
                f"MQTT rechazó publicación: {resultado.rc}"
            )
        envio = marca()

        # Esperar acuse de publicación QoS 1.
        resultado.wait_for_publish(timeout=timeout)

        if not resultado.is_published():
            raise TimeoutError(
                f"Sin confirmación MQTT: {identificador}"
            )
        acuse = marca()

        if not outbox.confirmar(identificador):
            raise RuntimeError(
                f"No se pudo confirmar en SQLite: {identificador}"
            )
        confirmacion = marca()

        logger.info(
            "Publicación confirmada | ID: %s | Tópico: %s",
            identificador,
            mensaje["topico"],
        )

        return True

    except Exception as error:
        logger.exception(
            "Fallo al publicar %s",
            identificador,
        )

        try:
            outbox.fallar(identificador, str(error))
        except Exception:
            logger.exception(
                "No se pudo registrar el fallo de %s",
                identificador,
            )

        return False
    finally:
        for nota_id in _notas_del_mensaje(mensaje.get("payload")):
            registrar(nota_id, "publicacion_mqtt", inicio=inicio, fin=envio,
                      resultado="ok" if envio else "error", mensaje_id=identificador)
            registrar(nota_id, "puback_mqtt", inicio=inicio, fin=acuse,
                      resultado="ok" if acuse else "sin_acuse", mensaje_id=identificador)
            if acuse:
                registrar(nota_id, "confirmacion_outbox", inicio=acuse, fin=confirmacion,
                          resultado="ok" if confirmacion else "error", mensaje_id=identificador)

