"""Evaluación E2-06 en dos fases para separar las cuotas de PostgreSQL y Ollama."""

import argparse
import json
from pathlib import Path
from statistics import median
from time import monotonic

from evaluar_contexto_diagnostico import escenario

from sistema.contexto_diagnostico_lecturas import LecturasDiagnostico
from sistema.ordenes.diagnostico import AdaptadorDiagnostico, validar_diagnostico
from sistema.ordenes.diagnostico_modelos import ErrorInferencia, PresupuestoInferencia
from sistema.ordenes.diagnostico_ollama import DiagnosticoOllama
from sistema.ordenes.laboratorio import transporte_fixture
from sistema.ordenes.workflow_modelos import CasoOrdenes, ContextoCaso, clasificar_diagnostico
from sistema.postgres import ConfiguracionPostgres


DATOS = Path(__file__).with_name("datos")


def preparar(grupo):
    config = ConfiguracionPostgres.desde_entorno()
    if config.host not in {"127.0.0.1", "::1"} or not config.base.startswith("pia3_i55_"):
        raise ValueError("Se requiere PostgreSQL E2-06 de laboratorio en loopback")
    suite = json.loads((DATOS / "evaluacion_llm_diagnostico.json").read_text(encoding="utf-8"))
    fixture = transporte_fixture(DATOS / "planta_contexto_diagnostico.json")
    adaptador = AdaptadorDiagnostico(LecturasDiagnostico(config, fixture), None)
    capturas = []
    for datos in suite["casos"]:
        if grupo not in ("todos", datos["grupo"]):
            continue
        caso, evidencia = escenario(datos | {"variables": [datos["variable"]] if datos["variable"] else []})
        contexto = adaptador.contextualizar(caso, evidencia, monotonic() + 3)
        capturas.append({"referencia": datos, "caso": caso.model_dump(mode="json"),
                         "contexto": contexto.model_dump(mode="json")})
    return {"revision": suite["revision"], "casos": capturas}


def evaluar_caso(adaptador, fuente):
    referencia = fuente["referencia"]
    caso = CasoOrdenes.model_validate_json(json.dumps(fuente["caso"]))
    contexto = ContextoCaso.model_validate_json(json.dumps(fuente["contexto"]))
    cuotas = PresupuestoInferencia()
    fila = {"id": referencia["id"], "grupo": referencia["grupo"], "esperada": referencia["esperada"],
            "causa_referencia": referencia["causa_referencia"], "trazas": [], "estructurada": False,
            "correccion_efectiva": False, "reviewer_acepta": False, "error": None}
    try:
        diagnostico = adaptador.diagnosticar(caso, contexto, None, monotonic() + cuotas.diagnostico_ms / 1000)
        if diagnostico.traza is None:
            fila["error"] = "contexto_fuera_del_caso"
            return fila
        fila.update(estructurada=True, ruta=diagnostico.ruta)
        fila["trazas"].append(diagnostico.traza.model_dump(mode="json"))
        fila["causas"] = [c.model_dump(mode="json") for c in diagnostico.analisis.causas] if diagnostico.analisis else []
        fila["fallo_determinista"] = validar_diagnostico(
            caso, contexto, diagnostico.analisis, adaptador.catalogo,
        ) if diagnostico.analisis else "analisis_ausente"
        nodo, _ = clasificar_diagnostico(caso.observado, contexto, diagnostico)
        fila["ruta_esperada"] = fila["ruta"] == fila["esperada"] and fila["fallo_determinista"] is None
        fila["citas_reportadas"] = sum(len(c["citas"]) for c in fila["causas"])
        fila["causas_declaradas_respaldadas"] = sum(c["respaldo"] == "respaldada" for c in fila["causas"])
        if diagnostico.propuesta and diagnostico.ruta in {"candidato", "f09"}:
            fila["plan_compatible"] = fila["fallo_determinista"] is None
        if nodo in {"revisar", "sin_orden"}:
            revision = adaptador.revisar(caso, contexto, diagnostico, monotonic() + cuotas.revisor_ms / 1000)
            if revision.traza:
                fila["trazas"].append(revision.traza.model_dump(mode="json"))
            fila.update(reviewer_acepta=revision.favorable, capa_revisor=revision.capa, motivo_revisor=revision.motivo)
            fila["aceptacion_contra_criterio"] = revision.favorable and not fila["ruta_esperada"]
            if not revision.favorable:
                corregido = adaptador.diagnosticar(caso, contexto, revision.motivo,
                                                   monotonic() + cuotas.correccion_ms / 1000)
                fila["trazas"].append(corregido.traza.model_dump(mode="json"))
                if corregido.analisis != diagnostico.analisis:
                    destino, _ = clasificar_diagnostico(caso.observado, contexto, corregido)
                    if destino in {"revisar", "sin_orden"}:
                        segunda = adaptador.revisar(caso, contexto, corregido, monotonic() + cuotas.revisor_ms / 1000)
                        if segunda.traza:
                            fila["trazas"].append(segunda.traza.model_dump(mode="json"))
                        fila["correccion_efectiva"] = segunda.favorable
    except ErrorInferencia as error:
        fila["error"] = error.motivo
        fila["trazas"].append(error.traza.model_dump(mode="json"))
    return fila


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_mutually_exclusive_group(required=True)
    modos.add_argument("--preparar", action="store_true")
    modos.add_argument("--contextos", type=Path)
    parser.add_argument("--url")
    parser.add_argument("--grupo", choices=("desarrollo", "reserva", "todos"), default="todos")
    parser.add_argument("--caso", action="append", help="Limita la inferencia a los casos indicados")
    parser.add_argument("--inspeccion-breve", action="store_true")
    parser.add_argument("--salida", required=True, type=Path)
    args = parser.parse_args()
    if args.preparar:
        informe = preparar(args.grupo)
    else:
        if not args.url:
            parser.error("La evaluación requiere --url de laboratorio")
        contextos = json.loads(args.contextos.read_text(encoding="utf-8"))
        adaptador = AdaptadorDiagnostico(None, DiagnosticoOllama(args.url), inspeccion_breve=args.inspeccion_breve)
        filas = [evaluar_caso(adaptador, c) for c in contextos["casos"]
                 if args.grupo in ("todos", c["referencia"]["grupo"])
                 and (not args.caso or c["referencia"]["id"] in args.caso)]
        if not filas:
            parser.error("La selección no contiene casos")
        resumen = {clave: sum(bool(f.get(clave)) for f in filas) for clave in (
            "estructurada", "ruta_esperada", "correccion_efectiva", "reviewer_acepta", "aceptacion_contra_criterio", "error",
        )}
        etapas = {}
        for etapa in ("diagnostico", "revisor", "correccion"):
            trazas = [t for f in filas for t in f["trazas"] if t["etapa"] == etapa]
            tiempos = sorted(t["duracion_ms"] for t in trazas)
            if tiempos:
                etapas[etapa] = {"n": len(trazas), "p50_ms": median(tiempos),
                                 "p95_ms": tiempos[(95 * len(tiempos) + 99) // 100 - 1],
                                 "entrada_real": [t["entrada_real"] for t in trazas],
                                 "salida_real": [t["salida_real"] for t in trazas]}
        informe = {"revision": contextos["revision"], "modo": "ollama_experimental",
                   "resumen": resumen, "etapas": etapas, "casos": filas}
        print(json.dumps({"resumen": resumen, "etapas": etapas}, ensure_ascii=False))
    with args.salida.open("x", encoding="utf-8") as salida:
        json.dump(informe, salida, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
