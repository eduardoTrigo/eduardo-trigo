import io
import json
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from planta_contrato import EstadoOrden, NotaCierre, NotaRecorrida, Topicos

from sistema.auditoria import diario_desde_entorno
from sistema.auditoria_postgres import leer_diario
from sistema.mqtt_client import cliente_cierres
from sistema.note_store import AlmacenNotas
from sistema.ordenes.certificacion import (
    CertificacionBloqueada, HorasAutorizadas, RegistroComercial, liquidar, tarifa,
)
from sistema.ordenes.cierre_agente import AgenteCierre
from sistema.ordenes.cierre_ingreso import InboxCierres, ingresar_cierre
from sistema.ordenes.cierre_modelos import DeclaracionCierre, PruebaFinal, conciliar
from sistema.ordenes.cierre_runtime import WorkerCierres
from sistema.ordenes.modelos import Ejecutor, Intervalo, MaterialNecesario, PlanPublicable
from sistema.ordenes.servicio import AprobacionSinPublicar
from sistema.ollama_contratos import DIGEST, MODELO, VERSION
from sistema.persistent_ingress import crear_entrada_persistente


def test_inbox_reinicio_duplicado_y_colision(tmp_path):
    ruta = tmp_path / "notas.sqlite3"
    nota = NotaCierre(id="C-1", orden_id="OT-1", tecnico="Ana", empresa="propio",
                      ts=datetime.fromisoformat("2026-01-05T15:00:00-03:00"), audio_url=None)
    InboxCierres(ruta).guardar(nota)
    inbox = InboxCierres(ruta)
    inbox.guardar(nota)
    primera, = inbox.pendientes()
    assert primera == nota
    inbox.guardar(nota.model_copy(update={"empresa": "Servipat"}))
    assert inbox.pendientes() == ()
    assert inbox.estado(nota.id) == "identificador_en_conflicto"


def test_tarifas_vigentes_por_inicio():
    assert tarifa(datetime.fromisoformat("2024-12-31T23:59:00-03:00"), "SVP-01")[1] == Decimal(980)
    assert tarifa(datetime.fromisoformat("2025-01-01T00:00:00-03:00"), "SVP-01")[1] == Decimal(1150)


def plan(tareas=("I-VIB",), equipo="B-101", repuestos=()):
    return PlanPublicable(equipo=equipo, tareas=tareas, repuestos=repuestos, detiene_equipo=False,
                          reduce_inyeccion=False, ejecutor=Ejecutor(tipo="contratista", nombre="Servipat"))


def declaracion(tareas=("I-VIB",), **cambios):
    datos = dict(orden_mencionada=None, tareas=tareas, horas=Decimal("3"), repuestos=(),
                 prueba=PruebaFinal(resultado="Sin pérdida", veredicto="conforme",
                                    valor=Decimal(110), unidad="kg/cm²"))
    return DeclaracionCierre(**(datos | cambios))


def registro(horas=4, **cambios):
    inicio = datetime.fromisoformat("2026-03-12T13:05:00-03:00")
    return RegistroComercial(**(dict(
        orden_id="OT-1", revision_aprobada=2, inicio_trabajo=inicio, referencia_inicio="parte de inicio",
        referencia_ingreso_egreso="planilla de ensayo", permanencia=Intervalo(
            desde=inicio, hasta=inicio + timedelta(hours=horas),
        ),
    ) | cambios))


def test_movilidad_y_horas_no_autorizadas():
    resultado = liquidar(plan(("T-B-ROD", "SVP-06")), declaracion(
        ("T-B-ROD",), horas=Decimal("26.5"), conceptos=("SVP-06", "SVP-04"),
    ), registro(17.5))
    assert resultado.monto_usd == Decimal(1150)
    assert len(resultado.diferencias) == 2
    assert [p.item for p in resultado.partidas] == ["SVP-01"]


def test_horas_reconocidas_y_movilizacion_de_orden():
    tareas = ("SVP-04", "SVP-06")
    with pytest.raises(CertificacionBloqueada, match="autorización"):
        liquidar(plan(tareas), declaracion(tareas), registro())
    autorizacion = HorasAutorizadas(item="SVP-04", referencia="permiso", horas=Decimal(4),
                                    emitida_en=registro().inicio_trabajo - timedelta(days=1))
    acreditado = registro().model_copy(update={"horas": autorizacion})
    resultado = liquidar(plan(tareas), declaracion(tareas, horas=Decimal("5.5")), acreditado)
    assert resultado.monto_usd == Decimal(452)
    assert resultado.diferencias
    assert liquidar(plan(tareas), declaracion(tareas), acreditado).monto_usd == Decimal(384)


def test_tarea_manual_horaria_excluye_recargo_en_turno_diurno():
    base = registro()
    permiso = HorasAutorizadas(item="SVP-04", referencia="permiso", horas=Decimal(4),
                               emitida_en=base.inicio_trabajo - timedelta(days=1),
                               horas_recargo=Decimal(4), referencia_recargo="pedido")
    tarea = ("NO-ESTANDAR",)
    with pytest.raises(CertificacionBloqueada, match="partida horaria"):
        liquidar(plan(tarea), declaracion(tarea), base)
    resultado = liquidar(plan(tarea), declaracion(tarea, horas=Decimal(4)),
                         base.model_copy(update={"horas": permiso}))
    assert resultado.monto_usd == Decimal(272)
    assert resultado.diferencias == ("El recargo autorizado excede el tiempo posible fuera de turno",)


