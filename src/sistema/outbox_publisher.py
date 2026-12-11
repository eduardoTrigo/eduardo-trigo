
"""Publicación MQTT de mensajes almacenados en la outbox."""

import json
import logging

import paho.mqtt.client as mqtt
from planta_contrato import Topicos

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

    mensaje = outbox.reclamar(con_intentos=True)

    if mensaje is None:
        return False

    identificador = mensaje["id"]
    inicio = marca()
    envio = acuse = confirmacion = None
    motivo = "error"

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
        motivo = type(error).__name__
        logger.warning("Fallo al publicar %s (%s)", identificador, motivo)

        try:
            outbox.fallar(identificador, motivo)
        except Exception as error_outbox:
            logger.warning("No se pudo registrar el fallo de %s (%s)", identificador, type(error_outbox).__name__)

        return False
    finally:
        notas = _notas_del_mensaje(mensaje.get("payload"))
        nota_id = notas[0] if len(notas) == 1 else None
        identidad = {"mensaje_id": identificador, "notas_relacionadas": notas if len(notas) > 1 else None}
        if mensaje["topico"] == Topicos.EVENTOS:
            identidad["evento_id"] = identificador
        intentos = mensaje.get("intentos")
        registrar(nota_id, "publicacion_mqtt", inicio=inicio, fin=envio,
                  resultado="ok" if envio else motivo, reintento=intentos > 0 if intentos is not None else None,
                  **identidad)
        if envio:
            registrar(nota_id, "puback_mqtt", inicio=inicio, fin=acuse,
                      resultado="ok" if acuse else motivo, **identidad)
        if acuse:
            registrar(nota_id, "confirmacion_outbox", inicio=acuse, fin=confirmacion,
                      resultado="ok" if confirmacion else motivo, **identidad)
