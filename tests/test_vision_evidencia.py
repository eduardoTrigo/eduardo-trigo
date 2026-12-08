import json
from datetime import timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_vision import AHORA, RUTA, ejecutar, png, respuesta, salida, trabajo

from sistema.b1_event_store import AlmacenEventosB1
from sistema.context_builder import ErrorContexto, construir_contexto
from sistema.context_builder_models import (
    Alcance, CasoDiagnostico, DatosDiagnostico, EvidenciaDiagnostico, FotoDiagnostico, Presupuesto,
    SolicitudContextoDiagnostico,
)
from sistema.ordenes.diagnostico_modelos import ReferenciaEvidencia
from sistema.ordenes.persistencia import desde_jsonb, documento
from sistema.ordenes.workflow_modelos import (
    CasoOrdenes, ContextoCaso, CorroboracionDiagnostico, Diagnostico, EstadoWorkflow, Hallazgo, LimitesWorkflow,
    clasificar_diagnostico,
)
from sistema.part_photos import FotoParte
from sistema.security_outbox import OutboxSeguridad
from sistema.sensor_store import AlmacenSensoresB1
from sistema.vision_evidencia import ErrorFotoVision, coincide_vision, preparar_trabajo_visual
from sistema.vision_modelos import ConsumoVision, FalloVision, ObservacionVisual, ResultadoVision


def caso_visual(*trabajos):
    t = trabajos[0]
    por_evento = {}
    for j in trabajos:
        por_evento.setdefault(j.evento_id, []).append(j)
    evidencias = []
    for j, *resto in por_evento.values():
        fotos = (j, *resto)
        evidencias.append(EvidenciaDiagnostico(
            evento_id=j.evento_id, revision=j.revision, revisiones=(j.revision,), origen="sensor",
            variable="presion_succion", equipo=j.equipo, ts=max(k.corte for k in fotos),
            nota_ids=tuple(dict.fromkeys(k.nota_id for k in fotos)), estado="registrado", huella=j.huella_b1,
            fotos=tuple(FotoDiagnostico(ruta=k.ruta, nota_id=k.nota_id, asociacion="nota", estado="recuperada",
                                        sha256=k.sha256, revision_parte=k.revision_parte) for k in fotos),
        ))
    return CasoDiagnostico(correlation_id=t.correlation_id, evento_id=t.evento_id, equipo_observado=t.equipo,
                           corte=max(e.ts for e in evidencias), evidencias=tuple(evidencias))


def contexto_visual(caso, *resultados, presupuesto=Presupuesto()):
    return construir_contexto(SolicitudContextoDiagnostico(
        caso=caso, evaluado_en=caso.corte, alcance=Alcance(equipos=(caso.equipo_observado,)),
        datos=DatosDiagnostico(evidencia_visual=resultados), presupuesto=presupuesto,
    ))


@pytest.fixture
def origen_visual(tmp_path):
    t = trabajo()
    foto = FotoParte(id=t.foto_id, nota_id=t.nota_id, ts=t.capturada_en, ruta=t.ruta,
                    tag=t.equipo, variable="estado_correas", estado_asociacion="fila", procedencia="mencion_explicita",
                    evidencia="Foto de la correa", motivo=None, estado_descarga="descargada",
                    sha256=t.sha256, mime=t.mime, bytes=len(png()))
    parte = SimpleNamespace(estado="confirmado", version=t.revision_parte,
                           nota=SimpleNamespace(id=t.nota_id, ts=t.capturada_en, fotos=(t.ruta,)),
                           contexto={"fotos": [foto.model_dump(mode="json")]},
                           filas=[SimpleNamespace(tag=t.equipo, variable="estado_correas")])
    partes = Mock()
    partes.obtener.return_value = parte
    partes.obtener_foto.return_value = None
    ruta_db = tmp_path / "b1.sqlite"
    AlmacenSensoresB1(ruta_db, "ensayo")
    eventos = AlmacenEventosB1(OutboxSeguridad(ruta_db, b1=True))
    with eventos._db() as db:
        db.execute("INSERT INTO fotos_evento_b1 VALUES (?, ?, ?, ?)", (t.evento_id, RUTA, t.mime, png()))
    return t, parte, partes, eventos


