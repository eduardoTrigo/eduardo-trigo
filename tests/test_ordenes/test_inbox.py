import json
import sqlite3
from contextlib import closing

import pytest
from planta_contrato import EventoSistema, TipoEvento

from sistema.ordenes.inbox import CapturaEscalado, TraspasoB1, correlacion_de


def test_escalado_separa_evento_y_revisiones(instante):
    evento = EventoSistema(
        id="EV-01", tipo=TipoEvento.escalado, ts=instante, equipo="B-102", origen="sensor", resumen="Prueba",
    )
    assert CapturaEscalado(evento=evento, revision=0).correlation_id is None
    assert correlacion_de(evento.id) == correlacion_de("EV-01")
    assert correlacion_de("EV-02") != correlacion_de(evento.id)
    with pytest.raises(ValueError):
        CapturaEscalado(evento=evento, revision=1)


def test_sqlite_reintenta_despues_del_commit_remoto_y_transfiere_revision(tmp_path, instante):
    ruta = tmp_path / "b1.sqlite"
    evento = EventoSistema(
        id="EV-01", tipo=TipoEvento.escalado, ts=instante, equipo="B-102", origen="sensor", resumen="Prueba",
    )
    with closing(sqlite3.connect(ruta)) as db, db:
        db.execute("CREATE TABLE eventos_b1 (id TEXT, detalle TEXT, contexto TEXT, intentos_contexto INTEGER)")
        db.execute("CREATE TABLE outbox (id TEXT, payload TEXT, es_b1 INTEGER)")
        db.execute("INSERT INTO eventos_b1 VALUES (?, ?, ?, ?)", (evento.id, "{}", "pendiente", 0))
        db.execute("INSERT INTO outbox VALUES (?, ?, 1)", (evento.id, evento.model_dump_json()))

    capturas = []

    def destino(captura):
        capturas.append(captura)
        if len(capturas) == 1:
            raise OSError("Se perdió la respuesta después del commit remoto")

    with pytest.raises(OSError):
        TraspasoB1(ruta, destino).transferir_siguiente()
    relay = TraspasoB1(ruta, destino)
    assert relay.transferir_siguiente()
    assert capturas[0] == capturas[1]
    assert capturas[0].revision == 0 and capturas[0].evidencia is None
    assert relay.transferir_siguiente()
    assert capturas[-1].revision == 1
    assert not relay.transferir_siguiente()
    with closing(sqlite3.connect(ruta)) as db, db:
        db.execute("UPDATE eventos_b1 SET detalle = ?, contexto = 'registrado', intentos_contexto = 1",
                   (json.dumps({"tendencia": [3, 4]}),))
    assert TraspasoB1(ruta, destino).transferir_siguiente()
    assert capturas[-1].revision == 2
    assert capturas[-1].evidencia["detalle"] == {"tendencia": [3, 4]}
