"""Trazas tipadas y diario local, fuera de las transacciones operativas."""

import logging
import os
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Thread
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat, ValidationError

from sistema.plant_tool_models import Codigo, Variable

logger = logging.getLogger(__name__)
CORRELACION: ContextVar[str | None] = ContextVar("correlacion_auditoria", default=None)
NOTA: ContextVar[str | None] = ContextVar("nota_auditoria", default=None)
ORDEN: ContextVar[str | None] = ContextVar("orden_auditoria", default=None)
Identificador = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,160}$")]
Modelo = Annotated[str, Field(max_length=128, pattern=r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?(?::[A-Za-z0-9_.-]+)?$")]
Conteo = Annotated[int, Field(ge=0, lt=2**63)]
MAX_LINEA = 4096


class ArgumentosTool(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    tag: Codigo | None = None
    equipo: Codigo | None = None
    codigo: Codigo | None = None
    variable: Variable | None = None
    desde: AwareDatetime | None = None
    hasta: AwareDatetime | None = None
    limite: Annotated[int, Field(ge=1, le=1000)] | None = None
    top_k: Annotated[int, Field(ge=1, le=1000)] | None = None
    modo: Literal["textual", "semantica", "hibrida"] | None = None
    almacen: Literal["yacimiento", "central"] | None = None


class PasoAuditoria(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    version: Literal[1] = 1
    nota_id: Identificador | None = None
    correlation_id: Identificador | None = None
    orden_id: Identificador | None = None
    etapa: Identificador
    ts_utc: AwareDatetime
    clase: Literal["determinista", "inferencia", "herramienta", "medicion"]
    estado: Literal["ok", "error", "timeout", "abstencion"] = "ok"
    resultado: Identificador
    duracion_ms: Annotated[FiniteFloat, Field(ge=0)] | None = None
    modelo: Modelo | None = None
    revision_modelo: Identificador | None = None
    version_runtime: Identificador | None = None
    herramienta: Identificador | None = None
    argumentos: ArgumentosTool | None = None
    tokens_entrada_reales: Conteo | None = None
    tokens_salida_reales: Conteo | None = None
    total_duration_ns: Conteo | None = None
    load_duration_ns: Conteo | None = None
    prompt_eval_duration_ns: Conteo | None = None
    eval_duration_ns: Conteo | None = None
    ejecucion_id: Identificador | None = None
    evento_id: Identificador | None = None
    mensaje_id: Identificador | None = None
    comando_id: Identificador | None = None
    notas_relacionadas: Annotated[tuple[Identificador, ...], Field(max_length=100)] | None = None
    reintento: bool | None = None
    circuito: Literal["cerrado", "abierto", "semiabierto"] | None = None
    circuito_anterior: Literal["cerrado", "abierto", "semiabierto"] | None = None
    fallos_consecutivos: Conteo | None = None
    costo_api: Literal[0] = 0

    def serializar(self) -> bytes:
        return self.model_dump_json(exclude_none=True).encode("ascii")

    def identificador(self) -> str:
        return sha256(self.serializar()).hexdigest()


def estado_error(codigo: str) -> Literal["error", "timeout"]:
    return "timeout" if "timeout" in codigo.lower() or codigo in {"plazo_modelo_agotado", "tiempo_agotado"} else "error"


class DiarioAuditoria:
    """El productor entrega sin esperar disco ni PostgreSQL."""

    def __init__(self, ruta: Path):
        self.ruta = ruta
        self.cola: Queue[bytes] = Queue(maxsize=256)
        self.fin = Event()
        self.hilo = Thread(target=self._escribir, name="pia3-auditoria", daemon=True)
        self.desborde = False

    def agregar(self, paso: PasoAuditoria) -> None:
        try:
            self.cola.put_nowait(paso.serializar())
        except Full:
            if not self.desborde:
                self.desborde = True
                logger.warning("Cola de auditoría llena, se omiten registros de auditoría")

    def _escribir(self) -> None:
        lote = []
        while not self.fin.is_set() or lote or not self.cola.empty():
            if not lote:
                try:
                    lote.append(self.cola.get(timeout=0.1))
                except Empty:
                    continue
                while len(lote) < 32:
                    try:
                        lote.append(self.cola.get_nowait())
                    except Empty:
                        break
            try:
                self._anexar(lote)
            except OSError:
                logger.warning("Diario de auditoría indisponible, se conserva el lote en memoria")
                if self.fin.wait(5):
                    logger.warning("Fin de auditoría con registros sin persistir")
                    return
            else:
                lote.clear()
                self.desborde = False

    def _anexar(self, lote: list[bytes]) -> None:
        fd = os.open(self.ruta, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "ab") as archivo:
            # Aísla un posible fragmento al final de una escritura interrumpida.
            archivo.write(b"\n" + b"\n".join(lote) + b"\n")
            archivo.flush()
            os.fsync(archivo.fileno())


_diario: DiarioAuditoria | None = None


@contextmanager
def diario_desde_entorno():
    global _diario
    ruta = os.getenv("PIA3_AUDITORIA_RUTA")
    if not ruta:
        yield
        return
    diario = DiarioAuditoria(Path(ruta))
    try:
        diario.hilo.start()
    except RuntimeError:
        logger.warning("No se pudo iniciar el diario de auditoría")
        yield
        return
    _diario = diario
    try:
        yield
    finally:
        _diario = None
        diario.fin.set()
        diario.hilo.join(timeout=2)
        if diario.hilo.is_alive():
            logger.warning("Fin de auditoría con escritura pendiente")


@contextmanager
def correlacionar(correlation_id: str, *, nota_id: str | None = None, orden_id: str | None = None):
    token = CORRELACION.set(correlation_id)
    nota = NOTA.set(nota_id)
    orden = ORDEN.set(orden_id)
    try:
        yield
    finally:
        ORDEN.reset(orden)
        NOTA.reset(nota)
        CORRELACION.reset(token)


def identidad_auditoria(nota_id=None):
    nota_id = NOTA.get() if nota_id is None else nota_id
    return {"nota_id": nota_id, "correlation_id": CORRELACION.get() or nota_id, "orden_id": ORDEN.get()}


def sanear_argumentos(argumentos: Mapping | None) -> ArgumentosTool | None:
    if not argumentos:
        return None
    saneados = {}
    for clave in ArgumentosTool.model_fields.keys() & argumentos.keys():
        try:
            valor = ArgumentosTool.model_validate({clave: argumentos[clave]})
        except ValidationError:
            continue
        saneados.update(valor.model_dump(exclude_none=True))
    return ArgumentosTool.model_validate(saneados) if saneados else None


def registrar_paso(*, argumentos: Mapping | ArgumentosTool | None = None, **campos) -> None:
    diario = _diario
    if diario is None:
        return
    campos.setdefault("ts_utc", datetime.now(timezone.utc))
    try:
        campos["argumentos"] = argumentos if isinstance(argumentos, ArgumentosTool) else sanear_argumentos(argumentos)
        for clave, valor in identidad_auditoria(campos.get("nota_id")).items():
            campos.setdefault(clave, valor)
        if isinstance(campos["ts_utc"], str):
            campos["ts_utc"] = datetime.fromisoformat(campos["ts_utc"])
        diario.agregar(PasoAuditoria.model_validate(campos))
    except (TypeError, ValueError, OSError, RuntimeError):
        logger.warning("No se pudo entregar un registro de auditoría")
