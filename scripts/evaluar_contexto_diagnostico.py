"""Mide la recuperación documental diagnóstica y su contexto con HTTP de ensayo."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from time import monotonic

from planta_contrato import EventoSistema, TipoEvento

from evaluar_rag_retrieval import K
from sistema.contexto_diagnostico import CORPUS_DIAGNOSTICO, seleccionar_evidencia
from sistema.contexto_diagnostico_lecturas import LecturasDiagnostico
from sistema.ordenes.inbox import CapturaEscalado
from sistema.ordenes.laboratorio import transporte_fixture
from sistema.ordenes.workflow_modelos import CasoOrdenes, ReferenciaEvidencia
from sistema.postgres import ConfiguracionPostgres
from sistema.rag_corpus import SHA_SIMULADOR
from sistema.rag_ollama import EmbeddingOllama
from sistema.rag_store import consultar_estado


DATOS = Path(__file__).with_name("datos")
CORTE = datetime.fromisoformat("2025-08-10T15:00:00+00:00")


def escenario(datos):
    incidente = f"evaluacion-{datos['id']}"
    tags = tuple(t for t in (datos["equipo"], datos.get("relacionado")) if t)
    capturas = []
    for i, equipo in enumerate(tags):
        evento = EventoSistema(id=f"{incidente}-{i}", equipo=equipo, ts=CORTE, tipo=TipoEvento.escalado,
                               origen="parte", parte_id=f"parte-{i}", nota_ids=[f"nota-{i}"], resumen="Fixture E2-05")
        variables = (datos["variables"] or ["observacion"]) if i == 0 else ["presion_diferencial"]
        filas = [
            {"tag": equipo, "variable": v, "valor": None, "unidad": None,
             "observacion": datos["observacion"] if i == 0 and j == 0 else None}
            for j, v in enumerate(variables)
        ]
        detalle = dict(equipo=equipo, origen="parte", ts=CORTE.isoformat(), parte_id=evento.parte_id,
                       nota_ids=evento.nota_ids, filas=filas)
        capturas.append(CapturaEscalado(evento=evento, revision=1, correlation_id=incidente,
                                       evidencia={"detalle": detalle, "contexto": "registrado"}))
    caso = CasoOrdenes(correlation_id=incidente, evento_id=capturas[0].evento.id, observado=tags[0],
                       origen="parte", instante_evento=CORTE, recibidas=len(capturas), referencias=tuple(
                           ReferenciaEvidencia(evento_id=c.evento.id, revision=c.revision) for c in capturas
                       ))
    return caso, tuple(capturas)


def metricas(citas, esperadas, distractores):
    if not esperadas:
        return {}
    primera = next((i for i, cita in enumerate(citas, 1) if cita in esperadas), None)
    resultado = {"mrr": 1 / primera if primera else 0}
    for k in K:
        aciertos = esperadas.intersection(citas[:k])
        resultado[f"hit@{k}"] = int(bool(aciertos))
        resultado[f"recall@{k}"] = len(aciertos) / len(esperadas)
        resultado[f"distractor@{k}"] = int(bool(distractores.intersection(citas[:min(k, (primera or k + 1) - 1)])))
    return resultado


def evaluar_caso(adaptador, datos):
    caso, capturas = escenario(datos)
    entrada = seleccionar_evidencia(caso, capturas)
    inicio = monotonic()
    solicitud = adaptador.obtener(entrada, inicio + 2.92, top_k=10)
    lectura_ms = (monotonic() - inicio) * 1000
    lote = solicitud.datos.documentos
    candidatos = sorted(lote.dato.resultados, key=lambda r: (r.posicion, r.cita)) if lote else ()
    resoluciones = {}
    for r in solicitud.datos.citas:
        if r.cita not in resoluciones or r.estado == "verificada":
            resoluciones[r.cita] = r.estado
    citas = list(dict.fromkeys(r.cita for r in candidatos))[:10]
    elegibles = [c for c in citas if resoluciones.get(c) == "verificada"]
    inicio = monotonic()
    salida = adaptador.contextualizar(caso, capturas, inicio + 3).diagnostico
    contexto_ms = (monotonic() - inicio) * 1000
    esperadas, distractores = set(datos["esperadas"]), set(datos["distractores"])
    return {
        "id": datos["id"], "grupo": datos["grupo"], "esperadas": datos["esperadas"], "citas": citas,
        "elegibilidad": {c: resoluciones[c] for c in citas}, "inelegibles": len(citas) - len(elegibles),
        "distractores_recuperados": sorted(distractores.intersection(citas)),
        "metricas_topicas": metricas(citas, esperadas, distractores),
        "metricas_elegibles": metricas(elegibles, esperadas, distractores),
        "lecturas_top10_ms": round(lectura_ms, 3), "contexto_ms": round(contexto_ms, 3),
        "errores": [f.model_dump() for f in solicitud.datos.fallos],
        "contexto": {
            "evidencias": len(salida.contexto.entrada_actual.caso.evidencias),
            "equipos": solicitud.alcance.equipos, "paginas": len(salida.contexto.paginas_fuente),
            "citas": [d.resultado.cita for d in salida.contexto.documentos],
            "elegibles_incluidas": [d.resultado.cita for d in salida.contexto.documentos
                                   if d.resolucion and d.resolucion.estado == "verificada"],
            "contradicciones": len(salida.contexto.contradicciones),
            "contradicciones_omitidas": len(salida.contradicciones_omitidas),
            "auditoria_retrieval": [r.model_dump(mode="json") for r in salida.auditoria_retrieval],
            "esperadas_incluidas": sorted(esperadas.intersection(d.resultado.cita for d in salida.contexto.documentos)),
            "uso": salida.uso.model_dump(),
        },
    }


def agregado(filas):
    resumen = {"casos": len(filas), "errores": sum(len(f["errores"]) for f in filas),
               "inelegibles": sum(f["inelegibles"] for f in filas)}
    for familia in ("metricas_topicas", "metricas_elegibles"):
        valores = [f[familia] for f in filas if f[familia]]
        resumen[familia] = {k: round(mean(f[k] for f in valores), 3) for k in valores[0]} if valores else {}
    for clave in ("lecturas_top10_ms", "contexto_ms"):
        tiempos = sorted(f[clave] for f in filas)
        resumen[clave] = {"p50": median(tiempos), "p95": tiempos[(95 * len(tiempos) + 99) // 100 - 1]}
    resumen["tokens_max"] = max(f["contexto"]["uso"]["tokens"] for f in filas)
    resumen["bytes_max"] = max(f["contexto"]["uso"]["bytes_serializados"] for f in filas)
    return resumen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grupo", choices=("desarrollo", "reservado", "todos"), required=True)
    parser.add_argument("--salida", type=Path, required=True)
    parser.add_argument("--modo", choices=("textual", "semantica", "hibrida"), default="textual")
    args = parser.parse_args()
    config = ConfiguracionPostgres.desde_entorno()
    if config.host not in {"127.0.0.1", "::1"} or not config.base.startswith(("pia3_i53_", "pia3_i67_")):
        parser.error("Se requiere PostgreSQL de diagnóstico en loopback")
    suite = json.loads((DATOS / "evaluacion_contexto_diagnostico.json").read_text(encoding="utf-8"))
    (estado,) = consultar_estado(config, CORPUS_DIAGNOSTICO, verificar=True)
    if (suite["corpus"], suite["revision"], estado["manifiesto"]["sha_simulador"]) != (
        CORPUS_DIAGNOSTICO, SHA_SIMULADOR, SHA_SIMULADOR,
    ):
        parser.error("La suite y la revisión del corpus deben coincidir")
    proveedor = EmbeddingOllama.desde_entorno() if args.modo != "textual" else None
    adaptador = LecturasDiagnostico(
        config, transporte_fixture(DATOS / "planta_contexto_diagnostico.json"),
        modo_documental=args.modo, proveedor_embedding=proveedor,
    )
    filas = [evaluar_caso(adaptador, c) for c in suite["casos"] if args.grupo in (c["grupo"], "todos")]
    grupos = {g: agregado([f for f in filas if f["grupo"] == g]) for g in sorted({f["grupo"] for f in filas})}
    with args.salida.open("x", encoding="utf-8") as archivo:
        json.dump({"corpus": suite["corpus"], "revision": suite["revision"],
                   "variante": "fts" if args.modo == "textual" else args.modo,
                   "espacios": estado["espacios"], "grupos": grupos, "casos": filas},
                  archivo, ensure_ascii=False, indent=2)
    print(json.dumps(grupos, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
