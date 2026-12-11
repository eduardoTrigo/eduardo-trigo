from contextlib import nullcontext
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from planta_contrato import EstadoOrden
from pydantic import ValidationError

from sistema.auditoria import diario_desde_entorno
from sistema.auditoria_postgres import leer_diario
from sistema.ordenes.estados import (
    Autoridad,
    CierreVerificado,
    ComandoTransicion,
    HabilitaVerificada,
    LiberacionEjecucion,
    OrdenTrabajo,
    TransicionInvalida,
    aplicar_transicion,
    crear_borrador,
)
from sistema.ordenes.modelos import AplicabilidadTareas, ContinuidadVerificada, Ejecutor, Hecho, PlanOrden
from sistema.ordenes.outbox import _motivo_aprobacion
from sistema.ordenes.persistencia import RepositorioOrdenes, documento
from sistema.ordenes.proyeccion import proyectar_orden
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion, RevisionInspeccion, RiesgoEstructural, evaluar_aprobacion, riesgo_resuelto
from sistema.ordenes.servicio import ServicioOrdenes, SolicitudComando


@pytest.fixture
def autoridad(fuente):
    def crear(rol):
        return Autoridad(actor_id=f"actor-{rol}", rol=rol, acreditacion=fuente("identidad"))
    return crear


@pytest.fixture
def borrador(entrada):
    return crear_borrador(entrada)


def comando(orden, accion, **cambios):
    datos = {
        "id": f"CMD-{orden.identidad.revision}", "orden_id": orden.identidad.id,
        "revision_esperada": orden.identidad.revision, "ts": orden.ts, "accion": accion,
    }
    return ComandoTransicion(**(datos | cambios))


def liberacion(orden, crear_fuente, **cambios):
    datos = {"identidad": orden.identidad, "plan": orden.plan, "fuente": crear_fuente("liberacion")}
    return LiberacionEjecucion(**(datos | cambios))


def cierre(orden, fuente, **cambios):
    datos = {
        "identidad": orden.identidad, "nota_id": "CIERRE-01",
        "diferencias_pendientes": False, "fuente": fuente("ejecucion"),
    }
    return CierreVerificado(**(datos | cambios))


def habilita(orden, fuente, **cambios):
    datos = {
        "identidad": orden.identidad, "nota_id": orden.cierre.nota_id, "numero": "HAB-2026-0001",
        "monto_usd": Decimal("320.00"), "fuente": fuente("certificacion"),
    }
    return HabilitaVerificada(**(datos | cambios))


def test_inspeccion_incierta_requiere_confirmacion_de_la_revision(entrada, autoridad, fuente, requisito_materiales):
    equipo, tareas = entrada.plan.equipo, ("I-VIB",)
    revision = RevisionInspeccion(huella="a" * 64, motivo="Revisión semántica incierta")
    plan = PlanOrden(equipo=equipo, tareas=tareas, materiales=(), citas=("MBP-4 §13.2",),
                     aplicabilidad=Hecho[AplicabilidadTareas](
                         valor=AplicabilidadTareas(equipo=equipo, tareas=tareas), fuente=fuente("planificacion")),
                     requisitos_materiales=(requisito_materiales("I-VIB", ()),))
    evaluacion = EvaluacionAprobacion(
        identidad=entrada.identidad, catalogo=entrada.catalogo, plan=plan, instante=entrada.instante,
        revision_inspeccion=revision, riesgo=entrada.riesgo,
        continuidad=Hecho[ContinuidadVerificada](valor=ContinuidadVerificada(
            equipo=equipo, tareas=tareas, detiene_equipo=False, reduce_inyeccion=False,
        ), fuente=fuente("planta")),
        ejecutor=Hecho[Ejecutor](valor=Ejecutor(tipo="contratista", nombre="Servipat"), fuente=fuente("planificacion")),
    )
    borrador = crear_borrador(evaluacion)
    assert borrador.evaluacion.publicable and borrador.revision_inspeccion == revision
    with pytest.raises(TransicionInvalida, match="requiere revisión humana"):
        aplicar_transicion(borrador, comando(borrador, "aprobar_automaticamente"), autoridad("sistema"),
                           evaluacion=evaluacion)
    pendiente = aplicar_transicion(borrador, comando(borrador, "enviar_revision"), autoridad("sistema"),
                                  evaluacion=evaluacion)
    assert pendiente.estado == EstadoOrden.pendiente
    actual = evaluacion.model_copy(update={"identidad": pendiente.identidad})
    for huella in (None, "b" * 64):
        with pytest.raises(TransicionInvalida, match="Confirma la revisión"):
            aplicar_transicion(pendiente, comando(pendiente, "aprobar", motivo="Verifiqué el corte",
                                                 confirmacion_revision_inspeccion=huella), autoridad("planificador"),
                               evaluacion=actual)
    cmd = comando(pendiente, "aprobar", motivo="Verifiqué el corte", confirmacion_revision_inspeccion=revision.huella)
    fuente_liberacion = fuente("liberacion", referencia=cmd.id, revision=str(cmd.revision_esperada),
                               observada_en=cmd.ts)
    aprobada = aplicar_transicion(pendiente, cmd, autoridad("planificador"), evaluacion=actual,
                                  liberacion=liberacion(pendiente, fuente, fuente=fuente_liberacion))
    assert aprobada.estado == EstadoOrden.aprobada and aprobada.revision_inspeccion.veredicto == "incierto"
    assert OrdenTrabajo.model_validate_json(aprobada.model_dump_json()) == aprobada