def test_prueba_fallida_queda_pendiente_de_conciliacion():
    resultado = declaracion(prueba=PruebaFinal(resultado="La junta pierde", veredicto="fallida"))
    assert conciliar(plan(), "OT-1", resultado) == ("La prueba final requiere un resultado conforme",)


def test_cierres_ejemplo_oficiales():
    ruta = Path(__file__).resolve().parents[3] / "academia2026-tp/datos/documentos/contrato/cierres_ejemplo.json"
    if not ruta.is_file():
        pytest.skip("Requiere el checkout oficial adyacente")
    casos = json.loads(ruta.read_text(encoding="utf-8"), parse_float=Decimal)
    for caso in casos:
        inicio = datetime.fromisoformat(caso["fecha_inicio"])
        horas = Decimal(caso["horas_registro_ingreso"])
        equipos = ("B-101", "B-102", "B-103") if caso["equipo"] == "PLANTA" else ()
        fuente = registro(
            inicio_trabajo=inicio, equipos_vibracion=equipos,
            permanencia=Intervalo(desde=inicio, hasta=inicio + timedelta(seconds=int(horas * 3600))),
        )

        def materiales(campo):
            return tuple(MaterialNecesario(codigo=r["codigo"], cantidad=Decimal(r["cantidad"]), unidad="unidad")
                         for r in caso[campo])

        tareas = tuple(caso["tareas"])
        prevista = plan(tareas, caso["equipo"], materiales("repuestos_orden"))
        dicha = declaracion(tareas, horas=Decimal(caso["horas_declaradas"]),
                            repuestos=materiales("repuestos_declarados"),
                            monto_declarado_usd=Decimal(caso["monto_declarado_usd"]))
        resultado = liquidar(prevista, dicha, fuente)
        assert resultado.lista == caso["lista_aplicada"], caso["orden_id"]
        esperado = Decimal(caso["monto_habilita_usd"])
        if caso["orden_id"] == "OT-24-0010":
            # El JSON identifica una bomba, pero su monto de referencia multiplica la tarifa por tres.
            assert resultado.monto_usd == Decimal(280) and esperado == Decimal(840)
        else:
            assert resultado.monto_usd == esperado, caso["orden_id"]
        assert bool(resultado.diferencias or conciliar(prevista, caso["orden_id"], dicha)) == (
            caso["estado"] == "Observada"
        ), caso["orden_id"]


def test_mqtt_confirma_despues_de_sqlite_y_reentrega_si_falla(tmp_path):
    inbox = InboxCierres(tmp_path / "sqlite.db")
    nota = NotaCierre(id="C-MQTT", orden_id="OT-1", tecnico="Ana", empresa="propio",
                      ts=registro().inicio_trabajo, audio_url=None)
    cliente = cliente_cierres("prueba-cierres", lambda datos: ingresar_cierre(inbox, datos))
    conectado = Mock()
    conectado.subscribe.return_value = (0, 1)
    cliente.on_connect(conectado, None, {}, 0, None)
    conectado.subscribe.assert_called_once_with(Topicos.CIERRES, qos=1)
    conectado.ack.side_effect = lambda *_: inbox.estado(nota.id) == "pendiente" or pytest.fail("ACK prematuro")
    mensaje = SimpleNamespace(topic=Topicos.CIERRES, payload=nota.model_dump_json().encode(), mid=8, qos=1)
    cliente.on_message(conectado, None, mensaje)
    conectado.ack.assert_called_once_with(8, 1)
    fallo = cliente_cierres("prueba-cierres", lambda _datos: False)
    fallo.on_message(conectado, None, mensaje)
    conectado.disconnect.assert_called_once()
    assert conectado.ack.call_count == 1


