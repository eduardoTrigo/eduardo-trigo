import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import timedelta, timezone
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from planta_contrato import EventoSistema, OrdenSistema, TipoEvento

from sistema.ordenes.checkpoint import CheckpointOrdenes, RepositorioCheckpoints
from sistema.ordenes.estados import Autoridad, CierreVerificado, ComandoTransicion, HabilitaVerificada, TransicionInvalida
from sistema.ordenes.inbox import CapturaEscalado, InboxOrdenes, TraspasoB1
from sistema.ordenes.modelos import Ejecutor, Hecho, Intervalo, MaterialNecesario, PlanOrden, PrecioUSD, TareaManual
from sistema.ordenes.outbox import ConciliacionEnvio, OutboxOrdenes
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, desde_jsonb, documento
from sistema.ordenes.recursos import InventarioOrdenes, SaldoApertura
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion, RiesgoEstructural, evaluar_aprobacion, riesgo_resuelto
from sistema.ordenes.servicio import ServicioOrdenes, SolicitudComando
from sistema.postgres import ConfiguracionPostgres


pytestmark = pytest.mark.skipif(
    os.getenv("PIA3_ORDENES_INTEGRATION") != "1",
    reason="Requiere PostgreSQL 16 aislado con la migración 004",
)


@pytest.fixture
def repositorio():
    config = ConfiguracionPostgres.desde_entorno()
    if not config.base.startswith("pia3_i49") or config.usuario.endswith("_admin"):
        pytest.fail("El ensayo exige una base de laboratorio pia3_i49 y el rol operativo")
    return RepositorioOrdenes(config)


@pytest.fixture
def repositorio_bombas(repositorio, fuente, kit):
    repo = RepositorioOrdenes(replace(repositorio.config, base=repositorio.config.base + "_bombas"))
    apertura(repo, kit, 30, fuente)
    return repo


@pytest.fixture
def repositorio_costos(repositorio, fuente, kit):
    repo = RepositorioOrdenes(replace(repositorio.config, base=repositorio.config.base + "_costos"))
    apertura(repo, kit, 60, fuente)
    return repo


def escalado(instante, equipo="B-102", *, id=None):
    return EventoSistema(id=id or f"EV-{uuid4().hex}", equipo=equipo, origen="sensor",
                         tipo=TipoEvento.escalado, ts=instante, resumen="Ensayo aislado")


def nueva_orden(repo, base, *, equipo="B-102", inicio=None, correlation_id=None, observado=None):
    evento = escalado(base.instante, observado or equipo)
    correlacion = InboxOrdenes(repo).recibir(CapturaEscalado(evento=evento, revision=0, correlation_id=correlation_id))
    identidad = base.identidad.model_copy(update={
        "id": f"OT-{uuid4().hex}", "correlation_id": correlacion,
        "evento_ids": (evento.id,), "equipo_observado": evento.equipo,
    })
    plan = base.plan.model_copy(update={"equipo": equipo})
    impacto = base.continuidad.valor
    cambios = {"equipo": equipo}
    if inicio is not None:
        ventana = Intervalo(desde=inicio, hasta=inicio + timedelta(hours=6))
        cambios.update(intervencion=ventana, reserva=impacto.reserva.model_copy(update={"disponibilidad": ventana}))
    continuidad = base.continuidad.model_copy(update={"valor": impacto.model_copy(update=cambios)})
    riesgo = base.riesgo.model_copy(update={"valor": base.riesgo.valor.model_copy(update={"equipo": equipo})})
    return base.model_copy(update={
        "identidad": identidad, "plan": plan, "continuidad": continuidad, "riesgo": riesgo,
    })


def ajustar_continuidad(entrada, **cambios):
    continuidad = entrada.continuidad
    return entrada.model_copy(update={"continuidad": continuidad.model_copy(update={
        "valor": continuidad.valor.model_copy(update=cambios),
    })})


def bomba_parada(entrada):
    return ajustar_continuidad(entrada, estado_bomba="parada", reserva=None)


def solicitud(entrada, fuente, accion="aprobar_automaticamente", *, rol="sistema", id=None):
    identidad = entrada.identidad
    return SolicitudComando(
        comando=ComandoTransicion(
            id=id or f"CMD-{uuid4().hex}", orden_id=identidad.id, revision_esperada=identidad.revision,
            accion=accion, ts=entrada.instante,
        ),
        autoridad=Autoridad(actor_id=f"actor-{rol}", rol=rol, acreditacion=fuente("identidad")),
        evaluacion=entrada if accion in ("aprobar_automaticamente", "aprobar", "enviar_revision") else None,
    )


def apertura(repo, repuesto, cantidad, fuente, *, almacen="yacimiento"):
    InventarioOrdenes(repo).registrar_apertura(SaldoApertura(
        codigo=repuesto.codigo, unidad=repuesto.unidad, almacen=almacen, cantidad=Decimal(cantidad),
        fuente=fuente("inventario"), autorizacion="LAB49-SALDO",
    ))


def con_precio(entrada, precio, revision):
    materiales = tuple(
        m.model_copy(update={"precio": PrecioUSD(importe=precio) if precio is not None else None})
        if m.codigo == entrada.plan.materiales[0].codigo else m for m in entrada.catalogo.materiales
    )
    return entrada.model_copy(update={"catalogo": entrada.catalogo.model_copy(update={
        "revision": f"{revision:040x}", "materiales": materiales,
    })})


@pytest.mark.parametrize(("anterior", "nuevo", "dia"), [
    (Decimal(2500), Decimal("2601.000001"), 40),
    (Decimal(2700), Decimal("2499.999999"), 41),
    (None, Decimal(2500), 42),
    (Decimal(2500), None, 43),
])
def test_costo_vigente_de_aprobacion_postgresql(repositorio_costos, entrada, fuente, anterior, nuevo, dia):
    repositorio = repositorio_costos
    inicial = nueva_orden(repositorio, con_precio(entrada, anterior, 1), inicio=entrada.instante + timedelta(days=dia))
    servicio = ServicioOrdenes(repositorio)
    repositorio.guardar_borrador(inicial)
    pendiente = servicio.ejecutar(solicitud(inicial, fuente, "enviar_revision")).orden
    vigente = con_precio(inicial.model_copy(update={"identidad": pendiente.identidad}), nuevo, 2)
    aprobar = solicitud(vigente, fuente, "aprobar", rol="planificador")
    resultado = servicio.ejecutar(aprobar)
    if nuevo is None:
        assert resultado.orden == pendiente
        assert resultado.bloqueo == "precio_no_acreditado"
        assert resultado.evaluacion.costo_repuestos_usd is None
        assert servicio.ejecutar(aprobar) == resultado
        with repositorio.transaccion() as db:
            assert db.execute("""
                SELECT count(*) FROM ordenes.revision WHERE orden_id = %s AND revision > 1
            """, (pendiente.identidad.id,)).fetchone() == (0,)
        return
    assert resultado.orden.estado.value == "Aprobada"
    with repositorio.transaccion() as db:
        revision, costo, captura = db.execute("""
            SELECT documento, costo_usd, snapshot FROM ordenes.revision WHERE (orden_id, revision) = (%s, 2)
        """, (pendiente.identidad.id,)).fetchone()
        assert costo == nuevo
        assert revision["evaluacion"]["costo_repuestos_usd"] == (str(anterior) if anterior is not None else None)
        assert revision["evaluacion_aprobacion"]["costo_repuestos_usd"] == str(nuevo)
        assert captura["catalogo"]["revision"] == vigente.catalogo.revision
        assert db.execute("""
            SELECT resultado FROM ordenes.comando WHERE id = %s
        """, (aprobar.comando.id,)).fetchone() == (documento(resultado),)
        assert db.execute("""
            SELECT revision, costo_usd FROM ordenes.revision
            WHERE orden_id = %s AND revision < 2 ORDER BY revision
        """, (pendiente.identidad.id,)).fetchall() == [(0, anterior), (1, anterior)]


