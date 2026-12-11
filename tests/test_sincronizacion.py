import asyncio
import json
import os
import runpy
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from threading import Event, Thread
from unittest.mock import MagicMock, Mock

import pytest
from planta_contrato import EstadoSistema, EventoSistema, TipoEvento, Topicos

from sistema.auditoria import diario_desde_entorno
from sistema.auditoria_postgres import leer_diario
from sistema.estado_operativo import MonitorEstadoOperativo
from sistema.mqtt_client import publicar_estado
from sistema.note_store import AlmacenNotas
from sistema.outbox_publisher import publicar_siguiente
from sistema.receptor_sincronizacion import ReceptorEventos, SolicitudEvento
from sistema.security_detector import CondicionInsegura
from sistema.security_messages import crear_mensajes_seguridad
from sistema.security_outbox import OutboxSeguridad
from sistema.security_transaction import completar_con_alertas
from sistema.sincronizacion import (
    CABECERA_RECIBO, RUTA_EVENTOS, ColaExterna, EstadoCircuito, EventoExterno, FalloComunicacion, Sincronizador,
)
from test_security_messages import crear_nota


def evento_b1(identificador):
    return EventoSistema(id=identificador, ts=datetime.now(timezone.utc), tipo=TipoEvento.escalado,
                         origen="sensor", equipo="F-201A", resumen="Texto privado de la prueba")


def registrar_alerta(ruta):
    notas = AlmacenNotas(ruta)
    nota = crear_nota()
    assert notas.guardar(nota)
    assert notas.reclamar_siguiente() == nota
    eventos, tablet = crear_mensajes_seguridad(nota, [CondicionInsegura("S1", "Agua a presión")])
    assert completar_con_alertas(notas, nota.id, eventos, tablet, transcripcion="Parte de prueba")
    assert notas.obtener_transcripcion(nota.id) == "Parte de prueba"
    return eventos[0], tablet


def recibidos(ruta):
    with closing(sqlite3.connect(ruta)) as db:
        return db.execute("SELECT id, cuerpo FROM eventos_recibidos ORDER BY rowid").fetchall()


@contextmanager
def ejecutar_receptor(ruta):
    with ReceptorEventos(("127.0.0.1", 0), ruta) as servidor:
        hilo = Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        hilo.start()
        try:
            yield servidor.server_port
        finally:
            servidor.shutdown()
            hilo.join(timeout=3)


def post(puerto, cuerpo):
    with closing(HTTPConnection("127.0.0.1", puerto, timeout=3)) as conexion:
        conexion.request("POST", RUTA_EVENTOS, cuerpo, {"Content-Type": "application/json"})
        with conexion.getresponse() as respuesta:
            return respuesta.status, respuesta.getheader(CABECERA_RECIBO)


def test_outbox_es_la_cola_transaccional_independiente_de_mqtt(tmp_path):
    ruta = tmp_path / "planta.sqlite3"
    mqtt = OutboxSeguridad(ruta)
    assert mqtt.pendientes() == 0
    primero, tablet = registrar_alerta(ruta)
    segundo = evento_b1("B1-fixture")
    b1 = OutboxSeguridad(ruta, b1=True)
    with closing(sqlite3.connect(ruta)) as db:
        assert b1.guardar_en(db, segundo.id, Topicos.EVENTOS, segundo.model_dump_json())
        assert ColaExterna(ruta).pendientes() == 1
        db.rollback()
    cola = ColaExterna(ruta)
    assert cola.pendientes() == 1
    cola.preparar()
    assert b1.guardar(segundo.id, Topicos.EVENTOS, segundo.model_dump_json())
    for esperado in (primero.id, tablet.id):
        assert mqtt.reclamar()["id"] == esperado
        assert mqtt.confirmar(esperado)
    assert cola.pendientes() == 2
    assert cola.siguiente()[0] == primero.id
    cola.confirmar(primero.id)
    restaurada = ColaExterna(ruta)
    assert restaurada.pendientes() == 1
    assert restaurada.siguiente()[0] == segundo.id
    assert b1.pendientes() == 1


