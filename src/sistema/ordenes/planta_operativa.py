"""Contraste del plan con el estado y las capacidades publicadas por planta."""

from datetime import datetime
from math import isfinite
from time import monotonic

from sistema.plant_tool_http import LectorPlanta
from sistema.plant_tool_models import ErrorTool


def validar_estado(datos):
    if not isinstance(datos, dict):
        raise ValueError("Estado de planta inválido")
    instante = datetime.fromisoformat(datos["ts"])
    if instante.utcoffset() is None:
        raise ValueError("Estado de planta sin zona horaria")
    return instante


def admite_ivib_simulada(estado, continuidad, catalogo):
    validar_estado(estado)
    if estado.get("escenario") != "contratista" or not admite_intervencion(estado, continuidad, catalogo):
        return False
    equipo = continuidad.equipo
    if any(e.get("equipo") == equipo and e.get("tipo") in {"disparo", "seguridad"}
           for e in estado["eventos_planta"]):
        return False
    bomba, = (b for b in estado["bombas"] if b["tag"] == equipo)
    limites = {s["variable"]: s for s in catalogo["sensores"] if s["tag"] == equipo}
    comparaciones = (
        (bomba["vib"], limites["vibracion"]["disparo"], False),
        (bomba["t_aceite"], limites["temperatura_aceite"]["disparo"], False),
        (bomba["ps"], limites["presion_succion"]["alarma_baja"], True),
    )
    return all(
        type(valor) in (int, float) and type(limite) in (int, float) and isfinite(valor) and isfinite(limite)
        and (valor > limite if minimo else valor < limite)
        for valor, limite, minimo in comparaciones
    )


def verificar_ivib_simulada(destino, continuidad):
    try:
        leer = LectorPlanta(destino, plazo=monotonic() + 3)
        estado = leer(f"{destino}/api/estado", None)
        catalogo = leer(f"{destino}/api/planta", None)
        return admite_ivib_simulada(estado, continuidad, catalogo)
    except (ErrorTool, KeyError, TypeError, ValueError):
        return False


def admite_intervencion(estado, continuidad, catalogo):
    if estado["hay_energia"] is not True or estado["pausado"] is not False:
        return False
    bombas = {b["tag"]: b["estado"] for b in estado["bombas"]}
    trabajos = {t["equipo"] for t in estado["trabajos"]}
    equipo = continuidad.equipo
    if equipo in trabajos or equipo in bombas and bombas[equipo] != continuidad.estado_bomba:
        return False
    if "I-VIB" in continuidad.tareas and bombas.get(equipo) != "marcha":
        return False
    if not continuidad.detiene_equipo:
        return True
    reserva = continuidad.reserva
    marcha = {tag for tag, fase in bombas.items() if fase == "marcha" and tag != equipo and tag not in trabajos}
    if reserva is not None:
        if reserva.equipo in trabajos or bombas.get(reserva.equipo) != "parada":
            return False
        marcha.add(reserva.equipo)
    if continuidad.reduce_inyeccion is True:
        return bool(marcha)
    capacidad = {e["tag"]: e.get("caudal_nominal_m3d") for e in catalogo["equipos"]}
    caudales = [capacidad.get(tag) for tag in marcha]
    objetivo = estado["q_programada"]
    return (
        type(objetivo) in (int, float) and isfinite(objetivo) and objetivo > 0
        and all(type(q) in (int, float) and isfinite(q) and q > 0 for q in caudales)
        and sum(caudales) >= objetivo
    )