def test_dano_grave_anterior_no_desaparece_sin_evidencia(repositorio_costos, entrada, fuente):
    repositorio = repositorio_costos
    captura = nueva_orden(repositorio, entrada, inicio=entrada.instante + timedelta(days=44))
    grave = captura.model_copy(update={"riesgo": Hecho[RiesgoEstructural](
        valor=RiesgoEstructural(equipo="B-102", resultado="grave"), fuente=fuente("inspeccion"),
    )})
    repositorio.guardar_borrador(grave)
    servicio = ServicioOrdenes(repositorio)
    pendiente = servicio.ejecutar(solicitud(grave, fuente, "enviar_revision")).orden
    sin_dato = captura.model_copy(update={"identidad": pendiente.identidad, "riesgo": Hecho[RiesgoEstructural]()})
    pedido = solicitud(sin_dato, fuente, "aprobar", rol="planificador")
    pedido = pedido.model_copy(update={"comando": pedido.comando.model_copy(update={"motivo": "Revisión"})})
    resultado = servicio.ejecutar(pedido)
    assert resultado.orden == pendiente
    assert resultado.bloqueo == "riesgo_estructural_no_resuelto"


def test_catalogo_nuevo_no_puede_eludir_la_reserva_de_bomba(repositorio_costos, entrada, fuente):
    repo = repositorio_costos
    captura = nueva_orden(repo, con_precio(entrada, Decimal(2500), 1), inicio=entrada.instante + timedelta(days=45))
    borrador = repo.guardar_borrador(captura)
    servicio = ServicioOrdenes(repo)
    catalogo_alterado = captura.catalogo.model_copy(update={"bombas": ()})
    alterada = captura.model_copy(update={"catalogo": catalogo_alterado})
    assert servicio.ejecutar(solicitud(alterada, fuente, "enviar_revision")).bloqueo == "catalogo_incompatible"
    assert repo.obtener(captura.identidad.id) == borrador
    with pytest.raises(ConflictoOrden, match="topología"):
        repo.guardar_borrador(alterada.model_copy(update={"identidad": alterada.identidad.model_copy(update={
            "revision": 1,
        })}))
    pendiente = servicio.ejecutar(solicitud(captura, fuente, "enviar_revision")).orden
    vigente = con_precio(captura.model_copy(update={"identidad": pendiente.identidad}), Decimal(2300), 2)
    vigente = vigente.model_copy(update={"catalogo": vigente.catalogo.model_copy(update={"bombas": ()})})
    resultado = servicio.ejecutar(solicitud(vigente, fuente, "aprobar", rol="planificador"))
    assert resultado.orden == pendiente
    assert resultado.bloqueo == "catalogo_incompatible"


def test_revision_intermedia_no_borra_antecedente_grave(repositorio_costos, entrada, fuente):
    repo = repositorio_costos
    captura = nueva_orden(repo, con_precio(entrada, Decimal(2500), 1), inicio=entrada.instante + timedelta(days=46))
    grave = captura.model_copy(update={"riesgo": Hecho[RiesgoEstructural](
        valor=RiesgoEstructural(equipo="B-102", resultado="grave"), fuente=fuente("inspeccion"),
    )})
    repo.guardar_borrador(grave)
    servicio = ServicioOrdenes(repo)
    pendiente = servicio.ejecutar(solicitud(captura, fuente, "enviar_revision")).orden
    assert "grave" not in pendiente.motivo.lower()
    vigente = captura.model_copy(update={"identidad": pendiente.identidad})
    resultado = servicio.ejecutar(solicitud(vigente, fuente, "aprobar", rol="planificador"))
    assert resultado.orden == pendiente and resultado.bloqueo == "riesgo_estructural_no_resuelto"


def test_historial_grave_de_dos_equipos_en_postgres(repositorio, entrada, instante, fuente, monkeypatch):
    # La prueba usa las tablas reales y revierte únicamente sus propias escrituras.
    with repositorio.transaccion() as db:
        @contextmanager
        def misma_transaccion():
            yield db

        monkeypatch.setattr(repositorio, "transaccion", misma_transaccion)
        try:
            captura = nueva_orden(repositorio, entrada, observado="B-103")
            for revision, equipo in enumerate((captura.identidad.equipo_observado, captura.plan.equipo)):
                repositorio.guardar_borrador(captura.model_copy(update={
                    "identidad": captura.identidad.model_copy(update={"revision": revision}),
                    "riesgo": Hecho[RiesgoEstructural](valor=RiesgoEstructural(equipo=equipo, resultado="grave"),
                        fuente=fuente("vision_validada", observada_en=instante - timedelta(minutes=2))),
                }))
            historicas = repositorio._antecedentes_graves(db, captura.identidad.id, 1)
            assert tuple(h.riesgo.valor.equipo for h in historicas) == ("B-102", "B-103")
            assert not riesgo_resuelto(historicas, captura, evaluar_aprobacion(captura))
        finally:
            db.rollback()


@pytest.mark.parametrize("cambio", ["cantidad", "ejecutor", "continuidad"])
def test_actualizacion_incompatible_preserva_la_pendiente(repositorio_costos, entrada, fuente, kit, cambio):
    repo = repositorio_costos
    captura = nueva_orden(repo, con_precio(entrada, Decimal(2500), 1), inicio=entrada.instante + timedelta(days=61))
    repo.guardar_borrador(captura)
    servicio = ServicioOrdenes(repo)
    pendiente = servicio.ejecutar(solicitud(captura, fuente, "enviar_revision")).orden
    vigente = captura.model_copy(update={"identidad": pendiente.identidad})
    if cambio == "cantidad":
        vigente = vigente.model_copy(update={"plan": vigente.plan.model_copy(update={
            "materiales": (kit.model_copy(update={"cantidad": Decimal(2)}),),
        })})
    elif cambio == "ejecutor":
        vigente = vigente.model_copy(update={"ejecutor": Hecho[Ejecutor](
            valor=Ejecutor(tipo="contratista", nombre="Servipat"), fuente=fuente("planificacion"),
        )})
    else:
        vigente = ajustar_continuidad(vigente, reduce_inyeccion=True)
    resultado = servicio.ejecutar(solicitud(vigente, fuente, "aprobar", rol="planificador"))
    assert resultado.orden == pendiente and resultado.bloqueo in ("plan_cambio", "recursos_no_confirmados")
    with repo.transaccion() as db:
        assert db.execute("""SELECT count(*) FROM ordenes.outbox WHERE orden_id = %s AND revision > 1""",
                          (pendiente.identidad.id,)).fetchone() == (0,)


