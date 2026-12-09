import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

import pytest

from ensayo_f07 import capturas_ensayo, foto_durable, transporte_ensayo
from sistema.context_builder_models import Lectura
from sistema.contexto_diagnostico import CORPUS_DIAGNOSTICO
from sistema.contexto_diagnostico_lecturas import LecturasDiagnostico
from sistema.ordenes.acreditacion import AcreditadorOperativo, ResultadoAcreditacion
from sistema.ordenes.configuracion_modelo import CONTROL_COMPACTO
from sistema.ordenes.contraste_causal import CITAS_F07
from sistema.ordenes.diagnostico import AdaptadorDiagnostico
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.modelos import ContinuidadVerificada, PlanOrden
from sistema.ordenes.operativo import _hechos_publicos
from sistema.ordenes.persistencia import RepositorioOrdenes
from sistema.ordenes.reglas_aprobacion import evaluar_aprobacion
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.ordenes.workflow_modelos import CasoOrdenes, ReferenciaEvidencia
from sistema.postgres import ConfiguracionPostgres
from sistema.rag_corpus import Aplicabilidad, alcance_diagnostico
from sistema.rag_retrieval import ResolucionCita, ResultadoManual, ResultadoManuales
from test_diagnostico_llm import mock_ollama


CORTE = datetime(2026, 11, 20, 15, tzinfo=timezone.utc)
CONFIG = ConfiguracionPostgres("127.0.0.1", 1, "pia3_ensayo", "aplicacion", "ensayo")
EXTRACTOS = (
    "Equipos | Filtros F-201A, F-201B\nPresión diferencial del filtro en aumento; presión de succión de todas las bombas en baja.\n"
    "Firma en la recorrida | Manómetro diferencial local alto.\nTarea | T-F-CAR",
    "Presión diferencial de filtro alta\nF07 | coincide con el manómetro local\n"
    "Caudal alto | Normal al corregir por caudal\nF10 | El manómetro local marca otra cosa",
    "T-F-CAR | Cambio de cartuchos | F-201A | No | 3 | propio | FC-CART-25 x 48 | USD 672\n"
    "T-F-CAR | Cambio de cartuchos | F-201B | No | 3 | propio | FC-CART-10 x 48 | USD 816",
    "ΔP corregida = ΔP medida x (2.400 / caudal actual)²",
    "Compare con el manómetro diferencial local en servicio: la diferencia admisible es 0,05 kg/cm².",
)


@pytest.fixture
def planta():
    tags = {"F-201B": "filtro", "FT-401": "caudalimetro", "B-101": "bomba", "B-102": "bomba", "B-103": "bomba"}
    equipos = [{"tag": tag, "tipo": tipo, "descripcion": tag, "nombres": [tag]} for tag, tipo in tags.items()]
    sensores = [{"tag": tag, "variable": "presion_succion", "unidad": "kg/cm2", "alarma_baja": 0.9}
                for tag, tipo in tags.items() if tipo == "bomba"]
    sensores += [
        {"tag": "F-201B", "variable": "presion_diferencial", "unidad": "kg/cm2", "alarma_alta": 1.5, "alarma_baja": 0.15},
        {"tag": "FT-401", "variable": "caudal", "unidad": "m3/d", "alarma_baja": 2200},
    ]
    return {"equipos": equipos, "sensores": sensores}


def lector_con_documentos(planta, *, caudal, succion, ajena=False, textos=EXTRACTOS, metadatos=None):
    class Lecturas(LecturasDiagnostico):
        def _secciones_causales(self, fecha, secciones, fallos, plazo):
            equipo, citas = secciones[0]
            if citas != CITAS_F07:
                return None, ()
            items, resoluciones = [], []
            for posicion, (cita, texto) in enumerate(zip(CITAS_F07, textos, strict=True), 1):
                doc, seccion = cita.split(" §")
                mbp = doc == "MBP-4"
                item = ResultadoManual(
                    documento=doc, titulo_documento=doc, tipo_documento="manual_operadora" if mbp else "manual_fabricante",
                    seccion=seccion, titulo=cita, cita=cita, pagina=8, revision="4" if mbp else "3", texto=texto,
                    texto_truncado=False, vigente=True, aplicabilidad=Aplicabilidad(estado="indeterminada"),
                    puntaje=0.0, posicion=posicion,
                )
                if metadatos:
                    item = item.model_copy(update=metadatos[cita])
                tag = "F-201A" if ajena and seccion == "13.1" else equipo
                alcance = alcance_diagnostico(item, tag)
                assert alcance is not None
                items.append(item)
                resoluciones.append(ResolucionCita(
                    cita=cita, corpus=CORPUS_DIAGNOSTICO, equipo=tag, estado="verificada",
                    sha_texto=sha256(texto.encode()).hexdigest(), huella_contenido=item.huella_contenido(),
                    alcance_heredado=alcance,
                ))
            lote = ResultadoManuales(corpus=CORPUS_DIAGNOSTICO, modo="textual_postgresql", resultados=items)
            return Lectura[ResultadoManuales](obtenida_en=datetime.now(timezone.utc), dato=lote), tuple(resoluciones)

    return Lecturas(CONFIG, transporte_ensayo(planta, CORTE, caudal=caudal, succion=succion), inspeccion_compacta=True)


