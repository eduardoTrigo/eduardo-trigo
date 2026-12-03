import asyncio
import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from time import monotonic
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from sistema.context_builder import construir_contexto
from sistema.context_builder_models import Alcance, DatosDiagnostico, Lectura, RelacionDiagnostico, SolicitudContextoDiagnostico
from sistema.contexto_diagnostico import CORPUS_DIAGNOSTICO, seleccionar_evidencia
from sistema.ordenes.catalogo import cargar_catalogo_ordenes
from sistema.ordenes.diagnostico import AdaptadorDiagnostico, validar_diagnostico
from sistema.ordenes.diagnostico_modelos import AnalisisMantenimiento, ErrorInferencia, PresupuestoInferencia, ReferenciaEvidencia
from sistema.ordenes.diagnostico_ollama import DiagnosticoOllama
from sistema.ordenes.modelos import MaterialNecesario, PropuestaOrden
from sistema.ordenes.persistencia import RepositorioOrdenes, desde_jsonb
from sistema.ordenes.workflow import WorkflowOrdenes, id_orden
from sistema.ordenes.workflow_modelos import (
    CasoOrdenes, ContextoCaso, CorroboracionDiagnostico, EstadoWorkflow, Hallazgo, LimitesWorkflow, clasificar_diagnostico,
)
from sistema.part_ollama import DIGEST, MODELO, VERSION
from sistema.postgres import ConfiguracionPostgres
from sistema.rag_corpus import Aplicabilidad
from sistema.rag_retrieval import ResolucionCita, ResultadoManual, ResultadoManuales

from test_contexto_diagnostico import captura


def salida(**cambios):
    return {"ruta": "insuficiente", "observado": "B-101", "motivo": "Falta corroboración",
            "faltantes": ("Medición complementaria",), **cambios}


def test_salida_cerrada_y_sin_autoridad():
    assert AnalisisMantenimiento.model_validate(salida()).ruta == "insuficiente"
    with pytest.raises(ValidationError):
        AnalisisMantenimiento.model_validate(salida(autoridad={"rol": "sistema"}))


def test_causa_sin_evidencia_se_rechaza():
    with pytest.raises(ValidationError):
        AnalisisMantenimiento.model_validate(salida(causas=(
            {"equipo": "B-101", "descripcion": "Acople", "respaldo": "respaldada", "evidencias": (), "citas": ()},
        )))


CORTE = datetime(2025, 8, 10, 15, tzinfo=timezone.utc)


def mock_ollama(salidas, peticiones, *, version=VERSION, digest=DIGEST):
    async def responder(peticion):
        if peticion.url.path == "/api/version":
            return httpx.Response(200, json={"version": version})
        if peticion.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODELO, "digest": digest}]})
        assert peticion.url.path == "/api/chat"
        peticiones.append(json.loads(peticion.content))
        valor = salidas.pop(0)
        if callable(valor):
            return await valor()
        if isinstance(valor, Exception):
            raise valor
        if isinstance(valor, str):
            valor = {"message": {"role": "assistant", "content": valor}}
        return httpx.Response(200, json={
            "model": MODELO, "done": True, "done_reason": "stop",
            "prompt_eval_count": 500, "eval_count": 60, **valor,
        })

    return DiagnosticoOllama("http://127.0.0.1:11434", transporte=httpx.MockTransport(responder))


@pytest.mark.parametrize(("respuesta", "codigo"), [
    ("{", "salida_invalida"),
    ('{"ruta":"insuficiente","ruta":"f10"}', "salida_invalida"),
    (json.dumps(salida(autoridad="sistema")), "salida_invalida"),
    ({"done_reason": "length", "message": {"role": "assistant", "content": json.dumps(salida())}}, "salida_invalida"),
    ({"model": "otro"}, "modelo_incompatible"),
    ({"eval_count": 321}, "tokens_contexto_agotados"),
    (httpx.ConnectError("indisponible"), "inferencia_no_disponible"),
])
def test_transporte_rechaza_respuestas_inseguras(respuesta, codigo):
    motor = mock_ollama([respuesta], [])
    with pytest.raises(ErrorInferencia) as error:
        motor.inferir("INC", "diagnostico", "prueba.v1", "Reglas", "{}", AnalisisMantenimiento, monotonic() + 2)
    assert error.value.motivo == codigo and error.value.traza.prompt == "prueba.v1"


