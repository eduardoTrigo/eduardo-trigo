
"""Sistema integrado de seguridad PIA-3.

MQTT -> SQLite -> Worker -> STT -> Detector -> Outbox.

Incluye heartbeat periodico y detencion controlada.
Las alertas se publican solamente cuando
PIA3_ENABLE_OUTBOX=1.
"""

import logging
import os
import sqlite3
import signal
import sys
import threading
from functools import partial
from pathlib import Path

from sistema.auditoria import diario_desde_entorno
from sistema.b1_event_store import AlmacenEventosB1
from sistema.b1_event_worker import WorkerEventosB1
from sistema.b1_evidence import EnriquecedorB1
from sistema.estado_operativo import MonitorEstadoOperativo
from sistema.mqtt_client import conectar_mqtt, ejecutar_heartbeat, retomar_ingreso
from sistema.mqtt_session import sesion_durable
from sistema.note_latency import marca, registrar
from sistema.note_store import AlmacenNotas
from sistema.security_outbox import OutboxSeguridad
from sistema.persistent_ingress import crear_entrada_persistente
from sistema.persistent_worker import WorkerPersistente
from sistema.security_persistent_processor import (
    crear_procesador_persistente,
)
from sistema.outbox_worker import WorkerOutbox
from sistema.part_classification_store import AlmacenClasificacionB1
from sistema.part_classification_worker import WorkerClasificacionB1
from sistema.part_context import ClientePlanta
from sistema.part_memory import RepositorioMemoriaPostgres, WorkerMemoria
from sistema.part_memory_store import AlmacenMemoriaLocal
from sistema.part_store import AlmacenPartes
from sistema.part_worker import WorkerPartes
from sistema.postgres import ConfiguracionPostgres
from sistema.sensor_store import AlmacenSensoresB1
from sistema.sensor_worker import WorkerSensoresB1
from sistema.sincronizacion import ColaExterna, Sincronizador
from sistema.transcription_service import TranscripcionPrioritaria
from sistema.whisper_adapter import WhisperLocal, ruta_modelo_operativo


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger(__name__)


