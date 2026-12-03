"""Inferencia estructurada de solo lectura para el laboratorio E2-06."""

import asyncio
import json
import logging
from hashlib import sha256
from math import ceil
from time import monotonic
from urllib.parse import urlsplit

import httpx

from sistema.context_builder import _SENSIBLE, _estimar_tokens
from sistema.execution_budget import CorteEjecucion
from sistema.ordenes.diagnostico_modelos import ErrorInferencia, HipotesisBreve, JuicioBreve, PresupuestoInferencia, TrazaInferencia
from sistema.part_ollama import DIGEST, MODELO, VERSION, _conteo, _json, _objeto_sin_duplicados, verificar_modelo
from sistema.rag_ollama import _url_local


logger = logging.getLogger(__name__)
VENTANA = 8192


class DiagnosticoOllama:
    def __init__(self, url, *, transporte=None):
        self.url = _url_local(url)
        if urlsplit(self.url).hostname not in {"127.0.0.1", "::1"}:
            raise ValueError("El laboratorio requiere Ollama en loopback")
        self.transporte = transporte

    def inferir(self, correlation_id, etapa, revision_prompt, instrucciones, datos, contrato, plazo):
        inicio = monotonic()
        limite = PresupuestoInferencia()
        salida = limite.salida_revisor if etapa == "revisor" else limite.salida_diagnostico
        salida = {HipotesisBreve: 112, JuicioBreve: 64}.get(contrato, salida)
        esquema = contrato.model_json_schema()
        mensajes = [{"role": "system", "content": instrucciones}, {"role": "user", "content": datos}]
        forma = json.dumps({"system": instrucciones, "format": esquema}, ensure_ascii=False, sort_keys=True)
        estimados = _estimar_tokens(forma) + _estimar_tokens(datos) + 32
        huella = sha256(forma.encode()).hexdigest()
        traza = TrazaInferencia(etapa=etapa, modelo=MODELO, version=VERSION, artefacto=DIGEST,
                                prompt=revision_prompt, huella_prompt=huella, tokens_estimados=estimados)
        motivo = "ok"
        try:
            if estimados > min(limite.entrada_por_llamada, VENTANA - salida):
                raise CorteEjecucion("tokens_contexto_agotados")
            restante = plazo - monotonic()
            if restante <= 0:
                raise TimeoutError
            respuesta = asyncio.run(self._chat(mensajes, esquema, salida, restante))
            traza = traza.model_copy(update={
                "entrada_real": _conteo(respuesta.get("prompt_eval_count")),
                "salida_real": _conteo(respuesta.get("eval_count")),
            })
            if monotonic() >= plazo:
                raise TimeoutError
            if respuesta.get("model") != MODELO:
                raise CorteEjecucion("modelo_incompatible")
            if ((traza.entrada_real or 0) > limite.entrada_por_llamada or (traza.salida_real or 0) > salida
                    or (traza.entrada_real or 0) + (traza.salida_real or 0) > VENTANA):
                raise CorteEjecucion("tokens_contexto_agotados")
            resultado = self._interpretar(respuesta, contrato)
            if _SENSIBLE.search(resultado.model_dump_json()):
                raise CorteEjecucion("salida_invalida")
            if monotonic() >= plazo:
                raise TimeoutError
        except (TimeoutError, httpx.TimeoutException):
            motivo = "inferencia_timeout"
        except httpx.HTTPError:
            motivo = "inferencia_no_disponible"
        except CorteEjecucion as error:
            motivo = error.motivo
        traza = traza.model_copy(update={"duracion_ms": ceil(max(0, monotonic() - inicio) * 1000)})
        logger.info("inferencia correlation_id=%s etapa=%s modelo=%s version=%s prompt=%s huella=%s "
                    "estimados=%d entrada=%s salida=%s duracion_ms=%d resultado=%s",
                    correlation_id, etapa, MODELO, VERSION, revision_prompt, huella, estimados,
                    traza.entrada_real, traza.salida_real, traza.duracion_ms, motivo)
        if motivo != "ok":
            raise ErrorInferencia(motivo, traza)
        return resultado, traza

    async def _chat(self, mensajes, esquema, salida, restante):
        async with asyncio.timeout(restante) as limite, httpx.AsyncClient(
            base_url=self.url, transport=self.transporte, timeout=restante, trust_env=False, follow_redirects=False,
        ) as cliente:
            await verificar_modelo(cliente)
            respuesta = await _json(cliente, "POST", "/api/chat", json={
                "model": MODELO, "runner": "llamacpp", "messages": mensajes, "format": esquema,
                "stream": False, "think": False, "truncate": False, "shift": False,
                "options": {"temperature": 0, "num_ctx": VENTANA, "num_predict": salida,
                            "num_thread": 1, "num_gpu": 0},
            })
        if limite.expired():
            raise TimeoutError
        return respuesta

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
