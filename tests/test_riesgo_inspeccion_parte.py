"""Clasificación de ausencia de fotos: ensayos unitarios, no acreditación de planta."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

import pytest

from sistema.ordenes.modelos import Hecho
from sistema.ordenes.reglas_aprobacion import RiesgoEstructural
from sistema.vision_evidencia import estado_riesgo_visual


@pytest.mark.parametrize(("documentada", "cambio", "esperado"), [
    (True, None, "sin_fotos"),
    (False, None, "evidencia_insuficiente"),
    (True, "foto", "fotos_pendientes"),
    (True, "referencia", "fotos_pendientes"),
    (True, "desconocido", "evidencia_insuficiente"),
    (True, "omision", "evidencia_insuficiente"),
    (True, "otra_tarea", "evidencia_insuficiente"),
    (True, "otro_incidente", "evidencia_insuficiente"),
    (True, "otro_evento", "evidencia_insuficiente"),
    (True, "antecedente", "indicios_danio"),
])
def test_riesgo_parte_documentado(documentada, cambio, esperado):
    ahora = datetime.now(timezone.utc)
    e = NS(equipo="B-102", evento_id="evento", origen="parte", estado="registrado", variable=None,
           fotos=(), omisiones=(), detalle={"estado_fotos": "sin_referencias"})
    caso = NS(correlation_id="incidente", equipo_observado=e.equipo, evidencias=(e,))
    contexto = NS(contexto=NS(entrada_actual=NS(caso=caso), evidencia_visual=()))
    entrada = NS(instante=ahora, riesgo=Hecho[RiesgoEstructural](),
                 plan=NS(equipo=e.equipo, tareas=("I-VIB",)),
                 identidad=NS(equipo_observado=e.equipo, correlation_id="incidente", evento_ids=("evento",)))
    antecedentes = ()
    if cambio == "foto":
        e.fotos = (NS(ruta="/media/foto.png"),)
    elif cambio == "referencia":
        e.detalle["estado_fotos"] = "con_referencias"
    elif cambio == "desconocido":
        e.detalle = {}
    elif cambio == "omision":
        e.omisiones = ("foto_no_verificada",)
    elif cambio == "otra_tarea":
        entrada.plan.tareas = ("T-B-ROD",)
    elif cambio == "otro_incidente":
        caso.correlation_id = "ajeno"
    elif cambio == "otro_evento":
        e.evento_id = "ajeno"
    elif cambio == "antecedente":
        antecedentes = (NS(correlation_id="incidente", equipo=e.equipo, evento_id=e.evento_id,
                           capturada_en=ahora),)
    assert estado_riesgo_visual(entrada, contexto, antecedentes, parte_documentada=documentada) == esperado