def test_outbox_exige_reserva_material_de_la_aprobacion(despacho_bombas):
    repo, entrada, fuente = despacho_bombas
    inicio = entrada.instante + timedelta(days=4)
    captura = nueva_orden(repo, entrada, inicio=inicio)
    repo.guardar_borrador(captura)
    assert ServicioOrdenes(repo).ejecutar(solicitud(captura, fuente)).orden.estado.value == "Aprobada"
    with repo.transaccion() as db:
        cambio = db.execute("UPDATE ordenes.reserva_material SET liberada_en = %s WHERE orden_id = %s",
                            (inicio, captura.identidad.id))
        assert cambio.rowcount == 1
    cola = OutboxOrdenes(repo)
    borrador = cola.reclamar()
    assert cola.empezar(borrador, inicio) and cola.confirmar(borrador)
    aprobada = cola.reclamar()
    assert cola.empezar(aprobada, inicio) is None
    with repo.transaccion() as db:
        assert db.execute("SELECT estado, motivo FROM ordenes.outbox WHERE (orden_id, revision) = (%s, 1)",
                          (captura.identidad.id,)).fetchone() == ("bloqueado", "compromisos_material_no_confirmados")


@pytest.mark.parametrize("contratista", [False, True], ids=["cierre_propio", "certificacion"])
def test_costos_autorizados_en_el_historial_y_replay(repositorio_costos, entrada, fuente, kit, requisito_materiales,
                                                      contratista, monkeypatch):
    repo = repositorio_costos
    captura = nueva_orden(repo, con_precio(entrada, Decimal(2500), 1))
    if contratista:
        plan = PlanOrden(equipo="B-102", tareas=("NO-ESTANDAR",), materiales=(kit,),
                         requisitos_materiales=(requisito_materiales("NO-ESTANDAR", (kit,)),),
                         tarea_manual=Hecho[TareaManual](valor=TareaManual(
                             equipo="B-102", descripcion="Intervención de contratista", detiene=True,
                             ejecutor="contratista", horas=Decimal(6),
                         ), fuente=fuente("planificacion")))
        captura = ajustar_continuidad(captura, tareas=plan.tareas).model_copy(update={
            "plan": plan,
            "ejecutor": Hecho[Ejecutor](valor=Ejecutor(tipo="contratista", nombre="Servipat"),
                                      fuente=fuente("planificacion")),
        })
    servicio, cola = ServicioOrdenes(repo), OutboxOrdenes(repo)
    repo.guardar_borrador(captura)
    pendiente = servicio.ejecutar(solicitud(captura, fuente, "enviar_revision")).orden
    actualizado = con_precio(captura.model_copy(update={"identidad": pendiente.identidad}), Decimal("2750.000001"), 2)
    pedido = solicitud(actualizado, fuente, "aprobar", rol="planificador")

    encolar = repo._encolar

    def fallar_despues_de_encolar(db, orden):
        encolar(db, orden)
        raise RuntimeError("Corte después de persistir la autorización")

    with monkeypatch.context() as parche:
        parche.setattr(repo, "_encolar", fallar_despues_de_encolar)
        with pytest.raises(RuntimeError, match="persistir la autorización"):
            servicio.ejecutar(pedido)
    assert repo.obtener(captura.identidad.id) == pendiente
    with repo.transaccion() as db:
        orden_id = captura.identidad.id
        assert db.execute("""
            SELECT (SELECT count(*) FROM ordenes.revision WHERE orden_id = %s AND revision >= 2),
                   (SELECT count(*) FROM ordenes.reserva_bomba WHERE orden_id = %s),
                   (SELECT count(*) FROM ordenes.reserva_material WHERE orden_id = %s),
                   (SELECT count(*) FROM ordenes.outbox WHERE orden_id = %s AND revision >= 2),
                   (SELECT count(*) FROM ordenes.comando WHERE id = %s)
        """, (orden_id, orden_id, orden_id, orden_id, pedido.comando.id)).fetchone() == (0, 0, 0, 0, 0)

    confirmado = servicio.ejecutar(pedido)
    aprobada = confirmado.orden
    with repo.transaccion() as db:
        db.execute("""UPDATE ordenes.outbox SET proximo_intento = '2000-01-01 UTC' WHERE orden_id = %s""",
                   (orden_id,))
    for revision in range(3):
        reclamo = cola.reclamar()
        assert (reclamo.orden_id, reclamo.revision) == (orden_id, revision)
        assert cola.empezar(reclamo, entrada.instante) is not None and cola.confirmar(reclamo)

    def avanzar(orden, accion, rol="sistema", **cambios):
        solicitud_actual = solicitud(captura.model_copy(update={"identidad": orden.identidad}), fuente, accion, rol=rol)
        motivo = cambios.pop("motivo", None)
        return servicio.ejecutar(solicitud_actual.model_copy(update={
            "comando": solicitud_actual.comando.model_copy(update={"motivo": motivo}), **cambios,
        })).orden

    ejecutada = avanzar(aprobada, "registrar_ejecucion", cierre=CierreVerificado(
        identidad=aprobada.identidad, nota_id="NOTA-COSTO", diferencias_pendientes=contratista, fuente=fuente("ejecucion"),
    ))
    posteriores = [aprobada, ejecutada]
    if contratista:
        observada = avanzar(ejecutada, "observar", "inspector", motivo="Conciliar ejecución")
        aclarada = avanzar(observada, "conciliar_aclaracion", cierre=CierreVerificado(
            identidad=observada.identidad, nota_id="NOTA-ACLARACION", diferencias_pendientes=False,
            fuente=fuente("ejecucion"),
        ))
        final = avanzar(aclarada, "certificar", "inspector", habilita=HabilitaVerificada(
            identidad=aclarada.identidad, nota_id=aclarada.cierre.nota_id, numero="HAB-2026-0050",
            monto_usd=Decimal("4120.25"), fuente=fuente("certificacion"),
        ))
        posteriores.extend((observada, aclarada))
    else:
        final = avanzar(ejecutada, "cerrar", "supervisor")
    posteriores.append(final)
    with repo.transaccion() as db:
        filas = db.execute("""
            SELECT estado, costo_usd, documento->'evaluacion_aprobacion' FROM ordenes.revision
            WHERE orden_id = %s AND revision >= 2 ORDER BY revision
        """, (orden_id,)).fetchall()
        assert filas == [(o.estado.value, Decimal("2750.000001"), documento(confirmado.evaluacion)) for o in posteriores]
        payload = db.execute("SELECT payload FROM ordenes.outbox WHERE (orden_id, revision) = (%s, %s)",
                             (orden_id, final.identidad.revision)).fetchone()[0]
        assert payload["estado"] == final.estado.value
        assert payload["monto_habilita_usd"] == (4120.25 if contratista else None)
    assert RepositorioOrdenes(repo.config).obtener(orden_id) == final
    assert servicio.ejecutar(pedido) == confirmado
    codigo = """
import sys
from sistema.ordenes.persistencia import RepositorioOrdenes
from sistema.ordenes.servicio import ServicioOrdenes, SolicitudComando
from sistema.postgres import ConfiguracionPostgres
repo = RepositorioOrdenes(ConfiguracionPostgres.desde_entorno())
pedido = SolicitudComando.model_validate_json(sys.stdin.buffer.read(), strict=True)
print(ServicioOrdenes(repo).ejecutar(pedido).orden.costo_repuestos_usd)
print(repo.obtener(pedido.comando.orden_id).costo_repuestos_usd)
"""
    proceso = subprocess.run([sys.executable, "-B", "-c", codigo], input=pedido.model_dump_json().encode(),
                             capture_output=True, timeout=20, check=True, env=os.environ | {"POSTGRES_DB": repo.config.base})
    assert proceso.stdout.splitlines() == [b"2750.000001", b"2750.000001"]


