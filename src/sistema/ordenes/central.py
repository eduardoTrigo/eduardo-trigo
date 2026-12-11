"""API local de la Central de órdenes."""

import argparse
import os
import re
from getpass import getpass
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from functools import partial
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

from sistema.auditoria import diario_desde_entorno
from sistema.ordenes.acreditacion import AporteInspeccion
from sistema.ordenes.checkpoint import RepositorioCheckpoints, SolicitudRecuperacion
from sistema.ordenes.certificacion import RegistroComercial
from sistema.ordenes.cierre_ingreso import InboxCierres
from sistema.ordenes.estados import Autoridad, TransicionInvalida, rol_accion
from sistema.ordenes.modelos import ContratoOrden, Fuente, Identificador
from sistema.ordenes.planta_operativa import verificar_ivib_simulada
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, documento
from sistema.ordenes.recuperacion import recuperar_presupuesto
from sistema.ordenes.servicio import (
    VALIDACIONES_CIERRE, CoordinacionAcreditada, DecisionHumana, LiberacionVencida, ServicioOrdenes,
)
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres


_ID = TypeAdapter(Identificador)
_TOKEN = re.compile(r"[0-9a-f]{64}")
ROLES_INICIALES = ("planificador", "supervisor", "inspector")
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


def _detalle(checkpoints, orden_id, cierres=None):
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
    resultado = {"orden": documento(orden), "motivo": orden.motivo, "workflow": workflow}
    if workflow is not None and cursor.aportes_inspeccion:
        resultado["aportes_inspeccion"] = cursor.aportes_inspeccion
    if orden.revision_inspeccion is not None:
        resultado["revision_inspeccion"] = documento(orden.revision_inspeccion) | {
            "citas": orden.plan.citas if orden.plan is not None else (),
        }
        if (workflow is not None and cursor.nodo == "pendiente" and orden.ultima_transicion is not None
                and orden.ultima_transicion.comando.id in cursor.comandos_confirmados):
            contexto = (cursor.estado.get("contexto") or {}).get("diagnostico") or {}
            entrada = contexto.get("contexto", {}).get("entrada_actual", {})
            resultado["revision_inspeccion"]["evidencias"] = entrada.get("caso", {}).get("evidencias", ())
    if cierres is not None:
        ingresos = cierres.estados_orden(orden_id)
        for ingreso in ingresos:
            if ingreso["estado"] in ("espera_confirmacion", "requiere_nuevo_cierre"):
                detalle = cierres.detalle(ingreso["nota_id"])
                if detalle is not None:
                    ingreso["evidencia_por_verificar"] = documento(detalle)
        resultado["ingresos_cierre"] = ingresos
    return resultado


def crear_app(servicio: ServicioOrdenes, credenciales: tuple[Credencial, ...], *, checkpoints=None,
              utc=None, cierres=None):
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
        return _json(await run_in_threadpool(_detalle, checkpoints, _id(request.path_params["orden_id"]), cierres))

    async def acreditaciones(request):
        if autenticar(request).rol != "planificador":
            raise HTTPException(403, "Se requiere autoridad de planificación")
        filas = await run_in_threadpool(checkpoints.esperas_comerciales)
        return _json({"pendientes": [{"correlation_id": hilo, "trabajo_id": ident, "propuesta": propuesta}
                                     for hilo, ident, _, propuesta in filas]})

    async def leer_cuerpo(request, modelo):
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise HTTPException(415, "Se requiere application/json")
        cuerpo = bytearray()
        try:
            async for bloque in request.stream():
                if len(cuerpo) + len(bloque) > _MAX_CUERPO:
                    raise HTTPException(413, "Decisión demasiado grande")
                cuerpo.extend(bloque)
            return modelo.model_validate_json(cuerpo)
        except (ValidationError, ClientDisconnect):
            raise HTTPException(422, "Solicitud inválida") from None

    async def recuperar(request):
        autoridad = autenticar(request)
        if autoridad.rol != "planificador":
            raise HTTPException(403, "Se requiere autoridad de planificación")
        solicitud = await leer_cuerpo(request, SolicitudRecuperacion)
        cursor = await run_in_threadpool(recuperar_presupuesto, repo,
                                       _id(request.path_params["incidente"]), solicitud, autoridad, reloj=reloj)
        return _json({"correlation_id": cursor.correlation_id, "revision": cursor.revision, "nodo": cursor.nodo})

    async def aportar(request):
        autoridad = autenticar(request)
        aporte = await leer_cuerpo(request, AporteInspeccion)
        if autoridad.rol != ("inspector" if aporte.riesgo else "planificador"):
            raise HTTPException(403, "El rol no está autorizado para acreditar el hecho")
        await run_in_threadpool(servicio.aportar_inspeccion, _id(request.path_params["orden_id"]),
                                aporte, autoridad, reloj=reloj)
        return _json({"aporte": aporte.id})

    async def decidir(request):
        autoridad = autenticar(request)
        decision = await leer_cuerpo(request, DecisionHumana)
        if autoridad.rol != rol_accion(decision.accion):
            raise HTTPException(403, "El rol no está autorizado para la acción")
        resultado = await run_in_threadpool(confirmar, _id(request.path_params["orden_id"]), decision, autoridad)
        return _json(documento(resultado), 409 if resultado.bloqueo else 200)

    def confirmar(orden_id, decision, autoridad):
        if cierres is None or decision.accion not in (*VALIDACIONES_CIERRE, "certificar"):
            return servicio.decidir(orden_id, decision, autoridad, reloj=reloj)
        with cierres.corte():
            ingreso = cierres.preparado(decision.nota_id) if decision.nota_id else None
            if decision.nota_id and (ingreso is None or ingreso[2] == "identificador_en_conflicto"):
                raise ConflictoOrden("El ingreso del cierre requiere conciliación")
            resultado = servicio.decidir(orden_id, decision, autoridad, reloj=reloj, ingreso_cierre=ingreso)
        if decision.nota_id and resultado.bloqueo is None:
            cierres.confirmar_validacion(decision.nota_id)
        elif decision.nota_id and resultado.bloqueo == "cierre_propio_no_conciliado":
            detalle = ingreso[1].model_copy(update={"diferencias": resultado.diferencias_cierre})
            cierres.actualizar(decision.nota_id, "requiere_nuevo_cierre", detalle=detalle)
        return resultado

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
        Route("/api/acreditaciones", acreditaciones),
        Route("/api/incidentes/{incidente}/recuperacion", recuperar, methods=["POST"]),
        Route("/api/ordenes/{orden_id}", detalle),
        Route("/api/ordenes/{orden_id}/decisiones", decidir, methods=["POST"]),
        Route("/api/ordenes/{orden_id}/evidencias", aportar, methods=["POST"]),
    ], exception_handlers={HTTPException: error_http, ConflictoOrden: conflicto, TransicionInvalida: conflicto,
                           LiberacionVencida: vencida, OperationalError: no_disponible,
                           ErrorConexionPostgres: no_disponible, sqlite3.Error: no_disponible})