def test_circuito_abre_reprueba_y_vuelve_a_cerrar_en_orden(tmp_path, monkeypatch, caplog):
    ruta = tmp_path / "planta.sqlite3"
    outbox = OutboxSeguridad(ruta, b1=True)
    alerta, tablet = registrar_alerta(ruta)
    segundo = evento_b1("B1-fixture")
    assert outbox.guardar(segundo.id, Topicos.EVENTOS, segundo.model_dump_json())
    cola = ColaExterna(ruta)
    cola.preparar()
    reloj = Mock(return_value=100.0)
    worker = Sincronizador(cola, "http://127.0.0.1:8100", "receptor:8097", reloj=reloj)
    conexion = MagicMock()
    respuesta = conexion.getresponse.return_value.__enter__.return_value
    intentos = []

    def enviar(metodo, url, *, body, headers):
        assert (metodo, url, headers["Content-Type"]) == ("POST", "http://receptor:8097/v1/eventos", "application/json")
        evento = EventoExterno.model_validate_json(body)
        intentos.append((worker.estado_circuito, evento.id))
        if len(intentos) == 1:
            raise ConnectionError("secreto-de-prueba")
        respuesta.status = 503 if len(intentos) == 2 else 204
        acuse = [sha256(body).hexdigest()] if len(intentos) >= 5 else []
        respuesta.headers.get_all.return_value = acuse

    conexion.request.side_effect = enviar
    monkeypatch.setattr("sistema.sincronizacion.HTTPConnection", Mock(return_value=conexion))
    diario = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(diario))
    with diario_desde_entorno():
        for estado in (EstadoCircuito.CERRADO, EstadoCircuito.CERRADO, EstadoCircuito.ABIERTO):
            with pytest.raises(FalloComunicacion):
                worker.transferir_siguiente()
            assert worker.estado_circuito == estado and cola.pendientes() == 2

        reloj.return_value = 107.99
        assert not worker.transferir_siguiente() and len(intentos) == 3
        seguridad = OutboxSeguridad(ruta)
        mqtt = MagicMock()
        mqtt.conectado.is_set.return_value = True
        mqtt.publish.return_value.rc = 0
        mqtt.publish.return_value.is_published.return_value = True
        assert publicar_siguiente(seguridad, mqtt) and publicar_siguiente(seguridad, mqtt)
        assert [json.loads(llamada.kwargs["payload"])["id"] for llamada in mqtt.publish.call_args_list] == [
            alerta.id, tablet.id,
        ]
        assert cola.pendientes() == 2

        reloj.return_value = 108.0
        with pytest.raises(FalloComunicacion):
            worker.transferir_siguiente()
        assert worker.estado_circuito == EstadoCircuito.ABIERTO
        assert not worker.transferir_siguiente() and len(intentos) == 4
        reloj.return_value = 116.0
        assert worker.transferir_siguiente() and cola.pendientes() == 1
        assert worker.estado_circuito == EstadoCircuito.CERRADO
        assert worker.transferir_siguiente() and cola.pendientes() == 0
    alerta_id, segundo_id = (sha256(e.id.encode()).hexdigest() for e in (alerta, segundo))
    assert intentos == ([(EstadoCircuito.CERRADO, alerta_id)] * 3
                        + [(EstadoCircuito.SEMIABIERTO, alerta_id)] * 2
                        + [(EstadoCircuito.CERRADO, segundo_id)])
    pasos = list(leer_diario(diario, [0]))
    transiciones = [p for p in pasos if p.etapa == "transicion_circuito"]
    assert [(p.circuito_anterior, p.circuito, p.fallos_consecutivos) for p in transiciones] == [
        ("cerrado", "abierto", 3), ("abierto", "semiabierto", 3), ("semiabierto", "abierto", 4),
        ("abierto", "semiabierto", 4), ("semiabierto", "cerrado", 0),
    ]
    transferencias = [p for p in pasos if p.etapa == "sincronizacion_externa"]
    assert [p.estado for p in transferencias] == ["error"] * 4 + ["ok"] * 2
    assert [p.reintento for p in transferencias] == [None, True, True, True, True, False]
    assert all(p.evento_id == alerta.id and p.correlation_id == alerta.nota_ids[0] for p in transferencias[:-1])
    assert transferencias[-1].evento_id == segundo.id and transferencias[-1].correlation_id is None
    assert all(p.nota_id is None and p.correlation_id is None and p.orden_id is None for p in transiciones)
    for privado in ("secreto-de-prueba", segundo.resumen, "receptor:8097"):
        assert privado.encode() not in diario.read_bytes() and privado not in caplog.text


