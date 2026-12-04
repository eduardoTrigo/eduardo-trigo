"""Vincula fotos y resultados visuales con evidencia B1 y el dominio."""

import json
from datetime import timedelta, timezone
from hashlib import sha256
from itertools import combinations
from typing import TYPE_CHECKING

from pydantic import ValidationError

from sistema.ordenes.modelos import Fuente, Hecho
from sistema.ordenes.reglas_aprobacion import (
    EvaluacionAprobacion, RiesgoEstructural, inspeccion_descarta_riesgo, riesgo_acreditado,
)
from sistema.part_context import MAX_BYTES_FOTO_B1
from sistema.part_photos import FotoParte, identidad_foto
from sistema.vision_modelos import ConfiguracionVision, PresupuestoVision, TrabajoVision


VIGENCIA_VISUAL = timedelta(hours=3)

if TYPE_CHECKING:
    from sistema.context_builder_models import CasoDiagnostico, ResultadoContexto


class ErrorFotoVision(ValueError):
    """La revisión seleccionada no acredita la foto para inferencia."""


def preparar_trabajo_visual(
    caso: "CasoDiagnostico", evento_id: str, ruta: str, partes, eventos, *,
    configuracion: ConfiguracionVision = ConfiguracionVision(), presupuesto: PresupuestoVision = PresupuestoVision(),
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


def coincide_vision(caso, trabajo):
    captura = trabajo.capturada_en.astimezone(timezone.utc)
    corte = trabajo.corte.astimezone(timezone.utc)
    if (trabajo.correlation_id != caso.correlation_id or corte > caso.corte.astimezone(timezone.utc)
            or trabajo.foto_id != identidad_foto(trabajo.nota_id, trabajo.ruta)
            or trabajo.asociacion != "verificada"):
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


def trabajos_graves_visuales(contexto):
    caso = getattr(contexto.contexto.entrada_actual, "caso", None)
    if caso is None:
        return ()
    return tuple(r.trabajo for r in seleccionar_visuales(caso, contexto.contexto.evidencia_visual)
                 if r.estado_visual == "grave")


def contradiccion_visual(resultados):
    hallazgos = [
        ((r.trabajo.equipo, h.pieza, h.tipo, h.localizacion), r.trabajo.sha256, h.severidad)
        for r in resultados if r.observacion and r.observacion.pertinencia == "pertinente"
        for h in r.observacion.hallazgos if h.localizacion and h.severidad != "indeterminada"
    ]
    return any(a == b and foto_a != foto_b and (gravedad_a == "grave") != (gravedad_b == "grave")
               for (a, foto_a, gravedad_a), (b, foto_b, gravedad_b) in combinations(hallazgos, 2))


def aplicar_riesgo_visual(entrada: EvaluacionAprobacion, contexto: "ResultadoContexto") -> EvaluacionAprobacion:
    """Aporta un veto. La evaluación y las transiciones siguen en el dominio."""
    caso = getattr(contexto.contexto.entrada_actual, "caso", None)
    if caso is None or (caso.correlation_id, caso.equipo_observado) != (
        entrada.identidad.correlation_id, entrada.identidad.equipo_observado,
    ):
        return entrada
    instante = entrada.instante.astimezone(timezone.utc)
    equipos = (entrada.plan.equipo, entrada.identidad.equipo_observado)
    vigente = riesgo_acreditado(entrada)
    grave = vigente if vigente and vigente.resultado == "grave" and vigente.equipo in equipos else None
    candidatos = []
    for trabajo in trabajos_graves_visuales(contexto):
        observada = trabajo.capturada_en.astimezone(timezone.utc)
        if (trabajo.evento_id not in entrada.identidad.evento_ids or trabajo.equipo not in equipos
                or not observada <= trabajo.corte.astimezone(timezone.utc) <= instante < observada + VIGENCIA_VISUAL
                or inspeccion_descarta_riesgo(entrada, trabajo.equipo, observada)):
            continue
        # Mantener el antecedente vigente si el único hecho disponible pertenece a otro equipo.
        if grave and (trabajo.equipo != grave.equipo
                      or observada <= entrada.riesgo.fuente.observada_en.astimezone(timezone.utc)):
            continue
        candidatos.append((observada, trabajo))
    if not candidatos:
        return entrada
    observada, trabajo = max(candidatos, key=lambda candidato: (candidato[0], candidato[1].id))
    riesgo = Hecho[RiesgoEstructural](
        valor=RiesgoEstructural(equipo=trabajo.equipo, resultado="grave"),
        fuente=Fuente(origen="vision_validada", referencia=trabajo.id, revision=str(trabajo.revision),
                      observada_en=observada, vence_en=observada + VIGENCIA_VISUAL),
    )
    return entrada.model_copy(update={"riesgo": riesgo})
