import socket
import traceback
from ipaddress import IPv4Address
from time import monotonic
from unittest.mock import Mock, patch

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from psycopg.pq import ConnStatus, PollingStatus

from sistema import postgres
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres, conectar_postgres, resolver_postgres_interno


def test_carga_configuracion_de_aplicacion_sin_exponer_clave(monkeypatch):
    for variable in ("HOST", "PORT", "DB", "USER", "CONNECT_TIMEOUT"):
        monkeypatch.delenv(f"POSTGRES_{variable}", raising=False)
    monkeypatch.setenv("POSTGRES_PASSWORD", "clave-de-prueba")
    monkeypatch.setenv("POSTGRES_ADMIN_PASSWORD", "clave-admin-de-prueba")

    config = ConfiguracionPostgres.desde_entorno()

    assert (config.host, config.puerto, config.base, config.usuario, config.timeout) == (
        "postgres", 5432, "pia3", "pia3_app", 5,
    )
    assert config.clave == "clave-de-prueba"
    assert "clave-de-prueba" not in repr(config)


def test_requiere_clave_de_aplicacion(monkeypatch):
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.setenv("POSTGRES_ADMIN_PASSWORD", "clave-admin-de-prueba")

    with pytest.raises(ValueError, match="POSTGRES_PASSWORD"):
        ConfiguracionPostgres.desde_entorno()


@pytest.mark.parametrize(
    ("variable", "valor"),
    [("POSTGRES_PORT", "65536"), ("POSTGRES_CONNECT_TIMEOUT", "1"),
     ("POSTGRES_CONNECT_TIMEOUT", "abc"), ("POSTGRES_HOST", "")],
)
def test_rechaza_configuracion_invalida(monkeypatch, variable, valor):
    monkeypatch.setenv("POSTGRES_PASSWORD", "clave-de-prueba")
    monkeypatch.setenv(variable, valor)

    with pytest.raises(ValueError, match=variable):
        ConfiguracionPostgres.desde_entorno()


def test_conexion_transmite_configuracion_y_timeout(monkeypatch):
    for variable, valor in {
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": "15432",
        "POSTGRES_DB": "pruebas",
        "POSTGRES_USER": "rol_pruebas",
        "POSTGRES_PASSWORD": "clave = 'prueba'",
        "POSTGRES_CONNECT_TIMEOUT": "3",
    }.items():
        monkeypatch.setenv(variable, valor)

    with patch("sistema.postgres.psycopg.connect") as conectar:
        conexion = conectar_postgres(ConfiguracionPostgres.desde_entorno())

    conectar.assert_called_once_with(
        host="127.0.0.1", port=15432, dbname="pruebas", user="rol_pruebas",
        password="clave = 'prueba'", connect_timeout=3,
    )
    assert conexion is conectar.return_value


def test_traduce_error_de_conexion_sin_exponer_detalles_del_driver():
    config = ConfiguracionPostgres("postgres", 5432, "pia3", "pia3_app", "clave-de-prueba", 5)
    error = psycopg.OperationalError("falló la conexión con clave-de-prueba")

    with patch("sistema.postgres.psycopg.connect", side_effect=error):
        with pytest.raises(ErrorConexionPostgres, match="PostgreSQL") as fallo:
            conectar_postgres(config)

    assert "clave-de-prueba" not in "".join(traceback.format_exception(fallo.value))


