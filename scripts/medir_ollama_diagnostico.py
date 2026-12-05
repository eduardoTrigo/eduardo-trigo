"""Mide las etapas del diagnóstico local sobre un solo snapshot de desarrollo."""

import argparse
import asyncio
import json
from pathlib import Path
from time import monotonic

import httpx
from pydantic import BaseModel, ConfigDict

from sistema.execution_budget import CorteEjecucion
from sistema.ordenes.configuracion_modelo import cargar_configuracion
from sistema.ordenes.diagnostico import AdaptadorDiagnostico, _ANALIZAR, _REVISAR, _cita_elegible, validar_diagnostico
from sistema.ordenes.diagnostico_modelos import AnalisisMantenimiento, HipotesisBreve, JuicioBreve, JuicioSemantico
from sistema.ordenes.diagnostico_ollama import DiagnosticoOllama
from sistema.ordenes.diagnostico_prompt import (
    DIAGNOSTICAR, DIAGNOSTICAR_BREVE, REVISAR, REVISAR_BREVE, presentar, presentar_general,
)
from sistema.ordenes.modelos import PropuestaOrden
from sistema.ordenes.workflow_modelos import CasoOrdenes, ContextoCaso, clasificar_diagnostico, Diagnostico
from sistema.part_ollama import _json


