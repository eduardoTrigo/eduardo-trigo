"""Vincula fotos y resultados visuales con evidencia B1 y el dominio."""

import json
import logging
from asyncio import run
from datetime import timedelta, timezone
from hashlib import sha256
from itertools import combinations
from sqlite3 import OperationalError
from time import monotonic
from typing import TYPE_CHECKING

from pydantic import ValidationError

from sistema.ordenes.modelos import Fuente, Hecho
from sistema.ordenes.reglas_aprobacion import (
    EvaluacionAprobacion, RiesgoEstructural, inspeccion_descarta_riesgo, riesgo_acreditado,
)
from sistema.part_context import MAX_BYTES_FOTO_B1
from sistema.part_photos import FotoParte, identidad_foto
from sistema.vision_modelos import ConfiguracionVision, ConfiguracionVisionLocal, PresupuestoVision, TrabajoVision


VIGENCIA_VISUAL = timedelta(hours=3)
logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from sistema.context_builder_models import CasoDiagnostico, ResultadoContexto
    from sistema.vision_ollama import OllamaVision


class ErrorFotoVision(ValueError):
    """La revisión seleccionada no acredita la foto para inferencia."""


def preparar_trabajo_visual(
    caso: "CasoDiagnostico", evento_id: str, ruta: str, partes, eventos, *,
    configuracion: ConfiguracionVisionLocal | ConfiguracionVision = ConfiguracionVision(),
    presupuesto: PresupuestoVision = PresupuestoVision(),
) -> tuple[TrabajoVision, bytes]:
    """Lee el parte confirmado y los bytes existentes. Carece de acceso HTTP."""
    evidencia = next((e for e in caso.evidencias if e.evento_id == evento_id), None)
    foto = next((f for f in evidencia.fotos if f.ruta == ruta), None) if evidencia else None
    if foto is None or foto.estado != "recuperada" or foto.sha256 is None or foto.revision_parte is None:
        raise ErrorFotoVision("foto_b1_no_acreditada")
    parte = partes.obtener(foto.nota_id)
    if (parte is None or parte.estado != "confirmado" or parte.version != foto.revision_parte
            or parte.nota.id != foto.nota_id or ruta not in parte.nota.fotos
            or parte.nota.ts.utcoffset() is None
            or parte.nota.ts.astimezone(timezone.utc) > caso.corte.astimezone(timezone.utc)):
        raise ErrorFotoVision("revision_parte_incompatible")

    foto_id = identidad_foto(foto.nota_id, ruta)
    candidatas = [f for f in parte.contexto.get("fotos", ()) if isinstance(f, dict) and f.get("ruta") == ruta]
    try:
        asociada = FotoParte.model_validate_json(json.dumps(candidatas[0])) if len(candidatas) == 1 else None
    except (TypeError, ValidationError):
        raise ErrorFotoVision("asociacion_indeterminada") from None
    if (asociada is None or (asociada.id, asociada.nota_id) != (foto_id, foto.nota_id)
            or asociada.ts.utcoffset() is None
            or asociada.ts.astimezone(timezone.utc) != parte.nota.ts.astimezone(timezone.utc)
            or asociada.estado_asociacion != "fila" or asociada.tag != evidencia.equipo
            or (asociada.tag, asociada.variable) not in {(f.tag, f.variable) for f in parte.filas}
            or asociada.sha256 not in (None, foto.sha256)):
        raise ErrorFotoVision("asociacion_indeterminada")
    archivo = eventos.obtener_foto(evento_id, ruta, MAX_BYTES_FOTO_B1)
    if archivo is None and asociada.sha256 == foto.sha256:
        archivo = partes.obtener_foto(foto.sha256)
    if archivo is None:
        raise ErrorFotoVision("archivo_ausente")
    mime, contenido = archivo
    if (not 0 < len(contenido) <= MAX_BYTES_FOTO_B1 or sha256(contenido).hexdigest() != foto.sha256
            or asociada.mime not in (None, mime) or asociada.bytes not in (None, len(contenido))):
        raise ErrorFotoVision("archivo_inconsistente")
    try:
        trabajo = TrabajoVision(correlation_id=caso.correlation_id, evento_id=evento_id,
                                revision=evidencia.revision, huella_b1=evidencia.huella, equipo=evidencia.equipo,
                                nota_id=foto.nota_id, revision_parte=foto.revision_parte, foto_id=foto_id, ruta=ruta,
                                capturada_en=parte.nota.ts, corte=caso.corte, sha256=foto.sha256,
                                asociacion="verificada", mime=mime, configuracion=configuracion, presupuesto=presupuesto)
    except ValidationError:
        raise ErrorFotoVision("trabajo_invalido") from None
    if not coincide_vision(caso, trabajo):
        raise ErrorFotoVision("foto_b1_no_acreditada")
    return trabajo, contenido


