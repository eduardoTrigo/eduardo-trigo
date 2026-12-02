import os
from dataclasses import dataclass, field
from selectors import EVENT_READ, EVENT_WRITE, DefaultSelector
from time import monotonic

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.pq import PGconn, PollingStatus


@dataclass(frozen=True)
class ConfiguracionPostgres:
    host: str
    puerto: int
    base: str
    usuario: str
    clave: str = field(repr=False)
    timeout: int = 5

    @classmethod
    def desde_entorno(cls) -> "ConfiguracionPostgres":
        host = os.getenv("POSTGRES_HOST", "postgres")
        base = os.getenv("POSTGRES_DB", "pia3")
        usuario = os.getenv("POSTGRES_USER", "pia3_app")
        clave = os.getenv("POSTGRES_PASSWORD")
        if not clave:
            raise ValueError("POSTGRES_PASSWORD debe estar definida")
        for variable, valor in (("HOST", host), ("DB", base), ("USER", usuario)):
            if not valor.strip():
                raise ValueError(f"POSTGRES_{variable} debe estar definida")

        puerto = _entero_de_entorno("POSTGRES_PORT", 5432)
        if not 1 <= puerto <= 65535:
            raise ValueError("POSTGRES_PORT debe estar entre 1 y 65535")
        timeout = _entero_de_entorno("POSTGRES_CONNECT_TIMEOUT", 5)
        if timeout < 2:
            raise ValueError("POSTGRES_CONNECT_TIMEOUT debe ser de al menos 2 segundos")
        return cls(host, puerto, base, usuario, clave, timeout)


def _entero_de_entorno(variable: str, defecto: int) -> int:
    try:
        return int(os.getenv(variable, str(defecto)))
    except ValueError:
        raise ValueError(f"{variable} debe ser un entero") from None


class ErrorConexionPostgres(RuntimeError):
    """No se pudo abrir una conexión con PostgreSQL."""


def conectar_postgres(
    config: ConfiguracionPostgres, *, timeout_sentencia_ms: int | None = None, plazo: float | None = None,
) -> psycopg.Connection:
    """Abre una conexión. El llamador la cierra al salir de su bloque with."""
    opciones = {}
    if timeout_sentencia_ms is not None:
        opciones = {"options": f"-c statement_timeout={timeout_sentencia_ms}"}
    try:
        if plazo is not None:
            return _conectar_local(config, plazo, opciones)
        return psycopg.connect(
            host=config.host,
            port=config.puerto,
            dbname=config.base,
            user=config.usuario,
            password=config.clave,
            connect_timeout=config.timeout,
            **opciones,
        )
    except TimeoutError:
        raise
    except (OSError, psycopg.Error):
        raise ErrorConexionPostgres("No se pudo conectar a PostgreSQL") from None


def _conectar_local(config, plazo, opciones):
    if config.host not in {"127.0.0.1", "::1"}:
        raise ErrorConexionPostgres("El plazo de conexión acotado requiere una dirección local sin DNS")
    conninfo = make_conninfo(hostaddr=config.host, port=config.puerto, dbname=config.base,
                             user=config.usuario, password=config.clave, **opciones)
    pgconn = PGconn.connect_start(conninfo.encode())
    try:
        evento = EVENT_WRITE
        while True:
            restante = plazo - monotonic()
            if restante <= 0:
                raise TimeoutError("Plazo de conexión PostgreSQL agotado")
            with DefaultSelector() as selector:
                selector.register(pgconn.socket, evento)
                if not selector.select(restante):
                    raise TimeoutError("Plazo de conexión PostgreSQL agotado")
            estado = pgconn.connect_poll()
            if estado == PollingStatus.OK:
                return psycopg.Connection(pgconn)
            if estado not in {PollingStatus.READING, PollingStatus.WRITING}:
                raise ErrorConexionPostgres("No se pudo conectar a PostgreSQL")
            evento = EVENT_READ if estado == PollingStatus.READING else EVENT_WRITE
    except (ErrorConexionPostgres, OSError, ValueError, psycopg.Error):
        pgconn.finish()
        raise