def test_fallos_locales_no_abren_circuito_y_el_acuse_reinicia_racha(monkeypatch):
    cola = Mock(spec=ColaExterna)
    evento = evento_b1("B1-fixture")
    fila = (evento.id, evento.model_dump_json())
    worker = Sincronizador(cola, "http://127.0.0.1:8100", "receptor:8097")
    http = Mock(side_effect=ConnectionError)
    monkeypatch.setattr("sistema.sincronizacion.HTTPConnection", http)
    cola.siguiente.return_value = fila
    for _ in range(2):
        with pytest.raises(FalloComunicacion):
            worker.transferir_siguiente()
    cola.siguiente.side_effect = sqlite3.OperationalError("database is locked")
    with pytest.raises(sqlite3.OperationalError):
        worker.transferir_siguiente()
    cola.siguiente.side_effect = None
    cola.siguiente.return_value = (evento.id, "{}")
    with pytest.raises(ValueError):
        worker.transferir_siguiente()
    assert http.call_count == 2 and worker.estado_circuito == EstadoCircuito.CERRADO
    cola.siguiente.return_value = fila
    cola.confirmar.side_effect = sqlite3.OperationalError("disk I/O error")
    conexion = MagicMock()
    respuesta = conexion.getresponse.return_value.__enter__.return_value
    respuesta.status = 204
    respuesta.headers.get_all.return_value = [sha256(EventoExterno.desde_outbox(*fila).cuerpo()).hexdigest()]
    http.side_effect = [conexion, ConnectionError(), ConnectionError()]
    with pytest.raises(sqlite3.OperationalError):
        worker.transferir_siguiente()
    cola.confirmar.assert_called_once_with(evento.id)
    for _ in range(2):
        with pytest.raises(FalloComunicacion):
            worker.transferir_siguiente()
    assert worker.estado_circuito == EstadoCircuito.CERRADO


def test_detener_interrumpe_espera_del_circuito(monkeypatch):
    cola = Mock(spec=ColaExterna)
    evento = evento_b1("B1-fixture")
    cola.siguiente.return_value = evento.id, evento.model_dump_json()
    worker = Sincronizador(cola, "http://127.0.0.1:8100", "receptor:8097")
    monkeypatch.setattr("sistema.sincronizacion.UMBRAL_FALLOS_EXTERNOS", 1)
    monkeypatch.setattr("sistema.sincronizacion.HTTPConnection", Mock(side_effect=ConnectionError))
    esperar = worker._detencion.wait
    esperando = Event()
    esperas = []

    def observar(plazo):
        esperas.append(plazo)
        esperando.set()
        return esperar(plazo)

    monkeypatch.setattr(worker._detencion, "wait", observar)
    worker.iniciar()
    try:
        assert esperando.wait(3)
        assert worker.estado_circuito == EstadoCircuito.ABIERTO and 7 < esperas[0] <= 8
    finally:
        assert worker.detener()
    assert len(esperas) == 1
    cola.confirmar.assert_not_called()


def test_receptor_valida_persiste_y_deduplica_tras_reinicio(tmp_path):
    ruta = tmp_path / "receptor.sqlite3"
    fuente = evento_b1("B1-fixture-privado")
    evento = EventoExterno.desde_outbox(fuente.id, fuente.model_dump_json())
    cuerpo = evento.cuerpo()
    datos = json.loads(cuerpo)
    assert set(datos) == {"id", "ts", "tipo", "origen", "equipo"}
    assert fuente.id.encode() not in cuerpo and fuente.resumen.encode() not in cuerpo
    acuse = (204, sha256(cuerpo).hexdigest())
    with ejecutar_receptor(ruta) as puerto:
        for invalido in (cuerpo + b" ", b"x" * 2049,
                         json.dumps(datos | {"equipo": 123}), json.dumps(datos | {"token": "fixture"})):
            assert post(puerto, invalido) == (400, None)
        assert recibidos(ruta) == []
        with closing(sqlite3.connect(ruta)) as db:
            db.execute("BEGIN IMMEDIATE")
            assert post(puerto, cuerpo) == (503, None)
        assert recibidos(ruta) == []
        assert post(puerto, cuerpo) == acuse
        assert recibidos(ruta) == [(evento.id, cuerpo)]
    with ejecutar_receptor(ruta) as puerto:
        assert post(puerto, cuerpo) == acuse
        assert post(puerto, evento.model_copy(update={"equipo": "F-201B"}).cuerpo()) == (409, None)
        assert recibidos(ruta) == [(evento.id, cuerpo)]