class SalidaMinima(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    estado: str


def preparar(ruta, compacto, breve=False):
    capturas = json.loads(ruta.read_text(encoding="utf-8"))["casos"]
    fuente = next(c for c in capturas if c["referencia"]["grupo"] == "desarrollo" and c["referencia"]["id"] == "acople")
    caso = CasoOrdenes.model_validate_json(json.dumps(fuente["caso"]))
    contexto = ContextoCaso.model_validate_json(json.dumps(fuente["contexto"]))
    adaptador = AdaptadorDiagnostico(None, None)
    prueba = next(p for p in contexto.corroboraciones if p.hallazgo.tipo == "inspeccion")
    candidato = AnalisisMantenimiento(
        observado=caso.observado, ruta="inspeccion", motivo="B1 registra vibración recurrente",
        referencias=(prueba.hallazgo.referencia,),
        propuesta=PropuestaOrden(equipo=caso.observado, tareas=("I-VIB",)),
    )
    if validar_diagnostico(caso, contexto, candidato, adaptador.catalogo) is not None or clasificar_diagnostico(
        caso.observado, contexto, Diagnostico(
            ruta=candidato.ruta, observado=candidato.observado, motivo=candidato.motivo,
            referencias=candidato.referencias, propuesta=candidato.propuesta,
        ),
    )[0] != "revisar":
        raise ValueError("El candidato de control debe pasar la verificación determinista")
    minimo = json.dumps({"observado": caso.observado, "nota": "Aviso sin mediciones"})
    datos_d = presentar(contexto, _cita_elegible)[0] if compacto else presentar_general(contexto, _cita_elegible)
    datos_e, _ = presentar(contexto, _cita_elegible, propuesta=candidato) if compacto else (
        adaptador._datos(contexto, propuesta=candidato.model_dump(mode="json")), ()
    )
    return (
        ("A", "Responde solo OK.", "Confirmación.", None, 8, 25),
        ("B", "Responde con estado OK.", "Confirmación.", SalidaMinima, 24, 35),
        ("C", DIAGNOSTICAR if compacto else _ANALIZAR, minimo, AnalisisMantenimiento, 320, 60),
        ("D", DIAGNOSTICAR_BREVE if breve else DIAGNOSTICAR if compacto else _ANALIZAR, datos_d,
         HipotesisBreve if breve else AnalisisMantenimiento, 112 if breve else 320, 60),
        ("E", REVISAR_BREVE if breve else REVISAR if compacto else _REVISAR, datos_e,
         JuicioBreve if breve else JuicioSemantico, 64 if breve else 112, 35),
    ), caso, contexto, adaptador


async def medir(motor, etapas, caso, contexto, adaptador, seleccion):
    cfg = motor.configuracion
    opciones = {"temperature": cfg.temperatura, "num_ctx": cfg.ventana, "num_thread": cfg.hilos, "num_gpu": cfg.gpu}
    async with httpx.AsyncClient(base_url=motor.url, timeout=8, trust_env=False, follow_redirects=False) as cliente:
        async with asyncio.timeout(8):
            verificado = await motor._verificar(cliente)
        base = {"model": cfg.referencia_ollama, "runner": cfg.runner, "stream": False,
                "truncate": False, "shift": False, "keep_alive": "10m"}
        if "thinking" in verificado["capacidades"]:
            base["think"] = cfg.razonamiento
        inicio = monotonic()
        async with asyncio.timeout(60):
            carga = await _json(cliente, "POST", "/api/chat", timeout=60, json=base | {
                "messages": [], "options": opciones,
            })
        if carga.get("model") != cfg.referencia_ollama or carga.get("remote_model") or carga.get("remote_host"):
            raise CorteEjecucion("modelo_incompatible")
        yield {"etapa": "carga", "segundos": round(monotonic() - inicio, 3), "manifiesto": cfg.digest,
               "huella_configuracion": cfg.huella}
        for etapa, instrucciones, datos, contrato, salida, plazo in etapas:
            if etapa not in seleccion:
                continue
            tarea = "revisor" if etapa == "E" else "diagnostico"
            ms_config, _, salida_config = cfg.cuotas.cuota(tarea, breve=contrato in (JuicioBreve, HipotesisBreve))
            plazo = min(plazo, ms_config / 1000)
            salida = min(salida, salida_config)
            fila = {"etapa": etapa, "estado": "ok", "limite_s": plazo}
            solicitud = base | {"messages": [{"role": "system", "content": instrucciones},
                                             {"role": "user", "content": datos}],
                                "options": opciones | {"num_predict": salida}}
            if contrato:
                solicitud["format"] = contrato.model_json_schema()
            inicio = monotonic()
            try:
                async with asyncio.timeout(plazo) as limite:
                    respuesta = await _json(cliente, "POST", "/api/chat", timeout=plazo, json=solicitud)
                if limite.expired() or monotonic() >= inicio + plazo:
                    raise TimeoutError
                if respuesta.get("model") != cfg.referencia_ollama or respuesta.get("remote_model") or respuesta.get("remote_host"):
                    raise CorteEjecucion("modelo_incompatible")
                for nombre in ("load_duration", "prompt_eval_count", "prompt_eval_duration", "eval_count",
                               "eval_duration", "total_duration", "done_reason"):
                    fila[nombre] = respuesta.get(nombre)
                if fila["eval_duration"] and fila["eval_count"] is not None:
                    fila["tokens_s_salida"] = round(fila["eval_count"] * 1e9 / fila["eval_duration"], 2)
                if fila["prompt_eval_duration"] and fila["prompt_eval_count"] is not None:
                    fila["tokens_s_entrada"] = round(fila["prompt_eval_count"] * 1e9 / fila["prompt_eval_duration"], 2)
                if contrato:
                    resultado = DiagnosticoOllama._interpretar(respuesta, contrato)
                    fila["json_valido"] = True
                    if etapa == "D" and contrato is HipotesisBreve:
                        fila.update(resultado=resultado.model_dump(mode="json"),
                                    cita_visible=resultado.usar_extracto and bool(json.loads(datos).get("extractos")))
                    elif etapa == "D":
                        fila["ruta"] = resultado.ruta
                        fila["control_determinista"] = validar_diagnostico(caso, contexto, resultado, adaptador.catalogo)
                    if etapa == "E":
                        fila["veredicto"] = resultado.veredicto
            except (TimeoutError, httpx.TimeoutException):
                fila["estado"] = "timeout"
            except httpx.HTTPStatusError as error:
                fila.update(estado="http", codigo_http=error.response.status_code)
            except (httpx.HTTPError, ValueError) as error:
                fila["estado"] = type(error).__name__
            except CorteEjecucion as error:
                fila["estado"] = error.motivo
            fila["segundos"] = round(monotonic() - inicio, 3)
            yield fila


async def ejecutar(args):
    cfg = cargar_configuracion(args.modelo_config)
    if args.hilos is not None:
        cfg = cfg.model_copy(update={"hilos": args.hilos})
    motor = DiagnosticoOllama(args.url, configuracion=cfg)
    etapas, caso, contexto, adaptador = preparar(args.contextos, args.compacto or args.breve, args.breve)
    with args.salida.open("x", encoding="utf-8") as archivo:
        async for fila in medir(motor, etapas, caso, contexto, adaptador, args.etapas):
            linea = json.dumps(fila, ensure_ascii=False)
            print(linea, flush=True)
            archivo.write(linea + "\n")
            archivo.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--contextos", type=Path, required=True)
    parser.add_argument("--salida", type=Path, required=True)
    parser.add_argument("--etapas", default="ABCDE", choices=("ABCDE", "AB", "CDE", "DE", "D", "E"))
    parser.add_argument("--modelo-config", default="historico")
    parser.add_argument("--hilos", type=int, choices=(1, 2))
    parser.add_argument("--compacto", action="store_true")
    parser.add_argument("--breve", action="store_true")
    asyncio.run(ejecutar(parser.parse_args()))


if __name__ == "__main__":
    main()