def test_inspeccion_fundada_puede_esperar_sin_plan_mqtt(entrada, autoridad):
    plan = PlanOrden(equipo=entrada.plan.equipo, tareas=("I-VIB",), materiales=(), citas=("MBP-4 §13.2",))
    revision = RevisionInspeccion(huella="a" * 64, motivo="Causa indeterminada")
    evaluacion = EvaluacionAprobacion(identidad=entrada.identidad, catalogo=entrada.catalogo, plan=plan,
                                     instante=entrada.instante, revision_inspeccion=revision)
    borrador = crear_borrador(evaluacion)
    assert borrador.plan is None
    pendiente = aplicar_transicion(borrador, comando(borrador, "enviar_revision"), autoridad("sistema"),
                                  evaluacion=evaluacion)
    assert pendiente.estado == EstadoOrden.pendiente and pendiente.plan is None
    assert pendiente.motivo and pendiente.revision_inspeccion == revision
    assert OrdenTrabajo.model_validate_json(pendiente.model_dump_json()) == pendiente
    with pytest.raises(ValueError, match="plan publicable"):
        proyectar_orden(pendiente)
    with pytest.raises(TransicionInvalida, match="plan publicable"):
        aplicar_transicion(pendiente, comando(pendiente, "aprobar"), autoridad("planificador"))
    rechazada = aplicar_transicion(pendiente, comando(pendiente, "rechazar", motivo="Evidencia insuficiente"),
                                  autoridad("planificador"))
    assert rechazada.estado == EstadoOrden.rechazada