async def analizar_foto_local(
    proveedor: "OllamaVision", caso: "CasoDiagnostico", evento_id: str, ruta: str, partes, eventos, *,
    obtener_caso_vigente, presupuesto: PresupuestoVision = PresupuestoVision(), plazo=None,
):
    """Consumidor local para la frontera durable. Revalida el estado antes de aceptar el intento."""
    plazo = proveedor.plazo(presupuesto, plazo)
    trabajo, imagen = preparar_trabajo_visual(caso, evento_id, ruta, partes, eventos,
                                             configuracion=proveedor.configuracion, presupuesto=presupuesto)

    def vigente(actual):
        snapshot = obtener_caso_vigente()
        if snapshot is None or not coincide_vision(snapshot, actual):
            return False
        parte = partes.obtener(actual.nota_id)
        return parte is not None and parte.estado == "confirmado" and parte.version == actual.revision_parte

    return await proveedor.analizar(trabajo, imagen, plazo=plazo, vigente=vigente)


def analizar_fotos_locales(proveedor, caso, partes, eventos, *, obtener_caso_vigente, presupuesto, plazo):
    """Consume hasta seis fotos B1 dentro de un único plazo de mantenimiento."""
    async def analizar():
        resultados = []
        for evidencia in caso.evidencias:
            for foto in evidencia.fotos:
                if len(resultados) == 6 or monotonic() >= plazo:
                    return tuple(resultados)
                if foto.estado != "recuperada":
                    continue
                try:
                    resultado = await analizar_foto_local(
                        proveedor, caso, evidencia.evento_id, foto.ruta, partes, eventos,
                        obtener_caso_vigente=obtener_caso_vigente, presupuesto=presupuesto, plazo=plazo,
                    )
                except (ErrorFotoVision, OperationalError) as error:
                    motivo = str(error) if isinstance(error, ErrorFotoVision) else "sqlite_indisponible"
                    logger.info("foto_b1 omitida correlation_id=%s motivo=%s", caso.correlation_id, motivo)
                    continue
                resultados.append(resultado)
                if resultado.fallo and resultado.fallo.codigo == "revision_obsoleta":
                    return tuple(resultados)
        return tuple(resultados)

    return run(analizar())


def trabajo_visual_vigente(trabajo, instante):
    instante = instante.astimezone(timezone.utc)
    captura = trabajo.capturada_en.astimezone(timezone.utc)
    return trabajo.corte.astimezone(timezone.utc) <= instante < captura + VIGENCIA_VISUAL


def coincide_vision(caso, trabajo):
    captura = trabajo.capturada_en.astimezone(timezone.utc)
    corte = trabajo.corte.astimezone(timezone.utc)
    if (trabajo.correlation_id != caso.correlation_id or corte > caso.corte.astimezone(timezone.utc)
            or trabajo.foto_id != identidad_foto(trabajo.nota_id, trabajo.ruta)
            or trabajo.asociacion != "verificada"):
        return False
    if isinstance(trabajo.configuracion, ConfiguracionVisionLocal) and not trabajo_visual_vigente(trabajo, caso.corte):
        return False
    return any(
        (e.evento_id, e.revision, e.huella, e.equipo) == (
            trabajo.evento_id, trabajo.revision, trabajo.huella_b1, trabajo.equipo,
        ) and captura <= e.ts.astimezone(timezone.utc) <= corte and any(
            (f.ruta, f.nota_id, f.sha256, f.revision_parte, f.estado) == (
                trabajo.ruta, trabajo.nota_id, trabajo.sha256, trabajo.revision_parte, "recuperada",
            ) for f in e.fotos
        ) for e in caso.evidencias
    )