@pytest.mark.parametrize("config", [{"version": "otra"}, {"digest": "0" * 64}])
def test_preflight_incompatible_no_abre_chat(config):
    peticiones = []
    motor = mock_ollama([], peticiones, **config)
    with pytest.raises(ErrorInferencia, match="modelo_incompatible"):
        motor.inferir("INC", "diagnostico", "prueba.v1", "Reglas", "{}", AnalisisMantenimiento, monotonic() + 2)
    assert not peticiones


def test_timeout_y_respuesta_tardia():
    async def tarde():
        try:
            await asyncio.sleep(2)
        except asyncio.CancelledError:
            return httpx.Response(200, json={"model": MODELO, "done": True, "done_reason": "stop",
                                             "message": {"role": "assistant", "content": json.dumps(salida())}})
        pytest.fail("No hubo cancelación del plazo")

    peticiones = []
    motor = mock_ollama([tarde], peticiones)
    with pytest.raises(ErrorInferencia, match="inferencia_timeout"):
        motor.inferir("INC", "diagnostico", "prueba.v1", "Reglas", "{}", AnalisisMantenimiento, monotonic() + 0.05)
    assert peticiones


def test_presupuesto_completo_antes_de_abrir_http():
    peticiones = []
    motor = mock_ollama([], peticiones)
    with pytest.raises(ErrorInferencia, match="tokens_contexto_agotados"):
        motor.inferir("INC", "diagnostico", "prueba.v1", "Reglas", "{}" * 4000, AnalisisMantenimiento, monotonic() + 2)
    assert not peticiones


def _caso(*capturas):
    e = capturas[0].evento
    return CasoOrdenes(correlation_id=capturas[0].correlation_id, evento_id=e.id, observado=e.equipo,
                       origen=e.origen, instante_evento=e.ts, recibidas=len(capturas), referencias=tuple(
                           ReferenciaEvidencia(evento_id=c.evento.id, revision=c.revision) for c in capturas
                       ))


def _documento(equipo, *, estado="verificada", aplicable="confirmada", vigente=True, integra=True):
    documento = ResultadoManual(
        documento="TX350-D", titulo_documento="Manual", tipo_documento="manual_fabricante",
        seccion="8.4", titulo="Válvulas", cita="TX350-D §8.4", pagina=8, revision="D",
        texto="El desgaste de válvulas puede reducir el caudal.", texto_truncado=False, vigente=vigente,
        aplicabilidad=Aplicabilidad(estado=aplicable), puntaje=1.0, posicion=1,
    )
    cita = ResolucionCita(cita=documento.cita, corpus=CORPUS_DIAGNOSTICO, equipo=equipo, estado=estado,
                         sha_texto=sha256(documento.texto.encode()).hexdigest() if integra else "0" * 64,
                         huella_contenido=documento.huella_contenido())
    return documento, cita


class ContextoEnsayo:
    def __init__(self, documentos=(), *, raiz=None, omitidos=False):
        self.documentos, self.raiz, self.omitidos = documentos, raiz, omitidos

    def contextualizar(self, caso, evidencia, plazo):
        from sistema.context_builder_models import Presupuesto

        entrada = seleccionar_evidencia(caso, evidencia)
        if self.raiz:
            entrada = entrada.model_copy(update={"raiz_candidata": RelacionDiagnostico(
                observado=caso.observado, candidato=self.raiz, fuente="Topología fixture",
            )})
        docs = Lectura(obtenida_en=CORTE, dato=ResultadoManuales(
            modo="textual_postgresql", corpus=CORPUS_DIAGNOSTICO, resultados=[d for d, _ in self.documentos],
        ))
        resultado = construir_contexto(SolicitudContextoDiagnostico(
            caso=entrada, evaluado_en=CORTE, alcance=Alcance(equipos=tuple(dict.fromkeys(
                (caso.observado, self.raiz) if self.raiz else (caso.observado,)
            ))),
            datos=DatosDiagnostico(documentos=docs, citas=tuple(r for _, r in self.documentos)),
            presupuesto=Presupuesto(tope_documentos=1) if self.omitidos else Presupuesto(),
        ))
        return ContextoCaso(referencias=caso.referencias, diagnostico=resultado)