@pytest.mark.parametrize("accion", ["aprobar", "aprobar_automaticamente"])
def test_servicio_conserva_el_alcance_de_antecedentes_graves(entrada, instante, fuente, autoridad, monkeypatch, accion):
    identidad = entrada.identidad.model_copy(update={"equipo_observado": "B-103"})
    entrada = entrada.model_copy(update={"identidad": identidad})
    graves = tuple(entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural](
        valor=RiesgoEstructural(equipo=equipo, resultado="grave"),
        fuente=fuente("vision_validada", observada_en=instante - timedelta(minutes=2)),
    )}) for equipo in (entrada.plan.equipo, identidad.equipo_observado))
    orden = crear_borrador(graves[0])
    historicas = graves[:1]
    if accion == "aprobar":
        # El último snapshot grave apoya el descarte de B-102, pero existe un antecedente previo de B-103.
        historicas = graves
        orden = aplicar_transicion(orden, comando(orden, "enviar_revision"), autoridad("sistema"), evaluacion=graves[0])

    evaluacion = entrada.model_copy(update={"identidad": orden.identidad})
    solicitud = SolicitudComando(comando=comando(orden, accion, motivo="Revisión de evidencia"), evaluacion=evaluacion,
                                 autoridad=autoridad("planificador" if accion == "aprobar" else "sistema"))
    recursos = SimpleNamespace(entrada=evaluacion, decision=evaluar_aprobacion(evaluacion), faltantes=(),
                               materiales=(), comprometer=Mock())
    capturar = Mock(return_value=recursos)
    monkeypatch.setattr("sistema.ordenes.servicio.capturar_recursos", capturar)
    repo = RepositorioOrdenes(None)
    monkeypatch.setattr(repo, "_snapshot", lambda *_: graves[0])
    monkeypatch.setattr(repo, "_avanzar", Mock())
    monkeypatch.setattr(repo, "_encolar", Mock())
    db = Mock()
    db.execute.return_value.fetchone.return_value = (documento(historicas[0]),)
    db.execute.return_value.fetchall.return_value = [(documento(h),) for h in historicas]

    resultado = ServicioOrdenes(repo)._ejecutar(db, orden, solicitud)
    capturar.assert_called_once_with(db, evaluacion, orden.plan, solicitud.almacen, None, para_ejecucion=True)
    assert resultado.orden == orden and resultado.bloqueo == "riesgo_estructural_no_resuelto"
    recursos.comprometer.assert_not_called()
    repo._encolar.assert_not_called()

    # Una aprobación almacenada con la política anterior también se revalida antes del despacho.
    orden_legacy = crear_borrador(evaluacion) if accion == "aprobar_automaticamente" else orden
    previa = aplicar_transicion(orden_legacy, solicitud.comando, solicitud.autoridad, evaluacion=evaluacion,
                                liberacion=liberacion(orden_legacy, fuente))
    monkeypatch.setattr(RepositorioOrdenes, "_snapshot", staticmethod(lambda *_: graves[0]))
    reclamo = SimpleNamespace(orden_id=previa.identidad.id, revision=previa.identidad.revision)
    bloqueo = _motivo_aprobacion(db, reclamo, documento(proyectar_orden(previa)), instante, instante + timedelta(minutes=5),
                                 documento(previa), documento(evaluacion), previa.costo_repuestos_usd, instante)
    assert bloqueo == "riesgo_estructural_no_resuelto"


def test_transicion_exige_revision_si_el_borrador_registro_danio_grave(entrada, instante, fuente, autoridad):
    grave = entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural](
        valor=RiesgoEstructural(equipo=entrada.plan.equipo, resultado="grave"),
        fuente=fuente("vision_validada", observada_en=instante - timedelta(minutes=2)),
    )})
    borrador = crear_borrador(grave)
    assert evaluar_aprobacion(entrada).estado_propuesto == EstadoOrden.aprobada
    with pytest.raises(TransicionInvalida, match="daño estructural grave"):
        aplicar_transicion(borrador, comando(borrador, "aprobar_automaticamente"), autoridad("sistema"),
                           evaluacion=entrada, liberacion=liberacion(borrador, fuente))


def test_borrador_solo_admite_transiciones_y_automatismo_exige_liberacion(borrador, entrada, autoridad, fuente):
    evaluacion = evaluar_aprobacion(entrada)
    with pytest.raises(ValidationError):
        OrdenTrabajo(identidad=borrador.identidad, ts=borrador.ts, plan=borrador.plan, estado=EstadoOrden.aprobada)
    cmd = comando(borrador, "aprobar_automaticamente")
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(borrador, cmd, autoridad("sistema"), evaluacion=entrada)
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(borrador, cmd, autoridad("sistema"), evaluacion=evaluacion,
                           liberacion=liberacion(borrador, fuente))
    aprobada = aplicar_transicion(borrador, cmd, autoridad("sistema"), evaluacion=entrada,
                                  liberacion=liberacion(borrador, fuente))
    assert aprobada.estado == EstadoOrden.aprobada
    assert aprobada.identidad.revision == borrador.identidad.revision + 1
    assert aprobada.identidad.id == borrador.identidad.id
    assert aprobada.identidad.correlation_id == borrador.identidad.correlation_id
    assert aprobada.identidad.evento_ids == borrador.identidad.evento_ids
    assert aprobada.ultima_transicion.comando == cmd
    assert aprobada.evaluacion == evaluacion
    assert borrador.estado == EstadoOrden.borrador