def motor_f07(llamadas, respuesta="1", juicio="1"):
    return mock_ollama([{"message": {"role": "assistant", "content": valor}, "prompt_eval_count": 300, "eval_count": 3}
                        for valor in (respuesta, juicio)], llamadas, configuracion=CONTROL_COMPACTO)


def situacion(planta, **opciones):
    capturas = capturas_ensayo(planta, CORTE, "f07", **opciones)
    inicial = capturas[0]
    caso = CasoOrdenes(correlation_id=inicial.correlation_id, evento_id=inicial.evento.id,
                       observado=inicial.evento.equipo, origen="sensor", instante_evento=CORTE, recibidas=len(capturas),
                       referencias=tuple(ReferenciaEvidencia(evento_id=c.evento.id, revision=c.revision) for c in capturas))
    return caso, capturas


@pytest.mark.parametrize(("control", "espera"), [
    ("suficiente", None),
    ("abstencion", "se abstuvo"),
    ("contradiccion", "contradijo"),
    ("sin_local", "Falta manómetro"),
    ("deriva", "no concordante"),
    ("caudal_alto", "Caudal alto"),
    ("sin_caudal", "Falta caudal"),
    ("succion_normal", "baja succión"),
    ("sin_subida", "Falta un aumento"),
    ("cita_ajena", "Faltan citas"),
])
def test_f07_seleccion_y_revision(planta, entrada, control, espera):
    opciones = {}
    if control in {"sin_local", "deriva", "caudal_alto"}:
        opciones["manometro"] = {"sin_local": None, "deriva": 1.15, "caudal_alto": 1.65}[control]
    if control == "caudal_alto":
        opciones["valores_filtro"] = (1.58, 1.65, 1.75)
    if control == "suficiente":
        opciones["manometro"] = 2.07
    if control == "sin_subida":
        opciones["valores_filtro"] = (2.04, 2.04, 2.04)
    caso, capturas = situacion(planta, **opciones)
    caudal = {"caudal_alto": 2950.0, "sin_caudal": None}.get(control, 2400.0)
    lecturas = lector_con_documentos(planta, caudal=caudal,
                                    succion=1.05 if control == "succion_normal" else 0.78, ajena=control == "cita_ajena")
    llamadas = []
    respuesta = {"abstencion": "0", "contradiccion": "2"}.get(control, "1")
    adaptador = AdaptadorDiagnostico(lecturas, motor_f07(llamadas, respuesta))
    contexto = adaptador.contextualizar(caso, capturas, monotonic() + 4)
    diagnostico = adaptador.diagnosticar(caso, contexto, None, monotonic() + 2)
    if espera is not None:
        assert diagnostico.ruta == "insuficiente" and diagnostico.propuesta is None and espera in diagnostico.motivo
        assert len(llamadas) == int(control in {"abstencion", "contradiccion"})
        return
    assert llamadas[0]["format"] == {
    "minimum": 0,
    "maximum": 2,
    "type": "integer",
    "description": "0 incierto, 1 favorable, 2 desfavorable.",
    }
    assert "B1-ENSAYO-F07" in diagnostico.referencias[0].evento_id
    assert diagnostico.ruta == "candidato"
    assert diagnostico.propuesta.tareas == ("T-F-CAR",)
    repuesto, = diagnostico.propuesta.materiales
    assert (repuesto.codigo, repuesto.cantidad, repuesto.unidad) == ("FC-CART-10", Decimal(48), "unidad")
    assert diagnostico.propuesta.citas == CITAS_F07
    revision = adaptador.revisar(caso, contexto, diagnostico, monotonic() + 2)
    assert revision.favorable and revision.capa == "semantica" and len(llamadas) == 2
    propuesta = diagnostico.propuesta
    plan = PlanOrden(equipo=propuesta.equipo, tareas=propuesta.tareas, materiales=propuesta.materiales, citas=propuesta.citas)
    impacto = ContinuidadVerificada(equipo=plan.equipo, tareas=plan.tareas, detiene_equipo=False, reduce_inyeccion=False)
    continuidad = entrada.continuidad.model_copy(update={"valor": impacto})
    decision = evaluar_aprobacion(entrada.model_copy(update={"plan": plan, "continuidad": continuidad, "inventario": ()}))
    assert decision.costo_repuestos_usd == Decimal(816) and decision.publicable
    assert decision.estado_propuesto.value == "PendienteAprobacion"
    assert any(m.codigo == "stock_no_verificado" for m in decision.motivos)

    for cambio in ({"citas": ("MBP-4 §6.11",)}, {"materiales": (repuesto.model_copy(update={"cantidad": Decimal(47)}),)}):
        propuesta = diagnostico.propuesta.model_copy(update=cambio)
        alterado = diagnostico.model_copy(update={
            "propuesta": propuesta, "analisis": diagnostico.analisis.model_copy(update={"propuesta": propuesta}),
        })
        revision = adaptador.revisar(caso, contexto, alterado, monotonic() + 2)
        assert not revision.favorable and revision.capa == "determinista" and len(llamadas) == 2