@pytest.mark.parametrize("variante", ["grave_nuevo", "grave_resuelto", "grave_vencido", "grave_descartado_anterior"])
def test_revision_estructural_exige_evidencia_y_motivo(repositorio_costos, entrada, fuente, variante):
    repo = repositorio_costos
    inicio = entrada.instante + timedelta(days=50 + ("grave_nuevo", "grave_resuelto", "grave_vencido",
                                                   "grave_descartado_anterior").index(variante))
    captura = nueva_orden(repo, con_precio(entrada, Decimal(2500), 1), inicio=inicio)

    def riesgo(resultado, **vigencia):
        return Hecho[RiesgoEstructural](valor=RiesgoEstructural(equipo="B-102", resultado=resultado),
                                       fuente=fuente("inspeccion", **vigencia))

    if variante != "grave_nuevo":
        captura = captura.model_copy(update={"riesgo": riesgo("grave")})
    servicio = ServicioOrdenes(repo)
    repo.guardar_borrador(captura)
    pendiente = servicio.ejecutar(solicitud(captura, fuente, "enviar_revision")).orden
    nuevo = {
        "grave_nuevo": riesgo("grave"),
        "grave_resuelto": riesgo("descartado", observada_en=entrada.instante),
        "grave_vencido": riesgo("grave", vence_en=entrada.instante),
        "grave_descartado_anterior": riesgo("descartado", observada_en=entrada.instante - timedelta(minutes=2)),
    }[variante]
    pedido = solicitud(captura.model_copy(update={"identidad": pendiente.identidad, "riesgo": nuevo}),
                       fuente, "aprobar", rol="planificador")
    if variante in ("grave_nuevo", "grave_resuelto"):
        with pytest.raises(TransicionInvalida, match="motivo explícito"):
            servicio.ejecutar(pedido)
    autorizado = pedido.model_copy(update={"comando": pedido.comando.model_copy(update={"motivo": "Inspección revisada"})})
    resultado = servicio.ejecutar(autorizado)
    if variante in ("grave_nuevo", "grave_resuelto"):
        assert resultado.orden.estado.value == "Aprobada"
        assert resultado.orden.evaluacion == pendiente.evaluacion
        assert resultado.orden.evaluacion_aprobacion.instante == entrada.instante
    else:
        assert resultado.orden == pendiente and resultado.bloqueo == "riesgo_estructural_no_resuelto"


def test_dos_ordenes_de_incidente_y_revision_concurrente_checkpoint(repositorio, entrada):
    primera = nueva_orden(repositorio, entrada, equipo="B-102", observado="B-101")
    incidente = primera.identidad.correlation_id
    segunda = nueva_orden(repositorio, entrada, equipo="B-101", correlation_id=incidente)
    for candidata in (primera, segunda):
        orden = repositorio.guardar_borrador(candidata)
        assert orden.identidad.correlation_id == incidente and orden.plan.equipo == candidata.plan.equipo
    assert primera.identidad.id != segunda.identidad.id

    inicial = CheckpointOrdenes(thread_id=incidente, correlation_id=incidente, version_workflow="v1",
                              revision=0, nodo="borrador", estado={})
    RepositorioCheckpoints(repositorio).guardar(inicial)
    barrera = Barrier(2)

    def avanzar(nodo):
        repo = RepositorioCheckpoints(RepositorioOrdenes(repositorio.config))
        barrera.wait(timeout=10)
        try:
            repo.guardar(inicial.model_copy(update={"revision": 1, "nodo": nodo}))
        except ConflictoOrden:
            return None
        return nodo

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultado = list(pool.map(avanzar, ("revision", "aprobacion")))
    assert resultado.count(None) == 1
    vigente = RepositorioCheckpoints(repositorio).obtener(incidente)
    assert vigente.revision == 1 and vigente.nodo in resultado


def competidores(repo, *solicitudes):
    barrera = Barrier(len(solicitudes))

    def ejecutar(pedido):
        barrera.wait(timeout=10)
        return ServicioOrdenes(RepositorioOrdenes(repo.config)).ejecutar(pedido)

    with ThreadPoolExecutor(max_workers=len(solicitudes)) as pool:
        return list(pool.map(ejecutar, solicitudes))


def test_esquema_nuevo_y_privilegios_operativos(repositorio):
    with repositorio.transaccion() as db:
        assert db.info.server_version // 10000 == 16
        assert db.execute("SELECT version FROM ordenes.esquema").fetchone() == (1,)
        assert db.execute("""
            SELECT has_schema_privilege('ordenes', 'CREATE'),
                   has_table_privilege('ordenes.revision', 'UPDATE'),
                   has_table_privilege('ordenes.comando', 'DELETE')
        """).fetchone() == (False, False, False)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), repositorio.transaccion() as db:
        db.execute("CREATE TABLE ordenes.ddl_operativo (id int)")


def test_inbox_parametrizado_replay_y_evidencia_tardia(repositorio, instante, tmp_path):
    inbox = InboxOrdenes(repositorio)
    evento = escalado(instante, id=f"{uuid4().hex}'; SELECT 1; --")
    inicial = CapturaEscalado(evento=evento, revision=0)
    tardia = CapturaEscalado(evento=evento, revision=2, evidencia={"muestras": 4})
    with pytest.raises(ConflictoOrden):
        inbox.recibir(tardia)
    correlacion = inbox.recibir(inicial)
    assert InboxOrdenes(repositorio).recibir(inicial) == correlacion
    assert inbox.recibir(tardia) == correlacion
    with pytest.raises(ConflictoOrden):
        inbox.recibir(tardia.model_copy(update={"evidencia": {"muestras": 5}}))
    with repositorio.transaccion() as db:
        assert db.execute("""
            SELECT revision, evidencia FROM ordenes.inbox WHERE evento_id = %s ORDER BY revision
        """, (evento.id,)).fetchall() == [(0, None), (2, {"muestras": 4})]

    ruta = tmp_path / "b1.sqlite"
    evento = escalado(instante)
    with closing(sqlite3.connect(ruta)) as local, local:
        local.execute("CREATE TABLE eventos_b1 (id TEXT, detalle TEXT, contexto TEXT, intentos_contexto INTEGER)")
        local.execute("CREATE TABLE outbox (id TEXT, payload TEXT, es_b1 INTEGER)")
        local.execute("INSERT INTO eventos_b1 VALUES (?, ?, ?, ?)", (evento.id, "{}", "registrado", 1))
        local.execute("INSERT INTO outbox VALUES (?, ?, 1)", (evento.id, evento.model_dump_json()))

    def interrumpir(captura):
        inbox.recibir(captura)
        raise OSError("Sin acuse local después del commit PostgreSQL")

    with pytest.raises(OSError, match="Sin acuse local"):
        TraspasoB1(ruta, interrumpir).transferir_siguiente()
    with closing(sqlite3.connect(ruta)) as local:
        assert local.execute("SELECT count(*) FROM entregas_ordenes_b1").fetchone() == (0,)
    relay = TraspasoB1(ruta, InboxOrdenes(RepositorioOrdenes(repositorio.config)).recibir)
    assert relay.transferir_siguiente() and relay.transferir_siguiente()
    assert not relay.transferir_siguiente()
    with repositorio.transaccion() as db:
        filas = db.execute("""
            SELECT i.revision, e.correlation_id FROM ordenes.inbox i
            JOIN ordenes.evento e ON e.id = i.evento_id WHERE e.id = %s ORDER BY i.revision
        """, (evento.id,)).fetchall()
        assert [revision for revision, _ in filas] == [0, 2]
        assert filas[0][1] == filas[1][1]


