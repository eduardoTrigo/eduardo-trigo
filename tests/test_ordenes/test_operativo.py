import socket
from pathlib import Path
from threading import Event
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from psycopg import OperationalError

from sistema.execution_budget import CorteEjecucion
from sistema.ordenes import operativo
from sistema.postgres import ConfiguracionPostgres


def test_reintenta_precarga_sin_detener_el_ingreso(monkeypatch, caplog):
    ingreso = Event()
    cargando = Event()
    motor = Mock()
    flujo = Mock()
    relay = Mock()
    vencimiento = monotonic() + 10

    def cargar():
        if motor.precargar.call_count == 1:
            raise CorteEjecucion("inferencia_no_disponible")
        cargando.set()
        assert ingreso.wait(5), "La precarga bloqueó el ingreso B1"
        return {"vram_bytes": 0}

    motor.precargar.side_effect = cargar

    def transferir(_limite):
        if cargando.is_set() and not ingreso.is_set():
            flujo.procesar.assert_not_called()
            ingreso.set()

    relay.transferir_lote.side_effect = transferir

    def avanzar_reloj(_segundos):
        assert cargando.wait(5), "La precarga fallida no se reintentó"
        assert monotonic() < vencimiento, "El workflow no se reanudó"

    def terminar(*, limite):
        assert limite == 20
        assert ingreso.is_set()
        raise KeyboardInterrupt

    flujo.procesar.side_effect = terminar
    for nombre, valor in (
        ("DiagnosticoOllama", Mock(return_value=motor)),
        ("WorkflowOrdenes", Mock(return_value=flujo)),
        ("TraspasoB1", Mock(return_value=relay)),
        ("LecturasDiagnostico", Mock()),
        ("cargar_catalogo_ordenes", Mock()),
        ("sleep", avanzar_reloj),
    ):
        monkeypatch.setattr(operativo, nombre, valor)
    monkeypatch.setattr(operativo, "INTERVALO_PRECARGA", 0, raising=False)

    with pytest.raises(KeyboardInterrupt):
        operativo.ejecutar(Path(__file__), SimpleNamespace(host="127.0.0.1"), limite=20, destino_planta="http://sim:8100",
                           perfil=object(), continuo=True, precargar=True)

    assert "inferencia_no_disponible" in caplog.text
    assert motor.precargar.call_count == 2
    assert relay.transferir_lote.call_count >= 2
    flujo.procesar.assert_called_once_with(limite=20)


def test_worker_reintenta_arranque_sin_postgres_y_actualiza_el_destino(tmp_path, monkeypatch):
    ruta = tmp_path / "seguridad.sqlite3"
    corpus = tmp_path / "corpus.zip"
    corpus.write_bytes(b"paquete-de-prueba")
    preparado = SimpleNamespace(identidad="documental", chunks=())
    config = ConfiguracionPostgres("postgres", 5432, "pia3", "pia3_app", "prueba")
    dns = Mock(side_effect=[
        socket.gaierror("PostgreSQL detenido"),
        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.19.0.7", 5432))],
        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.19.0.7", 5432))],
        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.19.0.7", 5432))],
        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.19.0.8", 5432))],
    ])
    ingesta = Mock(side_effect=[OperationalError("PostgreSQL aún no acepta conexiones"), False])
    flujo, relay, lecturas = Mock(), Mock(), SimpleNamespace(config=config)
    construir_relay = Mock(return_value=relay)

    def esperar(_segundos):
        if ingesta.call_count == 2 and not ruta.is_file():
            construir_relay.assert_not_called()
            ruta.touch()

    def comprobar_lote(limite):
        assert limite == 20
        assert relay.transferir_lote.call_count == flujo.procesar.call_count
        destino = "172.19.0.7" if flujo.procesar.call_count == 1 else "172.19.0.8"
        assert str(lecturas.config.direccion) == destino
        assert construir_flujo.call_args.args[0].config is lecturas.config
        if destino == "172.19.0.8":
            raise KeyboardInterrupt

    flujo.procesar.side_effect = comprobar_lote
    construir_flujo = Mock(return_value=flujo)
    preparar = Mock(return_value=preparado)
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    for nombre, valor in (
        ("WorkflowOrdenes", construir_flujo), ("TraspasoB1", construir_relay),
        ("LecturasDiagnostico", Mock(return_value=lecturas)), ("ingestar", ingesta),
        ("leer_corpus", Mock(return_value=object())), ("preparar_corpus", preparar), ("sleep", esperar),
    ):
        monkeypatch.setattr(operativo, nombre, valor)

    with pytest.raises(KeyboardInterrupt):
        operativo.ejecutar(ruta, config, limite=20, destino_planta="http://sim:8100", continuo=True, corpus=corpus)

    preparar.assert_called_once()
    assert ingesta.call_count == 2
    assert all(c.args[1] is preparado for c in ingesta.call_args_list)
    assert dns.call_count == 5
    assert flujo.procesar.call_count == 2
    construir_flujo.assert_called_once()
    construir_relay.assert_called_once_with(ruta, flujo.inbox.recibir)
