"""Pruebas dirigidas: evidencia y documentos sintéticos; no son resultados nativos."""

from hashlib import sha256
from time import monotonic

import pytest

from sistema.context_builder_models import DocumentoContexto
from sistema.contexto_diagnostico import CORPUS_DIAGNOSTICO
from sistema.ordenes.diagnostico import AdaptadorDiagnostico, _cita_elegible, _entrada, validar_diagnostico
from sistema.ordenes.inspeccion_parte import preparar_inspeccion
from sistema.ordenes.workflow_modelos import clasificar_diagnostico
from sistema.rag_corpus import Aplicabilidad, CITAS_INSPECCION_MBP, alcance_inspeccion_mbp
from sistema.rag_retrieval import ResolucionCita, ResultadoManual
from test_diagnostico_llm import CORTE, mock_ollama
from test_diagnostico_parte import _fixture


def _documentos(entrada, alcance):
    equipo = entrada.equipo_observado
    tablas = (
        "TAG | Variable | Unidad | Alarma baja | Alarma alta | Disparo\n"
        f"{equipo} | Vibración | mm/s | - | 7,1 | 11,2",
        "Código | Tarea | Detiene | Horas | Ejecutor\nI-VIB | Medir vibración | No | 1 | contratista",
        "Tarea | Procedimiento del fabricante\nI-VIB | TX-350 P-11",
    )
    docs = []
    for i, (cita, texto) in enumerate(zip(CITAS_INSPECCION_MBP, tablas, strict=True), 1):
        item = ResultadoManual(documento="MBP-4", titulo_documento="Manual", tipo_documento="manual_operadora",
                               seccion=cita.split("§")[1], titulo="Inspección", cita=cita, pagina=i, revision="4",
                               texto=texto, texto_truncado=False, vigente=True, posicion=i, puntaje=1.0,
                               aplicabilidad=Aplicabilidad(estado="indeterminada"))
        heredado = alcance_inspeccion_mbp(item, equipo, alcance)
        assert heredado is not None
        res = ResolucionCita(cita=cita, corpus=CORPUS_DIAGNOSTICO, equipo=equipo, estado="verificada",
                             sha_texto=sha256(texto.encode()).hexdigest(), huella_contenido=item.huella_contenido(),
                             alcance_heredado=heredado, inspeccion=alcance)
        docs.append(DocumentoContexto(obtenida_en=CORTE, corpus=CORPUS_DIAGNOSTICO, modo="textual_postgresql",
                                       resultado=item, resolucion=res))
    return tuple(docs)


@pytest.mark.parametrize("decision", [0, 1, 2])
def test_inspeccion_solo_con_hipotesis_compatible(monkeypatch, decision):
    caso, evento, lector = _fixture()
    llamadas = []
    respuesta = {"message": {"role": "assistant", "content": str(decision)}, "prompt_eval_count": 201, "eval_count": 2}
    adaptador = AdaptadorDiagnostico(lector, mock_ollama([respuesta], llamadas), inspeccion_compacta=True)
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 3)
    diagnostico = adaptador.diagnosticar(caso, contexto, None, monotonic() + 3)
    entrada = _entrada(caso, contexto)
    monkeypatch.setattr("sistema.ordenes.inspeccion_parte.leer_documentos",
                        lambda config, entrada, alcance, plazo: _documentos(entrada, alcance))
    nuevo = preparar_inspeccion(entrada, contexto, diagnostico, adaptador.catalogo, _cita_elegible, None, monotonic() + 3)
    assert len(llamadas) == 1
    if decision != 1:
        assert nuevo is None
        return
    contexto_nuevo, candidato = nuevo
    assert contexto_nuevo.diagnostico == contexto.diagnostico
    assert candidato.traza == diagnostico.traza and candidato.propuesta.tareas == ("I-VIB",)
    assert candidato.propuesta.materiales == () and candidato.analisis.causas == diagnostico.analisis.causas
    assert candidato.analisis.contradicciones == candidato.referencias
    assert "Aceite descendente" in candidato.motivo
    assert clasificar_diagnostico(caso.observado, contexto_nuevo, candidato) == ("revisar", None)
    assert validar_diagnostico(caso, contexto_nuevo, candidato.analisis, adaptador.catalogo) is None
    assert adaptador.usa_revision_determinista(candidato)
    revision = adaptador.revisar(caso, contexto_nuevo, candidato, monotonic() + 3)
    assert revision.favorable and revision.alcance == "inspeccion_documentada" and len(llamadas) == 1
    incompleto = contexto_nuevo.model_copy(update={"documentos_inspeccion_parte": contexto_nuevo.documentos_inspeccion_parte[:-1]})
    assert not adaptador.revisar(caso, incompleto, candidato, monotonic() + 3).favorable
    falso = candidato.analisis.model_copy(update={"contradicciones": ()})
    assert validar_diagnostico(caso, contexto_nuevo, falso, adaptador.catalogo) == "inspeccion_parte_no_justificada"


def test_inspeccion_no_procede_sin_documentacion(monkeypatch):
    caso, evento, lector = _fixture()
    respuesta = {"message": {"role": "assistant", "content": "1"}, "prompt_eval_count": 201, "eval_count": 2}
    adaptador = AdaptadorDiagnostico(lector, mock_ollama([respuesta], []), inspeccion_compacta=True)
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 3)
    diagnostico = adaptador.diagnosticar(caso, contexto, None, monotonic() + 3)
    monkeypatch.setattr("sistema.ordenes.inspeccion_parte.leer_documentos", lambda *args: ())
    assert preparar_inspeccion(_entrada(caso, contexto), contexto, diagnostico, adaptador.catalogo,
                               _cita_elegible, None, monotonic() + 3) is None


def test_golpeteo_con_tendencia_permite_inspeccion_no_invasiva(monkeypatch):
    caso, evento, lector = _fixture(golpeteo=True)
    respuesta = {"message": {"role": "assistant", "content": "1"}, "prompt_eval_count": 240, "eval_count": 2}
    adaptador = AdaptadorDiagnostico(lector, mock_ollama([respuesta], []), inspeccion_compacta=True)
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 3)
    diagnostico = adaptador.diagnosticar(caso, contexto, None, monotonic() + 3)
    monkeypatch.setattr("sistema.ordenes.inspeccion_parte.leer_documentos",
                        lambda config, entrada, alcance, plazo: _documentos(entrada, alcance))
    nuevo = preparar_inspeccion(_entrada(caso, contexto), contexto, diagnostico, adaptador.catalogo,
                               _cita_elegible, None, monotonic() + 3)
    assert nuevo is not None
    contexto, propuesto = nuevo
    assert propuesto.propuesta.tareas == ("I-VIB",) and propuesto.propuesta.materiales == ()
    assert "recambio de válvulas" in propuesto.motivo
    assert adaptador.revisar(caso, contexto, propuesto, monotonic() + 3).favorable
