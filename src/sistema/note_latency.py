"""Marcas UTC correlacionables y duraciones monotónicas de la nota."""

import json
import logging
from contextlib import contextmanager
from datetime import datetime, timezone
from time import monotonic

from sistema.auditoria import estado_error, identidad_auditoria, registrar_paso

logger = logging.getLogger(__name__)
_CAMPOS_AUDITORIA = (
    "nota_id", "orden_id", "correlation_id", "evento_id", "mensaje_id", "notas_relacionadas", "reintento",
    "modelo", "revision_modelo", "version_runtime", "tokens_entrada_reales", "tokens_salida_reales",
    "total_duration_ns", "load_duration_ns", "prompt_eval_duration_ns", "eval_duration_ns",
)


def marca():
    return monotonic(), datetime.now(timezone.utc).isoformat()


def registrar(nota_id, etapa, *, inicio=None, fin=None, resultado="ok", clase="medicion", **correlacion):
    reloj, utc = fin if fin is not None else marca()
    identidad = identidad_auditoria(nota_id) | correlacion
    estado = "ok" if resultado in ("ok", "sin_cambios") else estado_error(resultado)
    registro = {"etapa": etapa, "ts_utc": utc, "resultado": resultado, "estado": estado}
    if inicio is not None:
        registro["inicio_utc"] = inicio[1]
        registro["duracion_ms"] = round((reloj - inicio[0]) * 1000, 2)
    try:
        logger.info("latencia_nota %s", json.dumps(registro | identidad, ensure_ascii=True))
    except (TypeError, ValueError):
        logger.warning("Metadatos de latencia no serializables")
    registrar_paso(etapa=etapa, ts_utc=utc, clase=clase, resultado=resultado, estado=estado,
                   duracion_ms=registro.get("duracion_ms"),
                   **{clave: identidad[clave] for clave in _CAMPOS_AUDITORIA if clave in identidad})


@contextmanager
def medir(nota_id, etapa, *, clase="medicion", **identidad):
    if nota_id is None:
        yield
        return
    inicio = marca()
    resultado = "ok"
    try:
        yield
    except Exception as error:
        resultado = type(error).__name__
        raise
    finally:
        registrar(nota_id, etapa, inicio=inicio, resultado=resultado, clase=clase, **identidad)
