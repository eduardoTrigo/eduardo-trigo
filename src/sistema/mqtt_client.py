"""Cliente MQTT para la comunicación con la planta PIA-3."""

import logging
import os
import threading
from collections.abc import Callable
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

from planta_contrato import EstadoSistema, NotaRecorrida, RespuestaOperador, Topicos
from pydantic import ValidationError
from sistema.estado_operativo import LeerEstadoOperativo, estado_sin_sondeo
from sistema.nota_router import recibir_nota_mqtt

logger = logging.getLogger(__name__)

INTERVALO_HEARTBEAT = 30
PREFIJO_SENSORES = Topicos.SENSORES.split("{", 1)[0]


def _confirmar_recepcion(cliente, mensaje, aceptado, redelivery=None):
    if aceptado:
        if getattr(mensaje, "qos", 0) == 1:
            cliente.ack(mensaje.mid, mensaje.qos)
    elif getattr(mensaje, "qos", 0) == 1:
        # El broker conserva el mensaje sin acuse en la sesión persistente.
        cliente.disconnect()
        if redelivery is not None:
            redelivery.set()


def cliente_cierres(identidad: str, ingresar: Callable[[bytes], bool] | None) -> mqtt.Client:
    """Sesión persistente dedicada, con PUBACK después de confirmar SQLite."""
    cliente = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id=identidad,
                          clean_session=False, manual_ack=True)
    cliente.conectado = threading.Event()

    def conectar(client, _userdata, _flags, reason_code, _properties):
        if reason_code == 0 and (ingresar is None or client.subscribe(Topicos.CIERRES, qos=1)[0] == mqtt.MQTT_ERR_SUCCESS):
            client.conectado.set()
        else:
            client.disconnect()

    def desconectar(_client, _userdata, _flags, _reason_code, _properties):
        cliente.conectado.clear()

    def recibir(client, _userdata, mensaje):
        _confirmar_recepcion(client, mensaje, mensaje.topic != Topicos.CIERRES or ingresar(mensaje.payload))

    cliente.on_connect = conectar
    cliente.on_disconnect = desconectar
    if ingresar is not None:
        cliente.on_message = recibir
    return cliente


def conectar_mqtt(
    encolar_nota: Callable[[NotaRecorrida], bool] | None = None,
    *,
    encolar_respuesta: Callable[[RespuestaOperador], bool] | None = None,
    encolar_sensor: Callable[[str, bytes], bool] | None = None,
    discontinuidad_sensores: Callable[[], None] | None = None,
) -> mqtt.Client:
    """Configura y conecta el cliente MQTT al broker de PIA-3."""

    host = os.getenv("MQTT_HOST", "localhost")
    puerto = int(os.getenv("MQTT_PORT", "1883"))

    sesion = os.getenv("PIA3_MQTT_SESION")
    identidad = sesion or os.getenv("SISTEMA_NOMBRE", "Eduardo-Trigo")
    cliente = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=os.getenv("PIA3_MQTT_INGRESO_ID", f"pia3-ingreso-{identidad}"),
        clean_session=False, manual_ack=True,
    )

    # Señal que indica si el broker confirmó la conexión.
    cliente.conectado = threading.Event()
    cliente.redelivery = threading.Event()

    def on_connect(client, userdata, flags, reason_code, properties):
        """Se ejecuta cuando el broker responde a la conexión."""

        if reason_code == 0:
            logger.info(
                "Conectado al broker MQTT: %s:%s",
                host,
                puerto,
            )

            # Suscribirse nuevamente después de una reconexión.
            resultado, _ = client.subscribe(Topicos.RECORRIDAS, qos=1)

            if resultado == mqtt.MQTT_ERR_SUCCESS:
                logger.info(
                    "Suscripto a %s",
                    Topicos.RECORRIDAS,
                )
            else:
                logger.error(
                    "Error al suscribirse: %s",
                    resultado,
                )

            if encolar_respuesta is not None:
                resultado_respuestas, _ = client.subscribe(Topicos.RESPUESTAS, qos=1)
                if resultado_respuestas != mqtt.MQTT_ERR_SUCCESS:
                    logger.error("Error al suscribirse a %s: %s", Topicos.RESPUESTAS, resultado_respuestas)

            if encolar_sensor is not None:
                for topico, qos in ((f"{PREFIJO_SENSORES}#", 0), (Topicos.ENERGIA, 1)):
                    resultado, _ = client.subscribe(topico, qos=qos)
                    if resultado != mqtt.MQTT_ERR_SUCCESS:
                        logger.error("Error al suscribirse a %s: %s", topico, resultado)

            client.conectado.set()

        else:
            client.conectado.clear()
            logger.error(
                "Conexión MQTT rechazada: %s",
                reason_code,
            )

    def on_disconnect(
        client, userdata, disconnect_flags, reason_code, properties
    ):
        """Registra la pérdida de conexión con el broker."""

        client.conectado.clear()
        if discontinuidad_sensores is not None:
            discontinuidad_sensores()

        logger.warning(
            "MQTT desconectado: %s",
            reason_code,
        )

    
    def on_message(client, userdata, mensaje):
        """Recibe los mensajes MQTT de la planta."""

        if encolar_sensor is not None and (
            mensaje.topic.startswith(PREFIJO_SENSORES) or mensaje.topic == Topicos.ENERGIA
        ):
            encolar_sensor(mensaje.topic, mensaje.payload)
            _confirmar_recepcion(client, mensaje, True)
            return

        if mensaje.topic == Topicos.RESPUESTAS and encolar_respuesta is not None:
            try:
                respuesta = RespuestaOperador.model_validate_json(mensaje.payload, strict=True)
            except ValidationError:
                logger.warning("Mensaje MQTT inválido en %s", Topicos.RESPUESTAS)
                _confirmar_recepcion(client, mensaje, True)
                return
            try:
                aceptada = encolar_respuesta(respuesta)
            except Exception:
                logger.exception("Error al persistir la respuesta %s", respuesta.id)
                aceptada = False
            _confirmar_recepcion(client, mensaje, aceptada, cliente.redelivery)
            return

        if encolar_nota is not None and mensaje.topic == Topicos.RECORRIDAS:
            aceptada = recibir_nota_mqtt(
                topico=mensaje.topic,
                payload=mensaje.payload,
                encolar=encolar_nota,
                descartar_invalidas=True,
            )
            _confirmar_recepcion(client, mensaje, aceptada, cliente.redelivery)
            return

        # Comportamiento anterior, cuando no hay worker.
        contenido = mensaje.payload.decode(
            "utf-8",
            errors="replace",
        )

        logger.info(
            "Mensaje recibido | Tópico: %s | Contenido: %s",
            mensaje.topic,
            contenido,
        )
        _confirmar_recepcion(client, mensaje, True)


    cliente.on_connect = on_connect
    cliente.on_disconnect = on_disconnect
    cliente.on_message = on_message

    # Configuración de reconexiones automáticas.
    cliente.reconnect_delay_set(
        min_delay=1,
        max_delay=30,
    )

    cliente.connect(host, puerto, keepalive=60)

    return cliente


