import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from planta_contrato import EventoSistema, TipoEvento
from pydantic import ValidationError

from sistema.ordenes import recursos
from sistema.ordenes.acreditacion import AcreditadorOperativo, HechosOperativos, ResultadoAcreditacion, TrabajoAcreditacion
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.inbox import CapturaEscalado
from sistema.ordenes.laboratorio import AdaptadorGuion, CasoGuion, GuionLaboratorio
from sistema.ordenes.modelos import Ejecutor, Hecho, PropuestaOrden
from sistema.ordenes.outbox import OutboxOrdenes, RelayOrdenes
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes
from sistema.ordenes.recursos import InventarioOrdenes, SaldoApertura
from sistema.ordenes.workflow import WorkflowOrdenes, id_orden
from sistema.ordenes.workflow_modelos import ContextoCaso, Diagnostico, ReferenciaEvidencia, RevisionCandidato
from sistema.postgres import ConfiguracionPostgres


def test_identidad_del_trabajo_excluye_el_intento_y_el_plazo(identidad, instante):
    trabajo = TrabajoAcreditacion(
        identidad=identidad, propuesta=PropuestaOrden(equipo="B-102", tareas=("T-B-VAL",)),
        huella_entrada="a" * 64, revision_intento=5, vence_en=instante,
    )
    reintento = trabajo.model_copy(update={"revision_intento": 7, "vence_en": instante + timedelta(seconds=3)})
    otro_snapshot = trabajo.model_copy(update={"huella_entrada": "b" * 64})
    assert trabajo.id == reintento.id != otro_snapshot.id


@pytest.mark.parametrize("campo", ("catalogo", "inventario", "autoridad", "liberacion", "aprobada", "plan"))
def test_resultado_no_puede_acreditar_escrituras_ni_inyectar_dominio(campo):
    with pytest.raises(ValidationError):
        HechosOperativos.model_validate({campo: True})
    with pytest.raises(ValidationError):
        ResultadoAcreditacion.model_validate({"trabajo_id": "a" * 64, "revision_intento": "1"})


laboratorio = pytest.mark.skipif(os.getenv("PIA3_ISSUE61_INTEGRATION") != "1", reason="Requiere PostgreSQL del #61")


@pytest.fixture
def escenario(request, entrada, fuente, kit):
    config = ConfiguracionPostgres.desde_entorno()
    assert config.host == "127.0.0.1" and config.base.startswith("pia3_i61_") and config.usuario == "i61_app"
    repo = RepositorioOrdenes(replace(config, base=f"{config.base}_{request.param}"))
    InventarioOrdenes(repo).registrar_apertura(SaldoApertura(
        codigo=kit.codigo, unidad=kit.unidad, almacen="yacimiento", cantidad=Decimal(1),
        autorizacion="LAB-I61", fuente=fuente("inventario", vence_en=entrada.instante + timedelta(seconds=10)),
    ))
    hechos = HechosOperativos(continuidad=entrada.continuidad, ejecutor=entrada.ejecutor, riesgo=entrada.riesgo)
    autoridad = Autoridad(actor_id="lab-i61", rol="sistema", acreditacion=fuente("identidad"))

    def crear(consultar, reloj=None):
        evento = EventoSistema(id=f"EV-{uuid4().hex}", tipo=TipoEvento.escalado, equipo="B-102",
                               origen="sensor", ts=entrada.instante, resumen="Escalado de ensayo")
        referencias = (ReferenciaEvidencia(evento_id=evento.id, revision=0),)
        doble = AdaptadorGuion(GuionLaboratorio(casos=(CasoGuion(
            evento_id=evento.id, contexto=ContextoCaso(referencias=referencias),
            diagnostico=Diagnostico(ruta="candidato", observado=evento.equipo, motivo="Candidato de ensayo",
                                   referencias=referencias,
                                   propuesta=PropuestaOrden(equipo=evento.equipo, tareas=entrada.plan.tareas,
                                                           materiales=entrada.plan.materiales)),
            revision=RevisionCandidato(favorable=True, motivo="Revisión de ensayo"),
        ),)))
        acreditador = AcreditadorOperativo(consultar, autoridad, entrada.catalogo)
        utc = reloj or (lambda: entrada.instante)
        flujo = WorkflowOrdenes(repo, doble, utc=utc, acreditador=acreditador)
        cid = flujo.inbox.recibir(CapturaEscalado(evento=evento, revision=0))
        return flujo, cid, evento, lambda: WorkflowOrdenes(repo, doble, utc=utc, acreditador=acreditador)

    return repo, hechos, crear


def resultado(trabajo, hechos):
    return ResultadoAcreditacion(trabajo_id=trabajo.id, revision_intento=trabajo.revision_intento, hechos=hechos)


