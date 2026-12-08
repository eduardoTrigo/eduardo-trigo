
"""Pruebas unitarias del cliente MQTT de PIA-3."""

import threading
from unittest.mock import MagicMock

import paho.mqtt.client as mqtt

from planta_contrato import EstadoSistema, Topicos
from sistema.mqtt_client import publicar_estado


def test_publicar_heartbeat_conexion_activa(monkeypatch):
    """Verifica que se publique un EstadoSistema válido."""

    cliente = MagicMock()
    cliente.conectado = threading.Event()
    cliente.conectado.set()

    cliente.publish.return_value.rc = mqtt.MQTT_ERR_SUCCESS

    monkeypatch.setenv("SISTEMA_NOMBRE", "PIA3-test")
    publicar_estado(cliente, lambda: (False, 3))

    # Comprobar que se llamó exactamente una vez.
    cliente.publish.assert_called_once()

    argumentos = cliente.publish.call_args.kwargs

    # Comprobar el tópico oficial.
    assert argumentos["topic"] == Topicos.ESTADO

    # Validar el JSON enviado contra Pydantic.
    estado = EstadoSistema.model_validate_json(
        argumentos["payload"], strict=True,
    )

    assert estado.sistema == "PIA3-test"
    assert estado.enlace_ok is False
    assert estado.pendientes_sincronizar == 3
    assert estado.ts.utcoffset().total_seconds() == 0

    # Novit exige calidad de servicio QoS 1.
    assert argumentos["qos"] == 1


def test_no_publicar_sin_conexion():
    """No debe publicar si MQTT está desconectado."""

    cliente = MagicMock()
    cliente.conectado = threading.Event()

    publicar_estado(cliente)

    cliente.publish.assert_not_called()


def test_heartbeat_omite_pendientes_desconocidos_y_retoma_publicacion(caplog):
    cliente = MagicMock()
    cliente.conectado = threading.Event()
    cliente.conectado.set()
    cliente.publish.return_value.rc = mqtt.MQTT_ERR_SUCCESS

    publicar_estado(cliente, lambda: (True, None))
    cliente.publish.assert_not_called()
    assert "pendientes externos desconocidos" in caplog.text

    publicar_estado(cliente, lambda: (True, 0))
    estado = EstadoSistema.model_validate_json(cliente.publish.call_args.kwargs["payload"], strict=True)
    assert estado.enlace_ok and estado.pendientes_sincronizar == 0


def test_mqtt_entrega_nota_al_router(monkeypatch):
    """El callback MQTT entrega una nota válida al router."""

    from unittest.mock import MagicMock

    from sistema.mqtt_client import conectar_mqtt
    from test_security_messages import crear_nota
    import sistema.mqtt_client as modulo_mqtt

    cliente = MagicMock()

    # No establecer conexiones reales en esta prueba.
    monkeypatch.setattr(
        modulo_mqtt.mqtt,
        "Client",
        MagicMock(return_value=cliente),
    )

    encolar = MagicMock(side_effect=[False, True])

    conectar_mqtt(encolar_nota=encolar)

    mensaje = MagicMock()
    mensaje.topic = Topicos.RECORRIDAS
    mensaje.qos = 1
    mensaje.mid = 17
    mensaje.payload = (
        crear_nota().model_dump_json().encode("utf-8")
    )

    cliente.on_message(cliente, None, mensaje)
    cliente.ack.assert_not_called()
    cliente.disconnect.assert_called_once()
    assert cliente.redelivery.is_set()

    from sistema.mqtt_client import retomar_ingreso

    cliente.reconnect.return_value = mqtt.MQTT_ERR_SUCCESS
    cliente.loop_start.return_value = mqtt.MQTT_ERR_SUCCESS
    retomar_ingreso(cliente)
    cliente.reconnect.assert_called_once()
    assert not cliente.redelivery.is_set()
    cliente.on_message(cliente, None, mensaje)
    cliente.ack.assert_called_once_with(17, 1)

    nota = encolar.call_args.args[0]

    assert nota.id == "NOTA-00001"


def test_mqtt_respuestas_estrictas_y_resuscripcion(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import call

    from planta_contrato import RespuestaOperador
    from sistema.mqtt_client import conectar_mqtt
    from test_security_messages import crear_nota

    cliente = MagicMock()
    cliente.subscribe.return_value = (mqtt.MQTT_ERR_SUCCESS, 1)
    monkeypatch.setattr(mqtt, "Client", MagicMock(return_value=cliente))
    guardar_respuesta = MagicMock(return_value=True)
    guardar_nota = MagicMock(return_value=True)
    conectar_mqtt(encolar_nota=guardar_nota, encolar_respuesta=guardar_respuesta)

    cliente.on_connect(cliente, None, None, 0, None)
    cliente.on_disconnect(cliente, None, None, 0, None)
    assert not cliente.conectado.is_set()
    cliente.on_connect(cliente, None, None, 0, None)
    assert cliente.subscribe.call_args_list == [
        call(Topicos.RECORRIDAS, qos=1), call(Topicos.RESPUESTAS, qos=1),
    ] * 2

    nota = crear_nota()
    r = RespuestaOperador(id="R1", ts=nota.ts, mensaje_id="PARTE-NOTA-00001-1",
                          operador=nota.operador, texto="Sí, confirmo.", audio_url=None)
    for payload in (b"no-json", r.model_copy(update={"texto": 1}).model_dump_json(
        warnings=False).encode(), r.model_dump_json().replace('"id":', '"extra":0,"id":').encode()):
        cliente.on_message(cliente, None, SimpleNamespace(topic=Topicos.RESPUESTAS, payload=payload))
    guardar_respuesta.assert_not_called()
    cliente.on_message(cliente, None, SimpleNamespace(topic=Topicos.RESPUESTAS,
                                                      payload=r.model_dump_json().encode()))
    guardar_respuesta.assert_called_once_with(r)
    guardar_nota.assert_not_called()


def test_puerta_e2_respeta_rutas_y_qos_sin_suscribir_cierres(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import call

    from sistema.mqtt_client import conectar_mqtt
    from test_security_messages import crear_nota

    cliente = MagicMock()
    cliente.subscribe.return_value = (mqtt.MQTT_ERR_SUCCESS, 1)
    monkeypatch.setattr(mqtt, "Client", MagicMock(return_value=cliente))
    nota, respuesta, sensor = MagicMock(), MagicMock(), MagicMock()
    conectar_mqtt(encolar_nota=nota, encolar_respuesta=respuesta, encolar_sensor=sensor)
    cliente.on_connect(cliente, None, None, 0, None)
    assert cliente.subscribe.call_args_list == [call(Topicos.RECORRIDAS, qos=1), call(Topicos.RESPUESTAS, qos=1),
                                               call("planta/sensores/#", qos=0), call(Topicos.ENERGIA, qos=1)]
    for topico in ("planta/desconocido", "planta/cierres"):
        cliente.on_message(cliente, None, SimpleNamespace(topic=topico, payload=crear_nota().model_dump_json().encode()))
    cliente.on_message(cliente, None, SimpleNamespace(topic=Topicos.RECORRIDAS, payload=b"{}"))
    nota.assert_not_called()
    respuesta.assert_not_called()
    for topico in ("planta/sensores/B-101/presion_descarga", Topicos.ENERGIA):
        cliente.on_message(cliente, None, SimpleNamespace(topic=topico, payload=b"{}"))
    assert sensor.call_args_list == [call("planta/sensores/B-101/presion_descarga", b"{}"), call(Topicos.ENERGIA, b"{}")]
