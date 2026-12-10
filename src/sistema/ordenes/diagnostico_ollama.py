"""Inferencia estructurada de solo lectura para diagnóstico y reviewer local."""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from functools import partial
from hashlib import file_digest, sha256
from math import ceil
from pathlib import Path
from time import monotonic

import httpx

from sistema.auditoria import estado_error, registrar_paso
from sistema.context_builder import _SENSIBLE, _estimar_tokens
from sistema.execution_budget import CorteEjecucion
from sistema.ordenes.configuracion_modelo import CONTROL_HISTORICO, ConfiguracionModeloLocal, normalizar_endpoint_ollama
from sistema.ordenes.diagnostico_modelos import (
    DecisionCompacta, ErrorInferencia, HipotesisBreve, JuicioBreve, RevisionCompacta, SeleccionCausal, TrazaInferencia,
)
from sistema.ordenes.persistencia import huella
from sistema.part_ollama import _conteo, _json, _objeto_sin_duplicados, metricas_ollama


logger = logging.getLogger(__name__)
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


@dataclass(frozen=True)
class IntegridadAlmacen:
    digest: str
    blobs_verificados: int
    manifiesto_por_digest: bool


def _leer_manifiesto(ruta: Path, raiz: Path, digest: str):
    if not ruta.resolve().is_relative_to(raiz) or not ruta.is_file():
        raise ValueError("manifiesto_inconsistente")
    with ruta.open("rb") as archivo:
        datos = archivo.read(262_145)
    if len(datos) > 262_144 or sha256(datos).hexdigest() != digest:
        raise ValueError("manifiesto_inconsistente")
    try:
        objeto = json.loads(datos, object_pairs_hook=_objeto_sin_duplicados)
    except (ValueError, RecursionError):
        raise ValueError("manifiesto_inconsistente") from None
    if (not isinstance(objeto, dict) or type(objeto.get("schemaVersion")) is not int or objeto["schemaVersion"] != 2
            or not isinstance(objeto.get("config"), dict) or not isinstance(objeto.get("layers"), list)):
        raise ValueError("manifiesto_inconsistente")
    return objeto


def verificar_almacen(configuracion: ConfiguracionModeloLocal, raiz: Path, *, pesos: str | None = None) -> IntegridadAlmacen:
    """Comprobar bytes del almacén de Ollama sin cargar el modelo."""
    raiz = raiz.resolve()
    fijado = raiz / "blobs" / configuracion.referencia_ollama
    partes = tuple(configuracion.modelo.split("/"))
    sufijo = (*(("library",) if len(partes) == 1 else ()), *partes, configuracion.etiqueta.rpartition(":")[2])
    etiquetas = (raiz / "manifests-v2" / "ollama.com" / Path(*sufijo),
                 raiz / "manifests" / "registry.ollama.ai" / Path(*sufijo),
                 raiz / "manifests" / "ollama.com" / Path(*sufijo))
    etiqueta = next((ruta for ruta in etiquetas if ruta.exists() or ruta.is_symlink()), None)
    por_digest = fijado.exists() or fijado.is_symlink()
    if pesos is not None and (not por_digest or etiqueta is None):
        raise ValueError("manifiesto_inconsistente")
    manifiesto = _leer_manifiesto(fijado if por_digest or etiqueta is None else etiqueta, raiz, configuracion.digest)
    if por_digest and etiqueta is not None:
        for alias in (etiquetas if pesos is not None else (etiqueta,)):
            if (alias.exists() or alias.is_symlink()) and alias.resolve() != fijado.resolve():
                _leer_manifiesto(alias, raiz, configuracion.digest)
    descriptores = (manifiesto["config"], *manifiesto["layers"])
    if any(not isinstance(d, dict) or not isinstance(d.get("digest"), str) or not _DIGEST.fullmatch(d["digest"])
           or type(d.get("size")) is not int or d["size"] <= 0 for d in descriptores):
        raise ValueError("manifiesto_inconsistente")
    capas = manifiesto["layers"]
    modelos = [c["digest"][7:] for c in capas if c.get("mediaType") == "application/vnd.ollama.image.model"]
    if len(modelos) != 1 or (pesos is not None and modelos != [pesos]):
        raise ValueError("manifiesto_inconsistente")
    proyectores = [c["digest"][7:] for c in capas if c.get("mediaType") == "application/vnd.ollama.image.projector"]
    if proyectores != ([configuracion.proyector] if configuracion.proyector else []):
        raise ValueError("proyector_incompatible")
    for descriptor in descriptores:
        digest = descriptor["digest"][7:]
        ruta = raiz / "blobs" / f"sha256-{digest}"
        if not ruta.resolve().is_relative_to(raiz) or not ruta.is_file() or ruta.stat().st_size != descriptor["size"]:
            raise ValueError("blob_inconsistente")
        with ruta.open("rb") as archivo:
            if file_digest(archivo, "sha256").hexdigest() != digest:
                raise ValueError("blob_inconsistente")
    return IntegridadAlmacen(configuracion.digest, len(descriptores), por_digest)