@pytest.mark.parametrize("problema", ["rol", "id", "revision", "tiempo", "autoridad_vencida", "recurso_ajeno",
                                        "plan_distinto", "evaluacion_vencida", "evaluacion_ajena",
                                        "evaluacion_pendiente", "recurso_vencido"])
def test_rechaza_cambio_de_identidad_revision_o_autoridad(borrador, entrada, autoridad, fuente, problema):
    principal = autoridad("supervisor" if problema == "rol" else "sistema")
    recurso = liberacion(borrador, fuente)
    datos = {}
    if problema == "id":
        datos["orden_id"] = "OT-OTRA"
    if problema == "revision":
        datos["revision_esperada"] = 1
    if problema == "tiempo":
        datos["ts"] = borrador.ts - timedelta(seconds=1)
    if problema == "autoridad_vencida":
        principal = principal.model_copy(update={"acreditacion": fuente("identidad", vence_en=borrador.ts)})
    if problema == "recurso_ajeno":
        recurso = liberacion(borrador, fuente, identidad=borrador.identidad.model_copy(update={"id": "OT-OTRA"}))
    if problema == "plan_distinto":
        recurso = liberacion(borrador, fuente, plan=borrador.plan.model_copy(update={"reduce_inyeccion": True}))
    if problema == "evaluacion_vencida":
        entrada = entrada.model_copy(update={"instante": entrada.instante - timedelta(seconds=1)})
    if problema == "evaluacion_ajena":
        entrada = entrada.model_copy(update={"identidad": entrada.identidad.model_copy(update={"id": "OT-OTRA"})})
    if problema == "evaluacion_pendiente":
        entrada = entrada.model_copy(update={"riesgo": Hecho[RiesgoEstructural]()})
    if problema == "recurso_vencido":
        recurso = liberacion(borrador, fuente, fuente=fuente("liberacion", vence_en=borrador.ts))
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(borrador, comando(borrador, "aprobar_automaticamente", **datos),
                           principal, evaluacion=entrada, liberacion=recurso)


def test_liberacion_no_suple_una_reserva_mas_corta_que_las_tareas(borrador, entrada, autoridad, fuente):
    impacto = entrada.continuidad.valor
    corto = impacto.intervencion.model_copy(update={"hasta": entrada.instante + timedelta(hours=1)})
    reserva = impacto.reserva.model_copy(update={"disponibilidad": corto})
    continuidad = entrada.continuidad.model_copy(update={"valor": impacto.model_copy(update={
        "intervencion": corto, "reserva": reserva,
    })})
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(
            borrador, comando(borrador, "aprobar_automaticamente"), autoridad("sistema"),
            evaluacion=entrada.model_copy(update={"continuidad": continuidad}), liberacion=liberacion(borrador, fuente),
        )
    assert proyectar_orden(borrador).estado == EstadoOrden.borrador