def test_foto_reusa_sqlite_b1_y_la_asociacion_de_e1(origen_visual):
    t, _, partes, eventos = origen_visual
    caso = caso_visual(t)
    preparado, imagen = preparar_trabajo_visual(caso, t.evento_id, RUTA, partes, eventos)
    assert preparado == t and imagen == png()
    assert coincide_vision(caso, preparado)
    partes.obtener_foto.assert_not_called()
    assert eventos.obtener_foto("ajeno", RUTA, 10) is None
    assert eventos.obtener_foto(t.evento_id, RUTA, 10) == (t.mime, imagen[:11])
    huso = timezone(timedelta(hours=-3))
    equivalente = trabajo(capturada_en=AHORA.astimezone(huso), corte=AHORA.astimezone(huso))
    assert equivalente.id == preparado.id


@pytest.mark.parametrize(("cambio", "error"), [
    ("revision", "revision_parte_incompatible"), ("duplicada", "asociacion_indeterminada"),
    ("ambigua", "asociacion_indeterminada"), ("otro_equipo", "asociacion_indeterminada"),
    ("otro_incidente", "foto_b1_no_acreditada"), ("sha", "archivo_inconsistente"),
    ("tardia", "revision_parte_incompatible"), ("sin_zona", "asociacion_indeterminada"),
])
def test_origen_rechaza_asociaciones_o_archivos_incompatibles(origen_visual, cambio, error):
    t, parte, partes, eventos = origen_visual
    caso = caso_visual(t)
    fotos = parte.contexto["fotos"]
    if cambio == "revision":
        parte.version += 1
    elif cambio == "duplicada":
        fotos.append(fotos[0])
    elif cambio == "ambigua":
        fotos[0].update(estado_asociacion="nota", tag=None, variable=None, procedencia="nota", motivo="mencion_ambigua")
    elif cambio == "otro_equipo":
        fotos[0]["tag"] = "B-102"
    elif cambio == "sin_zona":
        fotos[0]["ts"] = t.capturada_en.replace(tzinfo=None).isoformat()
    elif cambio == "otro_incidente":
        caso = caso.model_copy(update={"evidencias": ()})
    elif cambio == "sha":
        with eventos._db() as db:
            db.execute("UPDATE fotos_evento_b1 SET contenido = ?", (png(texto=b"otra imagen"),))
    else:
        parte.nota.ts += timedelta(seconds=1)
    with pytest.raises(ErrorFotoVision, match=error):
        preparar_trabajo_visual(caso, t.evento_id, RUTA, partes, eventos)


def test_foto_reusa_partstore_si_b1_carece_de_binario(origen_visual):
    t, _, partes, _ = origen_visual
    eventos = Mock()
    eventos.obtener_foto.return_value = None
    partes.obtener_foto.return_value = t.mime, png()
    assert preparar_trabajo_visual(caso_visual(t), t.evento_id, t.ruta, partes, eventos) == (t, png())
    partes.obtener_foto.assert_called_once_with(t.sha256)


def test_contexto_preserva_veto_y_deduplica_por_identidad():
    t = trabajo()
    otra_foto = trabajo(ruta="/media/fotos/segundo-angulo.png", imagen=png(texto=b"segunda foto"))
    caso = caso_visual(t, otra_foto)
    grave = ejecutar(t, lambda _: respuesta(t))
    normal = ResultadoVision(trabajo=t, observacion=ObservacionVisual.model_validate_json(
        json.dumps(salida(t, hallazgos=[]))), consumo=ConsumoVision(latencia_ms=0))
    menor = salida(otra_foto)["hallazgos"][0] | {"severidad": "leve"}
    contradicha = ResultadoVision(trabajo=otra_foto, observacion=ObservacionVisual.model_validate_json(
        json.dumps(salida(otra_foto, hallazgos=[menor], contradicciones=["La guarda limita la visibilidad del acople"]))),
        consumo=ConsumoVision(latencia_ms=0))
    obsoleto = ResultadoVision(trabajo=trabajo(revision=t.revision - 1), fallo=FalloVision(codigo="red"),
                               consumo=ConsumoVision(latencia_ms=0))
    contexto = contexto_visual(caso, grave, normal, obsoleto, contradicha)
    assert contexto.contexto.evidencia_visual == (grave, contradicha)
    assert contradicha.estado_visual == "contradictoria" and contradicha.revision_humana
    assert {(d.estado, d.cantidad) for d in contexto.decisiones if d.fuente == "vision"} == {
        ("fuera_de_alcance", 1), ("duplicado", 1), ("seleccionada", 2), ("contradictoria", 1),
    }
    assert "evidencia_visual" not in contexto_visual(caso).serializar_contexto()
    with pytest.raises(ErrorContexto, match="presupuesto_insuficiente"):
        contexto_visual(caso, grave, presupuesto=Presupuesto(max_bytes=800))