def test_f07_corpus_completo_cabe_en_contexto(planta):
    ruta = os.getenv("PIA3_RAG_CORPUS")
    if not ruta:
        pytest.skip("Requiere el ZIP oficial del corpus")
    with ZipFile(Path(ruta)) as corpus:
        documentos = (json.loads(linea) for linea in corpus.read("fragmentos.jsonl").splitlines())
        fragmentos = {d["id"]: d for d in documentos if d["id"] in CITAS_F07}
        manuales = {d["id"]: d for d in json.loads(corpus.read("indice.json"))["documentos"]}
    metadatos = {c: {"titulo_documento": manuales[d["doc"]]["titulo"], "titulo": d["titulo"], "pagina": d["pagina"]}
                 for c, d in fragmentos.items()}
    lecturas = lector_con_documentos(planta, caudal=2400.0, succion=0.78,
                                    textos=tuple(fragmentos[c]["texto"] for c in CITAS_F07), metadatos=metadatos)
    caso, capturas = situacion(planta, manometro=2.04, valores_filtro=tuple(1.92 + n / 250 for n in range(61)))
    adaptador = AdaptadorDiagnostico(lecturas, motor_f07([]))
    contexto = adaptador.contextualizar(caso, capturas, monotonic() + 4)
    assert {d.resultado.cita for d in contexto.diagnostico.contexto.documentos} == set(CITAS_F07), (
        contexto.diagnostico.uso, [(a.resolucion.cita, a.destino) for a in contexto.diagnostico.auditoria_retrieval],
    )
    evidencia, = contexto.diagnostico.contexto.entrada_actual.caso.evidencias
    assert contexto.contraste.series[0].muestras == 61
    assert len(evidencia.detalle["episodio"]["evidencia"]) == 3
    assert adaptador.diagnosticar(caso, contexto, None, monotonic() + 2).propuesta is not None


@pytest.mark.skipif(os.getenv("PIA3_WORKFLOW_INTEGRATION") != "1" or os.getenv("PIA3_OPERATIVO_INTEGRATION") != "1",
                    reason="Requiere PostgreSQL E2-04 aislado con corpus oficial")
def test_f07_sin_stock_fts_workflow_postgres(planta, fuente):
    config = ConfiguracionPostgres.desde_entorno()
    assert config.host == "127.0.0.1" and config.base.startswith(("pia3_i51_", "pia3_i94_"))
    assert not config.usuario.endswith("_admin")
    repo = RepositorioOrdenes(config)
    ahora = datetime.now(timezone.utc)
    _, capturas = situacion(planta)
    estado = {"ts": CORTE.isoformat(), "bombas": [], "trabajos": [], "hay_energia": True, "pausado": False}

    def consultar(trabajo, plazo):
        return ResultadoAcreditacion(trabajo_id=trabajo.id, revision_intento=trabajo.revision_intento,
                                     hechos=_hechos_publicos(trabajo, estado, planta, adaptador.catalogo, ahora))

    lecturas = LecturasDiagnostico(config, transporte_ensayo(planta, CORTE), inspeccion_compacta=True)
    adaptador = AdaptadorDiagnostico(lecturas, motor_f07([]))
    identidad = fuente("identidad", observada_en=ahora, vence_en=ahora + timedelta(minutes=5))
    acreditador = AcreditadorOperativo(consultar, Autoridad(actor_id="ensayo", rol="sistema", acreditacion=identidad),
                                      adaptador.catalogo)
    flujo = WorkflowOrdenes(repo, adaptador, acreditador=acreditador, modelo_acreditado=CONTROL_COMPACTO,
                           utc=lambda: ahora)
    for captura in capturas:
        cid = flujo.inbox.recibir(captura)
    for _ in range(25):
        paso = flujo.avanzar(cid)
        if paso.espera:
            break
    resultado = foto_durable(repo, cid)
    assert "stock_no_verificado" in resultado["motivos"] and resultado["costo_usd"] == "816"
    assert resultado["tareas"] == ("T-F-CAR",)