@pytest.mark.parametrize("instante", [datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/New_York"))])
def test_no_reutiliza_evaluacion_expirada_en_hora_local_repetida(borrador, entrada, instante, fuente):
    segundo_instante = instante.replace(fold=1)
    limite = instante + timedelta(hours=2)
    autoridad = Autoridad(
        actor_id="sistema", rol="sistema", acreditacion=fuente("identidad", vence_en=limite),
    )
    recurso = liberacion(borrador, fuente, fuente=fuente("liberacion", vence_en=limite))
    assert not entrada.continuidad.fuente.vigente(segundo_instante)
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(
            borrador, comando(borrador, "aprobar_automaticamente", ts=segundo_instante), autoridad,
            evaluacion=entrada, liberacion=recurso,
        )


@pytest.fixture
def pendiente(borrador, entrada, autoridad, fuente):
    entrada = entrada.model_copy(update={
        "riesgo": Hecho[RiesgoEstructural](
            valor=RiesgoEstructural(equipo="B-102", resultado="grave"), fuente=fuente("inspeccion"),
        ),
    })
    return aplicar_transicion(borrador, comando(borrador, "enviar_revision"), autoridad("sistema"), evaluacion=entrada)


def test_planificador_decide_pendiente_y_acredita_motivo_en_caso_grave(pendiente, entrada, autoridad, fuente):
    assert pendiente.estado == EstadoOrden.pendiente
    assert "Daño estructural grave" in pendiente.motivo
    cmd = comando(pendiente, "aprobar")
    recurso = liberacion(pendiente, fuente)
    vigente = entrada.model_copy(update={"identidad": pendiente.identidad})
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(pendiente, cmd, autoridad("planificador"), evaluacion=vigente, liberacion=recurso)
    fundado = comando(pendiente, "aprobar", motivo="Revisión y condiciones aprobadas")
    with pytest.raises(TransicionInvalida, match="esta revisión"):
        aplicar_transicion(pendiente, fundado, autoridad("planificador"), liberacion=recurso)
    aprobada = aplicar_transicion(
        pendiente, fundado, autoridad("planificador"), evaluacion=vigente, liberacion=recurso,
    )
    assert aprobada.estado == EstadoOrden.aprobada
    assert aprobada.evaluacion == pendiente.evaluacion
    assert aprobada.evaluacion_aprobacion == evaluar_aprobacion(vigente)
    assert aprobada.liberacion == recurso
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(pendiente, comando(pendiente, "rechazar"), autoridad("planificador"))
    rechazada = aplicar_transicion(
        pendiente, comando(pendiente, "rechazar", motivo="Daño grave"), autoridad("planificador"),
    )
    assert rechazada.estado == EstadoOrden.rechazada and rechazada.motivo == "Daño grave"


@pytest.fixture
def aprobada(borrador, entrada, autoridad, fuente):
    return aplicar_transicion(
        borrador, comando(borrador, "aprobar_automaticamente"), autoridad("sistema"),
        evaluacion=entrada, liberacion=liberacion(borrador, fuente),
    )


@pytest.fixture
def ejecutada(aprobada, autoridad, fuente):
    return aplicar_transicion(aprobada, comando(aprobada, "registrar_ejecucion"), autoridad("sistema"),
                              cierre=cierre(aprobada, fuente))


def test_ejecucion_acreditada_y_cierre_propio_por_supervisor(aprobada, ejecutada, autoridad, fuente):
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(aprobada, comando(aprobada, "registrar_ejecucion"), autoridad("sistema"))
    cierre_ajeno = cierre(aprobada, fuente, identidad=aprobada.identidad.model_copy(update={"id": "OT-OTRA"}))
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(aprobada, comando(aprobada, "registrar_ejecucion"), autoridad("sistema"), cierre=cierre_ajeno)
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(ejecutada, comando(ejecutada, "cerrar"), autoridad("inspector"))
    cerrada = aplicar_transicion(ejecutada, comando(ejecutada, "cerrar"), autoridad("supervisor"))
    assert cerrada.estado == EstadoOrden.cerrada
    assert cerrada.cierre.nota_id == "CIERRE-01"
    assert proyectar_orden(ejecutada).estado == EstadoOrden.ejecutada
    assert proyectar_orden(cerrada).estado == EstadoOrden.cerrada


@pytest.fixture
def ejecutada_contratista(entrada, autoridad, fuente, requisito_materiales):
    plan = PlanOrden(
        equipo="B-102", tareas=("I-VIB",), materiales=(),
        requisitos_materiales=(requisito_materiales("I-VIB", ()),),
        aplicabilidad=Hecho[AplicabilidadTareas](
            valor=AplicabilidadTareas(equipo="B-102", tareas=("I-VIB",)), fuente=fuente("planificacion"),
        ),
    )
    continuidad = entrada.continuidad.model_copy(update={
        "valor": entrada.continuidad.valor.model_copy(update={"tareas": plan.tareas, "detiene_equipo": False}),
    })
    entrada = entrada.model_copy(update={
        "plan": plan, "ejecutor": Hecho[Ejecutor](
            valor=Ejecutor(tipo="contratista", nombre="Servipat"), fuente=fuente("planificacion"),
        ), "continuidad": continuidad,
    })
    borrador = crear_borrador(entrada)
    pendiente = aplicar_transicion(
        borrador, comando(borrador, "enviar_revision"), autoridad("sistema"), evaluacion=entrada,
    )
    aprobada = aplicar_transicion(
        pendiente, comando(pendiente, "aprobar", motivo="Trabajo de contratación autorizado"),
        autoridad("planificador"), evaluacion=entrada.model_copy(update={"identidad": pendiente.identidad}),
        liberacion=liberacion(pendiente, fuente),
    )
    return aplicar_transicion(
        aprobada, comando(aprobada, "registrar_ejecucion"), autoridad("sistema"),
        cierre=cierre(aprobada, fuente, diferencias_pendientes=True),
    )


def test_observacion_aclaracion_y_certificacion_con_evidencias(ejecutada_contratista, autoridad, fuente):
    orden = ejecutada_contratista
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(orden, comando(orden, "cerrar"), autoridad("supervisor"))
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(orden, comando(orden, "certificar"), autoridad("inspector"), habilita=habilita(orden, fuente))
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(orden, comando(orden, "observar"), autoridad("inspector"))
    observada = aplicar_transicion(
        orden, comando(orden, "observar", motivo="Diferencias pendientes"), autoridad("inspector"),
    )
    assert observada.estado == EstadoOrden.observada
    assert proyectar_orden(observada).motivo == "Diferencias pendientes"
    assert proyectar_orden(observada).habilita is None
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(
            observada, comando(observada, "conciliar_aclaracion"), autoridad("sistema"),
            cierre=cierre(observada, fuente),
        )
    corregida = aplicar_transicion(
        observada, comando(observada, "conciliar_aclaracion"), autoridad("sistema"),
        cierre=cierre(observada, fuente, nota_id="CIERRE-02"),
    )
    assert corregida.estado == EstadoOrden.ejecutada
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(corregida, comando(corregida, "certificar"), autoridad("inspector"))
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(
            corregida, comando(corregida, "certificar"), autoridad("inspector"),
            habilita=habilita(corregida, fuente, nota_id="CIERRE-01"),
        )
    certificada = aplicar_transicion(
        corregida, comando(corregida, "certificar"), autoridad("inspector"), habilita=habilita(corregida, fuente),
    )
    assert certificada.estado == EstadoOrden.certificada
    assert certificada.habilita.monto_usd == Decimal(320)
    mensaje = proyectar_orden(certificada)
    assert mensaje.habilita == "HAB-2026-0001"
    assert mensaje.monto_habilita_usd == 320.0


@pytest.mark.parametrize(("origen", "accion", "rol"), [
    ("borrador", "registrar_ejecucion", "sistema"),
    ("borrador", "aprobar", "planificador"),
    ("pendiente", "aprobar_automaticamente", "sistema"),
    ("pendiente", "registrar_ejecucion", "sistema"),
    ("aprobada", "rechazar", "planificador"),
    ("aprobada", "enviar_revision", "sistema"),
    ("ejecutada", "aprobar", "planificador"),
    ("ejecutada", "observar", "inspector"),
    ("ejecutada", "certificar", "inspector"),
    ("ejecutada_contratista", "cerrar", "supervisor"),
])
def test_matriz_transiciones_prohibidas(origen, accion, rol, request, autoridad):
    orden = request.getfixturevalue(origen)
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(orden, comando(orden, accion), autoridad(rol))


def test_rechaza_reuso_de_id_aunque_rev_y_accion_sean_validas(aprobada, autoridad, fuente):
    cmd = comando(aprobada, "registrar_ejecucion", id=aprobada.ultima_transicion.comando.id)
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(aprobada, cmd, autoridad("sistema"), cierre=cierre(aprobada, fuente))


def test_estado_terminal_no_admite_nuevas_transiciones(ejecutada, autoridad):
    terminal = aplicar_transicion(ejecutada, comando(ejecutada, "cerrar"), autoridad("supervisor"))
    for accion in ("enviar_revision", "aprobar_automaticamente", "aprobar", "rechazar",
                   "registrar_ejecucion", "cerrar", "observar", "conciliar_aclaracion", "certificar"):
        with pytest.raises(TransicionInvalida):
            aplicar_transicion(terminal, comando(terminal, accion), autoridad("supervisor"))


def test_adaptador_de_comandos_no_acepta_autoridad_o_liberacion_de_un_json(borrador, entrada, autoridad, fuente):
    cmd = comando(borrador, "aprobar_automaticamente")
    actor = autoridad("sistema")
    recurso = liberacion(borrador, fuente)
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(borrador, cmd, actor.model_dump(), evaluacion=entrada, liberacion=recurso)
    with pytest.raises(TransicionInvalida):
        aplicar_transicion(borrador, cmd, actor, evaluacion=entrada, liberacion=recurso.model_dump())


@pytest.mark.parametrize("estado_visual,fase,acepta,automatico,permite", [
    ("sin_fotos", "marcha", True, False, True),
    ("sin_fotos", "marcha", False, False, False),
    ("sin_fotos", "marcha", True, True, False),
    ("sin_fotos", "disparo", True, False, False),
    ("fotos_pendientes", "marcha", True, False, False),
    ("evidencia_insuficiente", "marcha", True, False, False),
    ("evidencia_contradictoria", "marcha", True, False, False),
    ("indicios_danio", "marcha", True, False, False),
    ("grave_confirmado", "marcha", True, False, False),
    (None, "marcha", True, False, False),
])
def test_riesgo_ivib_sin_fotos_requiere_revision_expresa(
    entrada, fuente, requisito_materiales, estado_visual, fase, acepta, automatico, permite, monkeypatch,
):
    equipo, tareas = entrada.plan.equipo, ("I-VIB",)
    plan = PlanOrden(
        equipo=equipo, tareas=tareas, materiales=(), citas=("MBP-4 §13.2",),
        aplicabilidad=Hecho[AplicabilidadTareas](
            valor=AplicabilidadTareas(equipo=equipo, tareas=tareas), fuente=fuente("planificacion")),
        requisitos_materiales=(requisito_materiales("I-VIB", ()),),
    )
    captura = EvaluacionAprobacion(
        identidad=entrada.identidad, catalogo=entrada.catalogo, plan=plan, instante=entrada.instante,
        revision_inspeccion=RevisionInspeccion(huella="a" * 64, motivo="Causa indeterminada"),
        estado_riesgo_visual=estado_visual,
        continuidad=Hecho[ContinuidadVerificada](valor=ContinuidadVerificada(
            equipo=equipo, tareas=tareas, detiene_equipo=False, reduce_inyeccion=False, estado_bomba=fase,
        ), fuente=fuente("planta")),
        ejecutor=Hecho[Ejecutor](valor=Ejecutor(tipo="contratista", nombre="Servipat"), fuente=fuente("planificacion")),
    )
    decision = evaluar_aprobacion(captura)
    assert decision.estado_propuesto == EstadoOrden.pendiente
    assert riesgo_resuelto((), captura, decision, automatico=automatico, acepta_incertidumbre=acepta) is permite
    assert not riesgo_resuelto((entrada,), captura, decision, acepta_incertidumbre=True)
    if permite:
        actor = Autoridad(actor_id="planificador", rol="planificador", acreditacion=fuente("identidad"))
        sistema = Autoridad(actor_id="sistema", rol="sistema", acreditacion=fuente("identidad"))
        borrador = crear_borrador(captura)
        orden = aplicar_transicion(borrador, comando(borrador, "enviar_revision"), sistema, evaluacion=captura)
        cmd = comando(orden, "aprobar", motivo="Revisión de marcha e incertidumbre",
                      confirmacion_revision_inspeccion=captura.revision_inspeccion.huella)
        actual = captura.model_copy(update={"identidad": orden.identidad})
        respaldo = liberacion(orden, fuente, fuente=fuente("liberacion", referencia=cmd.id,
                                                        revision=str(cmd.revision_esperada), observada_en=cmd.ts))
        with pytest.raises(TransicionInvalida, match="riesgo estructural"):
            aplicar_transicion(orden, cmd, actor, evaluacion=actual, liberacion=respaldo)
        confirmado = cmd.model_copy(update={"confirmacion_ivib_sin_fotos": "incertidumbre_y_condiciones_revisadas"})
        aprobada = aplicar_transicion(orden, confirmado, actor, evaluacion=actual, liberacion=respaldo)
        assert aprobada.estado == EstadoOrden.aprobada
        assert aprobada.evaluacion_aprobacion.estado_riesgo_visual == "sin_fotos"
        assert "riesgo_estructural_no_verificado" in {m.codigo for m in aprobada.evaluacion_aprobacion.motivos}
        assert OrdenTrabajo.model_validate_json(aprobada.model_dump_json()) == aprobada

        monkeypatch.setattr(RepositorioOrdenes, "_snapshot", lambda *_: actual)
        monkeypatch.setattr(RepositorioOrdenes, "_antecedentes_graves", lambda *_: ())
        monkeypatch.setattr("sistema.ordenes.outbox.InboxOrdenes.fijar_revision", lambda *_: 2)
        corte = SimpleNamespace(nodo="aprobada", comandos_confirmados=(cmd.id,), estado={"caso": {"recibidas": 1}})
        monkeypatch.setattr("sistema.ordenes.outbox.RepositorioCheckpoints._obtener", lambda *_: corte)
        reclamo = SimpleNamespace(orden_id=orden.identidad.id, revision=aprobada.identidad.revision)
        motivo = _motivo_aprobacion(
            Mock(), reclamo, documento(proyectar_orden(aprobada)), respaldo.fuente.observada_en,
            respaldo.fuente.vence_en, documento(aprobada), documento(actual),
            aprobada.costo_repuestos_usd, cmd.ts,
        )
        assert motivo == "evidencia_despacho_no_acreditada"


def test_servicio_mantiene_aprobada_tras_cierre_propio_no_conciliado(aprobada, autoridad, fuente, monkeypatch, tmp_path):
    repositorio = RepositorioOrdenes(None)
    avanzar = Mock()
    monkeypatch.setattr(repositorio, "_avanzar", avanzar)
    monkeypatch.setattr(repositorio, "_encolar", Mock())
    db = Mock()
    db.execute.return_value.fetchone.return_value = ("enviado",)
    servicio = ServicioOrdenes(repositorio)
    monkeypatch.setattr(repositorio, "transaccion", lambda: nullcontext(db))
    monkeypatch.setattr(repositorio, "_obtener", lambda *_: aprobada)
    monkeypatch.setattr(servicio, "_confirmado", lambda *_: None)
    diario = tmp_path / "auditoria.jsonl"
    monkeypatch.setenv("PIA3_AUDITORIA_RUTA", str(diario))
    primera = SolicitudComando(comando=comando(aprobada, "registrar_ejecucion"),
                               autoridad=autoridad("sistema"), cierre=cierre(aprobada, fuente,
                                   nota_id="CIERRE-INCOMPLETO", diferencias_pendientes=True))
    with diario_desde_entorno():
        bloqueada = servicio.ejecutar(primera)
        assert bloqueada.orden == aprobada and bloqueada.bloqueo == "cierre_propio_no_conciliado"
        avanzar.assert_not_called()
        posterior = primera.model_copy(update={
            "comando": comando(aprobada, "registrar_ejecucion", id="CMD-CIERRE-VALIDO"),
            "cierre": cierre(aprobada, fuente, nota_id="CIERRE-VALIDO"),
        })
        resultado = servicio.ejecutar(posterior)
    assert resultado.orden.estado == EstadoOrden.ejecutada and resultado.orden.cierre.nota_id == "CIERRE-VALIDO"
    intento, confirmado = leer_diario(diario, [0])
    assert (intento.estado, intento.nota_id, intento.resultado) == (
        "abstencion", "CIERRE-INCOMPLETO", bloqueada.bloqueo,
    )
    assert (confirmado.estado, confirmado.nota_id, confirmado.resultado) == ("ok", "CIERRE-VALIDO", "Ejecutada")
    for paso, solicitud in ((intento, primera), (confirmado, posterior)):
        assert paso.orden_id == aprobada.identidad.id and paso.correlation_id == aprobada.identidad.correlation_id
        assert paso.comando_id == solicitud.comando.id and paso.etapa == "decision_registrar_ejecucion"
