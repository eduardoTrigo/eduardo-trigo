import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest

from sistema.auditoria import correlacionar, diario_desde_entorno, registrar_paso
from sistema.auditoria_postgres import consultar, importar, leer_diario
from sistema.note_store import AlmacenNotas
from sistema.part_ollama import DIGEST, ExtraccionOllama
from sistema.plant_tools import CatalogoToolsPlanta
from sistema.postgres import ConfiguracionPostgres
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

    with diario_desde_entorno():
        assert almacen.guardar(nota)
        assert almacen.reclamar_siguiente() == nota
        assert procesar(nota)
    assert almacen.obtener_estado(nota.id) == "completada" and alertas.pendientes() == 2
    assert "Diario de auditoría indisponible" in caplog.text


def test_importar_de_nuevo_usa_la_misma_clave_y_consulta_postgres(tmp_path, monkeypatch):
    if os.getenv("PIA3_AUDITORIA_POSTGRES_INTEGRATION") != "1":
        pytest.skip("Requiere PostgreSQL aislado con la migración 005 aplicada")
    ruta = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(ruta))
    identidad = uuid4().hex
    ahora = datetime.now(timezone.utc)
    with diario_desde_entorno():
        registrar_paso(etapa="fixture", clase="determinista", resultado="ok", nota_id=identidad,
                       correlation_id=identidad, ts_utc=ahora)
    config = ConfiguracionPostgres.desde_entorno()
    assert importar(config, [ruta]) == {"leidas": 1, "insertadas": 1, "repetidas": 0, "descartadas": 0}
    assert importar(config, [ruta]) == {"leidas": 1, "insertadas": 0, "repetidas": 1, "descartadas": 0}
    filas = consultar(config, nota_id=identidad, correlation_id=identidad, etapa="fixture",
                      desde=ahora, hasta=ahora + timedelta(seconds=1))
    assert len(filas) == 1 and filas[0]["nota_id"] == filas[0]["correlation_id"] == identidad
    assert filas[0]["id"] == next(leer_diario(ruta, [0])).identificador()
    assert consultar(config, nota_id=identidad, etapa="otra") == []
