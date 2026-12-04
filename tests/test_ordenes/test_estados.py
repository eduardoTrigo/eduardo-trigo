from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from planta_contrato import EstadoOrden
from pydantic import ValidationError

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
from sistema.ordenes.modelos import AplicabilidadTareas, Ejecutor, Hecho, PlanOrden
from sistema.ordenes.outbox import _motivo_aprobacion
from sistema.ordenes.persistencia import RepositorioOrdenes, documento
from sistema.ordenes.proyeccion import proyectar_orden
from sistema.ordenes.reglas_aprobacion import RiesgoEstructural, evaluar_aprobacion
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
    monkeypatch.setattr("sistema.ordenes.servicio.capturar_recursos", lambda *_: recursos)
    repo = RepositorioOrdenes(None)
    monkeypatch.setattr(repo, "_snapshot", lambda *_: graves[0])
    monkeypatch.setattr(repo, "_avanzar", Mock())
    monkeypatch.setattr(repo, "_encolar", Mock())
    db = Mock()
    db.execute.return_value.fetchone.return_value = (documento(historicas[0]),)
    db.execute.return_value.fetchall.return_value = [(documento(h),) for h in historicas]

    resultado = ServicioOrdenes(repo)._ejecutar(db, orden, solicitud)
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