def seleccionar_visuales(caso, resultados):
    prioridad = {"sin_grave_visible": 0, "ajena": 1, "no_evaluable": 2, "contradictoria": 3, "grave": 4}
    elegidos = {}
    for resultado in resultados:
        trabajo = resultado.trabajo
        if not coincide_vision(caso, trabajo):
            continue
        anterior = elegidos.get(trabajo.id)
        if anterior is None or prioridad[resultado.estado_visual] > prioridad[anterior.estado_visual]:
            elegidos[trabajo.id] = resultado
    return tuple(elegidos.values())


def resultados_visuales(contexto, instante=None):
    """Selecciona evidencia vinculada y aplica la vigencia de aprobación si se indica el instante."""
    caso = getattr(contexto.contexto.entrada_actual, "caso", None)
    if caso is None:
        return ()
    resultados = seleccionar_visuales(caso, contexto.contexto.evidencia_visual)
    if instante is None:
        return resultados
    return tuple(r for r in resultados if trabajo_visual_vigente(r.trabajo, instante))


def contradiccion_visual(resultados):
    hallazgos = [
        ((r.trabajo.equipo, h.pieza, h.tipo, h.localizacion), r.trabajo.sha256, h.severidad)
        for r in resultados if r.observacion and r.observacion.pertinencia == "pertinente"
        for h in r.observacion.hallazgos if h.localizacion and h.severidad != "indeterminada"
    ]
    return any(a == b and foto_a != foto_b and (gravedad_a == "grave") != (gravedad_b == "grave")
               for (a, foto_a, gravedad_a), (b, foto_b, gravedad_b) in combinations(hallazgos, 2))


def antecedentes_no_descartados(entrada, antecedentes):
    return tuple(t for t in antecedentes if t.correlation_id == entrada.identidad.correlation_id
                 and t.equipo in (entrada.plan.equipo, entrada.identidad.equipo_observado)
                 and t.evento_id in entrada.identidad.evento_ids
                 and t.capturada_en <= entrada.instante
                 and not inspeccion_descarta_riesgo(entrada, t.equipo, t.capturada_en))


def estado_riesgo_visual(entrada, contexto, antecedentes=(), *, parte_documentada=False):
    riesgo = riesgo_acreditado(entrada)
    if riesgo is None and antecedentes_no_descartados(entrada, antecedentes):
        return "indicios_danio"
    if riesgo is not None:
        return "grave_confirmado" if riesgo.resultado == "grave" else "descartado"
    caso = getattr(contexto.contexto.entrada_actual, "caso", None)
    if caso is None:
        return "evidencia_insuficiente"
    equipos = (entrada.plan.equipo, entrada.identidad.equipo_observado)
    evidencias = tuple(e for e in caso.evidencias if e.equipo in equipos and e.evento_id in entrada.identidad.evento_ids)
    resultados = tuple(r for r in resultados_visuales(contexto, entrada.instante)
                       if r.trabajo.equipo in equipos and r.trabajo.evento_id in entrada.identidad.evento_ids)
    if entrada.riesgo.contradictorio or contradiccion_visual(resultados) or any(
        r.estado_visual == "contradictoria" for r in resultados
    ):
        return "evidencia_contradictoria"
    if any(
        r.observacion and r.observacion.pertinencia == "pertinente" and (
            any(h.pieza == "estructura" and h.tipo in {"fractura", "fisura", "deformacion", "desprendimiento"}
                for h in r.observacion.hallazgos)
            or getattr(getattr(r.observacion, "evaluacion_estructural", None), "estado", None) == "indicios_graves"
        ) for r in resultados
    ):
        return "indicios_danio"
    fotos = {f.ruta for e in evidencias for f in e.fotos}
    analizadas = {r.trabajo.ruta for r in resultados if r.observacion is not None}
    if fotos - analizadas or (not fotos and any(e.detalle.get("estado_fotos") == "con_referencias" for e in evidencias)):
        return "fotos_pendientes"
    if not resultados and evidencias and all(
        e.estado == "registrado" and e.origen == "sensor" and e.variable == "vibracion"
        and not e.fotos and not e.omisiones and e.detalle.get("estado_fotos") == "sin_referencias"
        for e in evidencias
    ):
        return "sin_fotos"
    # Solo la ruta documental revalidada por el workflow puede acreditar ausencia
    # de fotos en un parte. Ausencia de fotos no significa ausencia de daño.
    if (parte_documentada and not resultados and not contexto.contexto.evidencia_visual
            and not antecedentes and entrada.riesgo == Hecho[RiesgoEstructural]()
            and entrada.plan.tareas == ("I-VIB",)
            and entrada.plan.equipo == entrada.identidad.equipo_observado == caso.equipo_observado
            and entrada.identidad.correlation_id == caso.correlation_id
            and len(caso.evidencias) == len(evidencias) == 1):
        e, = evidencias
        if (e.origen == "parte" and e.estado == "registrado" and not e.fotos and not e.omisiones
                and e.detalle.get("estado_fotos") == "sin_referencias"):
            return "sin_fotos"
    return "evidencia_insuficiente"


