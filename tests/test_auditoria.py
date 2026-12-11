import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from threading import Barrier
from time import monotonic
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import httpx
import pytest
from planta_contrato import EventoSistema, TipoEvento

from sistema.auditoria import correlacionar, diario_desde_entorno, registrar_paso
from sistema.auditoria_postgres import consultar, importar, leer_diario, resumir
from sistema.execution_budget import AisladorLecturas, ConsumoEjecucion, ControlEjecucion, PresupuestoEjecucion
from sistema.note_store import AlmacenNotas
from sistema.ordenes.inbox import CapturaEscalado, InboxOrdenes, correlacion_de
from sistema.part_ollama import DIGEST, ExtraccionOllama
from sistema.plant_tools import CatalogoToolsPlanta
from sistema.outbox_publisher import publicar_siguiente
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres
from sistema.rag_retrieval import ResultadoManuales
from sistema.security_outbox import OutboxSeguridad
from sistema.security_persistent_processor import crear_procesador_persistente
from test_part_ollama import RESPUESTA, _servidor
from test_security_messages import crear_nota
from test_transcription_service import crear_wav_prueba


def test_diario_importable_con_proyeccion_saneada_y_estado(tmp_path, monkeypatch):
    ruta = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(ruta))
    retriever = Mock()
    retriever.buscar.return_value = ResultadoManuales(corpus="0" * 64, modo="textual_postgresql", resultados=[])
    with diario_desde_entorno(), correlacionar("INC-fixture"):
        CatalogoToolsPlanta(retriever=retriever).ejecutar("buscar_manuales", {
            "consulta": "Contenido sensible de fixture", "modo": "textual", "top_k": 3,
        })
        registrar_paso(etapa="lectura", clase="herramienta", nota_id="NOTA-fixture", resultado="ok",
                       argumentos={"tag": "B-102", "variable": "presion", "limite": "10",
                                   "token": "secreto-fixture", "desde": datetime.now(timezone.utc)})
    original = ruta.read_bytes()
    assert b"Contenido sensible" not in original and b"secreto-fixture" not in original

    with ruta.open("ab") as archivo:
        archivo.write(b'{"incompleto":')
    with diario_desde_entorno():
        registrar_paso(etapa="cierre", clase="determinista", resultado="revision_manual", estado="abstencion")
    descartadas = [0]
    tool, lectura, cierre = leer_diario(ruta, descartadas)
    assert descartadas == [1]
    assert tool.correlation_id == lectura.correlation_id == "INC-fixture"
    assert tool.herramienta == "buscar_manuales" and tool.argumentos.top_k == 3
    assert lectura.nota_id == "NOTA-fixture" and lectura.argumentos.tag == "B-102"
    assert lectura.argumentos.limite is None and lectura.argumentos.desde.utcoffset() == timedelta(0)
    assert cierre.estado == "abstencion" and cierre.correlation_id is None
    assert lectura.identificador() == type(lectura).model_validate_json(lectura.serializar()).identificador()


def test_inferencias_con_conteos_reales_y_fallo_sin_inventar_tokens(tmp_path, monkeypatch):
    ruta = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(ruta))
    contexto = json.dumps({"entrada_actual": {"nota": {"id": "NOTA-fixture"}, "transcripcion": "privada"}})

    async def indisponible(request):
        raise httpx.ReadTimeout("secreto presente en el mensaje de la excepción", request=request)

    with diario_desde_entorno():
        proveedor = _servidor(RESPUESTA | {"eval_duration": 400_000_000, "load_duration": 10_000_000})
        proveedor.extraer(contexto, timeout=1.0, max_tokens=100)
        fallido = ExtraccionOllama("http://ollama-llm:11434", transporte=httpx.MockTransport(indisponible))
        with pytest.raises(TimeoutError):
            fallido.extraer(contexto, timeout=1.0, max_tokens=100)

    exito, timeout = leer_diario(ruta, [0])
    assert exito.estado == "ok" and exito.revision_modelo == DIGEST and exito.costo_api == 0
    assert (exito.tokens_entrada_reales, exito.tokens_salida_reales, exito.eval_duration_ns) == (120, 20, 400_000_000)
    assert timeout.estado == "timeout" and timeout.tokens_salida_reales is None and timeout.eval_duration_ns is None
    assert b"privada" not in ruta.read_bytes() and b"secreto" not in ruta.read_bytes()