@pytest.mark.parametrize("antiguedad", [timedelta(minutes=1), timedelta(hours=3)])
def test_checkpoint_y_f10_con_antecedente_visual_grave(antiguedad):
    t = trabajo(capturada_en=AHORA - antiguedad)
    posterior = trabajo(ruta="/media/fotos/sin-danio-visible.png", imagen=png(texto=b"otra foto"))
    caso = caso_visual(t, posterior)
    resultado = ejecutar(t, lambda _: respuesta(t))
    normal = ResultadoVision(trabajo=posterior, observacion=ObservacionVisual.model_validate_json(
        json.dumps(salida(posterior, hallazgos=[]))), consumo=ConsumoVision(latencia_ms=0))
    contexto = contexto_visual(caso, resultado, normal)
    ref = ReferenciaEvidencia(evento_id=t.evento_id, revision=t.revision)
    corroboracion = CorroboracionDiagnostico(correlation_id=t.correlation_id, huella_evidencia=t.huella_b1,
                                             fuente="fixture_laboratorio",
                                             hallazgo=Hallazgo(tipo="f10", equipo=t.equipo, referencia=ref))
    contexto_caso = ContextoCaso(referencias=(ref,), diagnostico=contexto, corroboraciones=(corroboracion,))
    estado = EstadoWorkflow(caso=CasoOrdenes(correlation_id=t.correlation_id, evento_id=t.evento_id,
                                              observado=t.equipo, origen="sensor", instante_evento=t.corte,
                                              recibidas=1, referencias=(ref,)), contexto=contexto_caso, limites=LimitesWorkflow())
    recuperado = desde_jsonb(EstadoWorkflow, documento(estado))
    assert recuperado == estado and recuperado.contexto.diagnostico.contexto.evidencia_visual == (resultado, normal)
    diagnostico = Diagnostico(ruta="f10", observado=t.equipo, motivo="Señal aislada", referencias=(ref,))
    assert clasificar_diagnostico(t.equipo, recuperado.contexto, diagnostico) == (
        "espera_evidencia", "danio_estructural_grave",
    )
    control = contexto_caso.model_copy(update={"diagnostico": contexto_visual(caso, normal)})
    assert clasificar_diagnostico(t.equipo, control, diagnostico) == (
        "espera_evidencia", "riesgo_estructural_no_verificado",
    )
    sin_fotos = caso.model_copy(update={"evidencias": (caso.evidencias[0].model_copy(update={"fotos": ()}),)})
    control = contexto_caso.model_copy(update={"diagnostico": contexto_visual(sin_fotos)})
    assert clasificar_diagnostico(t.equipo, control, diagnostico) == ("sin_orden", "f10_corroborada")
    anomalia = corroboracion.model_copy(update={"hallazgo": Hallazgo(tipo="anomalia", equipo=t.equipo, referencia=ref)})
    coexistente = control.model_copy(update={"corroboraciones": (corroboracion, anomalia)})
    assert clasificar_diagnostico(t.equipo, coexistente, diagnostico) == (
        "espera_evidencia", "f10_no_aislada_o_no_corroborada",
    )


def test_corte_del_trabajo_excluye_evento_posterior():
    t = trabajo(capturada_en=AHORA - timedelta(minutes=2), corte=AHORA - timedelta(minutes=1))
    caso = caso_visual(t)
    e = caso.evidencias[0].model_copy(update={"ts": AHORA})
    resultado = ejecutar(t, lambda _: respuesta(t))
    caso = caso.model_copy(update={"evidencias": (e,), "corte": AHORA})
    assert not coincide_vision(caso, resultado.trabajo)
    assert not contexto_visual(caso, resultado).contexto.evidencia_visual


def test_contexto_conserva_fallo_y_vigila_foto_de_otro_incidente():
    t = trabajo()
    error = ResultadoVision(trabajo=t, fallo=FalloVision(codigo="tiempo_agotado"), consumo=ConsumoVision(latencia_ms=8))
    caso = caso_visual(t)
    assert contexto_visual(caso, error).contexto.evidencia_visual == (error,)
    ajeno = caso.model_copy(update={"correlation_id": "otro-incidente"})
    assert not contexto_visual(ajeno, error).contexto.evidencia_visual