def retomar_ingreso(cliente: mqtt.Client) -> None:
    """Restablece la sesión después de una desconexión solicitada por el ingreso."""
    if not cliente.redelivery.is_set():
        return
    cliente.loop_stop()
    cliente.redelivery.clear()
    try:
        if cliente.reconnect() == mqtt.MQTT_ERR_SUCCESS and cliente.loop_start() == mqtt.MQTT_ERR_SUCCESS:
            return
    except OSError:
        logger.warning("Broker MQTT de ingreso no disponible")
    cliente.redelivery.set()


def publicar_estado(cliente: mqtt.Client, leer_estado: LeerEstadoOperativo = estado_sin_sondeo) -> None:
    """Publica el latido utilizando el contrato oficial de Novit."""

    if not cliente.conectado.is_set():
        logger.warning(
            "Heartbeat omitido: MQTT no está conectado"
        )
        return

    enlace_ok, pendientes = leer_estado()
    if pendientes is None:
        logger.warning("Heartbeat omitido: pendientes externos desconocidos")
        return

    estado = EstadoSistema(
        ts=datetime.now(timezone.utc),
        sistema=os.getenv("SISTEMA_NOMBRE", "Eduardo-Trigo"),
        enlace_ok=enlace_ok,
        pendientes_sincronizar=pendientes,
    )

    resultado = cliente.publish(
        topic=Topicos.ESTADO,
        payload=estado.model_dump_json(),
        qos=1,
    )

    if resultado.rc == mqtt.MQTT_ERR_SUCCESS:
        logger.info(
            "Heartbeat solicitado en %s",
            Topicos.ESTADO,
        )
    else:
        logger.error(
            "Error al publicar heartbeat: %s",
            resultado.rc,
        )


def ejecutar_heartbeat(
    cliente: mqtt.Client, detener: threading.Event, leer_estado: LeerEstadoOperativo = estado_sin_sondeo,
) -> None:
    """Publica cada 30 segundos mientras el agente está activo."""
    while not detener.is_set():
        if not cliente.conectado.wait(timeout=1.0):
            continue
        if detener.is_set():
            break
        try:
            publicar_estado(cliente, leer_estado)
        except Exception:
            logger.exception("Error publicando heartbeat")
        detener.wait(INTERVALO_HEARTBEAT)
