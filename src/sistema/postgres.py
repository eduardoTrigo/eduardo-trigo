import os
import socket
from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address, IPv4Network
from selectors import EVENT_READ, EVENT_WRITE, DefaultSelector
from time import monotonic

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.pq import ConnStatus, PGconn, PollingStatus

LOOPBACK_POSTGRES = frozenset({"127.0.0.1", "::1"})
SERVICIO_POSTGRES = "postgres"
_REDES_PRIVADAS = tuple(IPv4Network(red) for red in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


@dataclass(frozen=True)
class ConfiguracionPostgres:
    host: str
    puerto: int
    base: str
    usuario: str
    clave: str = field(repr=False)
    timeout: int = 5
    direccion: IPv4Address | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if self.direccion is not None and (
            self.host != SERVICIO_POSTGRES
            or not isinstance(self.direccion, IPv4Address)
            or not any(self.direccion in red for red in _REDES_PRIVADAS)
        ):
            raise ValueError("El servicio interno postgres requiere una IPv4 privada")

    @classmethod
    def desde_entorno(cls) -> "ConfiguracionPostgres":
        host = os.getenv("POSTGRES_HOST", SERVICIO_POSTGRES)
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


def resolver_postgres_interno(config: ConfiguracionPostgres) -> ConfiguracionPostgres:
    """Fija la IPv4 del servicio para el lote, antes de iniciar plazos de consulta."""
    if config.host != SERVICIO_POSTGRES:
        raise ValueError("Solo se resuelve el servicio interno postgres")
    try:
        respuestas = socket.getaddrinfo(SERVICIO_POSTGRES, config.puerto, socket.AF_INET, socket.SOCK_STREAM)
        direcciones = {IPv4Address(respuesta[4][0]) for respuesta in respuestas}
        if len(direcciones) == 1:
            return replace(config, direccion=direcciones.pop())
    except (OSError, ValueError):
        raise ErrorConexionPostgres("No se obtuvo una dirección privada para el servicio postgres") from None
    raise ErrorConexionPostgres("La dirección del servicio postgres está ausente o es ambigua")


def conectar_postgres(
    config: ConfiguracionPostgres, *, timeout_sentencia_ms: int | None = None, plazo: float | None = None,
) -> psycopg.Connection:
    """Abre una conexión. El llamador la cierra al salir de su bloque with."""
    opciones = {}
    if timeout_sentencia_ms is not None:
        opciones = {"options": f"-c statement_timeout={timeout_sentencia_ms}"}
    if config.direccion is not None:
        opciones["require_auth"] = "scram-sha-256"
    try:
        if plazo is not None:
            return _conectar_local(config, plazo, opciones)
        if config.direccion is not None:
            opciones["hostaddr"] = str(config.direccion)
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
    if config.host not in LOOPBACK_POSTGRES and config.direccion is None:
        raise ErrorConexionPostgres("El plazo acotado requiere loopback o el servicio postgres resuelto")
    plazo = min(plazo, monotonic() + config.timeout)
    conninfo = make_conninfo(
        host=config.host, hostaddr=str(config.direccion or config.host),
        port=config.puerto, dbname=config.base, user=config.usuario, password=config.clave,
        gssencmode="disable", **opciones,
    )
    _restante_conexion(plazo)
    pgconn = PGconn.connect_start(conninfo.encode())
    try:
        if pgconn.status == ConnStatus.BAD:
            raise ErrorConexionPostgres("No se pudo conectar a PostgreSQL")
        evento = EVENT_WRITE
        while True:
            with DefaultSelector() as selector:
                selector.register(pgconn.socket, evento)
                if not selector.select(_restante_conexion(plazo)):
                    raise TimeoutError("Plazo de conexión PostgreSQL agotado")
            _restante_conexion(plazo)
            estado = pgconn.connect_poll()
            if estado == PollingStatus.OK:
                _restante_conexion(plazo)
                return psycopg.Connection(pgconn)
            if estado not in {PollingStatus.READING, PollingStatus.WRITING}:
                raise ErrorConexionPostgres("No se pudo conectar a PostgreSQL")
            evento = EVENT_READ if estado == PollingStatus.READING else EVENT_WRITE
    except (ErrorConexionPostgres, OSError, ValueError, psycopg.Error):
        pgconn.finish()
        raise


def _restante_conexion(plazo: float) -> float:
    restante = plazo - monotonic()
    if restante <= 0:
        raise TimeoutError("Plazo de conexión PostgreSQL agotado")
    return restante