def test_servicio_interno_fija_hostaddr_antes_de_abrir_las_conexiones(monkeypatch):
    config = ConfiguracionPostgres("postgres", 5432, "pia3", "pia3_app", "clave de prueba")
    dns = Mock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.19.0.7", 5432))])
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    resuelta = resolver_postgres_interno(config)

    pgconn = Mock(status=ConnStatus.STARTED, connect_poll=Mock(side_effect=[PollingStatus.READING, PollingStatus.OK]))
    inicio = Mock(return_value=pgconn)
    monkeypatch.setattr(postgres, "PGconn", Mock(connect_start=inicio))
    conexion = Mock()
    conectar = Mock()
    monkeypatch.setattr(psycopg, "Connection", conexion)
    monkeypatch.setattr(psycopg, "connect", conectar)
    with patch("sistema.postgres.DefaultSelector") as selector:
        assert conectar_postgres(resuelta, plazo=monotonic() + 1, timeout_sentencia_ms=250) is conexion.return_value
        assert selector.return_value.__enter__.return_value.register.call_count == 2
    conectar_postgres(resuelta, timeout_sentencia_ms=3000)

    dns.assert_called_once_with("postgres", 5432, socket.AF_INET, socket.SOCK_STREAM)
    assert conninfo_to_dict(inicio.call_args.args[0].decode()) == {
        "host": "postgres", "hostaddr": "172.19.0.7", "port": "5432", "dbname": "pia3", "user": "pia3_app",
        "password": "clave de prueba", "gssencmode": "disable", "options": "-c statement_timeout=250",
        "require_auth": "scram-sha-256",
    }
    conectar.assert_called_once_with(
        host="postgres", hostaddr="172.19.0.7", port=5432, dbname="pia3", user="pia3_app",
        password="clave de prueba", connect_timeout=5, options="-c statement_timeout=3000",
        require_auth="scram-sha-256",
    )
    pgconn.finish.assert_not_called()


@pytest.mark.parametrize("direcciones", [[], ["8.8.8.8"], ["127.0.0.1"], ["172.19.0.7", "172.19.0.8"]])
def test_rechaza_resolucion_ausente_publica_loopback_o_ambigua(monkeypatch, direcciones):
    dns = Mock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 5432)) for ip in direcciones])
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    config = ConfiguracionPostgres("postgres", 5432, "pia3", "pia3_app", "prueba")
    with pytest.raises(ErrorConexionPostgres):
        resolver_postgres_interno(config)


@pytest.mark.parametrize("host", ["postgres", "servidor-externo", "172.19.0.7"])
def test_conexion_acotada_falla_sin_resolver_ni_conectar_a_host_arbitrario(monkeypatch, host):
    dns = Mock()
    inicio = Mock()
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    monkeypatch.setattr(postgres, "PGconn", Mock(connect_start=inicio))
    config = ConfiguracionPostgres(host, 5432, "pia3", "pia3_app", "prueba")
    if host != "postgres":
        with pytest.raises(ValueError, match="servicio interno"):
            resolver_postgres_interno(config)
        with pytest.raises(ValueError, match="servicio interno"):
            ConfiguracionPostgres(host, 5432, "pia3", "pia3_app", "prueba", direccion=IPv4Address("172.19.0.7"))
    with pytest.raises(ErrorConexionPostgres, match="plazo acotado"):
        conectar_postgres(config, plazo=monotonic() + 1)
    inicio.assert_not_called()
    dns.assert_not_called()


def test_plazo_vencido_no_abre_socket():
    config = ConfiguracionPostgres("127.0.0.1", 5432, "pia3", "pia3_app", "prueba")
    with patch("sistema.postgres.PGconn") as driver, pytest.raises(TimeoutError, match="Plazo"):
        conectar_postgres(config, plazo=monotonic())
    driver.connect_start.assert_not_called()


def test_disponibilidad_del_socket_despues_del_plazo_cierra_conexion(monkeypatch):
    config = ConfiguracionPostgres("127.0.0.1", 5432, "pia3", "pia3_app", "prueba")
    pgconn = Mock(status=ConnStatus.STARTED)
    monkeypatch.setattr(postgres, "PGconn", Mock(connect_start=Mock(return_value=pgconn)))
    monkeypatch.setattr(postgres, "monotonic", Mock(side_effect=[0.0, 0.0, 0.1, 0.3]))
    with patch("sistema.postgres.DefaultSelector"), pytest.raises(TimeoutError, match="Plazo"):
        conectar_postgres(config, plazo=0.25)
    pgconn.connect_poll.assert_not_called()
    pgconn.finish.assert_called_once_with()


def test_libpq_interrumpe_handshake_sin_respuesta_al_vencer_el_plazo():
    with socket.socket() as servidor:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen()
        config = ConfiguracionPostgres("127.0.0.1", servidor.getsockname()[1], "pia3", "pia3_app", "prueba")
        inicio = monotonic()
        with pytest.raises(TimeoutError, match="Plazo"):
            conectar_postgres(config, plazo=inicio + 0.2)
        assert monotonic() - inicio < 2