@pytest.mark.asyncio
async def test_corte_y_recuperacion_por_proxy_oficial(tmp_path, monkeypatch):
    ruta_proxy = os.getenv("PIA3_ENLACE_OFICIAL")
    if not ruta_proxy:
        pytest.skip("PIA3_ENLACE_OFICIAL debe apuntar al enlace.py del simulador oficial")
    enlace = runpy.run_path(str(Path(ruta_proxy)))
    ruta_planta, ruta_receptor = tmp_path / "planta.sqlite3", tmp_path / "receptor.sqlite3"
    outbox = OutboxSeguridad(ruta_planta, b1=True)
    invalidar_recibo = Event()
    solicitud_original = SolicitudEvento._responder

    def responder(handler, estado, recibo=None):
        if estado == 204 and invalidar_recibo.is_set():
            return  # Simula que se pierde la respuesta después del commit en destino.
        solicitud_original(handler, estado, recibo)

    monkeypatch.setattr(SolicitudEvento, "_responder", responder)
    async with await asyncio.start_server(enlace["proxy"], "127.0.0.1", 0) as proxy:
        async with await asyncio.start_server(enlace["control"], "127.0.0.1", 0) as control:
            puerto_proxy, puerto_control = (s.sockets[0].getsockname()[1] for s in (proxy, control))

            async def cambiar_enlace(arriba):
                cuerpo = json.dumps({"arriba": arriba}).encode()
                lector, escritor = await asyncio.open_connection("127.0.0.1", puerto_control)
                try:
                    escritor.write(f"POST /estado HTTP/1.1\r\nContent-Length: {len(cuerpo)}\r\n\r\n".encode() + cuerpo)
                    await escritor.drain()
                    respuesta = await lector.read()
                    return json.loads(respuesta.split(b"\r\n\r\n", 1)[1])
                finally:
                    escritor.close()
                    await escritor.wait_closed()

            with ejecutar_receptor(ruta_receptor) as puerto_receptor:
                def crear_worker():
                    return Sincronizador(ColaExterna(ruta_planta), f"http://127.0.0.1:{puerto_proxy}",
                                         f"127.0.0.1:{puerto_receptor}")

                worker = crear_worker()

                async def latido(controlador):
                    await controlador.actualizar()
                    mqtt = Mock()
                    mqtt.conectado.is_set.return_value = True
                    publicar_estado(mqtt, controlador.leer)
                    return EstadoSistema.model_validate_json(mqtt.publish.call_args.kwargs["payload"], strict=True)

                monitor = MonitorEstadoOperativo(worker.sonda.consultar, fuentes=(worker.cola.pendientes,))
                inicial = await latido(monitor)
                assert (inicial.enlace_ok, inicial.pendientes_sincronizar) == (True, 0)
                corte = await cambiar_enlace(False)
                assert corte["arriba"] is False
                alerta, _ = registrar_alerta(ruta_planta)
                segundo = evento_b1("B1-fixture-durante-corte")
                assert outbox.guardar(segundo.id, Topicos.EVENTOS, segundo.model_dump_json())
                worker.iniciar()
                try:
                    async with asyncio.timeout(5):
                        while enlace["estado"]["rechazadas"] == corte["rechazadas"]:
                            await asyncio.sleep(0.02)
                    assert recibidos(ruta_receptor) == []
                    durante = await latido(monitor)
                    assert (durante.enlace_ok, durante.pendientes_sincronizar) == (False, 2)
                    invalidar_recibo.set()
                    assert (await cambiar_enlace(True))["arriba"] is True
                    async with asyncio.timeout(8):
                        while not recibidos(ruta_receptor):
                            await asyncio.sleep(0.02)
                    assert worker.cola.pendientes() == 2
                finally:
                    assert await asyncio.to_thread(worker.detener)

                primero = EventoExterno.desde_outbox(alerta.id, alerta.model_dump_json())
                ultimo = EventoExterno.desde_outbox(segundo.id, segundo.model_dump_json())
                assert recibidos(ruta_receptor) == [(primero.id, primero.cuerpo())]
                invalidar_recibo.clear()
                recuperado = crear_worker()
                recuperado.iniciar()
                try:
                    async with asyncio.timeout(8):
                        while recuperado.cola.pendientes():
                            await asyncio.sleep(0.02)
                    assert recibidos(ruta_receptor) == [(e.id, e.cuerpo()) for e in (primero, ultimo)]
                    final = await latido(monitor)
                    assert (final.enlace_ok, final.pendientes_sincronizar) == (True, 0)
                finally:
                    assert await asyncio.to_thread(recuperado.detener)