def credenciales_iniciales(identidades: dict[str, tuple[str, str]]) -> tuple[Credencial, ...]:
    ahora = datetime.now(timezone.utc)
    credenciales = []
    for rol in ROLES_INICIALES:
        actor, token = identidades[rol]
        if not isinstance(token, str) or not _TOKEN.fullmatch(token):
            raise ValueError("Formato de Bearer inválido")
        credenciales.append(Credencial(huella=sha256(token.encode()).hexdigest(), autoridad=Autoridad(
            actor_id=actor, rol=rol, acreditacion=Fuente(
                origen="identidad", referencia="Alta local de ensayo", revision="1",
                observada_en=ahora, vence_en=ahora + timedelta(days=1),
            ),
        )))
    if len({c.huella for c in credenciales}) != len(credenciales):
        raise ValueError("Cada rol requiere una credencial distinta")
    return tuple(credenciales)


def _inicializar_credenciales(ruta):
    if not sys.stdin.isatty():
        raise ValueError("La inicialización requiere una terminal interactiva")
    identidades = {}
    for rol in ROLES_INICIALES:
        actor = _ID.validate_python(input(f"Identificador del {rol} de ensayo: ").strip())
        token = getpass(f"Bearer de {actor} (64 caracteres hexadecimales): ")
        if not _TOKEN.fullmatch(token):
            raise ValueError("Formato de Bearer inválido")
        identidades[rol] = actor, token
    credenciales = credenciales_iniciales(identidades)
    with ruta.open("xb") as archivo:
        archivo.write(TypeAdapter(tuple[Credencial, ...]).dump_json(credenciales))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credenciales", required=True, type=Path)
    parser.add_argument("--inicializar-credenciales", action="store_true")
    parser.add_argument("--registros-comerciales", type=Path)
    parser.add_argument("--coordinaciones", type=Path)
    parser.add_argument("--sqlite-cierres", type=Path)
    parser.add_argument("--puerto", type=int, default=8183)
    parser.add_argument("--ivib-simulada", action="store_true", help="Habilita la revisión humana acotada en el simulador")
    opciones = parser.parse_args()
    if opciones.inicializar_credenciales:
        try:
            _inicializar_credenciales(opciones.credenciales)
        except (OSError, ValueError, EOFError):
            parser.error("Verifique los identificadores, los Bearer y que el destino sea nuevo")
        return
    if opciones.registros_comerciales and opciones.sqlite_cierres is None:
        parser.error("Para certificar se requiere la ruta del SQLite de ingreso de cierres")
    try:
        credenciales = TypeAdapter(tuple[Credencial, ...]).validate_json(opciones.credenciales.read_bytes())
        registros = TypeAdapter(tuple[RegistroComercial, ...]).validate_json(
            opciones.registros_comerciales.read_bytes(),
        ) if opciones.registros_comerciales else ()
        coordinaciones = TypeAdapter(tuple[CoordinacionAcreditada, ...]).validate_json(
            opciones.coordinaciones.read_bytes(),
        ) if opciones.coordinaciones else ()
        repo = RepositorioOrdenes(ConfiguracionPostgres.desde_entorno())
        cierres = InboxCierres(opciones.sqlite_cierres) if opciones.sqlite_cierres else None
        verificar_ivib = partial(verificar_ivib_simulada, os.getenv("PLANTA_API_URL", "http://sim:8100"))
        servicio = ServicioOrdenes(repo, registros_comerciales=registros,
                                   verificar_ivib_simulada=verificar_ivib if opciones.ivib_simulada else None,
                                   estado_ingreso=cierres.estado if cierres is not None else None,
                                   coordinaciones=coordinaciones)
        app = crear_app(servicio, credenciales, cierres=cierres)
    except (OSError, ValueError):
        parser.error("Verifique las credenciales, los registros comerciales y la configuración de persistencia")
    uvicorn.run(app, host="127.0.0.1", port=opciones.puerto, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    with diario_desde_entorno():
        main()