def test_proceso_interrumpido_reanuda_orden_pendiente_y_comando(repositorio, entrada, fuente):
    entrada = nueva_orden(repositorio, entrada)
    borrador = repositorio.guardar_borrador(entrada)
    assert repositorio.guardar_borrador(entrada) == borrador
    with pytest.raises(ConflictoOrden):
        repositorio.guardar_borrador(entrada.model_copy(update={"inventario": ()}))
    checkpoint = CheckpointOrdenes(
        thread_id=entrada.identidad.correlation_id, correlation_id=entrada.identidad.correlation_id,
        version_workflow="ensayo-1", revision=0, nodo="decidir", estado={"orden": borrador.identidad.id},
        deadline=entrada.instante + timedelta(minutes=1), espera="servicio",
    )
    RepositorioCheckpoints(repositorio).guardar(checkpoint)
    pedido = solicitud(entrada, fuente, "enviar_revision")
    codigo = """
import os
import sys
from sistema.ordenes.persistencia import RepositorioOrdenes
from sistema.ordenes.servicio import ServicioOrdenes, SolicitudComando
from sistema.postgres import ConfiguracionPostgres
servicio = ServicioOrdenes(RepositorioOrdenes(ConfiguracionPostgres.desde_entorno()))
servicio.ejecutar(SolicitudComando.model_validate_json(sys.stdin.buffer.read(), strict=True))
os._exit(37)
"""
    proceso = subprocess.run(
        [sys.executable, "-B", "-c", codigo], input=pedido.model_dump_json().encode(), timeout=20, check=False,
    )
    assert proceso.returncode == 37
    reiniciado = RepositorioOrdenes(repositorio.config)
    assert RepositorioCheckpoints(reiniciado).obtener(checkpoint.thread_id) == checkpoint
    resultado = ServicioOrdenes(reiniciado).ejecutar(pedido)
    assert resultado.orden.estado.value == "PendienteAprobacion"
    assert reiniciado.obtener(borrador.identidad.id) == resultado.orden
    assert resultado.orden.identidad.revision == 1
    assert resultado.orden.identidad.correlation_id == borrador.identidad.correlation_id
    nuevo = checkpoint.model_copy(update={
        "revision": 1, "nodo": "revision", "espera": "planificador", "comandos_confirmados": (pedido.comando.id,),
    })
    RepositorioCheckpoints(reiniciado).guardar(nuevo)
    assert RepositorioCheckpoints(reiniciado).obtener(nuevo.thread_id) == nuevo
    with reiniciado.transaccion() as db:
        snapshot, costo = db.execute("""
            SELECT snapshot, costo_usd FROM ordenes.revision WHERE orden_id = %s AND revision = 1
        """, (borrador.identidad.id,)).fetchone()
        assert desde_jsonb(EvaluacionAprobacion, snapshot).inventario == ()
        assert costo == Decimal(1900)
        assert db.execute("SELECT count(*) FROM ordenes.outbox WHERE orden_id = %s",
                          (borrador.identidad.id,)).fetchone() == (2,)

    identidad = resultado.orden.identidad
    tarde = solicitud(entrada.model_copy(update={"identidad": identidad}), fuente, "rechazar", rol="planificador")
    tarde = tarde.model_copy(update={"comando": tarde.comando.model_copy(update={"motivo": "Consulta pendiente"})})
    assert ServicioOrdenes(reiniciado).ejecutar(tarde).orden.estado.value == "Rechazada"
    assert ServicioOrdenes(reiniciado).ejecutar(pedido) == resultado
    with pytest.raises(ConflictoOrden, match="revisión esperada"):
        ServicioOrdenes(reiniciado).ejecutar(solicitud(entrada, fuente, "enviar_revision"))
    adulterado = pedido.model_copy(update={"autoridad": pedido.autoridad.model_copy(update={"actor_id": "otro"})})
    with pytest.raises(ConflictoOrden):
        ServicioOrdenes(reiniciado).ejecutar(adulterado)


def test_ultima_unidad_y_comando_simultaneo(repositorio, entrada, fuente):
    repuesto = MaterialNecesario(codigo="FC-CART-25", unidad="unidad", cantidad=Decimal(48))
    apertura(repositorio, repuesto, 48, fuente)
    plan = PlanOrden(equipo="F-201A", tareas=("T-F-CAR",), materiales=(repuesto,))
    impacto = entrada.continuidad.valor.model_copy(update={
        "equipo": plan.equipo, "tareas": plan.tareas, "detiene_equipo": False,
    })
    base = entrada.model_copy(update={
        "plan": plan, "continuidad": entrada.continuidad.model_copy(update={"valor": impacto}),
    })
    a, b = [nueva_orden(repositorio, base, equipo="F-201A") for _ in range(2)]
    for captura in (a, b):
        repositorio.guardar_borrador(captura)
    pedidos = [solicitud(captura, fuente) for captura in (a, b)]
    resultados = competidores(repositorio, *pedidos)
    assert sorted(r.orden.estado.value for r in resultados) == ["Aprobada", "Borrador"]
    assert any(r.bloqueo == "recursos_no_confirmados" for r in resultados)
    for pedido, resultado in zip(pedidos, resultados, strict=True):
        assert ServicioOrdenes(repositorio).ejecutar(pedido) == resultado
    with repositorio.transaccion() as db:
        assert db.execute("SELECT count(*), sum(cantidad) FROM ordenes.reserva_material WHERE codigo = %s",
                          (repuesto.codigo,)).fetchone() == (1, Decimal(48))


