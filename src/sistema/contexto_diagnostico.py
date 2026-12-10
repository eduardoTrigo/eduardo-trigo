"""Selección pura de evidencia B1 y consultas documentales para diagnóstico."""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from hashlib import sha256

from pydantic import ValidationError

from sistema.b1_evidence import _resumir_tendencia
from sistema.b1_events import ruta_foto_valida
from sistema.context_builder import _SENSIBLE
from sistema.context_builder_models import CasoDiagnostico, EvidenciaDiagnostico, FotoDiagnostico
from sistema.rag_corpus import CORPUS_PIA3
from sistema.rag_retrieval import ConsultaManuales, FiltrosManuales


CORPUS_DIAGNOSTICO = CORPUS_PIA3
CANTIDAD_CHUNKS = 701
_VARIABLE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", re.ASCII)
_IDENTIDADES_FABRICANTE = {
    "B-101": ("Trimax Industrial", "TX-350"), "B-102": ("Trimax Industrial", "TX-350"),
    "B-103": ("Trimax Industrial", "TX-350"), "F-201A": ("Filtrapat", "FC-48"),
    "F-201B": ("Filtrapat", "FC-48"),
}
_TEMAS = (
    (r"\bacople\b|\belastomero\b|\balineacion\b", "acople elastómero alineación"),
    (r"\bprensaestopas\b|\bempaquetadura\b|\bembolos?\b|\bgoteo\b", "empaquetadura émbolo prensaestopas"),
    (r"\bcartuchos?\b|\bcolmatad\w*\b|\bcolmatacion\b", "cartuchos colmatación filtro"),
    (r"\bsuccion\b|\bcavitacion\b|\bpiedras\b", "cavitación succión"),
    (r"\breten\b|\bpinon\b|\bcarter\b|\bperdida de aceite\b", "retén piñón pérdida nivel aceite"),
    (r"\bgolpeteo metalico\b", "golpeteo metálico válvulas pulsación"),
    (r"\brodamientos?\b|\bdesgaste\b", "desgaste rodamiento vibración"),
    (r"\btransmisor\b|\bderiva\b|\bmanometro\b|\bvalor plano\b", "lectura inconsistente transmisor manómetro deriva"),
    (r"\by?a se (?:alineo|reemplazo|cambio)\b|\breincidencia\b", "historial reincidencia"),
)