def _propuesta(caso, *, equipo=None, codigo="T-B-VAL", material="TX-VAL-KIT", cantidad=1, cita="TX350-D §8.4",
               ruta="candidato", ref=None, unidad="kit"):
    equipo = equipo or caso.observado
    ref = ref or caso.referencias[0]
    return AnalisisMantenimiento(
        ruta=ruta, observado=caso.observado, raiz=equipo, motivo="Propuesta de ensayo",
        causas=({"equipo": equipo, "descripcion": "Válvulas gastadas", "respaldo": "respaldada", "evidencias": (ref,),
                 "citas": (cita,)},),
        propuesta=PropuestaOrden(equipo=equipo, tareas=(codigo,),
                                materiales=(MaterialNecesario(codigo=material, unidad=unidad, cantidad=Decimal(cantidad)),)),
    )


@pytest.mark.parametrize(("config", "cambio", "omitir", "esperado"), [
    ({}, {}, False, None),
    ({}, {"cita": "TX350-D §99"}, False, "cita_no_elegible"),
    ({"vigente": False}, {}, False, "cita_no_elegible"),
    ({"estado": "indeterminada", "aplicable": "indeterminada"}, {}, False, "cita_no_elegible"),
    ({}, {}, True, "cita_no_elegible"),
    ({"integra": False}, {}, False, "cita_no_elegible"),
    ({}, {"material": "FC-CART-10"}, False, "materiales_incompatibles"),
    ({}, {"cantidad": 2}, False, "materiales_incompatibles"),
    ({}, {"unidad": "unidad"}, False, "materiales_incompatibles"),
    ({}, {"codigo": "T-F-CAR"}, False, "tarea_no_aplicable"),
    ({}, {"ref": ReferenciaEvidencia(evento_id="inventado", revision=1)}, False, "evidencia_no_presente"),
])
def test_guardas_deterministas(config, cambio, omitir, esperado):
    evento = captura("medicion", variable="caudal")
    caso = _caso(evento)
    contexto = ContextoEnsayo((_documento("B-101", **config),), omitidos=omitir).contextualizar(caso, (evento,), 0)
    assert validar_diagnostico(caso, contexto, _propuesta(caso, **cambio), cargar_catalogo_ordenes()) == esperado


def test_reviewer_semantico_separado_rechaza_cita_irrelevante_y_no_recibe_auditoria():
    evento = captura("medicion", variable="caudal")
    caso = _caso(evento)
    analisis = _propuesta(caso)
    peticiones = []
    modelo = mock_ollama([
        analisis.model_dump_json(),
        json.dumps({"veredicto": "desfavorable", "motivo": "La cita es genérica y falta una medición"}),
    ], peticiones)
    adaptador = AdaptadorDiagnostico(ContextoEnsayo((_documento("B-101"),)), modelo)
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 2)
    propuesta = adaptador.diagnosticar(caso, contexto, None, monotonic() + 2)
    salida = adaptador.revisar(caso, contexto, propuesta, monotonic() + 2)
    assert not salida.favorable and salida.capa == "semantica"
    primero, segundo = peticiones
    assert primero["messages"][0]["content"] != segundo["messages"][0]["content"]
    assert all(s["think"] is False and s["truncate"] is False and s["shift"] is False and "tools" not in s for s in peticiones)
    assert all("auditoria_retrieval" not in s["messages"][1]["content"] for s in peticiones)
    assert propuesta.traza.huella_prompt != salida.traza.huella_prompt