def aplicar_riesgo_visual(entrada: EvaluacionAprobacion, contexto: "ResultadoContexto", *,
                          exigir_inspeccion_con_fotos: bool = False, antecedentes=()) -> EvaluacionAprobacion:
    """Aporta un veto. La evaluación y las transiciones siguen en el dominio."""
    caso = getattr(contexto.contexto.entrada_actual, "caso", None)
    if caso is None or (caso.correlation_id, caso.equipo_observado) != (
        entrada.identidad.correlation_id, entrada.identidad.equipo_observado,
    ):
        return entrada
    equipos = (entrada.plan.equipo, entrada.identidad.equipo_observado)
    vigente = riesgo_acreditado(entrada)
    grave = vigente if vigente and vigente.resultado == "grave" and vigente.equipo in equipos else None
    anteriores = antecedentes_no_descartados(entrada, antecedentes)
    candidatos = [(t.capturada_en, t) for t in anteriores if trabajo_visual_vigente(t, entrada.instante)]
    incertidumbre_local = bool(anteriores) or exigir_inspeccion_con_fotos and any(
        e.evento_id in entrada.identidad.evento_ids and e.equipo in equipos
        and (e.fotos or e.detalle.get("estado_fotos") == "con_referencias")
        and not inspeccion_descarta_riesgo(entrada, e.equipo, caso.corte)
        for e in caso.evidencias
    )
    for resultado in resultados_visuales(contexto, entrada.instante):
        trabajo = resultado.trabajo
        observada = trabajo.capturada_en.astimezone(timezone.utc)
        if (trabajo.evento_id not in entrada.identidad.evento_ids or trabajo.equipo not in equipos
                or inspeccion_descarta_riesgo(entrada, trabajo.equipo, observada)):
            continue
        if resultado.estado_visual != "grave":
            if isinstance(trabajo.configuracion, ConfiguracionVisionLocal) and resultado.revision_humana:
                incertidumbre_local = True
            continue
        candidatos.append((observada, trabajo))
    # Mantener el hecho grave vigente si el único aporte pertenece a otro equipo o es anterior.
    if grave:
        candidatos = [(ts, t) for ts, t in candidatos
                      if t.equipo == grave.equipo and ts > entrada.riesgo.fuente.observada_en]
    if not candidatos:
        if incertidumbre_local and not grave:
            return entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural]()})
        return entrada
    observada, trabajo = max(candidatos, key=lambda candidato: (candidato[0], candidato[1].id))
    observada = observada.astimezone(timezone.utc)
    riesgo = Hecho[RiesgoEstructural](
        valor=RiesgoEstructural(equipo=trabajo.equipo, resultado="grave"),
        fuente=Fuente(origen="vision_validada", referencia=trabajo.id, revision=str(trabajo.revision),
                      observada_en=observada, vence_en=observada + VIGENCIA_VISUAL),
    )
    return entrada.model_copy(update={"riesgo": riesgo})