def test_alerta_local_confirma_con_diario_indisponible(tmp_path, monkeypatch, caplog):
    ruta = tmp_path / "seguridad.sqlite3"
    almacen = AlmacenNotas(ruta)
    alertas = OutboxSeguridad(ruta)
    nota = crear_nota()
    motor = Mock()
    motor.transcribir.return_value = "Hay un chorro de agua a presión"
    procesar = crear_procesador_persistente(almacen=almacen, motor=motor)
    monkeypatch.setattr("sistema.security_pipeline.descargar_audio", lambda _: crear_wav_prueba())
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(tmp_path / "directorio-ausente" / "auditoria.jsonl"))
    postgres = Mock(side_effect=ErrorConexionPostgres("PostgreSQL indisponible"))
    monkeypatch.setattr("sistema.auditoria_postgres.conectar_postgres", postgres)
    with pytest.raises(ErrorConexionPostgres):
        consultar(None)
    broker = MagicMock()
    broker.conectado.is_set.return_value = True
    broker.publish.return_value.rc = 0
    broker.publish.return_value.is_published.return_value = True

    with diario_desde_entorno():
        assert almacen.guardar(nota)
        assert almacen.reclamar_siguiente() == nota
        assert procesar(nota)
        assert alertas.pendientes() == 2
        assert publicar_siguiente(alertas, broker) and publicar_siguiente(alertas, broker)
    assert almacen.obtener_estado(nota.id) == "completada" and alertas.pendientes() == 0
    assert broker.publish.call_count == 2 and postgres.call_count == 1
    assert "Diario de auditoría indisponible" in caplog.text


def test_correlacion_de_dos_turnos_concurrentes_y_sus_workers(tmp_path, monkeypatch):
    ruta = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(ruta))
    barrera = Barrier(2)

    def turno(nota_id):
        control = ControlEjecucion(nota_id, f"TURNO-{nota_id}", PresupuestoEjecucion(), ConsumoEjecucion(),
                                   inicio=monotonic(), reloj=monotonic, cancelada=lambda: False)

        def leer():
            barrera.wait(timeout=3)
            registrar_paso(etapa="lectura_aislada", clase="herramienta", resultado="ok")

        control.paso("extraccion", leer, aislador=AisladorLecturas())
        registrar_paso(etapa="fuera_de_turno", clase="determinista", resultado="ok", ejecucion_id=control.id)

    with diario_desde_entorno(), ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(turno, ("NOTA-A", "NOTA-B")))
    pasos = list(leer_diario(ruta, [0]))
    assert len(pasos) == 6
    for nota in ("NOTA-A", "NOTA-B"):
        propios = [p for p in pasos if p.nota_id == nota]
        assert [p.etapa for p in propios] == ["lectura_aislada", "extraccion"]
        assert all(p.correlation_id == nota for p in propios)
        assert propios[1].ejecucion_id == f"TURNO-{nota}"
    assert all(p.correlation_id is None and p.nota_id is None for p in pasos if p.etapa == "fuera_de_turno")


def test_consulta_usa_parametros_y_valida_intervalo(monkeypatch):
    db = MagicMock()
    conectar = Mock(return_value=nullcontext(db))
    monkeypatch.setattr("sistema.auditoria_postgres.conectar_postgres", conectar)
    ahora = datetime.now(timezone.utc)
    assert consultar(None, nota_id="N1", correlation_id="INC-1", orden_id="OT-1",
                     desde=ahora, hasta=ahora + timedelta(seconds=1), limite=2) == []
    sentencia, parametros = db.execute.call_args.args
    assert "detalle->>'orden_id' = %(orden_id)s" in sentencia.as_string()
    assert (parametros["nota_id"], parametros["correlation_id"], parametros["orden_id"]) == ("N1", "INC-1", "OT-1")
    assert parametros["desde"] == ahora and parametros["limite"] == 2
    with pytest.raises(ValueError, match="zona horaria"):
        consultar(None, desde=ahora.replace(tzinfo=None))
    with pytest.raises(ValueError, match="Límite"):
        consultar(None, limite=1001)
    conectar.assert_called_once()


def test_inbox_vincula_solo_las_notas_del_evento_confirmado(tmp_path, monkeypatch):
    ruta = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(ruta))
    db = MagicMock()
    db.execute.return_value.fetchone.side_effect = [None, ("huella-insertada",)]
    repo = Mock()
    repo.transaccion.return_value = nullcontext(db)
    evento = EventoSistema(id="EV-1", ts=datetime.now(timezone.utc), tipo=TipoEvento.escalado,
                         origen="parte", equipo="B-102", resumen="contenido privado", nota_ids=["N1", "N2"])
    with diario_desde_entorno():
        cid = InboxOrdenes(repo).recibir(CapturaEscalado(evento=evento, revision=0))
    paso, = leer_diario(ruta, [0])
    assert paso.etapa == "ingreso_incidente" and paso.correlation_id == cid == correlacion_de(evento.id)
    assert paso.evento_id == evento.id and paso.notas_relacionadas == ("N1", "N2")
    assert paso.orden_id is None and paso.nota_id is None
    assert b"contenido privado" not in ruta.read_bytes()


