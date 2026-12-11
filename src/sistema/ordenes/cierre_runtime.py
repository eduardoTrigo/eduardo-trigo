"""Procesamiento y publicación de órdenes en hilos separados del carril de seguridad."""

import hashlib
import logging
import os
import sqlite3
from datetime import datetime, timezone
from functools import partial
from threading import Event, Thread
from time import monotonic

import httpx
from paho.mqtt.client import MQTT_ERR_NO_CONN, MQTT_ERR_SUCCESS
from planta_contrato import EstadoOrden
from psycopg import OperationalError
from pydantic import ValidationError

from sistema.audio_service import descargar_audio
from sistema.auditoria import correlacionar
from sistema.execution_budget import CorteEjecucion
from sistema.mqtt_client import cliente_cierres
from sistema.note_latency import medir
from sistema.ordenes.cierre_ingreso import InboxCierres, ingresar_cierre
from sistema.ordenes.cierre_modelos import DetalleCierre
from sistema.ordenes.estados import TransicionInvalida
from sistema.ordenes.outbox import OutboxOrdenes, RelayOrdenes
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, huella
from sistema.ordenes.planta_operativa import admite_intervencion, admite_ivib_simulada, validar_estado
from sistema.ordenes.servicio import AprobacionSinPublicar, ServicioOrdenes
from sistema.part_agent import ModeloNoDisponible
from sistema.plant_tool_http import LectorPlanta
from sistema.plant_tool_models import ErrorTool
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres
from sistema.transcription_service import validar_audio
from sistema.whisper_adapter import WhisperLocal


logger = logging.getLogger(__name__)


class WorkerCierres:
    def __init__(self, inbox, servicio, transcribir, extraer, *, descargar=descargar_audio,
                 requiere_confirmacion=False):
        self.inbox = inbox
        self.servicio = servicio
        self.transcribir = transcribir
        self.extraer = extraer
        self.descargar = descargar
        self.requiere_confirmacion = requiere_confirmacion

    def procesar(self, nota):
        try:
            previo = self.servicio.recuperar_cierre(nota)
            if previo is not None:
                self._registrar_resultado(nota, previo)
                return
            orden = self.servicio.repositorio.obtener(nota.orden_id)
            if orden is None or orden.estado in (EstadoOrden.borrador, EstadoOrden.pendiente):
                self.inbox.actualizar(nota.id, "espera_orden", espera=15)
                return
            rectificable = (
                orden.estado == EstadoOrden.ejecutada and orden.plan.ejecutor.tipo == "propio"
                and orden.cierre is not None and orden.cierre.diferencias_pendientes and orden.cierre.detalle is not None
                and nota.ts > orden.cierre.detalle.ts_nota
            )
            if (orden.estado != EstadoOrden.aprobada and not rectificable
                    or orden.plan.ejecutor.nombre.strip().casefold() != nota.empresa.strip().casefold()):
                self.inbox.actualizar(nota.id, "orden_o_ejecutor_incompatible")
                return
            if not nota.audio_url:
                self.inbox.actualizar(nota.id, "audio_ausente")
                return
            detalle = self.inbox.detalle(nota.id)
            if detalle is None:
                if self.extraer is None:
                    self.inbox.actualizar(nota.id, "modelo_no_configurado")
                    return
                with correlacionar(orden.identidad.correlation_id, nota_id=nota.id, orden_id=orden.identidad.id):
                    detalle = self._preparar(nota, orden.plan)
                if not detalle.declaracion.tareas:
                    self.inbox.actualizar(nota.id, "tareas_sin_identificar", detalle=detalle)
                    return
                if not self.inbox.actualizar(nota.id, "pendiente", detalle=detalle):
                    return
            if self.requiere_confirmacion or rectificable:
                self.inbox.actualizar(nota.id, "espera_confirmacion", detalle=detalle)
                return
            resultado = self.servicio.registrar_cierre(nota, detalle)
            self._registrar_resultado(nota, resultado)
        except AprobacionSinPublicar:
            self.inbox.actualizar(nota.id, "espera_aprobacion_publicada", espera=15)
        except ConflictoOrden:
            self.inbox.actualizar(nota.id, "conflicto_orden_o_ingreso")
        except TransicionInvalida:
            self.inbox.actualizar(nota.id, "identidad_de_cierre_incompatible")
        except (OperationalError, ErrorConexionPostgres):
            self.inbox.actualizar(nota.id, "espera_orden", espera=15)
        except (TimeoutError, httpx.HTTPError, CorteEjecucion, ModeloNoDisponible):
            self.inbox.actualizar(nota.id, "medio_o_modelo_no_disponible")
        except (ValidationError, ValueError, RuntimeError, OSError, ErrorTool):
            self.inbox.actualizar(nota.id, "audio_o_extraccion_invalida")

    def _registrar_resultado(self, nota, resultado):
        if resultado.bloqueo == "cierre_propio_no_conciliado":
            detalle = self.inbox.detalle(nota.id)
            if detalle is not None:
                detalle = detalle.model_copy(update={"diferencias": resultado.diferencias_cierre})
            self.inbox.actualizar(nota.id, "requiere_nuevo_cierre", detalle=detalle)
        else:
            self.inbox.actualizar(nota.id, "completada")

    def _preparar(self, nota, plan):
        with medir(nota.id, "preparar_cierre", orden_id=nota.orden_id):
            audio = self.descargar(nota.audio_url, plazo=8, limite_bytes=1_500_000)
            if not 0 < validar_audio(audio) <= 45:
                raise ValueError("Duración inválida para cierre")
            texto = self.transcribir(audio).strip()
            if not 0 < len(texto) <= 4096:
                raise ValueError("Transcripción ausente o excesiva")
            declaracion = self.extraer.extraer_cierre(nota.id, texto, plan)
        return DetalleCierre(
            tecnico=nota.tecnico, empresa=nota.empresa, ts_nota=nota.ts, audio_url=nota.audio_url,
            audio_sha256=hashlib.sha256(audio).hexdigest(), fotos=tuple(nota.fotos), transcripcion=texto,
            modelo=f"{self.extraer.nombre} {self.extraer.revision}", declaracion=declaracion,
        )


