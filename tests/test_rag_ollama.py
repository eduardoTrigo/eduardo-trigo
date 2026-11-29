import json

import httpx
import pytest

from sistema.rag_embeddings import ErrorEmbedding, TiempoEmbeddingAgotado, generar_vectores
from sistema.rag_ollama import EmbeddingOllama


DIGEST = "a" * 64
MODELO = "bge-m3:latest"


def preparar(editar=lambda _: None, *, digest=DIGEST):
    solicitudes = []

    def atender(request):
        solicitudes.append(request)
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.30.0"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODELO, "digest": digest}]})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={
                "details": {"format": "gguf", "quantization_level": "F16", "parameter_size": "567M"},
                "model_info": {"general.architecture": "bert", "bert.context_length": 8192,
                               "bert.embedding_length": 1024, "general.parameter_count": 567000000},
            })
        cuerpo = {"model": MODELO, "embeddings": [[1.0] + [0.0] * 1023]}
        respuesta = editar(cuerpo)
        return respuesta if respuesta is not None else httpx.Response(200, json=cuerpo)

    return EmbeddingOllama("http://ollama:11434", DIGEST, transporte=httpx.MockTransport(atender)), solicitudes


def test_identidad_configuracion_y_embeddings_sin_truncar():
    proveedor, solicitudes = preparar()
    assert proveedor.modelo.ambito == "prueba"
    assert proveedor.modelo.revision == f"sha256:{DIGEST}"
    assert proveedor.modelo.dimensiones == 1024
    assert proveedor.modelo.configuracion["ollama_version"] == "0.30.0"
    for consulta in (False, True):
        assert len(generar_vectores(proveedor, proveedor.modelo, ["texto"], para_consultas=consulta)[0]) == 1024
    for request in (r for r in solicitudes if r.url.path == "/api/embed"):
        cuerpo = json.loads(request.content)
        assert cuerpo["input"] == ["texto"] and cuerpo["truncate"] is False
        assert cuerpo["options"] == {"num_ctx": 8192, "num_thread": 1, "num_gpu": 0}


def test_digest_efectivo_debe_coincidir():
    with pytest.raises(ErrorEmbedding, match="digest"):
        preparar(digest="b" * 64)


@pytest.mark.parametrize("cambio", [
    {"model": "otro:latest"},
    {"embeddings": []},
    {"embeddings": [[1.0]]},
    {"embeddings": [[0.0] * 1024]},
    {"embeddings": [[1e39] * 1024]},
    {"embeddings": [[True] * 1024]},
])
def test_rechaza_respuesta_incompatible(cambio):
    proveedor, _ = preparar(lambda datos: datos.update(cambio))
    with pytest.raises(ErrorEmbedding):
        generar_vectores(proveedor, proveedor.modelo, ["texto"])


@pytest.mark.parametrize(("respuesta", "error"), [
    (httpx.Response(400, json={"error": "input length exceeds maximum context length"}), ErrorEmbedding),
    (httpx.Response(200, content=b'{"model":"bge-m3:latest","embeddings":[[NaN]]}'), ErrorEmbedding),
    (httpx.Response(200, content=b'{"model":"bge-m3:latest","embeddings":[[Infinity]]}'), ErrorEmbedding),
    (httpx.Response(200, content=b"no-json"), ErrorEmbedding),
    (httpx.Response(307, headers={"location": "http://otro"}), ErrorEmbedding),
    (httpx.ConnectError("falló la conexión"), ErrorEmbedding),
    (httpx.ReadTimeout("falló el plazo"), TiempoEmbeddingAgotado),
])
def test_fallos_del_motor_son_controlados(respuesta, error):
    def fallar(datos):
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    proveedor, _ = preparar(fallar)
    with pytest.raises(error):
        generar_vectores(proveedor, proveedor.modelo, ["texto"])


def test_rechaza_endpoint_publico():
    with pytest.raises(ErrorEmbedding):
        EmbeddingOllama("https://example.com:11434", DIGEST)
