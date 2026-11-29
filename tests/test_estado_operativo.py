import asyncio
from threading import Event
from unittest.mock import Mock

import pytest

from sistema.estado_operativo import MonitorEstadoOperativo, SondaProxy


def test_enlace_desconocido_disponible_caido_restablecido_y_vencido(caplog):
    reloj = Mock(return_value=1)
    resultados = iter((True, False, True, "true", True))

    async def sondear():
        return next(resultados)

    monitor = MonitorEstadoOperativo(sondear, reloj=reloj)
    assert monitor.leer() == (False, 0)
    with caplog.at_level("INFO"):
        for enlace in (True, False, True, False, True):
            asyncio.run(monitor.actualizar())
            assert monitor.leer() == (enlace, 0)
        reloj.return_value = 16
        assert monitor.leer() == (False, 0)
        assert monitor.leer() == (False, 0)

    assert "Enlace externo: caído" in caplog.text
    assert "Enlace externo: desconocido" in caplog.text
    assert caplog.text.count("observación vencida") == 1


def test_conteo_externo_se_actualiza_y_un_fallo_invalida_el_conteo():
    async def sondear():
        raise TimeoutError

    fuente = Mock(side_effect=[3, OSError(), 0, True, -1, 2])
    reloj = Mock(return_value=10)
    monitor = MonitorEstadoOperativo(sondear, (fuente, lambda: 1), reloj=reloj)
    assert monitor.leer() == (False, None)
    for pendientes in (4, None, 1, None, None, 3):
        asyncio.run(monitor.actualizar())
        assert monitor.leer() == (False, pendientes)
    reloj.return_value = 25
    assert monitor.leer() == (False, None)


@pytest.mark.parametrize(("respuesta", "observado"), [
    (b"HTTP/1.1 200 Connection Established\r\n\r\n", True),
    (b"", False),
    (b"HTTP/1.1 502 Bad Gateway\r\n\r\n", None),
    (b"HTTP/1.1 200\r\nX: valor\r\n", None),
    (b"HTTP/1.1 200\r\nInvalida\r\n\r\n", None),
    (b"respuesta invalida\r\n\r\n", None),
])
def test_sonda_solo_envia_connect_al_proxy(respuesta, observado):
    async def comprobar():
        recibido = asyncio.get_running_loop().create_future()

        async def atender(lector, escritor):
            recibido.set_result(await lector.readuntil(b"\r\n\r\n"))
            escritor.write(respuesta)
            await escritor.drain()
            escritor.close()

        async with await asyncio.start_server(atender, "127.0.0.1") as proxy:
            puerto = proxy.sockets[0].getsockname()[1]
            sonda = SondaProxy(f"http://127.0.0.1:{puerto}", "example.test:443")
            assert await sonda.consultar() is observado
            assert await recibido == (
                b"CONNECT example.test:443 HTTP/1.1\r\nHost: example.test:443\r\n\r\n"
            )

    asyncio.run(comprobar())


def test_sondeo_en_curso_no_bloquea_lecturas_y_tiene_plazo(monkeypatch):
    monkeypatch.setattr("sistema.estado_operativo.PLAZO_SONDEO", 0.05)
    iniciado = Event()
    cancelado = Event()

    async def sondear():
        iniciado.set()
        try:
            await asyncio.Future()
        finally:
            cancelado.set()

    monitor = MonitorEstadoOperativo(sondear)
    monitor.iniciar()
    try:
        assert iniciado.wait(2)
        assert monitor.leer() == (False, 0)
        assert cancelado.wait(2)
    finally:
        assert monitor.detener()


@pytest.mark.parametrize(("proxy", "destino"), [
    ("https://enlace:3128", "example.test:443"),
    ("http://user:pass@enlace:3128", "example.test:443"),
    ("http://enlace:3128", "example.test:443\r\nextra"),
    ("http://enlace:3128", "example.test:65536"),
    ("http://enlace:3128", "example.test"),
])
def test_sonda_rechaza_configuracion_invalida(proxy, destino):
    with pytest.raises(ValueError):
        SondaProxy(proxy, destino)
