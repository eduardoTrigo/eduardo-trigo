"""Proyección de una revisión de dominio al modelo oficial de planta."""

from planta_contrato import OrdenSistema, Repuesto

from sistema.ordenes.estados import OrdenTrabajo


def proyectar_orden(orden: OrdenTrabajo) -> OrdenSistema:
    """Validar la revisión y convertir cantidades únicamente en el borde MQTT."""
    if not isinstance(orden, OrdenTrabajo):
        raise TypeError("Se requiere una revisión del dominio de órdenes")
    orden = OrdenTrabajo.model_validate(orden)
    plan = orden.plan
    if plan is None:
        raise ValueError("La orden todavía carece de un plan publicable")
    habilita = orden.habilita
    return OrdenSistema.model_validate({
        "id": orden.identidad.id,
        "ts": orden.ts,
        "estado": orden.estado,
        "equipo": plan.equipo,
        "evento_ids": list(orden.identidad.evento_ids),
        "tareas": list(plan.tareas),
        "detiene_equipo": plan.detiene_equipo,
        "reduce_inyeccion": plan.reduce_inyeccion,
        "ejecutor": plan.ejecutor.nombre,
        "repuestos": [Repuesto(codigo=r.codigo, cantidad=float(r.cantidad)) for r in plan.repuestos],
        "motivo": orden.motivo,
        "habilita": habilita.numero if habilita else None,
        "monto_habilita_usd": float(habilita.monto_usd) if habilita else None,
    }, strict=True)