def test_reserva_bombas_incompatible_y_rollback(repositorio, entrada, fuente, kit, monkeypatch):
    apertura(repositorio, kit, 4, fuente)
    a, b = [nueva_orden(repositorio, entrada, equipo=equipo) for equipo in ("B-101", "B-102")]
    for captura in (a, b):
        repositorio.guardar_borrador(captura)
    resultados = competidores(repositorio, solicitud(a, fuente), solicitud(b, fuente))
    assert sorted(r.orden.estado.value for r in resultados) == ["Aprobada", "Borrador"]
    assert any("bomba_reemplazo_ocupada:B-103" in r.recursos_faltantes for r in resultados)

    c = nueva_orden(repositorio, entrada, inicio=entrada.instante + timedelta(hours=6))
    borrador = repositorio.guardar_borrador(c)
    pedido = solicitud(c, fuente)

    transaccion = repositorio.transaccion
    escrituras = (
        ("UPDATE ordenes.orden", 1), ("INSERT INTO ordenes.revision", 1), ("INSERT INTO ordenes.reserva_material", 1),
        ("INSERT INTO ordenes.reserva_bomba", 1), ("INSERT INTO ordenes.reserva_bomba", 2),
        ("INSERT INTO ordenes.outbox", 1), ("INSERT INTO ordenes.comando", 1),
    )
    for etapa, ocurrencia in escrituras:
        for antes in (True, False):
            @contextmanager
            def interrumpida():
                with transaccion() as db:
                    class ConexionInterrumpida:
                        coincidencias = 0

                        def execute(self, sql, *args):
                            coincide = sql.strip().startswith(etapa)
                            self.coincidencias += coincide
                            if not coincide or self.coincidencias != ocurrencia:
                                return db.execute(sql, *args)
                            if not antes:
                                db.execute(sql, *args)
                            raise RuntimeError("Caída transaccional")

                    yield ConexionInterrumpida()

            with monkeypatch.context() as parche:
                parche.setattr(repositorio, "transaccion", interrumpida)
                with pytest.raises(RuntimeError, match="transaccional"):
                    ServicioOrdenes(repositorio).ejecutar(pedido)
            assert repositorio.obtener(c.identidad.id) == borrador
            with repositorio.transaccion() as db:
                assert db.execute("""
                    SELECT (SELECT count(*) FROM ordenes.revision WHERE orden_id = %s),
                           (SELECT count(*) FROM ordenes.reserva_material WHERE orden_id = %s),
                           (SELECT count(*) FROM ordenes.reserva_bomba WHERE orden_id = %s),
                           (SELECT count(*) FROM ordenes.comando WHERE id = %s),
                           (SELECT count(*) FROM ordenes.outbox WHERE orden_id = %s)
                """, (c.identidad.id, c.identidad.id, c.identidad.id, pedido.comando.id,
                      c.identidad.id)).fetchone() == (1, 0, 0, 0, 1)
    r1, r2 = competidores(repositorio, pedido, pedido)
    assert r1 == r2 and r1.orden.estado.value == "Aprobada"


@pytest.mark.parametrize("primero", ["reemplazo", "intervencion"])
def test_solapamiento_intervencion_parada_y_reemplazo(repositorio_bombas, entrada, fuente, primero):
    repositorio = repositorio_bombas
    inicio = entrada.instante + timedelta(days=3 if primero == "reemplazo" else 4)
    reemplazo = nueva_orden(repositorio, entrada, inicio=inicio)
    parada = bomba_parada(nueva_orden(repositorio, entrada, equipo="B-103", inicio=inicio))
    a, b = (reemplazo, parada) if primero == "reemplazo" else (parada, reemplazo)
    borradores = [repositorio.guardar_borrador(captura) for captura in (a, b)]
    assert all(o.evaluacion.estado_propuesto.value == "Aprobada" for o in borradores)
    servicio = ServicioOrdenes(repositorio)
    aprobada = servicio.ejecutar(solicitud(a, fuente)).orden
    pedido_b = solicitud(b, fuente)
    bloqueada = servicio.ejecutar(pedido_b)
    assert (aprobada.estado.value, bloqueada.orden.estado.value) == ("Aprobada", "Borrador")
    rol = "intervenida" if primero == "reemplazo" else "reemplazo"
    assert bloqueada.recursos_faltantes == (f"bomba_{rol}_ocupada:B-103",)
    assert servicio.ejecutar(pedido_b) == bloqueada
    with repositorio.transaccion() as db:
        equipos = db.execute("""SELECT equipo FROM ordenes.reserva_bomba WHERE orden_id = %s ORDER BY equipo""",
                             (a.identidad.id,)).fetchall()
        assert equipos == ([("B-102",), ("B-103",)] if primero == "reemplazo" else [("B-103",)])
        assert db.execute("""
            SELECT (SELECT count(*) FROM ordenes.reserva_bomba WHERE orden_id = %s),
                   (SELECT count(*) FROM ordenes.reserva_material WHERE orden_id = %s),
                   (SELECT count(*) FROM ordenes.outbox WHERE orden_id = %s AND payload->>'estado' = 'Aprobada')
        """, (b.identidad.id, b.identidad.id, b.identidad.id)).fetchone() == (0, 0, 0)
    assert repositorio.obtener(b.identidad.id) == borradores[1]


@pytest.mark.parametrize(("horas", "aprobadas"), [(0, 1), (3, 1), (6, 2)])
def test_ordenes_concurrentes_sobre_bomba_parada(repositorio_bombas, entrada, fuente, horas, aprobadas):
    repo = repositorio_bombas
    inicio = entrada.instante + timedelta(days=10 + horas)
    otro_huso = timezone(timedelta(hours=-3))
    a = bomba_parada(nueva_orden(repo, entrada, inicio=inicio))
    b = bomba_parada(nueva_orden(repo, entrada, inicio=(inicio + timedelta(hours=horas)).astimezone(otro_huso)))
    for candidato in (a, b):
        repo.guardar_borrador(candidato)
    resultados = competidores(repo, solicitud(a, fuente), solicitud(b, fuente))
    assert sum(r.orden.estado.value == "Aprobada" for r in resultados) == aprobadas
    assert all(r.recursos_faltantes == ("bomba_intervenida_ocupada:B-102",) for r in resultados if r.bloqueo)
    with repo.transaccion() as db:
        filas = db.execute("""
            SELECT equipo, lower(ventana), upper(ventana) FROM ordenes.reserva_bomba
            WHERE orden_id = ANY(%s) ORDER BY lower(ventana)
        """, ([a.identidad.id, b.identidad.id],)).fetchall()
    assert len(filas) == aprobadas and all(equipo == "B-102" for equipo, *_ in filas)
    if aprobadas == 2:
        assert filas[0][2] == filas[1][1]


@pytest.mark.parametrize(("caso", "motivo"), [
    ("ausente", "ventana_intervencion_no_acreditada"),
    ("insuficiente", "duracion_intervencion_insuficiente"),
    ("iniciada", "ventana_intervencion_iniciada"),
    ("evidencia_vencida", "bomba_intervenida_no_acreditada"),
])
def test_liberacion_exige_ventana_acreditada_en_bomba_parada(repositorio_bombas, entrada, fuente, caso, motivo):
    repo = repositorio_bombas
    original = bomba_parada(nueva_orden(repo, entrada))
    borrador = repo.guardar_borrador(original)
    if caso == "evidencia_vencida":
        vencida = original.continuidad.fuente.model_copy(update={"vence_en": original.instante})
        captura = original.model_copy(update={"continuidad": original.continuidad.model_copy(update={"fuente": vencida})})
    else:
        ventana = original.continuidad.valor.intervencion
        ventanas = {
            "ausente": None,
            "insuficiente": Intervalo(desde=ventana.desde, hasta=ventana.hasta - timedelta(microseconds=1)),
            "iniciada": Intervalo(desde=ventana.desde - timedelta(seconds=1), hasta=ventana.hasta),
        }
        captura = ajustar_continuidad(original, intervencion=ventanas[caso])
    resultado = ServicioOrdenes(repo).ejecutar(solicitud(captura, fuente))
    assert resultado.orden == borrador
    assert resultado.recursos_faltantes == (motivo,)
    assert resultado.bloqueo == "recursos_no_confirmados"


