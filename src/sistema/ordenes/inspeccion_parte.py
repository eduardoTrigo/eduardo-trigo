"""Inspección no invasiva por parte B1 y tendencia histórica, sin confirmar una reparación."""

from datetime import datetime, timedelta, timezone

from sistema.context_builder_models import DocumentoContexto
from sistema.contexto_diagnostico import CANTIDAD_CHUNKS, CORPUS_DIAGNOSTICO, _IDENTIDADES_FABRICANTE
from sistema.ordenes.diagnostico_modelos import AnalisisMantenimiento, CausaProbable, ReferenciaEvidencia
from sistema.ordenes.diagnostico_parte import PROMPT_HIPOTESIS_PARTE, _serie, presentar_hipotesis_parte
from sistema.ordenes.modelos import PropuestaOrden
from sistema.ordenes.workflow_modelos import ContextoCaso, CorroboracionDiagnostico, Diagnostico, Hallazgo
from sistema.plant_tool_models import ErrorTool
from sistema.rag_corpus import CITAS_INSPECCION_MBP, SHA_SIMULADOR, AlcanceInspeccion, alcance_inspeccion_mbp
from sistema.rag_retrieval import RecuperadorPostgres


def _base(entrada, contexto, catalogo, elegible):
    if entrada is None or contexto is None or not contexto.diagnostico:
        return None
    candidato = presentar_hipotesis_parte(entrada, contexto, elegible)
    if candidato is None or entrada.equipo_observado not in catalogo.bombas:
        return None
    e, = entrada.evidencias
    ficha = catalogo.resolver(e.equipo, "I-VIB")
    identidad = _IDENTIDADES_FABRICANTE.get(e.equipo)
    if (ficha is None or identidad is None or ficha.estandar or ficha.detiene is not False
            or ficha.ejecutor != "contratista" or ficha.horas is None or ficha.repuestos):
        return None
    series = {t["variable"]: t for t in e.detalle.get("tendencias", ())}
    vib = series.get("vibracion")
    if vib is None or _serie(vib, entrada.corte) is None:
        return None
    a, b = (m["valor"] for m in vib["muestras"])
    if not 0 <= a < b:
        return None
    ref = ReferenciaEvidencia(evento_id=e.evento_id, revision=e.revision)
    prueba = CorroboracionDiagnostico(correlation_id=entrada.correlation_id, fuente="parte_tendencia",
                                     huella_evidencia=e.huella, hallazgo=Hallazgo(
                                         tipo="inspeccion", equipo=e.equipo, referencia=ref))
    if contexto.corroboraciones not in ((), (prueba,)):
        return None
    causa = CausaProbable(equipo=e.equipo, descripcion=candidato.causa, respaldo="hipotesis",
                          evidencias=(ref,), citas=(candidato.cita,))
    aceite = series.get("temperatura_aceite")
    contraria = bool(candidato.hallazgo == "ruido_rodamiento" and aceite
                     and aceite["muestras"][-1]["valor"] < aceite["muestras"][0]["valor"])
    alcance = AlcanceInspeccion(variable="vibracion", tarea=ficha.codigo, modelo=identidad[1])
    return candidato, ficha, alcance, prueba, causa, contraria


def compatible_previo(entrada, contexto, diagnostico, catalogo, elegible):
    base = _base(entrada, contexto, catalogo, elegible)
    if base is None or diagnostico is None or diagnostico.ruta != "insuficiente":
        return False
    candidato, _, _, prueba, causa, _ = base
    traza = diagnostico.traza
    motivo = "Hipótesis compatible; falta corroboración para intervenir"
    previo = AnalisisMantenimiento(ruta="insuficiente", observado=causa.equipo, motivo=motivo,
                                   referencias=(prueba.hallazgo.referencia,), causas=(causa,),
                                   faltantes=candidato.faltantes)
    return bool(traza and traza.prompt == PROMPT_HIPOTESIS_PARTE and traza.etapa == "diagnostico"
                and traza.resultado == "ok" and traza.entrada_real is not None and traza.salida_real is not None
                and 0 < traza.entrada_real <= 400 and 0 < traza.salida_real <= 8
                and diagnostico == Diagnostico(ruta=previo.ruta, observado=previo.observado, motivo=motivo,
                                                referencias=previo.referencias, analisis=previo, traza=traza))


