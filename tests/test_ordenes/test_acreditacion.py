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
from sistema.ordenes.acreditacion import (
    AcreditadorOperativo, AporteInspeccion, AporteRegistrado, HechosOperativos, ResultadoAcreditacion, TrabajoAcreditacion,
)
from sistema.ordenes.catalogo import cargar_catalogo_ordenes
from sistema.ordenes.estados import Autoridad, EstadoOrden
from sistema.ordenes.inbox import CapturaEscalado
from sistema.ordenes.laboratorio import AdaptadorGuion, CasoGuion, GuionLaboratorio
from sistema.ordenes.modelos import AplicabilidadTareas, ContinuidadVerificada, Ejecutor, Hecho, PropuestaOrden
from sistema.ordenes.outbox import OutboxOrdenes, RelayOrdenes
from sistema.ordenes.operativo import _aplicar_aportes, _hechos_publicos
from sistema.ordenes.planta_operativa import admite_ivib_simulada
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, documento
from sistema.ordenes.reglas_aprobacion import evaluar_aprobacion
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


@pytest.mark.parametrize("acreditada", [True, False])
def test_inspeccion_contratada_requiere_hechos_de_planificacion(entrada, fuente, requisito_materiales, acreditada):
    equipo, tareas = "B-102", ("I-VIB",)
    trabajo = TrabajoAcreditacion(
        identidad=entrada.identidad, propuesta=PropuestaOrden(equipo=equipo, tareas=tareas, materiales=()),
        huella_entrada="a" * 64, revision_intento=1, vence_en=entrada.instante + timedelta(seconds=5),
    )
    hechos = HechosOperativos(
        continuidad=Hecho[ContinuidadVerificada](valor=ContinuidadVerificada(
            equipo=equipo, tareas=tareas, detiene_equipo=False, reduce_inyeccion=False,
        ), fuente=fuente("planta")),
        ejecutor=Hecho[Ejecutor](valor=Ejecutor(tipo="contratista", nombre="Servipat"), fuente=fuente("planificacion")),
        riesgo=entrada.riesgo,
    )
    if acreditada:
        hechos = HechosOperativos.model_validate(hechos.model_dump() | {
            "aplicabilidad": Hecho[AplicabilidadTareas](valor=AplicabilidadTareas(equipo=equipo, tareas=tareas),
                                                       fuente=fuente("planificacion")).model_dump(),
            "requisitos_materiales": (requisito_materiales("I-VIB", ()),),
        })
    autoridad = Autoridad(actor_id="prueba", rol="sistema", acreditacion=fuente("identidad"))
    acreditador = AcreditadorOperativo(None, autoridad, entrada.catalogo)
    datos = acreditador.preparar(trabajo, resultado(trabajo, hechos), entrada.instante)
    decision = evaluar_aprobacion(datos.evaluacion)
    assert decision.estado_propuesto == EstadoOrden.pendiente
    assert decision.publicable == acreditada
    assert {m.codigo for m in decision.motivos} >= {"tarea_no_estandar"}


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


def test_fuentes_publicas_acreditan_solo_estado_contemporaneo(entrada, instante):
    trabajo = TrabajoAcreditacion(
        identidad=entrada.identidad, propuesta=PropuestaOrden(equipo="B-102", tareas=("I-VIB",)),
        huella_entrada="a" * 64, revision_intento=1, vence_en=instante + timedelta(seconds=5),
        corte_evidencia=instante,
    )
    planta = {"equipos": [{"tag": "B-102"}]}
    estado = {"ts": instante.isoformat(), "hay_energia": True, "pausado": False,
              "bombas": [{"tag": "B-102", "estado": "marcha"}], "trabajos": []}
    hechos = _hechos_publicos(trabajo, estado, planta, entrada.catalogo, instante)
    assert hechos.continuidad.valor is not None and hechos.ejecutor.valor is None
    assert hechos.riesgo.valor is None and not hechos.requisitos_materiales
    viejo = estado | {"ts": (instante - timedelta(seconds=1)).isoformat()}
    assert _hechos_publicos(trabajo, viejo, planta, entrada.catalogo, instante).continuidad.valor is None
    disparo = estado | {"bombas": [{"tag": "B-102", "estado": "disparo"}]}
    assert _hechos_publicos(trabajo, disparo, planta, entrada.catalogo, instante).continuidad.valor is None


