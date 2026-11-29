"""Capturas del enlace y de transferencias externas para el latido."""

import asyncio
import logging
import os
import re
import threading
from collections.abc import Awaitable, Callable
from time import monotonic
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

INTERVALO_SONDEO = 5
PLAZO_SONDEO = 2
VIGENCIA = 15
DESTINO_SONDEO = "example.com:443"
_AUTORIDAD = re.compile(r"[a-zA-Z0-9.-]+:[0-9]{1,5}")
_RESPUESTA_OK = re.compile(rb"HTTP/1\.[01] 200(?: [\t -~]*)?")
_CABECERA_HTTP = re.compile(rb"[!#$%&'*+.^_\x60|~0-9A-Za-z-]+:[\t -~\x80-\xff]*")

# El despliegue actual solo tiene consumidores en la LAN.
FUENTES_EXTERNAS: tuple[Callable[[], int], ...] = ()
LeerEstadoOperativo = Callable[[], tuple[bool, int | None]]


def contar_pendientes_externos(fuentes: tuple[Callable[[], int], ...]) -> int:
    total = 0
    for contar in fuentes:
        cantidad = contar()
        if type(cantidad) is not int or cantidad < 0:
            raise ValueError("El conteo debe ser un entero no negativo")
        total += cantidad
    return total


def estado_sin_sondeo() -> tuple[bool, int | None]:
    return False, contar_pendientes_externos(FUENTES_EXTERNAS) if not FUENTES_EXTERNAS else None


class SondaProxy:
    """Comprueba la apertura del túnel TCP y lo cierra sin enviar datos dentro."""

    def __init__(self, proxy: str, destino: str):
        url = urlsplit(proxy)
        if (url.scheme != "http" or not url.hostname or not url.port or url.username is not None
                or url.path not in ("", "/") or url.query or url.fragment):
            raise ValueError("Se requiere un proxy HTTP con host y puerto, sin credenciales")
        if not _AUTORIDAD.fullmatch(destino) or not 1 <= int(destino.rsplit(":", 1)[1]) <= 65535:
            raise ValueError("Se requiere un destino DNS o IPv4 con puerto")
        self.host = url.hostname
        self.puerto = url.port
        self.solicitud = f"CONNECT {destino} HTTP/1.1\r\nHost: {destino}\r\n\r\n".encode("ascii")

    async def consultar(self) -> bool | None:
        lector, escritor = await asyncio.open_connection(self.host, self.puerto, limit=4096)
        try:
            escritor.write(self.solicitud)
            await escritor.drain()
            cabecera = await lector.readuntil(b"\r\n\r\n")
        except asyncio.IncompleteReadError as error:
            # El proxy del simulador cierra sin responder durante el corte.
            return None if error.partial else False
        finally:
            escritor.close()

        estado, *campos = cabecera[:-4].split(b"\r\n")
        if _RESPUESTA_OK.fullmatch(estado) and all(_CABECERA_HTTP.fullmatch(campo) for campo in campos):
            return True
        return None


class MonitorEstadoOperativo:
    def __init__(
        self,
        sondear: Callable[[], Awaitable[bool | None]] | None = None,
        fuentes: tuple[Callable[[], int], ...] = FUENTES_EXTERNAS,
        *,
        reloj: Callable[[], float] = monotonic,
    ):
        self._sondear = sondear
        self._fuentes = fuentes
        self._reloj = reloj
        self._enlace: tuple[bool | None, float | None] = (None, None)
        self._pendientes: tuple[int | None, float] = (None, 0)
        self._lock = threading.Lock()
        self._detencion = threading.Event()
        self._hilo: threading.Thread | None = None

    @classmethod
    def desde_entorno(cls):
        proxy = os.getenv("HTTPS_PROXY")
        destino = os.getenv("PIA3_ENLACE_DESTINO", DESTINO_SONDEO)
        if proxy:
            try:
                return cls(SondaProxy(proxy, destino).consultar)
            except ValueError:
                logger.warning("Enlace externo: desconocido (configuración de sondeo inválida)")
        return cls()

    def leer(self) -> tuple[bool, int | None]:
        ahora = self._reloj()
        with self._lock:
            enlace, observado = self._enlace
            vencido = observado is not None and ahora - observado >= VIGENCIA
            if vencido:
                self._enlace = (None, None)
            pendientes, contado = self._pendientes

        if vencido:
            logger.info("Enlace externo: desconocido (observación vencida)")
        if not self._fuentes:
            pendientes = contar_pendientes_externos(self._fuentes)
        elif ahora - contado >= VIGENCIA:
            pendientes = None
        return enlace is True and not vencido, pendientes

    async def actualizar(self) -> None:
        observado = None
        try:
            if self._sondear is not None:
                observado = await asyncio.wait_for(self._sondear(), PLAZO_SONDEO)
        except Exception as error:
            motivo = type(error).__name__
        else:
            motivo = "sin confirmación del proxy" if self._sondear is not None else "sin proxy configurado"
        if type(observado) is not bool:
            observado = None

        with self._lock:
            previo, fecha = self._enlace
            self._enlace = observado, self._reloj()
        if fecha is None or previo is not observado:
            if observado is None:
                logger.info("Enlace externo: desconocido (%s)", motivo)
            else:
                logger.info("Enlace externo: %s", "disponible" if observado else "caído")

        if self._fuentes:
            try:
                pendientes = contar_pendientes_externos(self._fuentes)
            except Exception as error:
                logger.warning("Conteo de pendientes externos no disponible (%s)", type(error).__name__)
                pendientes = None
            with self._lock:
                self._pendientes = pendientes, self._reloj()

    def _ejecutar(self) -> None:
        bucle = asyncio.new_event_loop()
        try:
            while not self._detencion.is_set():
                bucle.run_until_complete(self.actualizar())
                self._detencion.wait(INTERVALO_SONDEO)
        finally:
            bucle.close()

    def iniciar(self) -> None:
        self._hilo = threading.Thread(target=self._ejecutar, name="pia3-estado-operativo", daemon=True)
        self._hilo.start()

    def detener(self) -> bool:
        self._detencion.set()
        if self._hilo is None or self._hilo.ident is None:
            return True
        self._hilo.join(timeout=PLAZO_SONDEO + 1)
        return not self._hilo.is_alive()
