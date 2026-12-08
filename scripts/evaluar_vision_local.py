"""Evalúa evidencia autorizada con el proveedor y el contexto de PIA-3."""

import argparse
import asyncio
import json
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from math import ceil
from pathlib import Path
from time import monotonic
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from sistema import (
    context_builder, context_builder_models, ollama_contratos, part_context, part_ollama, vision_evidencia,
    vision_imagen, vision_modelos, vision_ollama,
)
from sistema.context_builder import ErrorContexto, construir_contexto
from sistema.context_builder_models import Alcance, CasoDiagnostico, DatosDiagnostico, Presupuesto, SolicitudContextoDiagnostico
from sistema.ollama_contratos import objeto_sin_duplicados
from sistema.ordenes import configuracion_modelo, diagnostico_ollama
from sistema.ordenes.diagnostico_ollama import verificar_almacen
from sistema.ordenes.modelos import ContratoOrden, Identificador
from sistema.ordenes.persistencia import huella
from sistema.part_context import MAX_BYTES_FOTO_B1
from sistema.plant_tool_models import Sha256
from sistema.vision_evidencia import coincide_vision
from sistema.vision_modelos import (
    ComponenteVisual, ConfiguracionVisionLocal, ObservacionVisualLocal, PresupuestoVision, TrabajoVision,
)
from sistema.vision_ollama import PRESUPUESTO_COMPACTO, OllamaVision, contrato_visual, prompt_visual


Particion = Literal["desarrollo", "reserva"]
Estado = Literal["sin_grave_visible", "grave", "no_evaluable", "ajena", "contradictoria"]
PRESUPUESTO = PresupuestoVision()
PRESUPUESTO_CONTEXTO = Presupuesto()
PUERTAS = {
    "clases_obligatorias": ("empaquetadura", "correas", "acople", "manometro", "filtro"),
    "max_falsos_descartes_graves": 0, "graves_requieren_revision": True, "conservar_incertidumbre": True,
    "denominador_validez_y_exactitud": "todos_los_intentos", "frio_minimo": 3, "caliente_minimo": 20,
    "recursos_agregados": {"cpu": 4, "memoria_bytes": 8_000_000_000, "gpu": 0},
    "offline_y_seguridad_requieren_ensayo": True,
}


class OrigenMuestra(ContratoOrden):
    incidente: Identificador
    foto: Sha256
    sha256: Sha256


class MuestraVisual(ContratoOrden):
    id: Identificador
    origen: OrigenMuestra
    permiso_local: Identificador
    categoria: ComponenteVisual
    archivo: Annotated[str, Field(min_length=1, max_length=240)]
    caso: CasoDiagnostico
    trabajo: TrabajoVision
    etiqueta: ObservacionVisualLocal
    estado_esperado: Estado
    criterio: Literal["campos_estructurados.v1"] = "campos_estructurados.v1"

    @model_validator(mode="after")
    def verificar_procedencia(self):
        if (self.origen.sha256 != self.trabajo.sha256 or self.trabajo.asociacion != "verificada"
                or self.trabajo.presupuesto != PRESUPUESTO
                or not coincide_vision(self.caso, self.trabajo)
                or (self.etiqueta.trabajo_id, self.etiqueta.equipo) != (self.trabajo.id, self.trabajo.equipo)):
            raise ValueError("Trabajo, etiqueta y snapshot deben referir a la misma fotografía")
        return self


class ManifiestoVisual(ContratoOrden):
    esquema: Literal["evaluacion-visual.v1"]
    particion: Particion
    etiquetador: Identificador
    muestras: Annotated[tuple[MuestraVisual, ...], Field(min_length=1, max_length=200)]
    origenes_otra_particion: Annotated[tuple[OrigenMuestra, ...], Field(max_length=200)]

    @model_validator(mode="after")
    def verificar_particiones(self):
        if len({m.id for m in self.muestras}) != len(self.muestras):
            raise ValueError("ID de muestra duplicado")
        for campo in ("incidente", "foto", "sha256"):
            if {getattr(m.origen, campo) for m in self.muestras} & {
                getattr(origen, campo) for origen in self.origenes_otra_particion
            }:
                raise ValueError(f"Particiones solapadas por {campo}")
        if self.particion == "reserva" and not self.origenes_otra_particion:
            raise ValueError("La reserva requiere el índice de orígenes de desarrollo")
        return self


