"""Identidad del control Ollama y lectura estricta de objetos JSON."""

MODELO = "qwen3.5:2b"
VERSION = "0.40.19"
DIGEST = "0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a"
VENTANA_OPERATIVA = 4096


def objeto_sin_duplicados(pares):
    objeto = dict(pares)
    if len(objeto) != len(pares):
        raise ValueError("Claves JSON duplicadas")
    return objeto