def test_inspeccion_requiere_b1_y_se_deriva_ante_abstencion():
    evento = captura("medicion", variable="vibracion")
    caso = _caso(evento)
    adaptador = AdaptadorDiagnostico(ContextoEnsayo(), mock_ollama([json.dumps(salida())], []))
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 2)
    propuesta = adaptador.diagnosticar(caso, contexto, None, monotonic() + 2)
    assert not contexto.hallazgos and propuesta.propuesta.tareas == ("I-VIB",)
    assert clasificar_diagnostico(caso.observado, contexto, propuesta) == ("revisar", None)
    assert adaptador.preparar(caso, propuesta, None, 0) is None


@pytest.mark.parametrize("tipo", ["f09", "f10"])
@pytest.mark.parametrize("corroborada", [False, True])
def test_f09_y_f10_exigen_corroboracion_independiente(tipo, corroborada):
    a = captura("alarma", variable="presion_succion")
    b = captura("filtro", equipo="F-201B", variable="presion_diferencial")
    eventos = (a, b) if tipo == "f09" else (a,)
    caso = _caso(*eventos)
    equipo = "F-201B" if tipo == "f09" else "B-101"
    evidencia = next(e for e in seleccionar_evidencia(caso, eventos).evidencias if e.equipo == equipo)
    ref = ReferenciaEvidencia(evento_id=evidencia.evento_id, revision=evidencia.revision)
    pruebas = (CorroboracionDiagnostico(
        correlation_id=caso.correlation_id, fuente="fixture_laboratorio", huella_evidencia=evidencia.huella,
        hallazgo=Hallazgo(tipo=tipo, equipo=equipo, referencia=ref),
    ),) if corroborada else ()
    # El sello de diagnóstico proviene del fixture, no de la propuesta del LLM.
    base = ContextoEnsayo((_documento(equipo),), raiz=equipo if tipo == "f09" else None)
    analisis = _propuesta(caso, equipo=equipo, codigo="T-F-CAR", ruta=tipo, ref=ref,
                         material="FC-CART-10", cantidad=48, unidad="unidad") if tipo == "f09" else (
        AnalisisMantenimiento(ruta="f10", observado="B-101", motivo="Lectura inconsistente", referencias=(ref,))
    )
    adaptador = AdaptadorDiagnostico(base, mock_ollama([analisis.model_dump_json()], []), corroboraciones=pruebas)
    contexto = adaptador.contextualizar(caso, eventos, monotonic() + 2)
    resultado = adaptador.diagnosticar(caso, contexto, None, monotonic() + 2)
    esperado = ("revisar" if tipo == "f09" else "sin_orden") if corroborada else "espera_evidencia"
    assert clasificar_diagnostico(caso.observado, contexto, resultado)[0] == esperado
    assert validar_diagnostico(caso, contexto, resultado.analisis, adaptador.catalogo) is None


@pytest.mark.parametrize("coexistente", [False, True])
def test_f10_distingue_inspeccion_de_la_misma_medicion_y_anomalia_coexistente(coexistente):
    sensor = captura("deriva", variable="presion_descarga")
    otra = captura("vibracion", variable="vibracion")
    eventos = (sensor, otra) if coexistente else (sensor,)
    caso = _caso(*eventos)
    evidencia = next(e for e in seleccionar_evidencia(caso, eventos).evidencias if e.evento_id == sensor.evento.id)
    ref = ReferenciaEvidencia(evento_id=evidencia.evento_id, revision=evidencia.revision)
    prueba = CorroboracionDiagnostico(
        correlation_id=caso.correlation_id, fuente="fixture_laboratorio", huella_evidencia=evidencia.huella,
        hallazgo=Hallazgo(tipo="f10", equipo=caso.observado, referencia=ref),
    )
    datos = AnalisisMantenimiento(ruta="f10", observado=caso.observado, referencias=(ref,), motivo="Deriva")
    modelo = mock_ollama([datos.model_dump_json(), json.dumps({"veredicto": "incierto", "motivo": "No concluyente"})], [])
    adaptador = AdaptadorDiagnostico(ContextoEnsayo(), modelo, corroboraciones=(prueba,))
    contexto = adaptador.contextualizar(caso, eventos, 0)
    resultado = adaptador.diagnosticar(caso, contexto, None, monotonic() + 2)
    assert clasificar_diagnostico(caso.observado, contexto, resultado)[0] == (
        "espera_evidencia" if coexistente else "sin_orden"
    )
    assert not adaptador.revisar(caso, contexto, resultado, monotonic() + 2).favorable