def test_resumen_distingue_medidas_ausentes_de_ceros(tmp_path, monkeypatch):
    db = MagicMock()
    db.execute.return_value.fetchall.side_effect = [
        [("inferir", 4, 1, 1, 1, 1, 2, [20.0, 29.0], 1, 0, 0, None, 1, 0),
         ("inicio", 1, 1, 0, 0, 0, 0, None, 0, None, 0, None, 0, None)],
        [],
    ]
    db.execute.return_value.fetchone.return_value = None
    monkeypatch.setattr("sistema.auditoria_postgres.conectar_postgres", lambda *_a, **_k: nullcontext(db))
    ruta_ausente = tmp_path / "ausente.sqlite3"
    salida = resumir(None, sqlite=ruta_ausente)
    inferir, inicio = (salida["acumuladas"][etapa] for etapa in ("inferir", "inicio"))
    assert inferir["por_estado"] == {"ok": 1, "error": 1, "timeout": 1, "abstencion": 1}
    assert inferir["latencia_ms"] == {"muestras": 2, "p50": 20.0, "p95": 29.0}
    assert inferir["tokens_entrada_reales"] == {"muestras": 1, "total": 0}
    assert inferir["tokens_salida_reales"] == {"muestras": 0, "total": None}
    assert inferir["reintentos"] == {"muestras": 1, "total": 0}
    assert inicio["latencia_ms"] == {"muestras": 0, "p50": None, "p95": None}
    assert inicio["reintentos"] == {"muestras": 0, "total": None}
    assert salida["historicas"]["ultima_observacion_circuito"] is None
    assert salida["instantaneas"]["pendientes_sincronizacion"] == {
        "cantidad": None, "observado_en": None, "motivo": "fuente_no_disponible",
    }
    assert not ruta_ausente.exists()


def test_importar_de_nuevo_usa_la_misma_clave_y_consulta_postgres(tmp_path, monkeypatch):
    if os.getenv("PIA3_AUDITORIA_POSTGRES_INTEGRATION") != "1":
        pytest.skip("Requiere PostgreSQL aislado con la migración 005 aplicada")
    ruta = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(ruta))
    identidad = uuid4().hex
    orden_id = f"OT-{identidad}"
    ahora = datetime.now(timezone.utc)
    with diario_desde_entorno():
        for i, (estado, duracion) in enumerate((("ok", 10), ("timeout", 30), ("abstencion", None))):
            registrar_paso(etapa=identidad, clase="inferencia", resultado=estado, estado=estado,
                           nota_id=identidad if i < 2 else None, correlation_id=identidad, orden_id=orden_id,
                           notas_relacionadas=(identidad, "NOTA-ADICIONAL") if i == 2 else None,
                           ts_utc=ahora + timedelta(microseconds=i), duracion_ms=duracion,
                           tokens_entrada_reales=70 if i == 0 else None, reintento=bool(i) if i < 2 else None)
    with ruta.open("ab") as archivo:
        archivo.write(b'{"no_es_el_esquema":true}\n')
    config = ConfiguracionPostgres.desde_entorno()
    assert importar(config, [ruta]) == {"leidas": 3, "insertadas": 3, "repetidas": 0, "descartadas": 1}
    assert importar(config, [ruta]) == {"leidas": 3, "insertadas": 0, "repetidas": 3, "descartadas": 1}
    intervalo = {"desde": ahora, "hasta": ahora + timedelta(microseconds=3)}
    filas = consultar(config, nota_id=identidad, correlation_id=identidad, orden_id=orden_id, etapa=identidad,
                      **intervalo)
    assert len(filas) == 3 and filas[0]["nota_id"] == filas[0]["correlation_id"] == identidad
    assert filas[0]["id"] == next(leer_diario(ruta, [0])).identificador()
    assert consultar(config, orden_id=orden_id, limite=1) == filas[:1]
    assert consultar(config, nota_id=identidad, orden_id="OT-AJENA") == []
    assert consultar(config, nota_id=identidad, etapa="otra") == []
    acumuladas = resumir(config, **intervalo)["acumuladas"][identidad]
    assert acumuladas["por_estado"] == {"ok": 1, "error": 0, "timeout": 1, "abstencion": 1}
    assert acumuladas["latencia_ms"] == {"muestras": 2, "p50": 20.0, "p95": 29.0}
    assert acumuladas["tokens_entrada_reales"] == {"muestras": 1, "total": 70}
    assert acumuladas["tokens_salida_reales"] == {"muestras": 0, "total": None}
    assert acumuladas["reintentos"] == {"muestras": 2, "total": 1}