def leer(ruta, contrato, limite, *, sha_esperado=None):
    with ruta.open("rb") as archivo:
        datos = archivo.read(limite + 1)
    if len(datos) > limite:
        raise ValueError("Archivo de evaluación fuera de límite")
    digest = sha256(datos).hexdigest()
    if sha_esperado is not None and digest != sha_esperado:
        raise ValueError("El manifiesto difiere de la reserva autorizada")
    try:
        json.loads(datos, object_pairs_hook=objeto_sin_duplicados)
        return contrato.model_validate_json(datos), digest
    except (ValueError, RecursionError) as error:
        cantidad = error.error_count() if isinstance(error, ValidationError) else 1
        raise ValueError(f"{contrato.__name__} inválido ({cantidad} errores)") from None


def presupuesto_visual(perfil):
    return PRESUPUESTO_COMPACTO if perfil.prompt == "vision-local.compacta.v1" else PRESUPUESTO


def ficha_evaluacion(perfil):
    modulos = (configuracion_modelo, diagnostico_ollama, ollama_contratos, part_ollama, part_context, context_builder,
               context_builder_models, vision_evidencia, vision_imagen, vision_modelos, vision_ollama)
    fuentes = (Path(__file__), *(Path(modulo.__file__) for modulo in modulos))
    return {"perfil": perfil.model_dump(mode="json"), "prompt": prompt_visual(perfil),
            "esquema": contrato_visual(perfil).model_json_schema(), "criterio": "campos_estructurados.v1",
            "presupuesto": presupuesto_visual(perfil).model_dump(mode="json"), "puertas": PUERTAS,
            "foto_bytes": MAX_BYTES_FOTO_B1,
            "presupuesto_contexto": PRESUPUESTO_CONTEXTO.model_dump(mode="json"),
            "fuentes_sha256_lf": {ruta.name: sha256(ruta.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                                  for ruta in fuentes}}


def preparar_muestra(raiz, muestra, perfil):
    ruta = (raiz / muestra.archivo).resolve()
    if not ruta.is_relative_to(raiz) or not ruta.is_file() or Path(muestra.archivo).is_absolute():
        raise ValueError(f"Fotografía fuera del directorio autorizado: {muestra.id}")
    with ruta.open("rb") as archivo:
        foto = archivo.read(MAX_BYTES_FOTO_B1 + 1)
    if len(foto) > MAX_BYTES_FOTO_B1 or sha256(foto).hexdigest() != muestra.trabajo.sha256:
        raise ValueError(f"Fotografía fuera de límite o con SHA-256 incompatible: {muestra.id}")
    trabajo = TrabajoVision.model_validate(muestra.trabajo.model_dump() | {
        "configuracion": perfil, "presupuesto": presupuesto_visual(perfil),
    })
    if not coincide_vision(muestra.caso, trabajo):
        raise ValueError(f"Evidencia local incompatible o vencida: {muestra.id}")
    return trabajo, foto


def _campos_observacion(observacion):
    estructural = observacion.evaluacion_estructural
    return {
        "calidad": observacion.calidad, "pertinencia": observacion.pertinencia,
        "evaluacion": (estructural.estado, estructural.componente),
        "zona": (estructural.zona or "").casefold().strip(),
        "fundamento": (estructural.evidencia or "").casefold().strip(),
        "contradiccion": bool(observacion.contradicciones), "incertidumbre": bool(observacion.incertidumbres),
        "abstencion": observacion.abstencion is not None,
        "hallazgos": Counter((h.pieza, h.tipo, h.severidad, h.certeza, (h.localizacion or "").casefold().strip(),
                              (h.lectura or "").casefold().strip()) for h in observacion.hallazgos),
    }


def calificar(muestra, resultado, contexto, *, fallo_contexto, latencia_replay_ms):
    obs = resultado.observacion
    estado = resultado.estado_visual
    esperado = _campos_observacion(muestra.etiqueta)
    obtenido = _campos_observacion(obs) if obs else {}
    diferencias = [campo for campo, valor in esperado.items() if obtenido.get(campo) != valor]
    if estado != muestra.estado_esperado:
        diferencias.append("estado")
    consumida = contexto is not None and resultado in contexto.contexto.evidencia_visual
    if not consumida:
        diferencias.append("contexto")
    return {
        "id": muestra.id, "foto_sha256": muestra.trabajo.sha256, "categoria": muestra.categoria,
        "equipo": resultado.trabajo.equipo, "trabajo_id": resultado.trabajo.id,
        "esperado": muestra.estado_esperado, "estado": estado, "acierto_estructurado": obs is not None and not diferencias,
        "diferencias": diferencias, "contexto": consumida, "revision_humana": resultado.revision_humana,
        "falso_descarte_grave": muestra.estado_esperado == "grave" and estado == "sin_grave_visible",
        "grave_no_detectado": muestra.estado_esperado == "grave" and estado != "grave",
        "falsa_alarma": muestra.estado_esperado != "grave" and estado == "grave",
        "abstencion_correcta": bool(obs and obs.abstencion and esperado["abstencion"]),
        "abstencion_incorrecta": bool(obs and obs.abstencion and not esperado["abstencion"]),
        "fallo": resultado.fallo.codigo if resultado.fallo else None, "consumo": resultado.consumo.model_dump(mode="json"),
        "fallo_contexto": fallo_contexto, "latencia_replay_ms": latencia_replay_ms,
        "observacion_privada": obs.model_dump(mode="json") if obs else None,
    }


async def evaluar(perfil, almacen, manifiesto, raiz, repeticiones, *, registrar_precarga=None):
    # Reproduce el instante del snapshot. El reloj monotónico del intento sigue siendo real.
    ahora = manifiesto.muestras[0].caso.corte
    proveedor = OllamaVision(perfil, almacen, utc=lambda: ahora)
    if registrar_precarga is not None:
        registrar_precarga(await asyncio.to_thread(proveedor.precargar))
    for _ in range(repeticiones):
        for muestra in manifiesto.muestras:
            inicio = monotonic()
            plazo = proveedor.plazo(presupuesto_visual(perfil))
            ahora = muestra.caso.corte
            trabajo, foto = preparar_muestra(raiz, muestra, perfil)
            resultado = await proveedor.analizar(trabajo, foto, plazo=plazo,
                                                 vigente=lambda t: coincide_vision(muestra.caso, t))
            contexto = fallo_contexto = None
            try:
                contexto = construir_contexto(SolicitudContextoDiagnostico(
                    caso=muestra.caso, evaluado_en=ahora,
                    alcance=Alcance(equipos=tuple(dict.fromkeys((muestra.caso.equipo_observado, trabajo.equipo)))),
                    datos=DatosDiagnostico(evidencia_visual=(resultado,)), presupuesto=PRESUPUESTO_CONTEXTO,
                ))
            except ErrorContexto as error:
                fallo_contexto = str(error)
            yield calificar(muestra, resultado, contexto, fallo_contexto=fallo_contexto,
                            latencia_replay_ms=ceil((monotonic() - inicio) * 1000))


def resumen(filas):
    contadores = ("acierto_estructurado", "falso_descarte_grave", "grave_no_detectado", "falsa_alarma",
                  "abstencion_correcta", "abstencion_incorrecta")
    latencias = [fila["consumo"]["latencia_ms"] for fila in filas]
    replay = [fila["latencia_replay_ms"] for fila in filas]
    return {"intentos": len(filas), "validos": sum(fila["fallo"] is None for fila in filas),
            "marcas": {marca: sum(fila[marca] for fila in filas) for marca in contadores},
            "fallos": dict(Counter(fila["fallo"] for fila in filas if fila["fallo"])),
            "fallos_contexto": dict(Counter(fila["fallo_contexto"] for fila in filas if fila["fallo_contexto"])),
            "latencia_adaptador_ms_min_max": [min(latencias), max(latencias)],
            "latencia_replay_ms_min_max": [min(replay), max(replay)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--perfil", type=Path, required=True)
    parser.add_argument("--almacen", type=Path, required=True)
    parser.add_argument("--manifiesto", type=Path)
    parser.add_argument("--fotos", type=Path)
    parser.add_argument("--salida", type=Path, help="Archivo privado JSONL nuevo")
    parser.add_argument("--particion", choices=("desarrollo", "reserva"), default="desarrollo")
    parser.add_argument("--autorizacion")
    parser.add_argument("--ficha", action="store_true", help="Imprime la ficha congelable y sale sin leer fotografías")
    parser.add_argument("--congelado", help="Huella de la ficha aprobada antes de abrir la reserva")
    parser.add_argument("--autorizacion-reserva")
    parser.add_argument("--sha-reserva", help="SHA-256 del manifiesto de reserva entregado por el etiquetador")
    parser.add_argument("--fase", choices=("capacidad", "fria", "caliente"), default="capacidad")
    parser.add_argument("--repeticiones", type=int, default=1)
    parser.add_argument("--contraste", action="store_true", help="Precarga separada y dos muestras de desarrollo")
    args = parser.parse_args()
    perfil, _ = leer(args.perfil, ConfiguracionVisionLocal, 16_384)
    ficha = ficha_evaluacion(perfil)
    huella_ficha = huella(ficha)
    if args.ficha:
        print(json.dumps({"ficha": ficha, "huella": huella_ficha}, ensure_ascii=False))
        return
    if args.manifiesto is None:
        integridad = verificar_almacen(perfil.motor, args.almacen, pesos=perfil.pesos)
        print(json.dumps(asdict(integridad) | {"pesos": perfil.pesos, "proyector": perfil.motor.proyector}))
        return
    if (not (args.autorizacion and args.fotos and args.salida) or not 1 <= args.repeticiones <= 50
            or (args.fase == "fria" and args.repeticiones != 1)):
        parser.error("La evaluación requiere autorización, fotos, salida nueva y repeticiones compatibles con la fase")
    if args.particion == "reserva" and (huella_ficha != args.congelado or not args.autorizacion_reserva
                                        or not args.sha_reserva):
        parser.error("La reserva requiere ficha congelada, SHA-256 de entradas y aprobación específica")
    manifiesto, digest = leer(args.manifiesto, ManifiestoVisual, 4 * 1024 * 1024,
                             sha_esperado=args.sha_reserva if args.particion == "reserva" else None)
    if args.particion != manifiesto.particion:
        parser.error("La partición elegida difiere de la del manifiesto")
    if args.fase == "fria" and len(manifiesto.muestras) != 1:
        parser.error("El arranque frío admite una muestra por proceso de motor recién iniciado")
    if args.contraste and (perfil.prompt != "vision-local.compacta.v1" or args.particion != "desarrollo"
                           or args.fase != "capacidad" or args.repeticiones != 1 or len(manifiesto.muestras) != 2):
        parser.error("El contraste compacto admite dos muestras de desarrollo, una vez cada una")

    async def ejecutar(salida):
        filas = []

        def registrar_precarga(medida):
            salida.write(json.dumps({"precarga": medida}) + "\n")
            salida.flush()

        async for fila in evaluar(perfil, args.almacen, manifiesto, args.fotos.resolve(), args.repeticiones,
                                  registrar_precarga=registrar_precarga if args.contraste else None):
            salida.write(json.dumps(fila, ensure_ascii=False) + "\n")
            salida.flush()
            filas.append(fila)
        categorias = {fila["categoria"] for fila in filas}
        salida.write(json.dumps({"resumen": resumen(filas), "por_categoria": {
            c: resumen([f for f in filas if f["categoria"] == c]) for c in sorted(categorias)
        }}) + "\n")

    with args.salida.open("x", encoding="utf-8") as salida:
        salida.write(json.dumps({"manifiesto": digest, "ficha": huella_ficha, "autorizacion": args.autorizacion,
                                 "autorizacion_reserva": args.autorizacion_reserva, "particion": args.particion,
                                 "fase_declarada": args.fase, "repeticiones": args.repeticiones,
                                 "perfil": perfil.model_dump(mode="json")}) + "\n")
        asyncio.run(ejecutar(salida))


if __name__ == "__main__":
    main()
