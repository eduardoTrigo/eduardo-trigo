from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from sistema.ordenes.central import Credencial, crear_app
from sistema.ordenes.estados import Autoridad, crear_borrador
from sistema.ordenes.servicio import ResultadoComando, ServicioOrdenes


def credencial(rol, numero, fuente):
    token = f"{numero:064x}"
    return Credencial(huella=sha256(token.encode()).hexdigest(), autoridad=Autoridad(
        actor_id=f"actor-{rol}", rol=rol, acreditacion=fuente("identidad"),
    )), {"Authorization": f"Bearer {token}"}


@pytest.fixture
def central(entrada, fuente, instante):
    repo = Mock()
    orden = crear_borrador(entrada)
    repo.listar.return_value = (orden,)
    repo_checkpoint = Mock()
    repo_checkpoint.consultar_orden.return_value = (orden, None)
    credenciales, headers = zip(*(credencial(rol, i, fuente) for i, rol in enumerate(
        ("planificador", "supervisor", "inspector"), 1,
    )))
    servicio = Mock(spec=ServicioOrdenes)
    servicio.repositorio = repo
    servicio.decidir.return_value = ResultadoComando(orden=orden)
    app = crear_app(servicio, credenciales, checkpoints=repo_checkpoint, utc=lambda: instante)
    body = {"comando_id": "H-1", "correlation_id": orden.identidad.correlation_id,
            "revision_esperada": 0, "accion": "rechazar", "motivo": "Revisar condiciones"}
    return TestClient(app), servicio, headers, body


def test_consulta_orden_autenticada_y_evidencia(central):
    cliente, _, headers, _ = central
    assert cliente.get("/api/ordenes").status_code == 401
    assert cliente.get("/api/ordenes", headers=headers[0]).json()["ordenes"][0]["estado"] == "Borrador"
    respuesta = cliente.get("/api/ordenes/OT-001", headers=headers[2]).json()
    assert respuesta["orden"]["identidad"]["correlation_id"] == "INC-001"
    assert respuesta["orden"]["evaluacion"]["fuentes"]


def test_detalle_proyecta_revisiones_de_evidencia(central, fuente):
    _, servicio, _, _ = central
    orden, = servicio.repositorio.listar.return_value
    referencias = [{"evento_id": "EV-01", "revision": 0}, {"evento_id": "EV-01", "revision": 3}]
    cursor = SimpleNamespace(nodo="pendiente", espera="planificador", revision=4, evidencias=(), comandos_confirmados=(),
                             aportes_inspeccion=(),
                             estado={"orden_id": orden.identidad.id, "caso": {"referencias": referencias,
                                                                             "privado": "contenido interno"}})
    operador, headers = credencial("inspector", 3, fuente)
    app = crear_app(servicio, (operador,), checkpoints=Mock(consultar_orden=Mock(return_value=(orden, cursor))),
                    utc=lambda: orden.ts)
    respuesta = TestClient(app).get("/api/ordenes/OT-001", headers=headers)
    assert respuesta.json()["workflow"]["evidencias"] == referencias
    assert "contenido interno" not in respuesta.text


@pytest.mark.parametrize(("rol", "accion"), [(1, "rechazar"), (2, "aprobar"), (0, "cerrar"), (1, "observar")])
def test_roles_ajenos_no_llegan_al_servicio(central, rol, accion):
    cliente, servicio, headers, body = central
    respuesta = cliente.post("/api/ordenes/OT-001/decisiones", headers=headers[rol], json=body | {"accion": accion})
    assert respuesta.status_code == 403
    servicio.decidir.assert_not_called()


@pytest.mark.parametrize("falsificacion", [{"rol": "planificador"}, {"cierre": {}}, {"habilita": {}},
                                            {"evaluacion": {}}, {"revision_esperada": "0"}])
def test_contrato_rechaza_identidad_y_evidencia_del_cliente(central, falsificacion):
    cliente, servicio, headers, body = central
    respuesta = cliente.post("/api/ordenes/OT-001/decisiones", headers=headers[0], json=body | falsificacion)
    assert respuesta.status_code == 422
    servicio.decidir.assert_not_called()


def test_decision_entrega_la_identidad_autenticada(central):
    cliente, servicio, headers, body = central
    respuesta = cliente.post("/api/ordenes/OT-001/decisiones", headers=headers[0], json=body)
    assert respuesta.status_code == 200
    orden_id, decision, autoridad = servicio.decidir.call_args.args
    assert orden_id == "OT-001" and autoridad.actor_id == "actor-planificador"
    assert decision.correlation_id == "INC-001" and decision.revision_esperada == 0


def test_credenciales_vencidas_y_tokens_ajenos(central, fuente, instante):
    _, servicio, _, body = central
    operador, headers = credencial("planificador", 1, fuente)
    app = crear_app(servicio, (operador,), utc=lambda: instante + timedelta(minutes=5))
    cliente = TestClient(app)
    assert cliente.get("/api/ordenes", headers=headers).status_code == 401
    assert cliente.post("/api/ordenes/OT-001/decisiones", headers=headers, json=body).status_code == 401
    assert cliente.get("/api/ordenes", headers={"Authorization": "Bearer " + "f" * 64}).status_code == 401
    servicio.decidir.assert_not_called()


@pytest.mark.parametrize(("rol", "accion"), [(1, "cerrar"), (2, "observar")])
def test_supervisor_e_inspector_entregan_su_accion_al_dominio(central, rol, accion):
    cliente, servicio, headers, body = central
    respuesta = cliente.post("/api/ordenes/OT-001/decisiones", headers=headers[rol], json=body | {"accion": accion})
    assert respuesta.status_code == 200
    assert servicio.decidir.call_args.args[1].accion == accion


def test_aportes_de_inspeccion_usan_el_rol_autenticado(central):
    cliente, servicio, headers, _ = central
    url = "/api/ordenes/OT-001/evidencias"
    riesgo = {"id": "INSP-1", "revision_esperada": 1, "referencia": "Acta de inspección", "riesgo": "grave"}
    assert cliente.post(url, headers=headers[0], json=riesgo).status_code == 403
    assert cliente.post(url, headers=headers[2], json=riesgo | {"autoridad": "inspector"}).status_code == 422
    servicio.aportar_inspeccion.assert_not_called()
    assert cliente.post(url, headers=headers[2], json=riesgo).json() == {"aporte": "INSP-1"}
    orden_id, aporte, autoridad = servicio.aportar_inspeccion.call_args.args
    assert orden_id == "OT-001" and aporte.riesgo == "grave" and autoridad.rol == "inspector"
