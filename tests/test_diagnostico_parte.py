"""Regresión de parte cualitativo: fixture sintético, sin simulador ni Ollama real."""

from datetime import timedelta
from hashlib import sha256
from time import monotonic

import pytest

from sistema.contexto_diagnostico import CORPUS_DIAGNOSTICO
from sistema.ordenes.diagnostico import AdaptadorDiagnostico, _cita_elegible
from sistema.ordenes.diagnostico_parte import presentar_hipotesis_parte
from sistema.rag_corpus import Aplicabilidad
from sistema.rag_retrieval import ResolucionCita, ResultadoManual
from test_contexto_diagnostico import captura
from test_diagnostico_llm import CORTE, ContextoEnsayo, _caso, mock_ollama


def _fuente(equipo, vigente=True, *, golpeteo=False):
    texto = ("Firma en sensores | Vibración en aumento con tendencia que se acelera; temperatura de aceite en aumento.\n"
             "Firma en la recorrida | Ruido de rodamiento (zumbido grave en el cárter). Temperatura de rodamiento alta al IR.\n"
             "Tarea | T-B-ROD (no estándar)")
    if golpeteo:
        texto = ("Firma en sensores | Vibración creciente, pulsación de descarga, caudal en baja.\n"
                 "Firma en la recorrida | Golpeteo metálico en el extremo hidráulico.\nTarea | T-B-VAL")
    doc = ResultadoManual(documento="MBP-4", titulo_documento="Manual", tipo_documento="manual_operadora",
                          seccion="6.4" if golpeteo else "6.5",
                          titulo="Desgaste de válvulas" if golpeteo else "Rodamiento de cigüeñal dañado",
                          cita="MBP-4 §6.4" if golpeteo else "MBP-4 §6.5", pagina=1,
                          revision="4", texto=texto, texto_truncado=False, vigente=vigente, posicion=1, puntaje=1.0,
                          aplicabilidad=Aplicabilidad(estado="confirmada"))
    res = ResolucionCita(cita=doc.cita, corpus=CORPUS_DIAGNOSTICO, equipo=equipo, estado="verificada",
                         sha_texto=sha256(texto.encode()).hexdigest(), huella_contenido=doc.huella_contenido())
    return doc, res


def _fixture(*, equipo="B-102", cita=True, vigente=True, aceite=True, mixta=False, fuera=False, largo=False, golpeteo=False):
    observacion = "ruido raro de rodamiento" if not largo else "ruido raro de rodamiento " + "texto " * 40
    if golpeteo:
        observacion = "hace un golpeteo metálico"
    filas = [dict(tag=equipo, variable="ruido", observacion=observacion),
             dict(tag=equipo, variable="presion_descarga_local", valor=113.0, unidad="kg/cm2")]
    reglas = [dict(variable="ruido", hallazgo="ruido_rodamiento", motivo="hallazgo_afirmado",
                   resultado="Escalado", observacion=observacion),
              dict(variable="presion_descarga_local", variable_canonica="presion_descarga",
                   resultado="SinNovedad", motivo="dentro_de_limites", unidad_canonica="kg/cm2",
                   valor_canonico=113.0, alarma_baja=95, alarma_alta=125)]
    if golpeteo:
        reglas[0]["hallazgo"] = "golpeteo"
        filas[1].update(valor=1630.0, unidad="psi")
        reglas[1]["valor_canonico"] = 1630.0 / 14.2233
        filas.append(dict(tag=equipo, variable="temperatura_rodamiento_ir", valor=61.0, unidad="degC"))
        reglas.append(dict(variable="temperatura_rodamiento_ir", motivo="sin_limites", resultado=None))
    if mixta:
        reglas.append(dict(variable="ruido", hallazgo="otro", resultado="Escalado"))
    tendencias = []
    desde = CORTE - timedelta(hours=3)
    for variable, unidad, inicial, final in (
        ("vibracion", "mm/s", 3.08, 4.62), ("temperatura_aceite", "degC", 59.2, 57.0),
        ("presion_descarga", "kg/cm2", 111.4, 112.5), ("presion_succion", "kg/cm2", 1.71, 1.72),
    ):
        if variable == "temperatura_aceite" and not aceite:
            continue
        muestras = [dict(ts=(desde + timedelta(minutes=i)).isoformat(), calidad="no_informada",
                         valor=inicial + (final-inicial)*(i-1)/179) for i in range(1, 181)]
        muestras[-1]["valor"] = final
        if fuera and variable == "vibracion":
            muestras[-1]["ts"] = (CORTE + timedelta(seconds=1)).isoformat()
        tendencias.append(dict(variable=variable, unidad=unidad, desde=desde.isoformat(), hasta=CORTE.isoformat(),
                               estado="disponible", huecos=0, invalidas=0, muestras=muestras))
    captura_b1 = captura("parte-fixture", origen="parte", equipo=equipo, ts=CORTE,
                         filas=filas, reglas=reglas, tendencias=tendencias)
    caso = _caso(captura_b1)
    lector = ContextoEnsayo((_fuente(equipo, vigente, golpeteo=golpeteo),) if cita else ())
    return caso, captura_b1, lector


