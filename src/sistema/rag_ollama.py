"""Embeddings experimentales y locales de BGE-M3 mediante Ollama."""

import asyncio
import json
import logging
import os
import re
from hashlib import file_digest, sha256
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from sistema.rag_embeddings import ErrorEmbedding, ModeloEmbedding, TiempoEmbeddingAgotado

logger = logging.getLogger(__name__)
MODELO = "bge-m3:latest"
DIMENSIONES = 1024
CONTEXTO = 8192
OPCIONES = {"num_ctx": CONTEXTO, "num_thread": 1, "num_gpu": 0}
_DIGEST = re.compile(r"[0-9a-f]{64}")
_LIMITE_MANIFIESTO = 262_144


def _referencia(digest: str) -> str:
    if not _DIGEST.fullmatch(digest):
        raise ErrorEmbedding("Configura el digest SHA-256 de BGE-M3 instalado")
    return f"sha256-{digest}:latest"


def verificar_almacen_bge(raiz: Path, digest: str) -> int:
    """Coteja el manifiesto nombrado por digest y todos sus blobs antes de usar Ollama."""
    digest = digest.removeprefix("sha256:")
    referencia = _referencia(digest)
    raiz = raiz.resolve()
    biblioteca = raiz / "manifests" / "registry.ollama.ai" / "library"
    for etiqueta in (MODELO, referencia):
        ruta = biblioteca.joinpath(*etiqueta.split(":")).resolve()
        if not ruta.is_relative_to(raiz):
            raise ErrorEmbedding("Manifiesto de BGE-M3 fuera del almacén")
        with ruta.open("rb") as archivo:
            datos = archivo.read(_LIMITE_MANIFIESTO + 1)
        if len(datos) > _LIMITE_MANIFIESTO or sha256(datos).hexdigest() != digest:
            raise ErrorEmbedding("Manifiesto de BGE-M3 incompatible con el digest")
    try:
        manifiesto = json.loads(datos)
        if manifiesto["schemaVersion"] != 2:
            raise ValueError
        capas = manifiesto["layers"]
        tipos = [c["mediaType"] for c in capas]
        if tipos.count("application/vnd.ollama.image.model") != 1 or "application/vnd.ollama.image.projector" in tipos:
            raise ValueError
        blobs = [manifiesto["config"], *capas]
        for descriptor in blobs:
            prefijo, _, sha = descriptor["digest"].partition(":")
            tamano = descriptor["size"]
            if prefijo != "sha256" or not _DIGEST.fullmatch(sha) or type(tamano) is not int or tamano <= 0:
                raise ValueError
            ruta = (raiz / "blobs" / f"sha256-{sha}").resolve()
            if not ruta.is_relative_to(raiz) or ruta.stat().st_size != tamano:
                raise ValueError
            with ruta.open("rb") as archivo:
                if file_digest(archivo, "sha256").hexdigest() != sha:
                    raise ValueError
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
        raise ErrorEmbedding("El contenido del almacén de BGE-M3 no coincide con el manifiesto") from None
    return len(blobs)


