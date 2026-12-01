from datetime import timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from sistema.ordenes.checkpoint import CheckpointOrdenes
from sistema.ordenes.estados import crear_borrador
from sistema.ordenes.outbox import PublicacionOrden, Reclamo, RelayOrdenes
from sistema.ordenes.persistencia import desde_jsonb, documento
from sistema.ordenes.proyeccion import proyectar_orden


def test_checkpoint_de_ejecucion_round_trip(instante):
    checkpoint = CheckpointOrdenes(
        thread_id="INC-1", correlation_id="INC-1", version_workflow="wf-1", revision=0,
        nodo="decidir", estado={"fase": "analisis"}, espera="planificador", deadline=instante,
        comandos_confirmados=("CMD-1",), evidencias=("EV-1",),
    )
    assert desde_jsonb(CheckpointOrdenes, documento(checkpoint)) == checkpoint
    assert checkpoint.deadline.utcoffset() == timezone.utc.utcoffset(None)
    with pytest.raises(ValidationError):
        CheckpointOrdenes.model_validate(checkpoint.model_copy(update={"thread_id": "ajeno"}))


@pytest.mark.parametrize(("respuesta", "salida"), [
    ("ack", "confirmar"), ("sin_envio", "fallar"), ("desconocido", "fallar"), (None, "fallar"),
])
def test_relay_exige_inicio_confirmado_y_clasifica_resultado(entrada, instante, respuesta, salida):
    pasos = []
    mensaje = proyectar_orden(crear_borrador(entrada))
    reclamo = Reclamo(orden_id=mensaje.id, revision=0, token=uuid4())

    class Cola:
        def reclamar(self, *, lease_s):
            pasos.append("reclamar")
            return reclamo

        def empezar(self, actual, instante_planta):
            assert actual == reclamo and instante_planta == instante
            pasos.append("empezar")
            return PublicacionOrden(reclamo=actual, payload=mensaje)

        def confirmar(self, actual):
            assert actual == reclamo
            pasos.append("confirmar")
            return True

        def fallar(self, actual, *, sin_envio):
            assert actual == reclamo
            assert sin_envio == (respuesta == "sin_envio")
            pasos.append("fallar")
            return True

    def enviar(publicacion):
        assert publicacion.payload == mensaje
        pasos.append("enviar")
        if respuesta is None:
            raise TimeoutError("El transporte perdió la respuesta")
        return respuesta

    assert RelayOrdenes(Cola(), enviar).publicar_siguiente(instante)
    assert pasos == ["reclamar", "empezar", "enviar", salida]