@pytest.mark.parametrize("decision", (0, 1, 2))
def test_parte_compacto_evidencia_y_contrato(decision):
    caso, evento, lector = _fixture()
    llamadas = []
    respuesta = {"message": {"role": "assistant", "content": str(decision)}, "prompt_eval_count": 201, "eval_count": 2}
    adaptador = AdaptadorDiagnostico(lector, mock_ollama([respuesta], llamadas), inspeccion_compacta=True)
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 3)
    antes = contexto.model_dump_json()
    r = adaptador.diagnosticar(caso, contexto, None, monotonic() + 3)
    assert contexto.model_dump_json() == antes
    assert r.propuesta is None and r.ruta == "insuficiente"
    assert r.traza.prompt == "hipotesis-parte.v2" and r.traza.limite_entrada == 400 and r.traza.limite_salida == 8
    assert r.traza.tokens_estimados <= 290
    assert len(llamadas) == 1 and llamadas[0]["options"]["num_predict"] == 8
    texto = llamadas[0]["messages"][1]["content"]
    for esperado in ("B-102", "3.08→4.62 mm/s", "59.2→57 degC", "180/serie", "Sin temperatura IR", "MBP-4 §6.5"):
        assert esperado in texto
    assert "fin/extremos ~0/10740/0s antes del corte" in texto
    assert "no_informada" in texto
    assert "Extremos no prueban aceleración" in texto
    assert bool(r.analisis.causas) == (decision == 1)
    if decision == 1:
        assert r.analisis.causas[0].respaldo == "hipotesis"
        assert r.analisis.causas[0].citas == ("MBP-4 §6.5",)


@pytest.mark.parametrize("opciones", ({"cita": False}, {"vigente": False}, {"mixta": True}, {"fuera": True}, {"largo": True}))
def test_parte_compacto_no_infiere_si_no_representable(opciones):
    caso, evento, lector = _fixture(**opciones)
    llamadas = []
    adaptador = AdaptadorDiagnostico(lector, mock_ollama([], llamadas), inspeccion_compacta=True)
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 3)
    r = adaptador.diagnosticar(caso, contexto, None, monotonic() + 3)
    assert not llamadas and r.ruta == "insuficiente" and r.propuesta is None
    assert r.motivo == "hipotesis_parte_no_representable"


def test_parte_compacto_conserva_aceite_ausente():
    caso, evento, lector = _fixture(aceite=False)
    contexto = lector.contextualizar(caso, (evento,), monotonic() + 3)
    candidato = presentar_hipotesis_parte(contexto.diagnostico.contexto.entrada_actual.caso, contexto, _cita_elegible)
    assert candidato is not None and "Sin serie temperatura_aceite" in candidato.datos


def test_parte_compacto_margen_estable_sin_inferencia(monkeypatch):
    caso, evento, lector = _fixture()
    contexto = lector.contextualizar(caso, (evento,), monotonic() + 3)
    entrada = contexto.diagnostico.contexto.entrada_actual.caso
    antes = contexto.model_dump_json()
    assert presentar_hipotesis_parte(entrada, contexto, _cita_elegible) is not None
    monkeypatch.setattr("sistema.ordenes.diagnostico_parte._estimar_tokens", lambda texto: 130)
    assert presentar_hipotesis_parte(entrada, contexto, _cita_elegible) is None
    assert contexto.model_dump_json() == antes


def test_golpeteo_compacto_sin_reparacion_automatica():
    caso, evento, lector = _fixture(golpeteo=True)
    llamadas = []
    respuesta = {"message": {"role": "assistant", "content": "1"}, "prompt_eval_count": 240, "eval_count": 2}
    adaptador = AdaptadorDiagnostico(lector, mock_ollama([respuesta], llamadas), inspeccion_compacta=True)
    contexto = adaptador.contextualizar(caso, (evento,), monotonic() + 3)
    candidato = presentar_hipotesis_parte(contexto.diagnostico.contexto.entrada_actual.caso, contexto, _cita_elegible)
    assert candidato is not None and candidato.cita == "MBP-4 §6.4"
    assert "1630 psi" in candidato.datos and "61 degC" in candidato.datos
    diagnostico = adaptador.diagnosticar(caso, contexto, None, monotonic() + 3)
    assert len(llamadas) == 1 and diagnostico.propuesta is None
    assert diagnostico.analisis.causas[0].respaldo == "hipotesis"