def alcanzar(flujo, cid, *nodos):
    for _ in range(16):
        checkpoint = flujo.avanzar(cid)
        if checkpoint.nodo in nodos:
            return checkpoint
        if checkpoint.nodo in ("espera_evidencia", "bloqueado", "sin_orden", "pendiente", "aprobada"):
            break
    pytest.fail(f"Nodo inesperado: {checkpoint.nodo}, {checkpoint.estado.get('motivo')}")


@laboratorio
@pytest.mark.parametrize("escenario", ["replay"], indirect=True)
def test_reintento_y_reanudacion_de_efecto_confirmado(escenario, instante, monkeypatch):
    repo, hechos, crear = escenario
    trabajos = []

    def consultar(trabajo, plazo):
        trabajos.append(trabajo)
        if len(trabajos) == 1:
            raise TimeoutError
        return resultado(trabajo, hechos)

    flujo, cid, _, reanudar = crear(consultar)
    alcanzar(flujo, cid, "acreditar")
    assert flujo.avanzar(cid).intentos == 1
    flujo = reanudar()
    alcanzar(flujo, cid, "decidir")
    assert trabajos[0].id == trabajos[1].id
    assert trabajos[0].revision_intento < trabajos[1].revision_intento
    ejecutar = flujo.servicio.ejecutar

    def interrumpir(*args, **kwargs):
        ejecutar(*args, **kwargs)
        raise OSError("Corte después del commit")

    monkeypatch.setattr(flujo.servicio, "ejecutar", interrumpir)
    with pytest.raises(OSError, match="Corte"):
        flujo.avanzar(cid)
    flujo = reanudar()
    final = flujo.avanzar(cid)
    assert final.nodo == "aprobada" and len(final.comandos_confirmados) == 1
    assert flujo.avanzar(cid) == final
    assert repo.obtener(id_orden(cid)).estado.value == "Aprobada"
    enviados = []

    def enviar(publicacion):
        enviados.append(publicacion.payload)
        return "ack"

    relay = RelayOrdenes(OutboxOrdenes(repo), enviar)
    assert relay.publicar_siguiente(instante)
    assert relay.publicar_siguiente(instante)
    assert not relay.publicar_siguiente(instante)
    assert [(o.id, o.estado.value) for o in enviados] == [(id_orden(cid), "Borrador"), (id_orden(cid), "Aprobada")]
    with repo.transaccion() as db:
        assert db.execute("SELECT count(*) FROM ordenes.reserva_material").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM ordenes.reserva_bomba").fetchone() == (2,)


@laboratorio
@pytest.mark.parametrize("escenario", ["seguridad"], indirect=True)
@pytest.mark.parametrize("caso", ("identidad", "intento", "plazo", "evidencia", "sin_hechos", "ejecutor", "grave", "riesgo"))
def test_frontera_rechaza_resultados_obsoletos_y_evidencia_insuficiente(escenario, caso, instante):
    repo, hechos, crear = escenario
    ahora = instante

    def consultar(trabajo, plazo):
        nonlocal ahora
        actual = resultado(trabajo, hechos)
        if caso == "identidad":
            return actual.model_copy(update={"trabajo_id": "f" * 64})
        if caso == "intento":
            return actual.model_copy(update={"revision_intento": trabajo.revision_intento - 1})
        if caso == "plazo":
            ahora = trabajo.vence_en
        if caso == "evidencia":
            flujo.inbox.recibir(CapturaEscalado(evento=evento, revision=1, evidencia={"revision": 1}))
        return actual

    if caso == "sin_hechos":
        hechos = None
    elif caso == "ejecutor":
        hechos = hechos.model_copy(update={"ejecutor": Hecho[Ejecutor]()})
    elif caso == "grave":
        riesgo = hechos.riesgo.model_copy(update={"valor": hechos.riesgo.valor.model_copy(update={"resultado": "grave"})})
        hechos = hechos.model_copy(update={"riesgo": riesgo})
    elif caso == "riesgo":
        hechos = hechos.model_copy(update={"riesgo": type(hechos.riesgo)()})

    flujo, cid, evento, _ = crear(consultar, reloj=lambda: ahora)
    final = alcanzar(flujo, cid, "espera_evidencia", "pendiente", "aprobada")
    orden = repo.obtener(id_orden(cid))
    motivos = {"identidad": "resultado_acreditacion_obsoleto", "intento": "resultado_acreditacion_obsoleto",
               "plazo": "resultado_acreditacion_obsoleto", "evidencia": "evidencia_acreditacion_obsoleta",
               "sin_hechos": "hechos_operativos_ausentes"}
    if caso in motivos:
        assert final.nodo == "espera_evidencia" and orden is None
        assert final.estado["motivo"] == motivos[caso]
    elif caso == "ejecutor":
        assert final.nodo == "espera_evidencia" and orden.estado.value == "Borrador"
    else:
        assert final.nodo == "pendiente" and orden.estado.value == "PendienteAprobacion"
    with repo.transaccion() as db:
        assert db.execute("SELECT count(*) FROM ordenes.reserva_material").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM ordenes.reserva_bomba").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM ordenes.outbox WHERE payload->>'estado' = 'Aprobada'").fetchone() == (0,)