def test_aprobacion_humana_con_reduccion_respeta_compromiso(repositorio_bombas, entrada, fuente):
    repo = repositorio_bombas
    inicio = entrada.instante + timedelta(days=20)
    servicio = ServicioOrdenes(repo)
    capturas = [ajustar_continuidad(nueva_orden(repo, entrada, inicio=inicio), reduce_inyeccion=True, reserva=None)
                for _ in range(2)]
    pedidos = []
    for captura in capturas:
        repo.guardar_borrador(captura)
        pendiente = servicio.ejecutar(solicitud(captura, fuente, "enviar_revision")).orden
        assert pendiente.estado.value == "PendienteAprobacion"
        actual = captura.model_copy(update={"identidad": pendiente.identidad})
        pedidos.append(solicitud(actual, fuente, "aprobar", rol="planificador").model_copy(update={
            "coordinacion": fuente("planificacion"),
        }))
    ganador, perdedor = (servicio.ejecutar(pedido) for pedido in pedidos)
    assert (ganador.orden.estado.value, perdedor.orden.estado.value) == ("Aprobada", "PendienteAprobacion")
    assert perdedor.recursos_faltantes == ("bomba_intervenida_ocupada:B-102",)
    assert servicio.ejecutar(pedidos[0]) == ganador
    with repo.transaccion() as db:
        assert db.execute("""
            SELECT orden_id, equipo FROM ordenes.reserva_bomba WHERE orden_id = ANY(%s)
        """, ([c.identidad.id for c in capturas],)).fetchall() == [(capturas[0].identidad.id, "B-102")]


def test_aprobacion_humana_exige_duracion_tecnica(repositorio_bombas, entrada, fuente, requisito_materiales):
    repo = repositorio_bombas
    captura = nueva_orden(repo, entrada)
    plan = PlanOrden(
        equipo="B-102", tareas=("NO-ESTANDAR",), materiales=(),
        tarea_manual=Hecho[TareaManual](valor=TareaManual(
            equipo="B-102", descripcion="Intervención manual", detiene=True, ejecutor="propio",
        ), fuente=fuente("planificacion")),
        requisitos_materiales=(requisito_materiales("NO-ESTANDAR", ()),),
    )
    captura = bomba_parada(ajustar_continuidad(captura, tareas=plan.tareas)).model_copy(update={"plan": plan})
    repo.guardar_borrador(captura)
    servicio = ServicioOrdenes(repo)
    pendiente = servicio.ejecutar(solicitud(captura, fuente, "enviar_revision")).orden
    actual = captura.model_copy(update={"identidad": pendiente.identidad})
    resultado = servicio.ejecutar(solicitud(actual, fuente, "aprobar", rol="planificador"))
    assert resultado.orden == pendiente
    assert resultado.recursos_faltantes == ("duracion_intervencion_no_acreditada",)


@pytest.fixture
def despacho_bombas(repositorio, entrada, fuente, kit):
    base = os.getenv("PIA3_ORDENES_OUTBOX_DB", "pia3_i49_outbox") + "_ventana"
    repo = RepositorioOrdenes(replace(repositorio.config, base=base))
    vigencia = entrada.instante + timedelta(days=5)
    captura = entrada.model_copy(update={campo: getattr(entrada, campo).model_copy(update={
        "fuente": getattr(entrada, campo).fuente.model_copy(update={"vence_en": vigencia}),
    }) for campo in ("continuidad", "ejecutor", "riesgo")})

    def fuente_vigente(origen):
        return fuente(origen, vence_en=vigencia)

    apertura(repo, kit, 10, fuente_vigente)
    return repo, captura, fuente_vigente


@pytest.mark.parametrize("demora", [timedelta(hours=6), timedelta(microseconds=1)], ids=["al_fin", "dentro_sin_margen"])
def test_outbox_no_despacha_despues_de_la_ventana(despacho_bombas, demora):
    repo, entrada, fuente_vigente = despacho_bombas
    inicio = entrada.instante if demora == timedelta(hours=6) else entrada.instante + timedelta(days=1)
    captura = nueva_orden(repo, entrada, inicio=inicio)
    repo.guardar_borrador(captura)
    assert ServicioOrdenes(repo).ejecutar(solicitud(captura, fuente_vigente)).orden.estado.value == "Aprobada"
    cola = OutboxOrdenes(repo)
    borrador = cola.reclamar()
    assert cola.empezar(borrador, entrada.instante) is not None and cola.confirmar(borrador)
    reclamo = cola.reclamar()
    assert cola.empezar(reclamo, inicio + demora) is None
    with repo.transaccion() as db:
        assert db.execute("SELECT estado, motivo FROM ordenes.outbox WHERE (orden_id, revision) = (%s, %s)",
                          (reclamo.orden_id, reclamo.revision)).fetchone() == (
                              "bloqueado", "ventana_intervencion_insuficiente_al_despacho",
                          )
        assert db.execute("SELECT count(*) FROM ordenes.reserva_bomba WHERE orden_id = %s AND liberada_en IS NULL",
                          (reclamo.orden_id,)).fetchone() == (2,)