def main():
    inicio_agente = marca()
    logger.info("Iniciando seguridad integrada PIA-3")
    ruta_modelo = ruta_modelo_operativo()

    ruta = Path(
        os.getenv(
            "PIA3_DB_PATH",
            "data_runtime/seguridad.sqlite3",
        )
    )

    publicar = (
        os.getenv("PIA3_ENABLE_OUTBOX", "0") == "1"
    )

    sesion = sesion_durable(ruta)
    if sesion is not None:
        os.environ["PIA3_MQTT_SESION"] = sesion
    almacen = AlmacenNotas(ruta)
    outbox = OutboxSeguridad(ruta)
    outbox_borradores = OutboxSeguridad(ruta, borradores=True)
    outbox_b1 = OutboxSeguridad(ruta, b1=True)
    planta = ClientePlanta(os.getenv("PLANTA_API_URL", "http://localhost:8100"))
    partes = AlmacenPartes(almacen, outbox_borradores)
    worker_memoria = None
    try:
        config_memoria = ConfiguracionPostgres.desde_entorno()
    except ValueError as error:
        logger.warning("Sin sincronización de memoria PostgreSQL: %s", error)
    else:
        worker_memoria = WorkerMemoria(AlmacenMemoriaLocal(ruta), RepositorioMemoriaPostgres(config_memoria))

    logger.info("Base SQLite: %s", ruta)
    logger.info("Notas pendientes: %s", almacen.pendientes())
    logger.info("Notas agotadas: %s", almacen.agotadas())
    logger.info("Alertas pendientes: %s", outbox.pendientes())
    logger.info("Alertas agotadas: %s", outbox.agotadas())
    logger.info("Publicaciones locales pendientes | tablet=%s | B1=%s",
                outbox_borradores.pendientes(), outbox_b1.pendientes())

    if publicar:
        logger.warning("Publicacion MQTT habilitada")
    else:
        logger.info("Modo seguro: publicaciones desactivadas")

    worker_b1 = WorkerClasificacionB1(
        AlmacenClasificacionB1(almacen.ruta), partial(planta.catalogo, requerir_sensores=True),
    )
    sensores = AlmacenSensoresB1(almacen.ruta, os.getenv("PIA3_SENSOR_EPOCH", "local"))
    worker_sensores = WorkerSensoresB1(sensores, planta)
    eventos_b1 = AlmacenEventosB1(outbox_b1)
    worker_eventos_b1 = WorkerEventosB1(eventos_b1, EnriquecedorB1(eventos_b1, planta))

    entrada = crear_entrada_persistente(almacen)

    def entrada_respuesta(respuesta):
        partes.guardar_respuesta(respuesta, timeout=2.0)
        return True  # Un duplicado ya está persistido. Los fallos de SQLite se propagan.

    cierres = None
    recibir_cierres = os.getenv("PIA3_CIERRES") == "1"
    if recibir_cierres or publicar and os.getenv("PIA3_PUBLICAR_ORDENES") == "1":
        try:
            from sistema.ordenes.cierre_runtime import RuntimeCierres

            cierres = RuntimeCierres(almacen.ruta.with_name("cierres.sqlite3"), ruta_modelo,
                                     publicar=publicar, recibir=recibir_cierres)
        except (ImportError, OSError, sqlite3.Error, ValueError):
            logger.exception("Ingreso de cierres indisponible")

    cliente = None
    worker_outbox = None
    worker_borradores = None
    worker_publicacion_b1 = None
    hilo_heartbeat = None
    destino_externo = os.getenv("PIA3_SYNC_DESTINO")
    worker_sync = None
    if destino_externo:
        cola_externa = ColaExterna(ruta)
        try:
            worker_sync = Sincronizador(cola_externa, os.getenv("HTTP_PROXY", ""), destino_externo)
        except ValueError:
            logger.error("Sincronización externa: proxy o destino inválido")
        monitor = MonitorEstadoOperativo(
            worker_sync.sonda.consultar if worker_sync is not None else None,
            fuentes=(cola_externa.pendientes,),
        )
    else:
        monitor = MonitorEstadoOperativo.desde_entorno()

    detener_heartbeat = threading.Event()
    detener_sistema = threading.Event()

    mqtt_iniciado = False
    notas_iniciadas = False
    worker_partes = None
    worker_notas = None

    try:
        cliente = conectar_mqtt(
            encolar_nota=entrada,
            encolar_respuesta=entrada_respuesta,
            encolar_sensor=worker_sensores.encolar,
            discontinuidad_sensores=worker_sensores.marcar_discontinuidad,
        )

        cliente.loop_start()
        mqtt_iniciado = True
        if cierres is not None:
            cierres.iniciar()

        if worker_sync is not None:
            worker_sync.iniciar()
        monitor.iniciar()
        hilo_heartbeat = threading.Thread(
            target=ejecutar_heartbeat,
            args=(cliente, detener_heartbeat, monitor.leer),
            name="pia3-heartbeat",
            daemon=True,
        )
        hilo_heartbeat.start()

        # El ingreso durable y sensores no dependen del tiempo de carga del STT.
        worker_sensores.iniciar()

        logger.info("Cargando motor Whisper desde %s", ruta_modelo)
        logging.getLogger("sistema.whisper_adapter").setLevel(logging.WARNING)
        inicio_whisper = marca()
        identidad_stt = {"modelo": "whisper", "revision_modelo": ruta_modelo.name}
        try:
            whisper = WhisperLocal(modelo=str(ruta_modelo), solo_local=True)
        except Exception as error:
            registrar(None, "carga_whisper", inicio=inicio_whisper, resultado=type(error).__name__, **identidad_stt)
            raise
        registrar(None, "carga_whisper", inicio=inicio_whisper, **identidad_stt)
        motor = TranscripcionPrioritaria(whisper, almacen.hay_seguridad_lista, identidad_auditoria=identidad_stt)
        logger.info("Motor Whisper disponible (%s)", ruta_modelo.name)
        planta_partes = ClientePlanta(planta.url)
        modelo = None
        solo_residual = os.getenv("PIA3_LLM_PARTES_RESIDUAL") == "1"
        if solo_residual or os.getenv("PIA3_LLM_EXPERIMENTAL") == "1":
            try:
                from sistema.part_ollama import proveedor_experimental
            except ImportError:
                logger.warning("Adaptador Ollama experimental no disponible")
            else:
                modelo = proveedor_experimental()
        worker_partes = WorkerPartes(
            partes, planta_partes.catalogo, historial=planta_partes.historial, fuentes_con_timeout=True,
            transcribir_respuesta=motor.transcribir_respuesta, hay_seguridad=almacen.hay_seguridad_lista,
            foto=planta_partes.foto_parte, modelo=modelo, solo_residual=solo_residual,
        )
        procesador = crear_procesador_persistente(
            almacen=almacen,
            motor=motor,
        )

        worker_notas = WorkerPersistente(
            almacen=almacen,
            procesar=procesador,
            intervalo=0.5,
            espera_error=2.0,
            finalizacion_transaccional=True,
        )

        worker_notas.iniciar()
        notas_iniciadas = True

        if publicar:
            worker_outbox = WorkerOutbox(
                outbox=outbox,
                cliente=cliente,
                intervalo=0.5,
                espera_error=3.0,
            )
            worker_outbox.iniciar()
            worker_borradores = WorkerOutbox(outbox=outbox_borradores, cliente=cliente)
            worker_borradores.iniciar()

        worker_partes.iniciar()
        if worker_memoria is not None:
            worker_memoria.iniciar()
        worker_b1.iniciar()
        worker_eventos_b1.iniciar()
        if publicar:
            worker_publicacion_b1 = WorkerOutbox(outbox=outbox_b1, cliente=cliente)
            worker_publicacion_b1.iniciar()

        logger.info("Sistema integrado iniciado")
        registrar(None, "arranque_agente", inicio=inicio_agente)

        while not detener_sistema.wait(0.5):
            retomar_ingreso(cliente)

    except KeyboardInterrupt:
        logger.info("Detencion solicitada")

    except Exception:
        logger.exception("Fallo en sistema integrado")
        raise

    finally:
        detener_sistema.set()
        detener_heartbeat.set()
        if cierres is not None:
            cierres.detener()
        if not monitor.detener():
            logger.error("Monitor de estado operativo sigue activo")
        if hilo_heartbeat is not None and hilo_heartbeat.ident is not None:
            hilo_heartbeat.join(timeout=5)
            if hilo_heartbeat.is_alive():
                logger.error("Hilo de heartbeat sigue activo")

        if worker_partes is not None and not worker_partes.detener():
            logger.error("Worker de partes sigue activo")

        if worker_memoria is not None and not worker_memoria.detener():
            logger.error("Worker de memoria sigue activo")

        if not worker_b1.detener():
            logger.error("Worker de clasificación B1 sigue activo")

        if not worker_sensores.detener():
            logger.error("Worker de sensores B1 sigue activo")

        if not worker_eventos_b1.detener():
            logger.error("Worker de eventos B1 sigue activo")

        if worker_publicacion_b1 is not None and not worker_publicacion_b1.detener():
            logger.error("Publicador B1 sigue activo")

        if worker_borradores is not None and not worker_borradores.detener():
            logger.error("Publicador de borradores sigue activo")

        # Detener publicaciones de seguridad.
        if worker_outbox is not None:
            if not worker_outbox.detener(timeout=10):
                logger.error("Worker outbox sigue activo")

        # Detener worker de notas.
        if notas_iniciadas:
            if not worker_notas.detener(timeout=30):
                logger.error("Worker de notas sigue activo")

        if worker_sync is not None and not worker_sync.detener():
            logger.error("Worker de sincronización externa sigue activo")

        # Desconectar MQTT despues de detener workers.
        if cliente is not None:
            cliente.disconnect()

            if mqtt_iniciado:
                cliente.loop_stop()

        logger.info(
            "Notas pendientes: %s",
            almacen.pendientes(),
        )
        logger.info(
            "Notas agotadas: %s",
            almacen.agotadas(),
        )
        logger.info(
            "Alertas pendientes: %s",
            outbox.pendientes(),
        )
        logger.info(
            "Alertas agotadas: %s",
            outbox.agotadas(),
        )

        logger.info("Sistema integrado detenido")


def ejecutar(argumentos: list[str]) -> None:
    if argumentos and argumentos[0] == "--laboratorio-ordenes":
        from sistema.ordenes.laboratorio import cli

        cli(argumentos[1:])
        return
    if argumentos:
        raise SystemExit("Modo de ejecución desconocido")
    main()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with diario_desde_entorno():
        ejecutar(sys.argv[1:])