@dataclass(frozen=True, init=False)
class DiagnosticoOllama:
    url: str
    configuracion: ConfiguracionModeloLocal
    transporte: httpx.AsyncBaseTransport | None

    def __init__(self, url: str, *, configuracion: ConfiguracionModeloLocal = CONTROL_HISTORICO, transporte=None,
                 red_compose: bool = False):
        endpoint = url if red_compose and url == "http://ollama-llm:11434" else normalizar_endpoint_ollama(url)
        object.__setattr__(self, "url", endpoint)
        object.__setattr__(self, "configuracion", ConfiguracionModeloLocal.model_validate(configuracion))
        object.__setattr__(self, "transporte", transporte)

    def _cliente(self, restante):
        return httpx.AsyncClient(base_url=self.url, transport=self.transporte, timeout=restante,
                                 trust_env=False, follow_redirects=False)

    async def _verificar(self, cliente, *, capacidad_adicional=None, limite=None):
        cfg = self.configuracion
        leer = partial(_json, cliente, limite=limite)
        version = (await leer("GET", "/api/version")).get("version")
        if version != cfg.version_runtime:
            raise CorteEjecucion("modelo_incompatible")
        etiquetas = (await leer("GET", "/api/tags")).get("models")
        if not isinstance(etiquetas, list):
            raise CorteEjecucion("modelo_incompatible")
        digests = [m.get("digest") for m in etiquetas if isinstance(m, dict) and m.get("name") == cfg.etiqueta]
        if digests not in ([cfg.digest], [f"sha256:{cfg.digest}"]):
            raise CorteEjecucion("modelo_incompatible")
        try:
            datos = await leer("POST", "/api/show", json={"model": cfg.referencia_ollama, "runner": cfg.runner})
        except httpx.HTTPStatusError as error:
            if error.response.status_code in (400, 404):
                raise CorteEjecucion("modelo_incompatible") from None
            raise
        detalles, capacidades, info = (datos.get(campo) for campo in ("details", "capabilities", "model_info"))
        if (not isinstance(detalles, dict) or not isinstance(capacidades, list) or not isinstance(info, dict)
                or datos.get("remote_host") or datos.get("remote_model")
                or (detalles.get("format"), detalles.get("quantization_level"), detalles.get("runner"))
                != (cfg.formato, cfg.cuantizacion, cfg.runner) or any(c not in capacidades for c in cfg.capacidades)):
            raise CorteEjecucion("modelo_incompatible")
        arquitectura = info.get("general.architecture")
        contexto = info.get(f"{arquitectura}.context_length") if isinstance(arquitectura, str) else None
        if type(contexto) is not int or contexto < cfg.ventana:
            raise CorteEjecucion("modelo_incompatible")
        if capacidad_adicional and capacidad_adicional not in capacidades:
            raise CorteEjecucion("capacidad_incompatible")
        return {"modelo": cfg.referencia_ollama, "etiqueta": cfg.etiqueta, "digest": cfg.digest,
                "version": version, "runner": detalles["runner"], "formato": detalles["format"],
                "cuantizacion": detalles["quantization_level"],
                "capacidades": tuple(c for c in ("completion", "thinking", capacidad_adicional) if c and c in capacidades),
                "ventana_anunciada": contexto, "estado": "manifiesto_http", "huella_configuracion": cfg.huella}

    @staticmethod
    def _motivo_http(error):
        if isinstance(error, httpx.HTTPStatusError) and error.response.is_redirect:
            return "redireccion_inferencia_rechazada"
        return "inferencia_no_disponible"

    def verificar(self):
        async def consultar():
            restante = min(self.configuracion.cuotas.cuota(e)[0] for e in ("diagnostico", "correccion", "revisor")) / 1000
            async with asyncio.timeout(restante) as limite, self._cliente(restante) as cliente:
                identidad = await self._verificar(cliente)
            if limite.expired():
                raise TimeoutError
            return identidad

        try:
            return asyncio.run(consultar())
        except (TimeoutError, httpx.TimeoutException):
            raise CorteEjecucion("inferencia_timeout") from None
        except httpx.HTTPError as error:
            raise CorteEjecucion(self._motivo_http(error)) from None

    def precargar(self, *, timeout: float = 150) -> dict:
        """Carga el perfil fuera del presupuesto de inferencia de cada incidente."""
        cfg = self.configuracion

        async def cargar():
            async with asyncio.timeout(timeout), self._cliente(timeout) as cliente:
                await self._verificar(cliente)
                inicio = monotonic()
                salida = await _json(cliente, "POST", "/api/chat", json={
                    "model": cfg.referencia_ollama, "runner": cfg.runner, "messages": [], "stream": False,
                    "keep_alive": "30m",
                    "options": {"num_ctx": cfg.ventana, "num_thread": cfg.hilos, "num_gpu": 0},
                })
                if (salida.get("model") != cfg.referencia_ollama or salida.get("done") is not True
                        or salida.get("done_reason") != "load"):
                    raise CorteEjecucion("precarga_no_confirmada")
                residentes = (await _json(cliente, "GET", "/api/ps")).get("models")
                if (not isinstance(residentes, list) or len(residentes) != 1 or not isinstance(residentes[0], dict)
                        or residentes[0].get("digest") not in (cfg.digest, "sha256:" + cfg.digest)
                        or residentes[0].get("size_vram") != 0):
                    raise CorteEjecucion("residencia_no_verificada")
                return {"carga_ms": round((monotonic() - inicio) * 1000), "digest": cfg.digest,
                        "residente_bytes": residentes[0].get("size"), "vram_bytes": residentes[0]["size_vram"]}

        try:
            return asyncio.run(cargar())
        except TimeoutError:
            raise CorteEjecucion("precarga_timeout") from None
        except httpx.HTTPError as error:
            raise CorteEjecucion(self._motivo_http(error)) from None

    def inferir(self, correlation_id, etapa, revision_prompt, instrucciones, datos, contrato, plazo):
        inicio = monotonic()
        cfg = self.configuracion
        ms, entrada, salida = cfg.cuotas.cuota(etapa, breve=contrato in (HipotesisBreve, JuicioBreve))
        compacto = contrato in (DecisionCompacta, RevisionCompacta) or issubclass(contrato, SeleccionCausal)
        if compacto:
            entrada, salida = min(entrada, 400), min(salida, 8)
        plazo = min(plazo, inicio + ms / 1000)
        esquema = contrato.model_json_schema()
        if compacto:
            esquema.pop("title", None)
        mensajes = [{"role": "system", "content": instrucciones}, {"role": "user", "content": datos}]
        forma = json.dumps({"system": instrucciones, "format": esquema}, ensure_ascii=False, sort_keys=True)
        estimados = _estimar_tokens(forma) + _estimar_tokens(datos) + 32
        traza = TrazaInferencia(etapa=etapa, modelo=cfg.etiqueta, version=cfg.version_runtime, artefacto=cfg.digest,
                                prompt=revision_prompt, huella_prompt=sha256(forma.encode()).hexdigest(),
                                tokens_estimados=estimados, huella_esquema=huella(esquema),
                                huella_configuracion=cfg.huella, runtime=cfg.runtime, cuantizacion=cfg.cuantizacion,
                                limite_ms=max(0, ceil((plazo - inicio) * 1000)), limite_entrada=entrada, limite_salida=salida)
        verificado = None
        huella_solicitud = None
        inicio_validacion = None

        async def consultar():
            nonlocal verificado, huella_solicitud
            restante = plazo - monotonic()
            if restante <= 0:
                raise TimeoutError
            async with asyncio.timeout(restante) as limite, self._cliente(restante) as cliente:
                verificado = await self._verificar(cliente)
                if monotonic() >= plazo:
                    raise TimeoutError
                opciones_razonamiento = {"think": cfg.razonamiento} if "thinking" in verificado["capacidades"] else {}
                solicitud = {
                    "model": cfg.referencia_ollama, "runner": cfg.runner, "messages": mensajes, "format": esquema,
                    "stream": False, "keep_alive": "30m", "truncate": False, "shift": False, **opciones_razonamiento,
                    "options": {"temperature": cfg.temperatura, "num_ctx": cfg.ventana, "num_predict": salida,
                                "num_thread": cfg.hilos, "num_gpu": cfg.gpu},
                }
                huella_solicitud = huella(solicitud)
                respuesta = await _json(cliente, "POST", "/api/chat", json=solicitud)
            if limite.expired():
                raise TimeoutError
            return respuesta

        motivo = "ok"
        try:
            if estimados > entrada:
                raise CorteEjecucion("tokens_contexto_agotados")
            respuesta = asyncio.run(consultar())
            inicio_validacion = monotonic()
            traza = traza.model_copy(update={
                "entrada_real": _conteo(respuesta.get("prompt_eval_count")),
                "salida_real": _conteo(respuesta.get("eval_count")),
                "metricas_ollama_ns": metricas_ollama(respuesta),
            })
            if monotonic() >= plazo:
                raise TimeoutError
            if respuesta.get("model") != cfg.referencia_ollama or respuesta.get("remote_host") or respuesta.get("remote_model"):
                raise CorteEjecucion("modelo_incompatible")
            if compacto and (not traza.entrada_real or not traza.salida_real):
                raise CorteEjecucion("consumo_no_verificable")
            if (traza.entrada_real or 0) > entrada or (traza.salida_real or 0) > salida:
                raise CorteEjecucion("tokens_contexto_agotados")
            resultado = self._interpretar(respuesta, contrato)
            if _SENSIBLE.search(resultado.model_dump_json()):
                raise CorteEjecucion("salida_invalida")
            if monotonic() >= plazo:
                raise TimeoutError
        except (TimeoutError, httpx.TimeoutException):
            motivo = "inferencia_timeout"
        except httpx.HTTPError as error:
            motivo = self._motivo_http(error)
        except CorteEjecucion as error:
            motivo = error.motivo
        fin = monotonic()
        traza = traza.model_copy(update={
            "duracion_ms": ceil(max(0, fin - inicio) * 1000), "resultado": motivo,
            "huella_solicitud": huella_solicitud,
            "validacion_ms": ceil(max(0, fin - inicio_validacion) * 1000) if inicio_validacion is not None else None,
            "estado_verificacion": "manifiesto_http" if verificado else "sin_verificar",
            "modelo_verificado": verificado["modelo"] if verificado else None,
        })
        logger.info("inferencia correlation_id=%s traza=%s", correlation_id, traza.model_dump_json())
        registrar_paso(correlation_id=correlation_id, etapa=traza.etapa, clase="inferencia", resultado=motivo,
                       estado="ok" if motivo == "ok" else estado_error(motivo), duracion_ms=traza.duracion_ms,
                       modelo=traza.modelo, revision_modelo=traza.artefacto, version_runtime=traza.version,
                       tokens_entrada_reales=traza.entrada_real, tokens_salida_reales=traza.salida_real,
                       **{campo + "_ns": valor for campo, valor in traza.metricas_ollama_ns.items()})
        if motivo != "ok":
            raise ErrorInferencia(motivo, traza)
        return resultado, traza

    @staticmethod
    def _interpretar(respuesta, contrato):
        mensaje = respuesta.get("message")
        if (respuesta.get("done") is not True or respuesta.get("done_reason") != "stop"
                or not isinstance(mensaje, dict) or mensaje.get("role") != "assistant"
                or set(mensaje) - {"role", "content", "thinking", "tool_calls"}
                or mensaje.get("thinking") or mensaje.get("tool_calls")
                or not isinstance(contenido := mensaje.get("content"), str)):
            raise CorteEjecucion("salida_invalida")
        try:
            json.loads(contenido, object_pairs_hook=_objeto_sin_duplicados)
            return contrato.model_validate_json(contenido, strict=True)
        except (ValueError, RecursionError):
            raise CorteEjecucion("salida_invalida") from None