def _json(datos):
    return json.dumps(datos, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _fecha(texto):
    try:
        fecha = datetime.fromisoformat(texto)
        return fecha if fecha.utcoffset() is not None else None
    except (TypeError, ValueError):
        return None


def _objetos(datos, clave):
    valores = datos.get(clave)
    return (v for v in valores if isinstance(v, dict)) if isinstance(valores, list) else ()


def _muestras(datos, clave, corte, omisiones):
    for muestra in _objetos(datos, clave):
        fecha = _fecha(muestra.get("ts"))
        if fecha is None or fecha > corte:
            omisiones.add("muestra_fuera_del_corte_o_invalida")
            continue
        yield muestra


def _tendencias(datos, corte, omisiones):
    for tendencia in _objetos(datos, "tendencias"):
        variable, unidad = tendencia.get("variable"), tendencia.get("unidad")
        if (not isinstance(variable, str) or len(variable) > 64 or not _VARIABLE.fullmatch(variable)
                or not isinstance(unidad, str) or not 1 <= len(unidad) <= 40):
            omisiones.add("identidad_tendencia_invalida")
            continue
        desde, hasta = _fecha(tendencia.get("desde")), _fecha(tendencia.get("hasta"))
        if desde is None or hasta is None or not desde <= hasta <= corte:
            omisiones.add("ventana_fuera_del_corte_o_invalida")
            continue
        muestras = sorted((m for m in _muestras(tendencia, "muestras", corte, omisiones)
                           if desde <= _fecha(m["ts"]) <= hasta), key=lambda m: _fecha(m["ts"]))
        indices = [i for i, m in enumerate(muestras) if m.get("valor") is None][:2]
        conservar = sorted({0, len(muestras) - 1, *indices}) if muestras else []
        nulos = sum(m.get("valor") is None for m in muestras)
        recibidas = tendencia.get("muestras")
        if isinstance(recibidas, list) and len(muestras) != len(recibidas):
            omisiones.add("muestras_excluidas_de_tendencia")
        # Comprobar la cobertura sobre la serie original, antes de conservar solo sus extremos y nulos.
        cobertura_verificada = (
            tendencia.get("estado") == "disponible" and tendencia.get("huecos", 0) == tendencia.get("invalidas", 0) == 0
            and isinstance(recibidas, list) and len(muestras) == len(recibidas)
            and _resumir_tendencia(recibidas, desde, hasta)["estado"] == "disponible"
        )
        yield {k: v for k, v in tendencia.items() if k in (
            "variable", "unidad", "desde", "hasta", "estado", "huecos", "invalidas", "ultimo_resultado",
        )} | {
            "muestras": [muestras[i] for i in conservar],
            "recibidas": len(recibidas) if isinstance(recibidas, list) else None,
            "incluidas_en_ventana": len(muestras), "nulas_en_ventana": nulos,
            "primera_recibida_en_ventana": muestras[0]["ts"] if muestras else None,
            "ultima_recibida_en_ventana": muestras[-1]["ts"] if muestras else None,
            "cobertura_verificada": cobertura_verificada,
            "compactada": len(muestras) > len(conservar),
        }


def _contenido(captura, datos, corte, notas_del_caso):
    evento, omisiones = captura.evento, set()
    detalle = {k: datos[k] for k in (
        "formato", "version", "huella_catalogo", "huella_limites", "epoca",
        "estado_tendencias", "estado_fotos", "estado_parte",
    ) if k in datos}
    if evento.origen == "parte":
        detalle["filas"] = [f for f in _objetos(datos, "filas") if f.get("tag") == evento.equipo]
        detalle["reglas"] = list(_objetos(datos, "reglas"))
        unidades = defaultdict(set)
        for fila in detalle["filas"]:
            if isinstance(fila.get("variable"), str) and isinstance(fila.get("unidad"), str):
                unidades[fila["variable"]].add(fila["unidad"])
        if any(len(variantes) > 1 for variantes in unidades.values()):
            omisiones.add("unidades_incompatibles_sin_conversion")
    elif isinstance(episodio := datos.get("episodio"), dict):
        detalle["episodio"] = {k: v for k, v in episodio.items() if k in (
            "id", "estado", "direccion", "inicio", "abierto", "duracion_s",
        )} | {"evidencia": list(_muestras(episodio, "evidencia", corte, omisiones))}
    parte = datos.get("contexto_parte")
    if isinstance(parte, dict):
        fecha = _fecha(parte.get("ts"))
        vinculo = parte.get("parte_id"), parte.get("nota_id")
        if all(isinstance(id_, str) for id_ in vinculo) and vinculo in notas_del_caso and fecha and fecha <= corte:
            detalle["parte_asociado"] = {k: parte[k] for k in ("parte_id", "nota_id", "ts", "version") if k in parte}
        else:
            omisiones.add("parte_sin_vinculo_al_incidente")
        variable = datos.get("variable")
        variable_local = f"{variable}_local" if variable in ("presion_descarga", "presion_diferencial") else None
        resultado = parte.get("resultado_b1")
        escalado_filtro = variable == "presion_diferencial" and resultado == "Escalado"
        if (evento.origen == "sensor" and variable_local and fecha and fecha <= corte
                and (resultado == "SinNovedad" or escalado_filtro)
                and all(isinstance(id_, str) and id_ for id_ in (*vinculo, parte.get("respuesta_id")))
                and type(parte.get("version")) is int and parte["version"] > 0):
            filas = [f for f in _objetos(parte, "filas")
                     if f.get("tag") == evento.equipo and f.get("variable") == variable_local]
            if len(filas) == 1:
                clave = "lectura_local_escalada" if escalado_filtro else "lectura_local_confirmada"
                detalle[clave] = {
                    k: parte[k] for k in ("parte_id", "nota_id", "respuesta_id", "version", "ts")
                } | {k: filas[0].get(k) for k in ("valor", "unidad")}
    tendencias = list(_tendencias(datos, corte, omisiones))
    if tendencias:
        detalle["tendencias"] = tendencias
    fotos = []
    notas = set(evento.nota_ids or ())
    if "parte_asociado" in detalle:
        notas.add(parte["nota_id"])
    for datos_foto in _objetos(datos, "fotos"):
        try:
            nota_foto = datos_foto.get("nota_id")
            version = None
            if evento.origen == "parte" and nota_foto in (evento.nota_ids or ()):
                version = detalle.get("version")
            elif "parte_asociado" in detalle and nota_foto == parte["nota_id"]:
                version = parte.get("version")
            foto = FotoDiagnostico.model_validate({
                k: v for k, v in datos_foto.items() if k in FotoDiagnostico.model_fields
            } | {"revision_parte": version if type(version) is int and version > 0 else None})
            if foto.nota_id not in notas or not ruta_foto_valida(foto.ruta):
                raise ValueError
        except (ValidationError, ValueError):
            omisiones.add("foto_fuera_de_alcance_o_invalida")
            continue
        if foto not in fotos:
            fotos.append(foto)
    if len(fotos) > 3:
        omisiones.add("fotos_omitidas_por_tope")
    if _SENSIBLE.search(_json(detalle)):
        detalle = {}
        omisiones.add("detalle_sensible")
    return detalle, tuple(fotos[:3]), tuple(sorted(omisiones))


def seleccionar_evidencia(caso, capturas, *, corte_historico=None) -> CasoDiagnostico:
    """Usa exclusivamente las revisiones referenciadas. Deduplica por evento y revisión."""
    esperadas = {(r.evento_id, r.revision) for r in caso.referencias}
    grupos, firmas, invalidas = defaultdict(list), {}, set()
    incertidumbres = set()
    for captura in capturas:
        evento = captura.evento
        clave = evento.id, captura.revision
        if (clave not in esperadas or captura.correlation_id != caso.correlation_id
                or evento.origen not in {"parte", "sensor"}):
            incertidumbres.add("referencia_no_validada")
            continue
        try:
            firma = sha256(_json(captura.model_dump(mode="json")).encode()).hexdigest()
        except (RecursionError, TypeError, ValueError):
            incertidumbres.add("referencia_no_validada")
            continue
        if clave in firmas:
            if firma != firmas[clave]:
                invalidas.add(clave)
            continue
        firmas[clave] = firma
        grupos[evento.id].append(captura)
    if invalidas or esperadas - firmas.keys():
        incertidumbres.add("referencia_no_validada")
    if caso.recibidas > len(esperadas):
        incertidumbres.add("referencias_fuera_de_la_ventana_del_workflow")
    grupos = {
        evento_id: sorted((c for c in grupo if (evento_id, c.revision) not in invalidas), key=lambda c: c.revision)
        for evento_id, grupo in grupos.items()
    }
    corte = corte_historico if corte_historico is not None else max(
        (grupo[0].evento.ts for grupo in grupos.values() if grupo and grupo[0].evento.id != caso.evento_id),
        default=caso.instante_evento,
    )
    if corte_historico is None:
        corte = max(corte, caso.instante_evento)
    notas_del_caso = {
        (c.evento.parte_id, nota)
        for grupo in grupos.values() for c in grupo[:1]
        if c.evento.origen == "parte" and c.evento.ts <= corte
        for nota in (c.evento.nota_ids or ())
    }
    evidencias = []
    for evento_id, grupo in sorted(grupos.items()):
        if not grupo:
            continue
        evento = grupo[0].evento
        if evento.ts > corte:
            incertidumbres.add("evento_posterior_al_corte")
            continue
        if evento.id == caso.evento_id and (
            evento.equipo, evento.origen, evento.ts
        ) != (caso.observado, caso.origen, caso.instante_evento):
            incertidumbres.add("evento_principal_inconsistente")
            continue
        validas = [c for c in grupo if c.evento == evento]
        captura = validas[-1]
        estado, variable = "sin_detalle", None
        detalle, fotos, omisiones = {}, (), set()
        for candidata in reversed(validas):
            if candidata.revision == 0:
                break
            bruto = candidata.evidencia or {}
            datos = bruto.get("detalle")
            if not isinstance(datos, dict) or (
                datos.get("equipo"), datos.get("origen"), _fecha(datos.get("ts")),
                datos.get("parte_id"), datos.get("nota_ids")
            ) != (evento.equipo, evento.origen, evento.ts, evento.parte_id, evento.nota_ids or []):
                omisiones.add("detalle_inconsistente_con_el_evento")
                continue
            captura = candidata
            estado = bruto.get("contexto")
            if estado not in ("pendiente", "parcial", "registrado"):
                estado = "sin_detalle"
            variable = datos.get("variable")
            variable = variable if isinstance(variable, str) and len(variable) <= 64 and _VARIABLE.fullmatch(variable) else None
            detalle, fotos, omitidas = _contenido(captura, datos, corte, notas_del_caso)
            omisiones.update(omitidas)
            break
        if len(validas) != len(grupo):
            incertidumbres.add("versiones_con_evento_inconsistente")
        evidencias.append(EvidenciaDiagnostico(
            evento_id=evento_id, revision=captura.revision, revisiones=tuple(c.revision for c in validas),
            origen=evento.origen, equipo=evento.equipo, ts=evento.ts, parte_id=evento.parte_id,
            nota_ids=tuple(evento.nota_ids or ()), variable=variable, estado=estado,
            huella=firmas[evento_id, captura.revision], detalle=detalle, fotos=fotos, omisiones=tuple(sorted(omisiones)),
        ))
    return CasoDiagnostico(correlation_id=caso.correlation_id, evento_id=caso.evento_id, equipo_observado=caso.observado,
                           corte=corte, evidencias=tuple(evidencias),
                           incertidumbres=tuple(sorted(incertidumbres)))


def terminos_tecnicos(observaciones):
    normalizada = unicodedata.normalize("NFD", " ".join(observaciones).casefold())
    texto = "".join(c for c in normalizada if not unicodedata.combining(c))
    return tuple(terminos for patron, terminos in _TEMAS if re.search(patron, texto))


def consultas_documentales(equipo, variables, terminos, *, definicion=None, antecedentes=(), top_k=4):
    # El TAG se aplica como filtro. Los textos recuperados se reducen al vocabulario técnico.
    desde_historial = terminos_tecnicos(antecedentes) if terminos else ()
    palabras = dict.fromkeys((*[v.replace("_", " ") for v in variables], *terminos, *desde_historial))
    if not palabras:
        return ()
    texto = " ".join(palabras)[:400]
    identidad = (definicion.fabricante, definicion.modelo) if definicion and definicion.tag == equipo else None
    fabricante, modelo = identidad if identidad and identidad == _IDENTIDADES_FABRICANTE.get(equipo) else (None, None)
    especialista = FiltrosManuales(equipo=equipo, vigencia="vigente", tipo_documento="manual_fabricante",
                                   fabricante=fabricante, modelo=modelo)
    planta = FiltrosManuales(equipo=equipo, vigencia="vigente", tipo_documento="manual_operadora")
    return (
        ConsultaManuales(consulta=texto, filtros=especialista, top_k=(top_k + 1) // 2),
        ConsultaManuales(consulta=texto, filtros=planta, top_k=top_k // 2),
    )
