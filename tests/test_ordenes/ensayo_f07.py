"""Ensayos dirigidos con B1, muestras sintéticas y el worker operativo."""

import argparse
import json
import logging
import os
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
from planta_contrato import Calidad, LecturaSensor

from sistema.b1_event_store import AlmacenEventosB1
from sistema.b1_events import evento_de_sensor
from sistema.ordenes.checkpoint import RepositorioCheckpoints, VERSION_WORKFLOW
from sistema.ordenes.configuracion_modelo import CONTROL_COMPACTO
from sistema.ordenes.inbox import CapturaEscalado, InboxOrdenes
from sistema.ordenes.operativo import ejecutar
from sistema.ordenes.persistencia import RepositorioOrdenes, huella
from sistema.ordenes.workflow import id_orden
from sistema.part_extraction import convertir_presion
from sistema.plant_tool_http import LectorPlanta
from sistema.postgres import ConfiguracionPostgres, resolver_postgres_interno
from sistema.security_outbox import OutboxSeguridad
from sistema.sensor_detection import LimitesSensor, Serie, avanzar, evaluar
from sistema.sensor_store import AlmacenSensoresB1


DESTINO = "http://sim:8100"


def capturas_ensayo(planta, corte, escenario, *, manometro=2.04, id_ensayo=None, valores_filtro=(1.9, 2.04, 2.16)):
    filtro = escenario == "f07"
    tag, variable, valores = ("F-201B", "presion_diferencial", valores_filtro) if filtro else (
        "B-102", "presion_descarga", (132.0, 132.0, 132.0),
    )
    if escenario == "f09":
        tag, variable, valores = "B-101", "presion_succion", (0.82, 0.76, 0.70)
    elif escenario == "f10":
        tag, variable, valores = "B-102", "presion_descarga", (132.0, 132.0, 132.0)
    id_ensayo = id_ensayo or uuid4().hex
    sensor = next(s for s in planta["sensores"] if (s["tag"], s["variable"]) == (tag, variable))
    limites = LimitesSensor(sensor["unidad"], baja=sensor.get("alarma_baja"), alta=sensor.get("alarma_alta"),
                            disparo=sensor.get("disparo"), tipo_equipo="filtro" if filtro else "bomba")
    serie = Serie()
    for segundos, valor in zip(range(120, -1, -(120 // (len(valores) - 1))), valores, strict=True):
        muestra = LecturaSensor(tag=tag, variable=variable, ts=corte - timedelta(seconds=segundos),
                                valor=valor, unidad=limites.unidad, calidad=Calidad.buena)
        punto = evaluar(muestra, limites, "marcha", origen="ensayo-sintetico")
        resultado = avanzar(serie, punto, epoca=id_ensayo, clave=(tag, variable), huella=limites.huella)
        serie = resultado.serie
    episodio = resultado.apertura
    assert episodio is not None
    evidencia = [asdict(punto) | {"ts": punto.ts.isoformat()} for punto in episodio.evidencia]
    evento, detalle = evento_de_sensor({
        "id": f"B1-ENSAYO-{escenario.upper()}-{id_ensayo}", "equipo": tag, "variable": variable, "direccion": episodio.direccion,
        "inicio": episodio.inicio.isoformat(), "abierto": episodio.apertura.isoformat(), "huella_limites": limites.huella,
        "epoca": id_ensayo, "evidencia": json.dumps({"direccion": episodio.direccion, "evidencia": evidencia}),
    })
    if filtro and manometro is not None:
        detalle["contexto_parte"] = {
            "parte_id": "PARTE-ENSAYO", "nota_id": "NOTA-ENSAYO", "respuesta_id": "RESPUESTA-ENSAYO",
            "ts": (corte - timedelta(seconds=60)).isoformat(), "version": 1,
            "resultado_b1": "Escalado" if manometro >= limites.alta else "SinNovedad",
            "filas": [{"tag": tag, "variable": "presion_diferencial_local", "valor": manometro, "unidad": limites.unidad}],
        }
    if escenario == "f10":
        assert limites.baja < 115.0 < limites.alta
        equipo = next(e for e in planta["equipos"] if e["tag"] == tag)
        unidad_local = equipo["manometro_local"]["unidad"]
        valor_local = convertir_presion(115.0, limites.unidad, unidad_local)
        assert valor_local is not None
        detalle["contexto_parte"] = {
            "parte_id": "PARTE-ENSAYO", "nota_id": "NOTA-ENSAYO", "respuesta_id": "RESPUESTA-ENSAYO",
            "ts": (corte - timedelta(seconds=60)).isoformat(), "version": 1,
            "resultado_b1": "SinNovedad",
            "filas": [{"tag": tag, "variable": "presion_descarga_local",
                       "valor": valor_local, "unidad": unidad_local}],
        }
    cid = f"INC-ENSAYO-{escenario.upper()}-{id_ensayo}"
    return (
        CapturaEscalado(evento=evento, revision=0, correlation_id=cid),
        CapturaEscalado(evento=evento, revision=1, correlation_id=cid, evidencia={"detalle": detalle, "contexto": "registrado"}),
    )


def transporte_ensayo(planta, corte, *, caudal=2400.0, succion=0.78, escenario=None):
    valores = {"/api/historian/FT-401/caudal": caudal}
    valores.update({f"/api/historian/{tag}/presion_succion": succion for tag in ("B-101", "B-102", "B-103")})

    if escenario == "f09":
        # F09: series sintéticas cronológicas; no se afirma haber medido nivel TK-301.
        valores.update({"/api/historian/F-201A/presion_diferencial": (1.0, 1.0, 1.0),
                        "/api/historian/F-201B/presion_diferencial": (1.65, 1.9, 2.15),
                        "/api/historian/B-101/vibracion": (3.3, 4.5, 6.2),
                        "/api/historian/FT-401/caudal": (2150.0, 2050.0, 1950.0)})
    elif escenario == "f10":
        # Valores sintéticos dentro de los límites publicados, no lecturas nativas.
        for variable in ("presion_succion", "vibracion", "temperatura_aceite"):
            sensor = next(s for s in planta["sensores"] if (s["tag"], s["variable"]) == ("B-102", variable))
            baja, alta = sensor.get("alarma_baja"), sensor.get("alarma_alta")
            normal = ((baja + alta) / 2 if baja is not None and alta is not None else
                      baja + 1 if baja is not None else alta / 2 if alta is not None else None)
            assert normal is not None
            valores[f"/api/historian/B-102/{variable}"] = normal

    def responder(peticion):
        ruta = peticion.url.path
        if ruta == "/api/planta":
            return httpx.Response(200, json=planta)
        if ruta in valores:
            desde, hasta = (datetime.fromisoformat(peticion.url.params[k]) for k in ("desde", "hasta"))
            valor = valores[ruta]
            puntos = valor if isinstance(valor, tuple) else (valor,) * 3
            serie = [{"ts": ts.isoformat(), "valor": v}
                     for s, v in zip((120, 60, 0), puntos, strict=True)
                     if desde <= (ts := corte - timedelta(seconds=s)) <= hasta]
            return httpx.Response(200, json=serie)
        return httpx.Response(404)

    return httpx.MockTransport(responder)


def foto_durable(repo, cid):
    cp = RepositorioCheckpoints(repo).obtener(cid)
    orden = repo.obtener(id_orden(cid))
    if cp is None or cp.nodo != "pendiente" or orden is None or orden.estado.value != "PendienteAprobacion":
        raise RuntimeError(f"El ensayo no llegó a pendiente: {cp.nodo if cp else None}; "
                           f"{cp.estado.get('motivo') if cp else None}; "
                           f"{(cp.estado.get('diagnostico') or {}).get('motivo') if cp else None}")
    with repo.transaccion() as db:
        ordenes = db.execute("SELECT id FROM ordenes.orden WHERE correlation_id = %s", (cid,)).fetchall()
        revisiones = db.execute("SELECT revision, estado FROM ordenes.revision WHERE orden_id = %s ORDER BY revision",
                                (orden.identidad.id,)).fetchall()
        outbox = db.execute("""
            SELECT revision, payload->>'estado', estado FROM ordenes.outbox WHERE orden_id = %s ORDER BY revision
        """, (orden.identidad.id,)).fetchall()
    esperadas = [(0, "Borrador"), (1, "PendienteAprobacion")]
    assert ordenes == [(orden.identidad.id,)] and revisiones == esperadas
    assert [fila[:2] for fila in outbox] == esperadas
    ver = cp.estado["revision_agente"]
    return {"incidente": cid, "orden": orden.identidad.id, "estado": orden.estado.value,
            "revision": orden.identidad.revision, "checkpoint": cp.revision, "huella_checkpoint": huella(cp.estado),
            "revisiones": revisiones, "outbox": outbox, "tareas": orden.plan.tareas,
            "materiales": [r.model_dump(mode="json") for r in orden.plan.repuestos],
            "costo_usd": str(orden.costo_repuestos_usd.normalize()) if orden.costo_repuestos_usd is not None else None,
            "motivos": cp.estado["motivos_dominio"],
            "seleccion": cp.estado["diagnostico"]["traza"], "reviewer": ver}


def foto_causal(repo, cid, escenario):
    cp = RepositorioCheckpoints(repo).obtener(cid)
    if cp is None:
        raise RuntimeError("No existe checkpoint causal")
    estado = cp.estado
    diagnostico = estado.get("diagnostico") or {}
    revision = estado.get("revision_agente") or {}
    con = estado.get("contexto") or {}
    with repo.transaccion() as db:
        ordenes = db.execute("SELECT id FROM ordenes.orden WHERE correlation_id = %s", (cid,)).fetchall()
    foto = {"incidente": cid, "nodo": cp.nodo, "motivo": estado.get("motivo"),
            "checkpoint": cp.revision, "huella_checkpoint": huella(estado),
            "diagnostico": diagnostico, "reviewer": revision, "contraste": con.get("contraste"),
            "ordenes": ordenes, "origen": "ensayo_sintetico"}
    print(json.dumps(foto, ensure_ascii=False, sort_keys=True))
    assert not ordenes and repo.obtener(id_orden(cid)) is None
    assert diagnostico.get("propuesta") is None
    assert revision.get("favorable") is True
    if escenario == "f09":
        assert cp.nodo == "espera_evidencia" and estado.get("motivo") == "hipotesis_causal_revisada"
        assert diagnostico.get("ruta") == "f09" and diagnostico.get("raiz") == "F-201B"
        assert diagnostico["traza"]["prompt"] == "juicio-raiz-causal.v2"
        caudal, = (s for s in foto["contraste"]["series"] if s["equipo"] == "FT-401" and s["variable"] == "caudal")
        assert caudal["estado"] == "baja" and caudal["primera"] > caudal["ultima"]
        assert revision.get("capa") == "semantica"
    else:
        assert cp.nodo == "sin_orden" and estado.get("motivo") == "f10_corroborada"
        assert diagnostico.get("ruta") == "f10" and diagnostico.get("traza") is None
        assert revision.get("capa") == "determinista"
    logging.info("%s DIRIGIDO: OK", escenario.upper())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paso", choices=("f07", "recuperacion", "estado", "replay", "f09", "f10",
                                         "estado-f09", "estado-f10"))
    parser.add_argument("id", help="Identificador del ensayo. Usar uno nuevo por ejecución.")
    opciones = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    config = ConfiguracionPostgres.desde_entorno()
    if os.getenv("PIA3_ENSAYO_94") != "1" or config.host != "postgres" or config.usuario.endswith("_admin"):
        parser.error("Ejecutar solo en el proyecto Compose aislado con PIA3_ENSAYO_94=1 y el rol de aplicación")
    repo = RepositorioOrdenes(resolver_postgres_interno(config))
    inbox = InboxOrdenes(repo)
    if opciones.paso in ("estado-f09", "estado-f10"):
        escenario = opciones.paso.removeprefix("estado-")
        if not opciones.id.startswith(f"INC-ENSAYO-{escenario.upper()}-"):
            parser.error("Identificador de incidente dirigido incompatible")
        foto_causal(repo, opciones.id, escenario)
        return
    if opciones.paso in ("f07", "recuperacion", "f09", "f10"):
        if opciones.paso == "f07":
            with repo.transaccion() as db:
                assert db.execute("""
                    SELECT 1 FROM ordenes.saldo WHERE codigo = 'FC-CART-10' AND almacen = 'yacimiento'
                """).fetchone() is None, "La prueba de stock requiere que el laboratorio carezca de apertura FC-CART-10"
        leer = LectorPlanta(DESTINO)
        planta = leer(f"{DESTINO}/api/planta", None)
        corte = datetime.fromisoformat(leer(f"{DESTINO}/api/estado", None)["ts"])
        capturas = capturas_ensayo(planta, corte, opciones.paso, id_ensayo=opciones.id)
        assert not inbox.incidentes_listos(VERSION_WORKFLOW, limite=1), "El buzón del laboratorio debe estar libre"
        cid = inbox.recibir(capturas[0])
        inbox.recibir(capturas[1])
    else:
        cid = opciones.id
        _, capturas = inbox.leer_incidente(cid, limite=2)
        corte = capturas[0].evento.ts
        if opciones.paso == "replay":
            assert cid.startswith("INC-ENSAYO-RECUPERACION-")
            for captura in capturas:
                assert inbox.recibir(captura) == cid
            assert cid not in inbox.incidentes_listos(VERSION_WORKFLOW, limite=100)
    if opciones.paso in ("f07", "recuperacion", "f09", "f10"):
        with TemporaryDirectory(prefix="pia3-ensayo-94-") as temporal:
            ruta = Path(temporal) / "ensayo.sqlite3"
            AlmacenSensoresB1(ruta, "ensayo")
            AlmacenEventosB1(OutboxSeguridad(ruta, b1=True))
            ejecutar(ruta, config, limite=1, destino_planta=DESTINO,
                     transporte=transporte_ensayo(planta, corte, escenario=opciones.paso), perfil=CONTROL_COMPACTO,
                     inspeccion_compacta=True, precargar=True, corpus=Path("/corpus.zip"))
    if opciones.paso in ("f09", "f10"):
        foto_causal(repo, cid, opciones.paso)
        return
    foto = foto_durable(repo, cid)
    if opciones.paso == "f07":
        assert foto["tareas"] == ("T-F-CAR",)
        assert foto["materiales"] == [{"codigo": "FC-CART-10", "cantidad": "48", "unidad": "unidad"}]
        assert foto["costo_usd"] == "816" and "stock_no_verificado" in foto["motivos"]
        assert foto["reviewer"]["veredicto"] == "favorable"
    if opciones.paso == "recuperacion":
        assert foto["tareas"] == ("I-VAL",)
    print(json.dumps(foto, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