def test_outbox_espera_ventana_y_ejecucion_anterior_acreditada(despacho_bombas):
    repo, entrada, fuente = despacho_bombas
    inicio = entrada.instante + timedelta(days=2)
    sucesiva = inicio + timedelta(hours=6)
    a, b = [nueva_orden(repo, entrada, inicio=desde) for desde in (inicio, sucesiva)]
    servicio = ServicioOrdenes(repo)
    cola = OutboxOrdenes(repo)

    def aprobar_y_publicar_borrador(captura):
        repo.guardar_borrador(captura)
        aprobada = servicio.ejecutar(solicitud(captura, fuente)).orden
        assert aprobada.estado.value == "Aprobada"
        borrador = cola.reclamar()
        assert (borrador.orden_id, borrador.revision) == (aprobada.identidad.id, 0)
        assert cola.empezar(borrador, entrada.instante) and cola.confirmar(borrador)
        return aprobada

    def reintentar(orden_id):
        with repo.transaccion() as db:
            db.execute("UPDATE ordenes.outbox SET proximo_intento = clock_timestamp() WHERE orden_id = %s AND revision = 1",
                       (orden_id,))

    aprobada = aprobar_y_publicar_borrador(a)
    assert cola.empezar(cola.reclamar(), inicio - timedelta(microseconds=1)) is None
    reintentar(a.identidad.id)
    reclamo = cola.reclamar()
    assert cola.empezar(reclamo, inicio) is not None and cola.fallar(reclamo, sin_envio=False)
    aprobar_y_publicar_borrador(b)
    siguiente = cola.reclamar()
    assert (siguiente.orden_id, siguiente.revision) == (b.identidad.id, 1)
    assert cola.empezar(siguiente, sucesiva) is None
    with repo.transaccion() as db:
        assert db.execute("SELECT estado, motivo, intentos FROM ordenes.outbox WHERE (orden_id, revision) = (%s, 1)",
                          (b.identidad.id,)).fetchone() == ("pendiente", "ejecucion_anterior_sin_conciliar", 0)

    ejecutar = solicitud(a.model_copy(update={"identidad": aprobada.identidad, "instante": sucesiva}), fuente,
                         "registrar_ejecucion").model_copy(update={"cierre": CierreVerificado(
                             identidad=aprobada.identidad, nota_id="NOTA-PR50", diferencias_pendientes=False,
                             fuente=fuente("ejecucion"),
                         )})
    with pytest.raises(ConflictoOrden, match="conciliación"):
        servicio.ejecutar(ejecutar)
    cola.conciliar(ConciliacionEnvio(
        id=f"REC-{uuid4().hex}", orden_id=a.identidad.id, revision=1, resultado="enviado", emisor_inactivo=True,
        autoridad=Autoridad(actor_id="planificador", rol="planificador", acreditacion=fuente("identidad")),
        evidencia=fuente("ejecucion"), instante=sucesiva,
    ))
    with repo.transaccion() as db:
        assert db.execute("SELECT liberada_en FROM ordenes.reserva_bomba WHERE orden_id = %s",
                          (a.identidad.id,)).fetchall() == [(None,), (None,)]
    resuelto = servicio.ejecutar(ejecutar)
    assert resuelto.orden.estado.value == "Ejecutada" and servicio.ejecutar(ejecutar) == resuelto
    with repo.transaccion() as db:
        assert db.execute("SELECT liberada_en FROM ordenes.reserva_bomba WHERE orden_id = %s",
                          (a.identidad.id,)).fetchall() == [(sucesiva,), (sucesiva,)]
    cierre = cola.reclamar()
    if cierre.orden_id == a.identidad.id:
        assert cierre.revision == 2 and cola.empezar(cierre, sucesiva) and cola.confirmar(cierre)
        reintentar(b.identidad.id)
        cierre = cola.reclamar()
    assert (cierre.orden_id, cierre.revision) == (b.identidad.id, 1)
    assert cola.empezar(cierre, sucesiva) is not None


def test_outbox_fencing_ambiguedad_reenvio_y_vigencia(repositorio, entrada, fuente, kit):
    base_outbox = os.getenv("PIA3_ORDENES_OUTBOX_DB", "pia3_i49_outbox")
    if not base_outbox.startswith("pia3_i49_"):
        pytest.fail("El ensayo de outbox requiere su base aislada")
    config = replace(repositorio.config, base=base_outbox)
    repo = RepositorioOrdenes(config)
    entrada = nueva_orden(repo, entrada)
    apertura(repo, kit, 1, fuente)
    repo.guardar_borrador(entrada)
    servicio = ServicioOrdenes(repo)
    resultado = servicio.ejecutar(solicitud(entrada, fuente))
    assert resultado.orden.estado.value == "Aprobada"
    cola = OutboxOrdenes(repo)
    barrera = Barrier(2)

    def reclamar():
        barrera.wait(timeout=10)
        return OutboxOrdenes(RepositorioOrdenes(config)).reclamar()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futuros = [pool.submit(reclamar) for _ in range(2)]
        reclamos = [futuro.result() for futuro in futuros]
    efectivos = [reclamo for reclamo in reclamos if reclamo is not None]
    assert len(efectivos) == 1
    preliminar = efectivos[0]
    assert preliminar.revision == 0 and cola.reclamar() is None

    def vencer(reclamo):
        with repo.transaccion() as db:
            db.execute("""
                UPDATE ordenes.outbox SET lease_hasta = clock_timestamp() - interval '1 second'
                WHERE orden_id = %s AND revision = %s
            """, (reclamo.orden_id, reclamo.revision))
        assert cola.recuperar() == 1

    vencer(preliminar)
    assert cola.empezar(preliminar, entrada.instante) is None
    primero = cola.reclamar()
    emitido = cola.empezar(primero, entrada.instante)
    assert emitido.reclamo.revision == 0
    assert desde_jsonb(OrdenSistema, documento(emitido.payload)) == emitido.payload
    vencer(primero)
    assert not cola.confirmar(primero) and cola.reclamar() is None

    evidencia = ConciliacionEnvio(
        id=f"REC-{uuid4().hex}", orden_id=entrada.identidad.id, revision=0, resultado="sin_envio",
        emisor_inactivo=True, autoridad=Autoridad(
            actor_id="planificador", rol="planificador", acreditacion=fuente("identidad"),
        ),
        evidencia=fuente("ejecucion"), instante=entrada.instante,
    )
    cola.conciliar(evidencia)
    cola.conciliar(evidencia)
    repetido = cola.reclamar()
    assert cola.empezar(repetido, entrada.instante).payload == emitido.payload
    assert cola.fallar(repetido, sin_envio=True)
    assert cola.reclamar() is None
    with repo.transaccion() as db:
        db.execute("""
            UPDATE ordenes.outbox SET proximo_intento = clock_timestamp() WHERE orden_id = %s AND revision = 0
        """, (entrada.identidad.id,))
    reintento = cola.reclamar()
    assert cola.empezar(reintento, entrada.instante).payload == emitido.payload
    assert cola.confirmar(reintento)
    aprobado = cola.reclamar()
    assert aprobado.revision == 1
    assert cola.empezar(aprobado, entrada.instante).payload.estado.value == "Aprobada"
    vencer(aprobado)
    identidad_aprobada = resultado.orden.identidad
    ejecutar = solicitud(entrada.model_copy(update={"identidad": identidad_aprobada}), fuente, "registrar_ejecucion")
    ejecutar = ejecutar.model_copy(update={"cierre": CierreVerificado(
        identidad=identidad_aprobada, nota_id="NOTA-LAB", diferencias_pendientes=False, fuente=fuente("ejecucion"),
    )})
    with pytest.raises(ConflictoOrden, match="conciliación"):
        servicio.ejecutar(ejecutar)
    assert repo.obtener(entrada.identidad.id) == resultado.orden
    cola.conciliar(evidencia.model_copy(update={"id": f"REC-{uuid4().hex}", "revision": 1}))
    aprobado = cola.reclamar()
    assert cola.empezar(aprobado, entrada.instante + timedelta(hours=1)) is None
    with repo.transaccion() as db:
        assert db.execute("""
            SELECT estado, motivo FROM ordenes.outbox WHERE orden_id = %s AND revision = 1
        """, (entrada.identidad.id,)).fetchone() == ("bloqueado", "autorizacion_fuera_de_vigencia")
        assert db.execute("""
            SELECT liberada_en FROM ordenes.reserva_material WHERE orden_id = %s
        """, (entrada.identidad.id,)).fetchone() == (None,)
        assert db.execute("""
            SELECT liberada_en FROM ordenes.reserva_bomba WHERE orden_id = %s
        """, (entrada.identidad.id,)).fetchall() == [(None,), (None,)]