class RuntimeCierres:
    def __init__(self, ruta, ruta_modelo, *, publicar, recibir=True):
        self.inbox = InboxCierres(ruta) if recibir else None
        self.ruta_modelo = ruta_modelo
        identidad = huella(os.getenv("PIA3_MQTT_SESION") or os.getenv("SISTEMA_NOMBRE", "Eduardo-Trigo"))[:16]
        prefijo = "pia3-cierres" if recibir else "pia3-ordenes"
        self.cliente = cliente_cierres(f"{prefijo}-{identidad}", partial(ingresar_cierre, self.inbox) if recibir else None)
        self.parar = Event()
        self.hilos = (Thread(target=self._mqtt, name="pia3-mqtt-cierres", daemon=True),)
        if recibir:
            self.hilos += (Thread(target=self._procesar, name="pia3-worker-cierres", daemon=True),)
        if publicar:
            self.hilos += (Thread(target=self._publicar_ordenes, name="pia3-relay-ordenes", daemon=True),)
        self.whisper = None

    def iniciar(self):
        for hilo in self.hilos:
            hilo.start()

    def detener(self):
        self.parar.set()
        self.cliente.disconnect()
        for hilo in self.hilos:
            if hilo.ident is not None:
                hilo.join(timeout=2)

    def _mqtt(self):
        host, puerto = os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883"))
        while not self.parar.is_set():
            try:
                self.cliente.connect(host, puerto, keepalive=30)
                while not self.parar.is_set() and self.cliente.loop(timeout=0.5) == MQTT_ERR_SUCCESS:
                    pass
            except OSError:
                logger.warning("Broker MQTT de cierres no disponible")
            finally:
                self.cliente.conectado.clear()
            self.parar.wait(3)

    def _transcribir(self, audio):
        if self.whisper is None:
            self.whisper = WhisperLocal(modelo=str(self.ruta_modelo), solo_local=True, hilos=1)
        return self.whisper.transcribir_cierre(audio)

    def _enviar(self, publicacion):
        if not self.cliente.conectado.is_set():
            return "sin_envio"
        if publicacion.payload.estado == EstadoOrden.aprobada and not self._planta_admite(publicacion):
            return "sin_envio"
        info = self.cliente.publish(publicacion.topico, publicacion.payload.model_dump_json(), qos=1)
        if info.rc == MQTT_ERR_NO_CONN:
            # Paho puede conservar un QoS 1 en memoria pese al error de conexión.
            return "desconocido"
        if info.rc != MQTT_ERR_SUCCESS:
            return "sin_envio"
        try:
            info.wait_for_publish(timeout=4)
            confirmado = info.is_published()
        except (RuntimeError, ValueError):
            return "desconocido"
        if not confirmado:
            raise TimeoutError("PUBACK de orden fuera del plazo")
        return "ack"

    def _planta_admite(self, publicacion):
        destino = os.getenv("PLANTA_API_URL", "http://sim:8100")
        try:
            leer = LectorPlanta(destino, plazo=monotonic() + 2)
            datos = leer(f"{destino}/api/estado", None)
            validar_estado(datos)
            catalogo = leer(f"{destino}/api/planta", None)
            orden = self.repo.obtener(publicacion.payload.id, publicacion.reclamo.revision)
            ahora = datetime.now(timezone.utc)
            if orden is None or not orden.liberacion.fuente.vigente(ahora):
                return False
            # La ventana y el saldo comprometido se verificaron dentro del outbox. Aquí
            # se toma un corte HTTP nuevo para detectar cambios de planta antes del envío.
            with self.repo.transaccion() as db:
                cmd = orden.ultima_transicion.comando
                impacto = self.repo._snapshot(db, orden.identidad.id, cmd.revision_esperada).continuidad
            continuidad = impacto.leer(ahora, "planta")
            verificar = admite_ivib_simulada if cmd.confirmacion_ivib_sin_fotos else admite_intervencion
            return continuidad is not None and verificar(datos, continuidad, catalogo)
        except (ErrorTool, OperationalError, ErrorConexionPostgres, AttributeError, KeyError, TypeError, ValueError):
            return False

    def _procesar(self):
        try:
            repo = RepositorioOrdenes(ConfiguracionPostgres.desde_entorno())
        except ValueError:
            logger.error("PostgreSQL de órdenes sin configuración; el ingreso de cierres continúa")
            return
        extraer = None
        if os.getenv("PIA3_LLM_LOCAL", os.getenv("PIA3_LLM_EXPERIMENTAL", "0")) == "1":
            from sistema.ordenes.cierre_agente import AgenteCierre
            from sistema.rag_ollama import ErrorEmbedding

            try:
                extraer = AgenteCierre(os.getenv("PIA3_LLM_URL", "http://ollama-llm:11434"))
            except ErrorEmbedding:
                logger.error("Proveedor local de cierres sin configuración válida")
        worker = WorkerCierres(self.inbox, ServicioOrdenes(repo), self._transcribir, extraer,
                               requiere_confirmacion=True)
        activar_modelo = extraer is not None
        while not self.parar.is_set():
            try:
                if activar_modelo:
                    self.inbox.habilitar_pendientes_del_modelo()
                    activar_modelo = False
                for nota in self.inbox.pendientes(limite=1):
                    worker.procesar(nota)
            except (OperationalError, ErrorConexionPostgres, sqlite3.Error):
                self.parar.wait(10)
            self.parar.wait(0.5)

    def _publicar_ordenes(self):
        try:
            self.repo = RepositorioOrdenes(ConfiguracionPostgres.desde_entorno())
        except ValueError:
            logger.error("Despacho de órdenes sin configuración de PostgreSQL")
            return
        outbox = OutboxOrdenes(self.repo)
        relay = RelayOrdenes(outbox, self._enviar)
        while not self.parar.is_set():
            try:
                if self.cliente.conectado.is_set():
                    outbox.recuperar()
                    relay.publicar_siguiente(datetime.now(timezone.utc))
            except (OperationalError, ErrorConexionPostgres):
                self.parar.wait(10)
            self.parar.wait(0.5)