def test_aporte_de_planificacion_acredita_alcance_sin_inferir_riesgo(entrada, fuente, instante):
    trabajo = TrabajoAcreditacion(
        identidad=entrada.identidad, propuesta=PropuestaOrden(equipo="B-102", tareas=("I-VIB",), materiales=()),
        huella_entrada="a" * 64, revision_intento=1, vence_en=instante + timedelta(seconds=5),
    )
    aporte = AporteInspeccion(
        id="ACTA-1", revision_esperada=1, referencia="Plan de intervención", confirma_sin_repuestos=True,
        ejecutor=Ejecutor(tipo="contratista", nombre="Servipat"),
    )
    registro = AporteRegistrado(aporte=aporte, instante=instante, autoridad=Autoridad(
        actor_id="planificador", rol="planificador", acreditacion=fuente("identidad"),
    ))
    hechos = _aplicar_aportes(HechosOperativos(), trabajo, (documento(registro),))
    assert hechos.aplicabilidad.valor.equipo == "B-102" and hechos.ejecutor.valor == aporte.ejecutor
    assert hechos.requisitos_materiales[0].repuestos.leer(instante, "planificacion") == ()
    assert hechos.riesgo.valor is None and hechos.continuidad.valor is None


@pytest.mark.parametrize("fase,vibracion,incidentes,permite", [
    ("marcha", 7.5, [], True),
    ("marcha", 11.2, [], False),
    ("disparo", 0.1, [], False),
    ("marcha", 7.5, [{"equipo": "B-102", "tipo": "seguridad"}], False),
])
def test_ivib_simulada_revalida_la_planta(instante, fase, vibracion, incidentes, permite):
    impacto = ContinuidadVerificada(equipo="B-102", tareas=("I-VIB",), detiene_equipo=False,
                                   reduce_inyeccion=False, estado_bomba="marcha")
    estado = {"ts": instante.isoformat(), "escenario": "contratista", "hay_energia": True, "pausado": False,
              "bombas": [{"tag": "B-102", "estado": fase, "vib": vibracion, "ps": 1.5, "t_aceite": 58}],
              "eventos_planta": incidentes, "trabajos": []}
    catalogo = {"sensores": [{"tag": "B-102", "variable": variable, **limite} for variable, limite in (
        ("vibracion", {"disparo": 11.2}), ("temperatura_aceite", {"disparo": 90}),
        ("presion_succion", {"alarma_baja": 0.9}),
    )]}
    assert admite_ivib_simulada(estado, impacto, catalogo) is permite


@pytest.mark.parametrize("codigo,ejecutor,material", [
    ("I-VIB", "Servipat", None), ("I-VAL", "propio", "TX-VAL-KIT"),
])
def test_plan_publico_de_inspeccion_no_acredita_riesgo(identidad, instante, fuente, codigo, ejecutor, material):
    catalogo = cargar_catalogo_ordenes()
    trabajo = TrabajoAcreditacion(
        identidad=identidad, propuesta=PropuestaOrden(equipo="B-102", tareas=(codigo,), materiales=()),
        huella_entrada="a" * 64, revision_intento=1, vence_en=instante + timedelta(minutes=1),
        corte_evidencia=instante,
    )
    plano = {"equipos": [{"tag": tag, "modelo": "TX-350", "caudal_nominal_m3d": 1300}
                         for tag in ("B-101", "B-102", "B-103")]}
    estado = {"ts": instante.isoformat(), "hay_energia": True, "pausado": False, "trabajos": [],
              "bombas": [{"tag": "B-101", "estado": "marcha"}, {"tag": "B-102", "estado": "marcha"},
                         {"tag": "B-103", "estado": "parada"}], "q_programada": 2400}
    hechos = _hechos_publicos(trabajo, estado, plano, catalogo, instante)
    acreditador = AcreditadorOperativo(None, Autoridad(actor_id="sistema", rol="sistema", acreditacion=fuente("identidad")),
                                      catalogo)
    preparacion = acreditador.preparar(trabajo, resultado(trabajo, hechos), instante)
    decision = evaluar_aprobacion(preparacion.evaluacion)
    assert decision.estado_propuesto == EstadoOrden.pendiente
    assert decision.plan_publicable.ejecutor.nombre == ejecutor
    assert [m.codigo for m in decision.plan_publicable.repuestos] == ([material] if material else [])
    assert hechos.riesgo.valor is None
