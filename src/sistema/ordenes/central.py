"""API local de la Central de órdenes."""

import argparse
import re
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Annotated

import uvicorn
from psycopg import OperationalError
from pydantic import Field, TypeAdapter, ValidationError, model_validator
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.routing import Route

from sistema.ordenes.checkpoint import RepositorioCheckpoints
from sistema.ordenes.estados import Autoridad, TransicionInvalida, rol_accion
from sistema.ordenes.modelos import ContratoOrden, Identificador
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, documento
from sistema.ordenes.servicio import DecisionHumana, LiberacionVencida, ServicioOrdenes
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres


_ID = TypeAdapter(Identificador)
_TOKEN = re.compile(r"[0-9a-f]{64}")
_PAGINA = 20
_MAX_CUERPO = 32 * 1024


class Credencial(ContratoOrden):
    huella: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    autoridad: Autoridad

    @model_validator(mode="after")
    def autoridad_humana(self):
        if self.autoridad.rol == "sistema" or self.autoridad.acreditacion.origen != "identidad":
            raise ValueError("La Central requiere una acreditación de identidad humana")
        return self


def _json(datos, estado=200, headers=None):
    return JSONResponse(datos, status_code=estado, headers={"Cache-Control": "no-store", **(headers or {})})


def _id(valor):
    try:
        return _ID.validate_python(valor)
    except ValidationError:
        raise HTTPException(422, "Identificador inválido") from None


def _resumen(orden):
    return {"identidad": documento(orden.identidad), "estado": orden.estado.value, "motivo": orden.motivo}


def _detalle(checkpoints, orden_id):
    orden, cursor = checkpoints.consultar_orden(orden_id)
    if orden is None:
        raise HTTPException(404, "Orden inexistente")
    workflow = None
    if cursor is not None and cursor.estado.get("orden_id") == orden_id:
        workflow = {"nodo": cursor.nodo, "espera": cursor.espera, "revision": cursor.revision,
                    "evidencias": [{"evento_id": r["evento_id"], "revision": r["revision"]}
                                   for r in cursor.estado.get("caso", {}).get("referencias", ())],
                    "comandos_confirmados": cursor.comandos_confirmados}
        for campo in ("motivo", "motivos_dominio", "diagnostico", "revision_agente"):
            workflow[campo] = cursor.estado.get(campo)
    return {"orden": documento(orden), "motivo": orden.motivo, "workflow": workflow}


def crear_app(servicio: ServicioOrdenes, credenciales: tuple[Credencial, ...], *, checkpoints=None, utc=None):
    reloj = utc or (lambda: datetime.now(timezone.utc))
    autoridades = {c.huella: c.autoridad for c in credenciales}
    if not autoridades or len(autoridades) != len(credenciales):
        raise ValueError("Se requieren credenciales con huellas únicas")
    repo = servicio.repositorio
    checkpoints = checkpoints if checkpoints is not None else RepositorioCheckpoints(repo)

    def autenticar(request):
        encabezados = request.headers.getlist("authorization")
        if len(encabezados) == 1:
            esquema, _, token = encabezados[0].partition(" ")
            if esquema.lower() == "bearer" and _TOKEN.fullmatch(token):
                autoridad = autoridades.get(sha256(token.encode()).hexdigest())
                if autoridad is not None and autoridad.vigente(reloj()):
                    return autoridad
        raise HTTPException(401, "Credencial requerida o inválida", headers={"WWW-Authenticate": "Bearer"})

    async def listar(request):
        autenticar(request)
        cursor = request.query_params.get("despues_de")
        ordenes = await run_in_threadpool(repo.listar, _id(cursor) if cursor is not None else "", limite=_PAGINA + 1)
        siguiente = ordenes[_PAGINA - 1].identidad.id if len(ordenes) > _PAGINA else None
        return _json({"ordenes": [_resumen(o) for o in ordenes[:_PAGINA]], "siguiente": siguiente})

    async def detalle(request):
        autenticar(request)
        return _json(await run_in_threadpool(_detalle, checkpoints, _id(request.path_params["orden_id"])))

    async def decidir(request):
        autoridad = autenticar(request)
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise HTTPException(415, "Se requiere application/json")
        cuerpo = bytearray()
        try:
            async for bloque in request.stream():
                if len(cuerpo) + len(bloque) > _MAX_CUERPO:
                    raise HTTPException(413, "Decisión demasiado grande")
                cuerpo.extend(bloque)
            decision = DecisionHumana.model_validate_json(cuerpo)
        except (ValidationError, ClientDisconnect):
            raise HTTPException(422, "Decisión inválida") from None
        if autoridad.rol != rol_accion(decision.accion):
            raise HTTPException(403, "El rol no está autorizado para la acción")
        resultado = await run_in_threadpool(servicio.decidir, _id(request.path_params["orden_id"]), decision,
                                           autoridad, reloj=reloj)
        return _json(documento(resultado), 409 if resultado.bloqueo else 200)

    async def error_http(_request, error):
        return _json({"error": error.detail}, error.status_code, error.headers)

    async def conflicto(_request, error):
        return _json({"error": str(error)}, 409)

    async def vencida(_request, _error):
        return _json({"error": "La liberación venció durante la decisión"}, 409)

    async def no_disponible(_request, _error):
        return _json({"error": "Persistencia temporalmente no disponible"}, 503)

    return Starlette(routes=[
        Route("/api/ordenes", listar),
        Route("/api/ordenes/{orden_id}", detalle),
        Route("/api/ordenes/{orden_id}/decisiones", decidir, methods=["POST"]),
    ], exception_handlers={HTTPException: error_http, ConflictoOrden: conflicto, TransicionInvalida: conflicto,
                           LiberacionVencida: vencida, OperationalError: no_disponible,
                           ErrorConexionPostgres: no_disponible})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credenciales", required=True, type=Path)
    parser.add_argument("--puerto", type=int, default=8183)
    opciones = parser.parse_args()
    try:
        credenciales = TypeAdapter(tuple[Credencial, ...]).validate_json(opciones.credenciales.read_bytes())
        app = crear_app(ServicioOrdenes(RepositorioOrdenes(ConfiguracionPostgres.desde_entorno())), credenciales)
    except (OSError, ValueError):
        parser.error("Verifique el archivo de credenciales y la configuración de PostgreSQL")
    uvicorn.run(app, host="127.0.0.1", port=opciones.puerto, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