def analisis_documentado(entrada, contexto, catalogo, elegible):
    base = _base(entrada, contexto, catalogo, elegible)
    if base is None:
        return None
    candidato, ficha, alcance, prueba, causa, contraria = base
    docs = contexto.documentos_inspeccion_parte
    if (contexto.corroboraciones != (prueba,) or tuple(d.resultado.cita for d in docs) != CITAS_INSPECCION_MBP
            or any(not elegible(d, causa.equipo) or d.resultado.texto_truncado or d.resolucion is None
                   or d.resolucion.inspeccion != alcance or d.resolucion.alcance_heredado is None
                   or d.resolucion.alcance_heredado != alcance_inspeccion_mbp(d.resultado, causa.equipo, alcance)
                   for d in docs)):
        return None
    fila = docs[1].resolucion.alcance_heredado.evidencia.split(" | ")
    try:
        if len(fila) != 5 or (fila[0], fila[2], float(fila[3]), fila[4]) != (
            ficha.codigo, "No", float(ficha.horas), ficha.ejecutor,
        ):
            return None
    except (TypeError, ValueError):
        return None
    ref = prueba.hallazgo.referencia
    motivo = ("Golpeteo confirmado y vibración creciente justifican inspección, no recambio de válvulas."
              if candidato.hallazgo == "golpeteo" else
              "Ruido confirmado y vibración creciente justifican inspección, no reparación.")
    if contraria:
        motivo += " Aceite descendente contradice parcialmente la firma documental."
    analisis = AnalisisMantenimiento(
        ruta="inspeccion", observado=causa.equipo, motivo=motivo, causas=(causa,), referencias=(ref,),
        contradicciones=(ref,) if contraria else (), faltantes=candidato.faltantes,
        propuesta=PropuestaOrden(equipo=causa.equipo, tareas=(ficha.codigo,), materiales=()),
    )
    return analisis, (*CITAS_INSPECCION_MBP, candidato.cita)


def leer_documentos(config, entrada, alcance, plazo):
    fecha = entrada.corte.astimezone(timezone(timedelta(hours=-3))).date()
    recuperador = RecuperadorPostgres(config, CORPUS_DIAGNOSTICO, plazo=plazo, revision=SHA_SIMULADOR,
                                     cantidad_chunks=CANTIDAD_CHUNKS, fecha_corte=fecha)
    with recuperador.lote_lectura() as lector:
        items = lector.buscar_inspeccion(entrada.equipo_observado, alcance)
    ahora = datetime.now(timezone.utc)
    return tuple(DocumentoContexto(obtenida_en=ahora, corpus=CORPUS_DIAGNOSTICO, modo="textual_postgresql",
                                    resultado=item, resolucion=res) for item, res in items)


def preparar_inspeccion(entrada, contexto, diagnostico, catalogo, elegible, config, plazo):
    if not compatible_previo(entrada, contexto, diagnostico, catalogo, elegible):
        return None
    _, _, alcance, prueba, _, _ = _base(entrada, contexto, catalogo, elegible)
    try:
        docs = leer_documentos(config, entrada, alcance, plazo)
    except ErrorTool:
        return None
    nuevo = ContextoCaso.model_validate(contexto.model_copy(update={
        "documentos_inspeccion_parte": docs, "corroboraciones": (prueba,),
    }))
    resultado = analisis_documentado(entrada, nuevo, catalogo, elegible)
    if resultado is None:
        return None
    analisis, _ = resultado
    propuesto = Diagnostico(ruta=analisis.ruta, observado=analisis.observado, motivo=analisis.motivo,
                           referencias=analisis.referencias, propuesta=analisis.propuesta,
                           analisis=analisis, traza=diagnostico.traza)
    return nuevo, propuesto
