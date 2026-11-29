"""Punto de entrada de PIA-3."""

import logging
import signal
import threading

from sistema.estado_operativo import MonitorEstadoOperativo
from sistema.mqtt_client import conectar_mqtt, ejecutar_heartbeat


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    logger = logging.getLogger(__name__)
    logger.info("Iniciando sistema PIA-3...")

    cliente = conectar_mqtt()
    monitor = MonitorEstadoOperativo.desde_entorno()
    detener = threading.Event()
    hilo = threading.Thread(
        target=ejecutar_heartbeat, args=(cliente, detener, monitor.leer),
        daemon=True, name="pia3-heartbeat",
    )

    try:
        monitor.iniciar()
        hilo.start()
        cliente.loop_forever()

    except KeyboardInterrupt:
        logger.info("Deteniendo sistema PIA-3...")

    finally:
        detener.set()
        if not monitor.detener():
            logger.error("Monitor de estado operativo sigue activo")
        if hilo.ident is not None:
            hilo.join(timeout=5)
            if hilo.is_alive():
                logger.error("Hilo de heartbeat sigue activo")
        cliente.disconnect()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    main()
