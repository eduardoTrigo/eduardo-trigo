from types import SimpleNamespace as NS

from planta_contrato import EstadoOrden

from sistema.ordenes.persistencia import _misma_inspeccion_pendiente


def orden(equipo="B-101", riesgo="sin_fotos", estado=EstadoOrden.pendiente, tareas=("I-VIB",)):
    plan = NS(equipo=equipo, tareas=tareas, detiene_equipo=False, reduce_inyeccion=False,
              ejecutor="Servipat", repuestos=())
    decision = NS(estado_riesgo_visual=riesgo, estado_propuesto=EstadoOrden.pendiente)
    return NS(plan=plan, evaluacion=decision, reevaluacion_pendiente=None, estado=estado)


def test_equivalencia_solo_inspeccion_pendiente_sin_fotos():
    nueva = orden(estado=EstadoOrden.borrador)
    assert _misma_inspeccion_pendiente(nueva, orden())
    assert not _misma_inspeccion_pendiente(nueva, orden(equipo="B-102"))
    assert not _misma_inspeccion_pendiente(nueva, orden(estado=EstadoOrden.aprobada))
    assert not _misma_inspeccion_pendiente(nueva, orden(tareas=("I-VAL",)))
    for riesgo in ("grave_confirmado", "fotos_pendientes", "evidencia_contradictoria", "descartado"):
        assert not _misma_inspeccion_pendiente(orden(riesgo=riesgo), orden())
        assert not _misma_inspeccion_pendiente(nueva, orden(riesgo=riesgo))