@pytest.fixture
def postgres55():
    if os.getenv("PIA3_DIAGNOSTICO_LLM_INTEGRATION") != "1":
        pytest.skip("Requiere PostgreSQL E2-06 aislado")
    config = ConfiguracionPostgres.desde_entorno()
    assert config.host in {"127.0.0.1", "::1"} and config.base.startswith("pia3_i55_")
    return RepositorioOrdenes(config)


@pytest.mark.parametrize("modo", ["favorable", "corregida", "repetida", "corte", "sin_tokens"])
def test_workflow_preserva_revision_presupuesto_y_bloquea_efectos(postgres55, modo):
    incidente = f"I55-{uuid4().hex}"
    captura_inicial = captura(f"EV-{incidente}", 0, correlation=incidente)
    enriquecida = captura(captura_inicial.evento.id, 1, correlation=incidente, variable="caudal")
    caso = _caso(captura_inicial, enriquecida)
    analisis = _propuesta(caso, ref=caso.referencias[-1])
    corregido = analisis.model_copy(update={"faltantes": ("Revisar otra medición",)})
    favorable = json.dumps({"veredicto": "favorable", "motivo": "Ensayo controlado"})
    negativo = json.dumps({"veredicto": "desfavorable", "motivo": "Corregir causa"})
    datos = [analisis.model_dump_json(), favorable]
    if modo in {"corregida", "repetida"}:
        datos = [analisis.model_dump_json(), negativo,
                 (corregido if modo == "corregida" else analisis).model_dump_json(), favorable]
    if modo == "corte":
        datos.insert(0, RuntimeError("corte controlado tras reserva"))
    negocio = []
    presupuesto = PresupuestoInferencia(entrada_total=6800) if modo == "sin_tokens" else PresupuestoInferencia()
    limites = LimitesWorkflow(inferencia=presupuesto, tiempo_activo_ms=180_000)
    adaptador = AdaptadorDiagnostico(ContextoEnsayo((_documento("B-101"),)), mock_ollama(datos, negocio))
    flujo = WorkflowOrdenes(postgres55, adaptador, limites=limites)
    flujo.inbox.recibir(captura_inicial)
    flujo.inbox.recibir(enriquecida)
    if modo == "corte":
        assert flujo.avanzar(incidente).nodo == "contexto"
        assert flujo.avanzar(incidente).nodo == "diagnostico"
        with pytest.raises(RuntimeError, match="corte controlado"):
            flujo.avanzar(incidente)
        intermedio = desde_jsonb(EstadoWorkflow, flujo.checkpoints.obtener(incidente).estado)
        assert (intermedio.tokens_entrada, intermedio.tokens_salida) == (6800, 320)
        flujo = WorkflowOrdenes(postgres55, adaptador)
    for _ in range(18):
        cp = flujo.avanzar(incidente)
        if cp.nodo in {"espera_evidencia", "bloqueado"}:
            break
    estado = desde_jsonb(EstadoWorkflow, cp.estado)
    motivos = {"repetida": "diagnostico_repetido", "sin_tokens": "tokens_inferencia_agotados"}
    assert estado.motivo == motivos.get(modo, "hechos_operativos_ausentes")
    assert estado.diagnostico.traza.artefacto == DIGEST
    assert estado.tokens_entrada == {"repetida": 1500, "corregida": 2000, "corte": 7800, "sin_tokens": 500}.get(modo, 1000)
    if modo != "sin_tokens":
        assert estado.revision_agente.capa == "semantica"
    assert flujo.avanzar(incidente) == cp and postgres55.obtener(id_orden(incidente)) is None
    with postgres55.transaccion() as db:
        assert db.execute("SELECT count(*) FROM ordenes.comando WHERE correlation_id = %s", (incidente,)).fetchone() == (0,)