@laboratorio
@pytest.mark.parametrize("escenario", ["vigencia"], indirect=True)
@pytest.mark.parametrize("el_fallo", ("saldo", "hechos", "evidencia"))
def test_no_autoriza_un_borrador_con_datos_superados(escenario, el_fallo, instante):
    repo, hechos, crear = escenario
    ahora = instante
    flujo, cid, evento, _ = crear(lambda trabajo, plazo: resultado(trabajo, hechos), reloj=lambda: ahora)
    alcanzar(flujo, cid, "decidir")
    if el_fallo == "evidencia":
        flujo.inbox.recibir(CapturaEscalado(evento=evento, revision=1, evidencia={"revision": 1}))
    else:
        ahora += timedelta(seconds=10 if el_fallo == "saldo" else 300)
    final = alcanzar(flujo, cid, "espera_evidencia", "pendiente", "aprobada")
    assert final.nodo != "aprobada"
    assert repo.obtener(id_orden(cid)).estado.value != "Aprobada"
    if el_fallo == "evidencia":
        assert flujo.avanzar(cid).nodo == "contexto"
    with repo.transaccion() as db:
        assert db.execute("SELECT count(*) FROM ordenes.reserva_material").fetchone() == (0,)


@laboratorio
@pytest.mark.parametrize("escenario", ["vigencia"], indirect=True)
def test_no_aprueba_si_el_saldo_vence_al_obtener_el_bloqueo(escenario, instante, monkeypatch):
    repo, hechos, crear = escenario
    ahora = instante
    flujo, cid, _, _ = crear(lambda trabajo, plazo: resultado(trabajo, hechos), reloj=lambda: ahora)
    alcanzar(flujo, cid, "decidir")
    bloquear = recursos.bloquear

    def obtener_bloqueo(db, clave):
        nonlocal ahora
        bloquear(db, clave)
        ahora = instante + timedelta(seconds=10)

    monkeypatch.setattr(recursos, "bloquear", obtener_bloqueo)
    final = flujo.avanzar(cid)
    assert final.nodo == "espera_evidencia"
    assert final.estado["motivo"] == "liberacion_vencida_antes_del_commit"
    orden_id = id_orden(cid)
    assert repo.obtener(orden_id).estado.value == "Borrador"
    with repo.transaccion() as db:
        assert db.execute("SELECT count(*) FROM ordenes.comando WHERE orden_id = %s", (orden_id,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM ordenes.reserva_material WHERE orden_id = %s", (orden_id,)).fetchone() == (0,)
        assert db.execute("""
            SELECT count(*) FROM ordenes.outbox WHERE orden_id = %s AND payload ->> 'estado' = 'Aprobada'
        """, (orden_id,)).fetchone() == (0,)


@laboratorio
@pytest.mark.parametrize("escenario", ["concurrencia"], indirect=True)
def test_dos_incidentes_compiten_por_la_ultima_reserva(escenario):
    repo, hechos, crear = escenario

    def consultar(trabajo, plazo):
        return resultado(trabajo, hechos)

    a, ida, _, _ = crear(consultar)
    b, idb, _, _ = crear(consultar)
    alcanzar(a, ida, "decidir")
    alcanzar(b, idb, "decidir")
    with ThreadPoolExecutor(2) as pool:
        resultados = (pool.submit(a.avanzar, ida), pool.submit(b.avanzar, idb))
        assert sum(t.result(timeout=15).nodo == "aprobada" for t in resultados) == 1
    with repo.transaccion() as db:
        assert db.execute("SELECT count(*) FROM ordenes.reserva_material").fetchone() == (1,)


@laboratorio
@pytest.mark.parametrize("escenario", ["vigencia"], indirect=True)
def test_conflicto_de_apertura_revierte_el_lote(escenario, fuente, kit):
    repo, _, _ = escenario
    conflicto = SaldoApertura(codigo=kit.codigo, unidad=kit.unidad, almacen="yacimiento", cantidad=Decimal(2),
                              fuente=fuente("inventario"), autorizacion="LAB-I61")
    nueva = conflicto.model_copy(update={"codigo": "AB-I61"})
    with pytest.raises(ConflictoOrden):
        InventarioOrdenes(repo).registrar_aperturas((conflicto, nueva))
    with repo.transaccion() as db:
        assert db.execute("SELECT cantidad FROM ordenes.saldo WHERE codigo = %s", (nueva.codigo,)).fetchone() is None
        assert db.execute("SELECT cantidad FROM ordenes.saldo WHERE codigo = %s", (kit.codigo,)).fetchone() == (1,)
