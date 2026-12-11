"""Replica metadatos de eventos de la outbox local por el enlace oficial."""

import logging
import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing
from enum import StrEnum
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic
from typing import Literal

from planta_contrato import EventoSistema, TipoEvento, Topicos
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from sistema.auditoria import estado_error, registrar_paso
from sistema.estado_operativo import SondaProxy

logger = logging.getLogger(__name__)
RUTA_EVENTOS = "/v1/eventos"
CABECERA_RECIBO = "X-PIA3-Recibo"
MAX_MENSAJE = 2048
PLAZO_IO = 2.0
UMBRAL_FALLOS_EXTERNOS = 3
PAUSA_CIRCUITO_S = 8.0


class EstadoCircuito(StrEnum):
    CERRADO = "cerrado"
    ABIERTO = "abierto"
    SEMIABIERTO = "semiabierto"


class FalloComunicacion(Exception):
    """Fallo del transporte externo o del acuse del receptor."""


class EventoExterno(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: str = Field(pattern=r"^[0-9a-f]{64}$")
    ts: AwareDatetime
    tipo: TipoEvento
    origen: Literal["parte", "sensor"]
    equipo: str | None = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{0,63}$")

    @classmethod
    def desde_outbox(cls, identificador: str, payload: str) -> "EventoExterno":
        return cls.desde_evento(_evento_de_outbox(identificador, payload))

    @classmethod
    def desde_evento(cls, evento: EventoSistema) -> "EventoExterno":
        return cls(id=sha256(evento.id.encode()).hexdigest(), ts=evento.ts, tipo=evento.tipo,
                   origen=evento.origen, equipo=evento.equipo)

    def cuerpo(self) -> bytes:
        return self.model_dump_json().encode()


def _evento_de_outbox(identificador: str, payload: str) -> EventoSistema:
    evento = EventoSistema.model_validate_json(payload, strict=True)
    if identificador != evento.id:
        raise ValueError("El identificador de outbox no coincide con el evento")
    return evento


class ColaExterna:
    """Vista durable de los eventos sin acuse del receptor externo."""

    def __init__(self, ruta: Path):
        self.ruta = ruta

    def preparar(self) -> None:
        with closing(sqlite3.connect(self.ruta, timeout=PLAZO_IO)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS recibos_externos (evento_id TEXT NOT NULL PRIMARY KEY)")

    def pendientes(self) -> int:
        uri = self.ruta.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'recibos_externos'").fetchone():
                return db.execute("SELECT COUNT(*) FROM outbox WHERE topico = ?", (Topicos.EVENTOS,)).fetchone()[0]
            return db.execute("""
                SELECT COUNT(*) FROM outbox AS o
                LEFT JOIN recibos_externos AS r ON r.evento_id = o.id
                WHERE o.topico = ? AND r.evento_id IS NULL
            """, (Topicos.EVENTOS,)).fetchone()[0]

    def siguiente(self) -> tuple[str, str] | None:
        with closing(sqlite3.connect(self.ruta, timeout=PLAZO_IO)) as db:
            return db.execute("""
                SELECT o.id, o.payload FROM outbox AS o
                LEFT JOIN recibos_externos AS r ON r.evento_id = o.id
                WHERE o.topico = ? AND r.evento_id IS NULL
                ORDER BY o.rowid LIMIT 1
            """, (Topicos.EVENTOS,)).fetchone()

    def confirmar(self, identificador: str) -> None:
        with closing(sqlite3.connect(self.ruta, timeout=PLAZO_IO)) as db, db:
            db.execute("PRAGMA synchronous = FULL")
            db.execute("INSERT OR IGNORE INTO recibos_externos VALUES (?)", (identificador,))


class Sincronizador:
    """Un único worker envía en orden y realiza la prueba del circuito semiabierto."""

    def __init__(self, cola: ColaExterna, proxy: str, destino: str, *, reloj: Callable[[], float] = monotonic):
        self.cola = cola
        self.sonda = SondaProxy(proxy, destino)
        self.url = f"http://{destino}{RUTA_EVENTOS}"
        self.estado_circuito = EstadoCircuito.CERRADO
        self._reloj = reloj
        self._fallos_externos = 0
        self._ultimo_intento: str | None = None
        self._proxima_prueba = 0.0
        self._detencion = threading.Event()
        self._hilo = threading.Thread(target=self._ejecutar, name="pia3-sync-externa", daemon=True)

    def _cambiar_estado(self, estado: EstadoCircuito) -> None:
        anterior = self.estado_circuito
        if estado != anterior:
            self.estado_circuito = estado
            logger.info("Circuito de sincronización externa: %s", estado)
            registrar_paso(etapa="transicion_circuito", clase="medicion", resultado=estado.value,
                           circuito=estado.value, circuito_anterior=anterior.value,
                           fallos_consecutivos=self._fallos_externos)

    def _espera_circuito(self) -> float:
        if self.estado_circuito == EstadoCircuito.ABIERTO:
            return max(0.0, self._proxima_prueba - self._reloj())
        return 0.0

    def transferir_siguiente(self) -> bool:
        if self._espera_circuito():
            return False
        try:
            fila = self.cola.siguiente()
            if fila is None:
                return False
            identificador, payload = fila
            evento = _evento_de_outbox(identificador, payload)
            cuerpo = EventoExterno.desde_evento(evento).cuerpo()
        except (OSError, sqlite3.Error, ValueError) as error:
            motivo = type(error).__name__
            registrar_paso(etapa="leer_cola_externa", clase="medicion", estado=estado_error(motivo), resultado=motivo)
            raise
        recibo = sha256(cuerpo).hexdigest()
        notas = tuple(dict.fromkeys(evento.nota_ids))
        # El primer envío del proceso puede ser un replay de la cabeza durable tras un reinicio.
        reintento = self._ultimo_intento == identificador if self._ultimo_intento is not None else None
        self._ultimo_intento = identificador
        inicio = monotonic()
        resultado = "ok"
        if self.estado_circuito == EstadoCircuito.ABIERTO:
            self._cambiar_estado(EstadoCircuito.SEMIABIERTO)
        try:
            # La forma absoluta obliga a pasar por el proxy. No usa NO_PROXY ni redirecciones.
            with closing(HTTPConnection(self.sonda.host, self.sonda.puerto, timeout=PLAZO_IO)) as conexion:
                conexion.request("POST", self.url, body=cuerpo,
                                 headers={"Content-Type": "application/json", "Connection": "close"})
                with conexion.getresponse() as respuesta:
                    if respuesta.status != 204 or respuesta.headers.get_all(CABECERA_RECIBO) != [recibo]:
                        raise HTTPException("Sin acuse válido del receptor")
        except (OSError, HTTPException) as error:
            resultado = type(error).__name__
            self._fallos_externos += 1
            if self._fallos_externos >= UMBRAL_FALLOS_EXTERNOS:
                self._proxima_prueba = self._reloj() + PAUSA_CIRCUITO_S
                self._cambiar_estado(EstadoCircuito.ABIERTO)
            raise FalloComunicacion(resultado) from error
        else:
            self._fallos_externos = 0
            self._cambiar_estado(EstadoCircuito.CERRADO)
            try:
                self.cola.confirmar(identificador)
            except (OSError, sqlite3.Error) as error:
                resultado = type(error).__name__
                raise
        finally:
            registrar_paso(etapa="sincronizacion_externa", clase="medicion", evento_id=identificador,
                           nota_id=notas[0] if len(notas) == 1 else None,
                           notas_relacionadas=notas if len(notas) > 1 else None, resultado=resultado,
                           estado="ok" if resultado == "ok" else estado_error(resultado),
                           duracion_ms=(monotonic() - inicio) * 1000, reintento=reintento,
                           circuito=self.estado_circuito.value, fallos_consecutivos=self._fallos_externos)
        return True

    def _ejecutar(self) -> None:
        registrar_paso(etapa="estado_circuito", clase="medicion", resultado=self.estado_circuito.value,
                       circuito=self.estado_circuito.value, fallos_consecutivos=self._fallos_externos)
        preparado = False
        espera_error = 1.0
        ultimo_error = None
        while not self._detencion.is_set():
            try:
                if not preparado:
                    self.cola.preparar()
                    preparado = True
                enviado = self.transferir_siguiente()
            except (FalloComunicacion, OSError, sqlite3.Error, ValueError) as error:
                motivo = type(error).__name__
                if not isinstance(error, FalloComunicacion) and not preparado:
                    registrar_paso(etapa="preparar_sincronizacion", clase="medicion", resultado=motivo,
                                   estado=estado_error(motivo))
                if motivo != ultimo_error:
                    logger.warning("Sincronización externa pendiente (%s)", motivo)
                    ultimo_error = motivo
                self._detencion.wait(max(espera_error, self._espera_circuito()))
                espera_error = min(espera_error * 2, 8.0)
            else:
                ultimo_error = None
                espera_error = 1.0
                espera = 0.05 if enviado else 1.0
                self._detencion.wait(max(espera, self._espera_circuito()))

    def iniciar(self) -> None:
        self._hilo.start()

    def detener(self) -> bool:
        self._detencion.set()
        if self._hilo.ident is not None:
            self._hilo.join(timeout=3 * PLAZO_IO + 1)
        return not self._hilo.is_alive()
