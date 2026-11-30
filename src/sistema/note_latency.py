"""Marcas UTC correlacionables y duraciones monotónicas de la nota."""

import json
import logging
from contextlib import contextmanager
from datetime import datetime, timezone
from time import monotonic

logger = logging.getLogger(__name__)


def marca():
    return monotonic(), datetime.now(timezone.utc).isoformat()


def registrar(nota_id, etapa, *, inicio=None, fin=None, resultado="ok", **correlacion):
    reloj, utc = fin if fin is not None else marca()
    registro = {"nota_id": nota_id, "etapa": etapa, "ts_utc": utc, "resultado": resultado}
    if inicio is not None:
        registro["inicio_utc"] = inicio[1]
        registro["duracion_ms"] = round((reloj - inicio[0]) * 1000, 2)
    logger.info("latencia_nota %s", json.dumps(registro | correlacion, ensure_ascii=True))


@contextmanager
def medir(nota_id, etapa):
    if nota_id is None:
        yield
        return
    inicio = marca()
    resultado = "ok"
    try:
        yield
    except Exception:
        resultado = "error"
        raise
    finally:
        registrar(nota_id, etapa, inicio=inicio, resultado=resultado)