def _url_local(url: str) -> str:
    try:
        partes = urlsplit(url)
        host = partes.hostname or ""
        puerto = partes.port
    except ValueError:
        raise ErrorEmbedding("Endpoint Ollama inválido") from None
    try:
        direccion = ip_address(host)
        local = direccion.is_loopback or direccion.is_private
    except ValueError:
        local = bool(re.fullmatch(r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?", host))
    if (partes.scheme != "http" or not local or puerto == 0 or partes.username is not None
            or partes.path not in ("", "/") or partes.query or partes.fragment):
        raise ErrorEmbedding("Ollama requiere un endpoint HTTP local sin credenciales")
    return url.rstrip("/")


class EmbeddingOllama:
    """Proveedor de alcance de prueba con artefacto fijado por digest."""

    max_tokens = CONTEXTO
    valida_limite_en_motor = True

    def __init__(self, url: str, digest: str, *, transporte: httpx.AsyncBaseTransport | None = None):
        self._url = _url_local(url)
        self._digest = digest.removeprefix("sha256:")
        self._referencia = _referencia(self._digest)
        self._transporte = transporte
        self._modelo = asyncio.run(self._identificar())

    @classmethod
    def desde_entorno(cls) -> "EmbeddingOllama":
        return cls(os.getenv("PIA3_OLLAMA_URL", "http://ollama:11434"),
                   os.getenv("PIA3_OLLAMA_BGE_M3_DIGEST", ""))

    @property
    def modelo(self) -> ModeloEmbedding:
        return self._modelo

    def contar_tokens(self, texto: str) -> None:
        """Ollama valida cada entrada con el tokenizer del modelo y truncate=false."""
        return None

    def documentos(self, textos, *, timeout_s):
        return asyncio.run(self._generar(textos, timeout_s))

    def consultas(self, textos, *, timeout_s):
        return self.documentos(textos, timeout_s=timeout_s)

    def _cliente(self):
        # _identificar y _generar limitan todas las solicitudes con asyncio.timeout.
        return httpx.AsyncClient(base_url=self._url, trust_env=False, follow_redirects=False,  # nosec B113
                                 transport=self._transporte, timeout=None)

    async def _verificar_digest(self, cliente):
        datos = await _json(cliente, "GET", "/api/tags")
        modelos = datos.get("models")
        if not isinstance(modelos, list):
            raise ErrorEmbedding("Ollama no informó el digest de BGE-M3")
        for nombre in (MODELO, self._referencia):
            digests = [m.get("digest") for m in modelos if isinstance(m, dict) and m.get("name") == nombre]
            if digests not in ([self._digest], [f"sha256:{self._digest}"]):
                raise ErrorEmbedding("El digest local de BGE-M3 difiere del digest fijado")

    async def _identificar(self):
        try:
            async with asyncio.timeout(5), self._cliente() as cliente:
                await self._verificar_digest(cliente)
                version = (await _json(cliente, "GET", "/api/version")).get("version")
                datos = await _json(cliente, "POST", "/api/show", json={"model": self._referencia})
                await self._verificar_digest(cliente)
        except (TimeoutError, httpx.TimeoutException):
            raise TiempoEmbeddingAgotado("Ollama excedió el plazo de identificación") from None

        info, detalles = datos.get("model_info"), datos.get("details")
        if not isinstance(info, dict) or not isinstance(detalles, dict):
            raise ErrorEmbedding("Metadatos de BGE-M3 inválidos")
        arquitectura = info.get("general.architecture")
        dimension = info.get(f"{arquitectura}.embedding_length")
        contexto = info.get(f"{arquitectura}.context_length")
        formato, cuantizacion = detalles.get("format"), detalles.get("quantization_level")
        parametros = detalles.get("parameter_size")
        capacidades = datos.get("capabilities")
        if (datos.get("remote_host") or datos.get("remote_model")
                or (arquitectura, formato, cuantizacion) != ("bert", "gguf", "F16")
                or not all(isinstance(v, str) and v.strip() for v in (parametros, version))
                or capacidades is not None and (not isinstance(capacidades, list) or "embedding" not in capacidades)
                or type(dimension) is not int or dimension != DIMENSIONES
                or type(contexto) is not int or contexto < CONTEXTO):
            raise ErrorEmbedding("Configuración de BGE-M3 incompatible con el espacio esperado")
        return ModeloEmbedding(
            nombre=MODELO, revision=f"sha256:{self._digest}", dimensiones=DIMENSIONES, ambito="prueba",
            configuracion={
                "proveedor": "BAAI", "motor": "Ollama", "ollama_version": version,
                "arquitectura": arquitectura, "formato": formato, "cuantizacion": cuantizacion,
                "parametros": parametros, "contexto_artefacto": contexto, "opciones": OPCIONES.copy(),
                "truncar": False, "prefijo_documentos": "", "prefijo_consultas": "",
                "normalizacion": "salida_del_motor",
            },
        )

    async def _generar(self, textos, timeout_s):
        try:
            async with asyncio.timeout(timeout_s), self._cliente() as cliente:
                await self._verificar_digest(cliente)
                version = (await _json(cliente, "GET", "/api/version")).get("version")
                if version != self.modelo.configuracion["ollama_version"]:
                    raise ErrorEmbedding("La versión de Ollama cambió durante el uso del espacio")
                datos = await _json(cliente, "POST", "/api/embed", json={
                    "model": self._referencia, "input": list(textos), "truncate": False,
                    "keep_alive": "10m", "options": OPCIONES,
                })
                await self._verificar_digest(cliente)
        except (TimeoutError, httpx.TimeoutException):
            raise TiempoEmbeddingAgotado("Ollama excedió el plazo de embeddings") from None
        if (datos.get("model") != self._referencia or datos.get("remote_host") or datos.get("remote_model")
                or not isinstance(datos.get("embeddings"), list)):
            raise ErrorEmbedding("Respuesta de embeddings de Ollama incompatible")
        for campo in ("prompt_eval_count", "total_duration", "load_duration"):
            if campo in datos and (type(datos[campo]) is not int or datos[campo] < 0):
                raise ErrorEmbedding("Telemetría de Ollama inválida")
        logger.info("Embeddings Ollama | entradas=%d tokens_motor=%s duración_ns=%s carga_ns=%s",
                    len(textos), datos.get("prompt_eval_count"), datos.get("total_duration"), datos.get("load_duration"))
        return datos["embeddings"]


async def _json(cliente, metodo, ruta, **opciones):
    try:
        respuesta = await cliente.request(metodo, ruta, **opciones)
        respuesta.raise_for_status()
        datos = respuesta.json()
    except httpx.TimeoutException:
        raise
    except (httpx.HTTPError, ValueError):
        raise ErrorEmbedding(f"Ollama rechazó o no completó {ruta}") from None
    if not isinstance(datos, dict):
        raise ErrorEmbedding(f"Respuesta Ollama inválida en {ruta}")
    return datos