def test_cadena_langchain_y_reinicio_del_worker(tmp_path, monkeypatch):
    monkeypatch.setenv("PIA3_ORDENES_MODELO", "historico-compacto")
    ruta_auditoria = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(ruta_auditoria))
    nota = NotaCierre(id="C-2", orden_id="OT-1", tecnico="Ana", empresa="Servipat", ts=registro().inicio_trabajo,
                      audio_url="/media/audios/C-2.wav", fotos=["/media/fotos/fin.jpg"])
    inbox = InboxCierres(tmp_path / "notas.sqlite3")
    inbox.guardar(nota)
    texto = "Hice análisis de vibraciones. Fueron 3 horas. Prueba a 110 kg/cm² sin pérdida."
    consulta = []

    def ollama(request):
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": VERSION})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODELO, "digest": DIGEST}]})
        cuerpo = json.loads(request.content)
        assert cuerpo["format"] == DeclaracionCierre.model_json_schema()
        assert cuerpo["options"]["num_ctx"] == 4096
        assert texto in cuerpo["messages"][1]["content"]
        referencias = json.loads(cuerpo["messages"][1]["content"])["codigos_y_unidades"]
        assert referencias["tareas"] == {"I-VIB": "Análisis de vibraciones con colector"}
        consulta.append(request.url.path)
        return httpx.Response(200, json={
            "model": MODELO, "done": True, "done_reason": "stop", "eval_count": 88,
            "prompt_eval_count": 103, "eval_duration": 5_000_000_000,
            "message": {"role": "assistant", "content": declaracion().model_dump_json()},
        })

    wav = io.BytesIO()
    with wave.open(wav, "wb") as archivo:
        archivo.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        archivo.writeframes(b"\0" * 3200)
    servicio = Mock()
    servicio.recuperar_cierre.return_value = None
    servicio.repositorio.obtener.return_value = SimpleNamespace(
        estado=EstadoOrden.aprobada, plan=plan(), identidad=SimpleNamespace(id=nota.orden_id, correlation_id="INC-C2"),
    )
    servicio.registrar_cierre.side_effect = [AprobacionSinPublicar(), SimpleNamespace(bloqueo=None)]
    motor = Mock(return_value=texto)
    agente = AgenteCierre("http://127.0.0.1:11434", transporte=httpx.MockTransport(ollama))
    with diario_desde_entorno():
        WorkerCierres(inbox, servicio, motor, agente, descargar=lambda *a, **k: wav.getvalue()).procesar(nota)
    assert inbox.estado(nota.id) == "espera_aprobacion_publicada"
    detalle = inbox.detalle(nota.id)
    assert detalle.fotos == tuple(nota.fotos)
    assert detalle.declaracion.prueba.valor == 110
    relanzado = InboxCierres(inbox.ruta)
    WorkerCierres(relanzado, servicio, motor, agente).procesar(nota)
    assert relanzado.estado(nota.id) == "completada"
    assert motor.call_count == len(consulta) == 1
    inferencia, validacion, preparacion = leer_diario(ruta_auditoria, [0])
    assert inferencia.etapa == "metricas_ollama_cierre" and inferencia.nota_id == nota.id
    assert inferencia.tokens_entrada_reales == 103 and inferencia.tokens_salida_reales == 88
    assert inferencia.eval_duration_ns == 5_000_000_000 and inferencia.estado == "ok"
    assert validacion.etapa == "validacion_cierre" and preparacion.orden_id == nota.orden_id
    for paso in (inferencia, validacion, preparacion):
        assert (paso.nota_id, paso.orden_id, paso.correlation_id) == (nota.id, nota.orden_id, "INC-C2")
    assert texto.encode() not in ruta_auditoria.read_bytes()


def test_extraccion_de_cierre_no_retiene_ingreso_de_seguridad(tmp_path):
    ruta = tmp_path / "notas.sqlite3"
    recibir_recorrida = crear_entrada_persistente(AlmacenNotas(ruta))
    inbox = InboxCierres(ruta)
    nota = NotaCierre(id="C-BLOQUEADA", orden_id="OT-1", tecnico="Ana", empresa="Servipat",
                      ts=registro().inicio_trabajo, audio_url="/media/audios/cierre.wav")
    inbox.guardar(nota)
    servicio = Mock()
    servicio.recuperar_cierre.return_value = None
    servicio.repositorio.obtener.return_value = SimpleNamespace(
        estado=EstadoOrden.aprobada, plan=plan(), identidad=SimpleNamespace(id=nota.orden_id, correlation_id="INC-C"),
    )
    extrayendo, liberar = Event(), Event()

    def preparar(_nota, _plan):
        extrayendo.set()
        liberar.wait(5)
        raise TimeoutError

    worker = WorkerCierres(inbox, servicio, Mock(), Mock())
    worker._preparar = preparar
    with ThreadPoolExecutor(max_workers=1) as pool:
        futuro = pool.submit(worker.procesar, nota)
        try:
            assert extrayendo.wait(2)
            assert recibir_recorrida(NotaRecorrida(
                id="REC-S1", ts=nota.ts, operador="Operador", audio_url="/media/audios/s1.wav", recorrida_id="R-1",
            ))
            assert not futuro.done()
        finally:
            liberar.set()
        futuro.result(timeout=2)
    assert inbox.estado(nota.id) == "medio_o_modelo_no_disponible"
    servicio.registrar_cierre.assert_not_called()


def test_supervisor_registra_cierre_discrepante(tmp_path):
    inbox = InboxCierres(tmp_path / "cierres.sqlite3")
    nota = NotaCierre(
        id="C-P2", orden_id="OT-1", tecnico="Ana",
        empresa="propio", ts=registro().inicio_trabajo,
        audio_url=None,
    )
    inbox.guardar(nota)
    assert inbox.actualizar(nota.id, "espera_confirmacion")
    assert not inbox.actualizar(nota.id, "pendiente")
    assert inbox.actualizar(nota.id, "requiere_nuevo_cierre")
    assert inbox.estado(nota.id) == "requiere_nuevo_cierre"
