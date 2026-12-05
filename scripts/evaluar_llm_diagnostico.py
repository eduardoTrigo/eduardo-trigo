"""Evaluación E2-06 en dos fases para separar las cuotas de PostgreSQL y Ollama."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import monotonic

from evaluar_contexto_diagnostico import escenario
from pydantic import ValidationError

from sistema.contexto_diagnostico_lecturas import LecturasDiagnostico
from sistema.execution_budget import CorteEjecucion
from sistema.ordenes.configuracion_modelo import CONTROL_HISTORICO, ConfiguracionModeloLocal, cargar_configuracion
from sistema.ordenes.diagnostico import AdaptadorDiagnostico, validar_diagnostico
from sistema.ordenes.diagnostico_modelos import ErrorInferencia
from sistema.ordenes.diagnostico_ollama import DiagnosticoOllama, verificar_almacen
from sistema.ordenes.laboratorio import transporte_fixture
from sistema.ordenes.workflow_modelos import (
    CasoOrdenes, ContextoCaso, Diagnostico, RevisionCandidato, clasificar_diagnostico,
    enrutar_diagnostico, huella_diagnostico,
)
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


def _llamar(fila, plazo, operacion, contrato, *argumentos):
    respuesta = contrato.model_validate(operacion(*argumentos, plazo))
    if monotonic() >= plazo:
        raise TimeoutError
    if respuesta.traza is not None:
        fila["trazas"].append(respuesta.traza.model_dump(mode="json"))
    return respuesta


def _registrar_inicial(fila, diagnostico, fallo, ruta_esperada):
    causas = diagnostico.analisis.causas if diagnostico.analisis else ()
    fila.update(estructurada=diagnostico.traza is not None, ruta=diagnostico.ruta, fallo_determinista=fallo,
                ruta_esperada=ruta_esperada, causas=[c.model_dump(mode="json") for c in causas],
                citas_reportadas=sum(len(c.citas) for c in causas),
                causas_declaradas_respaldadas=sum(c.respaldo == "respaldada" for c in causas))
    if diagnostico.propuesta and diagnostico.ruta in {"candidato", "f09"}:
        fila["plan_compatible"] = fallo is None


def evaluar_caso(adaptador, fuente):
    referencia = fuente["referencia"]
    configuracion = getattr(adaptador, "configuracion_modelo", None)
    con_modelo = isinstance(configuracion, ConfiguracionModeloLocal)
    configuracion = configuracion if con_modelo else CONTROL_HISTORICO
    cuotas = configuracion.cuotas
    vencimiento = monotonic() + configuracion.tiempo_activo_ms / 1000
    fila = {"id": referencia["id"], "grupo": referencia["grupo"], "esperada": referencia["esperada"],
            "causa_referencia": referencia["causa_referencia"], "trazas": [], "estructurada": False,
            "correccion_efectiva": False, "reviewer_acepta": False, "aceptacion_contra_criterio": False, "error": None,
            "tokens_entrada": 0, "tokens_salida": 0}

    def llamar(nodo, etapa, operacion, contrato, argumento):
        fila.update(nodo_final=nodo, motivo_final=None)
        breve = con_modelo and adaptador.usa_contrato_breve(caso, contexto, argumento if nodo == "revisar" else None)
        ms, entrada, salida = cuotas.cuota(etapa, breve=breve)
        previo_entrada, previo_salida = fila["tokens_entrada"], fila["tokens_salida"]
        if previo_entrada + entrada > cuotas.entrada_total or previo_salida + salida > cuotas.salida_total:
            raise CorteEjecucion("tokens_inferencia_agotados")
        ahora = monotonic()
        plazo = min(vencimiento, ahora + ms / 1000)
        if ahora >= plazo:
            raise TimeoutError
        fila.update(tokens_entrada=previo_entrada + entrada, tokens_salida=previo_salida + salida)
        resultado = _llamar(fila, plazo, operacion, contrato, caso, contexto, argumento)
        t = resultado.traza
        if (t and t.entrada_real is not None and t.salida_real is not None
                and t.entrada_real <= entrada and t.salida_real <= salida):
            fila.update(tokens_entrada=previo_entrada + t.entrada_real, tokens_salida=previo_salida + t.salida_real)
        elif t is None and nodo == "revisar" and resultado.capa == "determinista":
            fila.update(tokens_entrada=previo_entrada, tokens_salida=previo_salida)
        return resultado

    correccion = primera_huella = None
    try:
        caso = CasoOrdenes.model_validate_json(json.dumps(fuente["caso"]))
        contexto = ContextoCaso.model_validate_json(json.dumps(fuente["contexto"]))
        for etapa in ("diagnostico", "correccion"):
            diagnostico = llamar("diagnostico", etapa, adaptador.diagnosticar, Diagnostico, correccion)
            firma = huella_diagnostico(diagnostico)
            if firma == primera_huella:
                fila.update(nodo_final="espera_evidencia", motivo_final="diagnostico_repetido")
                break
            nodo, motivo = enrutar_diagnostico(caso.observado, contexto, diagnostico)
            fila.update(ruta_final=diagnostico.ruta, nodo_final=nodo, motivo_final=motivo)
            fallo = validar_diagnostico(
                caso, contexto, diagnostico.analisis, adaptador.catalogo,
            ) if diagnostico.analisis else "analisis_ausente"
            nodo_esperado = "espera_evidencia" if fila["esperada"] == "insuficiente" else "revisar"
            ruta_esperada = diagnostico.ruta == fila["esperada"] and fallo is None and nodo == nodo_esperado
            if primera_huella is None:
                primera_huella = firma
                _registrar_inicial(fila, diagnostico, fallo, ruta_esperada)
            if nodo != "revisar":
                break
            revision = llamar(nodo, "revisor", adaptador.revisar, RevisionCandidato, diagnostico)
            fila.update(reviewer_acepta=revision.favorable, capa_revisor=revision.capa, motivo_revisor=revision.motivo)
            if revision.veredicto is not None:
                fila["veredicto_revisor"] = revision.veredicto
            if revision.favorable:
                nodo, motivo = clasificar_diagnostico(caso.observado, contexto, diagnostico) if diagnostico.ruta == "f10" else (
                    "acreditar", None,
                )
                fila.update(nodo_final=nodo, motivo_final=motivo, correccion_efectiva=correccion is not None,
                            aceptacion_contra_criterio=not ruta_esperada)
                break
            if correccion is not None:
                fila.update(nodo_final="espera_evidencia", motivo_final="revision_correctiva_agotada")
                break
            correccion = revision.motivo
    except ErrorInferencia as error:
        fila.update(error=error.motivo, motivo_final=error.motivo)
        if error.traza is not None:
            fila["trazas"].append(error.traza.model_dump(mode="json"))
        if error.motivo not in {"inferencia_timeout", "inferencia_no_disponible"}:
            fila["nodo_final"] = "espera_evidencia"
    except CorteEjecucion as error:
        fila.update(error=error.motivo, motivo_final=error.motivo)
        if error.motivo == "tokens_inferencia_agotados":
            fila["nodo_final"] = "bloqueado"
    except TimeoutError:
        fila.update(error="lectura_transitoria_agotada", motivo_final="lectura_transitoria_agotada")
    except ValidationError:
        fila.update(error="entrada_invalida", nodo_final="espera_evidencia", motivo_final="entrada_invalida")
    return fila


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_mutually_exclusive_group(required=True)
    modos.add_argument("--preparar", action="store_true")
    modos.add_argument("--contextos", type=Path)
    modos.add_argument("--verificar-modelo", action="store_true", help="Ejecuta el preflight sin realizar inferencia")
    parser.add_argument("--url")
    parser.add_argument("--modelo-config", metavar="historico|JSON")
    parser.add_argument("--almacen-modelos", type=Path, help="Raíz local de Ollama para verificar manifiesto y blobs")
    parser.add_argument("--grupo", choices=("desarrollo", "reserva", "todos"), default="todos")
    parser.add_argument("--caso", action="append", help="Limita la inferencia a los casos indicados")
    parser.add_argument("--inspeccion-breve", action="store_true")
    parser.add_argument("--salida", type=Path)
    args = parser.parse_args()
    if args.verificar_modelo:
        if not (args.url or args.almacen_modelos):
            parser.error("Indique --url o --almacen-modelos para verificar")
        try:
            cfg = cargar_configuracion(args.modelo_config or "historico")
            informe = {"configuracion": cfg.model_dump(mode="json"), "huella_configuracion": cfg.huella}
            if args.almacen_modelos:
                informe["archivos"] = asdict(verificar_almacen(cfg, args.almacen_modelos))
            if args.url:
                informe["runtime"] = DiagnosticoOllama(args.url, configuracion=cfg).verificar()
        except CorteEjecucion as error:
            parser.exit(1, f"Preflight de Ollama rechazado ({error.motivo}).\n")
        except (OSError, ValueError):
            parser.exit(1, "Configuración, manifiesto o blobs locales inválidos.\n")
        print(json.dumps(informe, ensure_ascii=False))
        if args.salida:
            with args.salida.open("x", encoding="utf-8") as salida:
                json.dump(informe, salida, ensure_ascii=False, indent=2)
        return
    if args.salida is None:
        parser.error("La evaluación requiere --salida")
    if args.almacen_modelos or (args.preparar and args.modelo_config):
        parser.error("Use --almacen-modelos en el preflight y --modelo-config al verificar o evaluar")
    if args.preparar:
        informe = preparar(args.grupo)
    else:
        if not args.url:
            parser.error("La evaluación requiere --url de laboratorio")
        contextos = json.loads(args.contextos.read_text(encoding="utf-8"))
        try:
            cfg = cargar_configuracion(args.modelo_config or "historico")
            motor = DiagnosticoOllama(args.url, configuracion=cfg)
        except (OSError, ValueError):
            parser.error("Configuración o endpoint de modelo inválidos")
        adaptador = AdaptadorDiagnostico(None, motor, inspeccion_breve=args.inspeccion_breve)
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
        informe = {"revision": contextos["revision"], "modo": "ollama_experimental", "huella_configuracion": cfg.huella,
                   "inspeccion_breve": args.inspeccion_breve,
                   "resumen": resumen, "etapas": etapas, "casos": filas}
        print(json.dumps({"resumen": resumen, "etapas": etapas}, ensure_ascii=False))
    with args.salida.open("x", encoding="utf-8") as salida:
        json.dump(informe, salida, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
