"""Contrastes medidos al corte del incidente, previos a la inferencia."""

from datetime import timedelta
from math import isfinite
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, FiniteFloat, ValidationError

from sistema.contexto_diagnostico import _fecha
from sistema.ordenes.diagnostico_modelos import ReferenciaEvidencia
from sistema.ordenes.modelos import ContratoOrden, Identificador
from sistema.part_extraction import convertir_presion, normalizar_unidad
from sistema.plant_tool_models import Codigo, Unidad, Variable


_HISTORIAN_MAX_GAP = timedelta(seconds=90)
_LECTURA_MAX_DISTANCIA = timedelta(seconds=60)
RELACIONADAS = {
    "presion_descarga": (("presion_succion", None), ("vibracion", None), ("temperatura_aceite", None)),
    "presion_diferencial": (("presion_succion", "B-101"), ("presion_succion", "B-102")),
}
FILTROS = frozenset({"F-201A", "F-201B"})
VARIABLE_FILTRO = "presion_diferencial"
PARES_F07 = (("FT-401", "caudal"), *((tag, "presion_succion") for tag in ("B-101", "B-102", "B-103")))
CITAS_F07 = ("MBP-4 §6.9", "MBP-4 §7.5", "MBP-4 §13.1", "FC48-3 §7.1", "FC48-3 §9.5")


class SerieCausal(ContratoOrden):
    equipo: Codigo
    variable: Variable
    unidad: Unidad
    desde: AwareDatetime
    hasta: AwareDatetime
    muestras: Annotated[int, Field(ge=2)]
    primera: FiniteFloat
    ultima: FiniteFloat
    minima: FiniteFloat
    maxima: FiniteFloat
    baja: FiniteFloat | None
    alta: FiniteFloat | None
    estado: Literal["baja", "alta", "normal", "mixta"]


class LecturaLocal(ContratoOrden):
    parte_id: Identificador
    nota_id: Identificador
    respuesta_id: Identificador
    version: Annotated[int, Field(gt=0)]
    ts: AwareDatetime
    valor: FiniteFloat
    unidad: Unidad
    homologado: FiniteFloat


class ContrasteCausal(ContratoOrden):
    tipo: Literal["succion", "instrumento", "filtro"]
    referencia: ReferenciaEvidencia
    series: Annotated[tuple[SerieCausal, ...], Field(max_length=5)]
    local: LecturaLocal | None = None
    candidato: Codigo | None = None
    faltantes: tuple[str, ...] = ()


def episodio_filtro_alto(entrada):
    return next((e for e in entrada.evidencias
                 if e.evento_id == entrada.evento_id and e.origen == "sensor" and e.equipo in FILTROS
                 and e.variable == VARIABLE_FILTRO and e.detalle.get("episodio", {}).get("direccion") == "alta"), None)


def muestras_b1(evidencia):
    muestras = evidencia.detalle.get("episodio", {}).get("evidencia", ())
    return tuple((_fecha(m.get("ts")), m.get("valor_canonico") if m.get("calidad") == "buena" else None,
                  m.get("unidad_canonica")) for m in muestras)


def _finito(valor):
    return type(valor) in (int, float) and isfinite(valor)


def resumir(sensor, muestras, desde, hasta, *, tolerancia=_HISTORIAN_MAX_GAP):
    if sensor is None or (sensor.alarma_baja is None and sensor.alarma_alta is None):
        return None
    if any(ts is None or unidad != sensor.unidad for ts, _, unidad in muestras):
        return None
    ventana = sorted((ts, valor) for ts, valor, _ in muestras if desde <= ts <= hasta)
    if (len(ventana) < 2 or any(not _finito(v) for _, v in ventana)
            or ventana[0][0] - desde > tolerancia or hasta - ventana[-1][0] > tolerancia
            or ventana[-1][0] - ventana[0][0] < timedelta(seconds=45)
            or any(not timedelta(0) < b[0] - a[0] <= tolerancia for a, b in zip(ventana, ventana[1:]))):
        return None
    valores = [v for _, v in ventana]
    minimo, maximo = min(valores), max(valores)
    baja, alta = sensor.alarma_baja, sensor.alarma_alta
    if baja is not None and maximo < baja:
        estado = "baja"
    elif alta is not None and minimo > alta:
        estado = "alta"
    elif (baja is None or minimo > baja) and (alta is None or maximo < alta):
        estado = "normal"
    else:
        estado = "mixta"
    return SerieCausal(equipo=sensor.tag, variable=sensor.variable, unidad=sensor.unidad,
                       desde=ventana[0][0], hasta=ventana[-1][0], muestras=len(valores),
                       primera=valores[0], ultima=valores[-1], minima=minimo, maxima=maximo,
                       baja=baja, alta=alta, estado=estado)


def lectura_local_comparable(evidencia, definicion, primaria, muestras, *, admitir_escalada=False):
    datos = evidencia.detalle.get("lectura_local_confirmada")
    if admitir_escalada:
        datos = evidencia.detalle.get("lectura_local_escalada", datos)
    if not datos or not primaria or not definicion:
        return None
    unidad_local = (definicion.manometro_local.unidad if definicion.manometro_local else
                    primaria.unidad if primaria.variable == "presion_diferencial" else None)
    ts, valor, unidad = _fecha(datos["ts"]), datos["valor"], datos["unidad"]
    if (ts is None or not primaria.desde <= ts <= primaria.hasta or not _finito(valor)
            or not isinstance(unidad, str)
            or unidad_local is None or not normalizar_unidad(unidad)
            or normalizar_unidad(unidad) != normalizar_unidad(unidad_local)):
        return None
    homologado = convertir_presion(valor, unidad, primaria.unidad)
    antes = [t for t, _, _ in muestras if primaria.desde <= t <= ts]
    despues = [t for t, _, _ in muestras if ts <= t <= primaria.hasta]
    if (homologado is None or not antes or not despues
            or max(ts - max(antes), min(despues) - ts) > _LECTURA_MAX_DISTANCIA):
        return None
    try:
        return LecturaLocal.model_validate(datos | {"ts": ts, "homologado": homologado})
    except ValidationError:
        return None


def contrastar_local(evidencia, definicion, primaria, muestras):
    local = lectura_local_comparable(evidencia, definicion, primaria, muestras)
    if (local is not None and primaria.estado in ("alta", "baja")
            and primaria.baja is not None and primaria.alta is not None
            and primaria.baja < local.homologado < primaria.alta):
        return local
    return None
