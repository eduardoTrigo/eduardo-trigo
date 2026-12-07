"""Liquidación CT-SVP con fuentes comerciales del lado del servidor."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, model_validator

from sistema.ordenes.cierre_modelos import DeclaracionCierre
from sistema.ordenes.modelos import (
    Cantidad, CantidadPositiva, ContratoOrden, Identificador, ImporteUSD, Intervalo, PlanPublicable, Revision,
    TextoNoVacio,
)
from sistema.plant_tool_models import Codigo


class CertificacionBloqueada(ValueError):
    pass


_PIA = ZoneInfo("America/Argentina/Buenos_Aires")
_ITEMS = ("SVP-01", "SVP-02", "SVP-03", "SVP-04", "SVP-05", "SVP-06", "SVP-07")
_ANTERIOR = dict(zip(_ITEMS, map(Decimal, (980, 650, 280, 55, 38, 150, 300))))
_VIGENTE = dict(zip(_ITEMS, map(Decimal, (1150, 780, 320, 68, 45, 180, 350))))
_TAREAS = {"T-B-ROD": "SVP-01", "T-B-ALI": "SVP-02", "I-VIB": "SVP-03"}
_HORAS_INCLUIDAS = {"SVP-01": Decimal(16), "SVP-02": Decimal(5)}


def fecha_planta(instante: datetime) -> date:
    return instante.astimezone(_PIA).date()


def tarifa(inicio: datetime, item: str) -> tuple[str, Decimal]:
    fecha = fecha_planta(inicio)
    if date(2022, 1, 1) <= fecha < date(2025, 1, 1):
        return "CT-SVP-2022", _ANTERIOR[item]
    if date(2025, 1, 1) <= fecha <= date(2026, 12, 31):
        return "CT-SVP-2025", _VIGENTE[item]
    raise CertificacionBloqueada("No hay lista contractual para la fecha de inicio")


class AutorizacionPrevia(ContratoOrden):
    referencia: TextoNoVacio
    emitida_en: AwareDatetime


class HorasAutorizadas(AutorizacionPrevia):
    item: Literal["SVP-04", "SVP-05"]
    horas: CantidadPositiva
    horas_recargo: Cantidad = Decimal(0)
    referencia_recargo: TextoNoVacio | None = None

    @model_validator(mode="after")
    def acreditar_recargo(self):
        if self.horas_recargo > self.horas or self.horas_recargo and not self.referencia_recargo:
            raise ValueError("El recargo requiere pedido de la operadora y horas acreditadas fuera de horario")
        return self


class RepuestoAutorizado(AutorizacionPrevia):
    codigo: Codigo
    cantidad: CantidadPositiva
    costo_unitario_lista_usd: ImporteUSD
    referencia_lista: TextoNoVacio


class RegistroComercial(ContratoOrden):
    orden_id: Identificador
    revision_aprobada: Revision
    referencia_ingreso_egreso: TextoNoVacio
    permanencia: Intervalo
    inicio_trabajo: AwareDatetime
    referencia_inicio: TextoNoVacio
    equipos_vibracion: tuple[Codigo, ...] = ()
    horas: HorasAutorizadas | None = None
    movilizacion_autorizada: AutorizacionPrevia | None = None
    repuestos_contratista: tuple[RepuestoAutorizado, ...] = ()

    @model_validator(mode="after")
    def fuentes_unicas_y_previas(self):
        autorizaciones = (*self.repuestos_contratista, self.horas, self.movilizacion_autorizada)
        if not self.permanencia.desde <= self.inicio_trabajo < self.permanencia.hasta:
            raise ValueError("El inicio acreditado debe estar comprendido en la permanencia")
        if any(a and a.emitida_en >= self.inicio_trabajo for a in autorizaciones):
            raise ValueError("La autorización debe ser anterior al trabajo")
        if (len(set(self.equipos_vibracion)) != len(self.equipos_vibracion)
                or len({a.codigo for a in self.repuestos_contratista}) != len(self.repuestos_contratista)):
            raise ValueError("La fuente repite equipos o autorizaciones de material")
        return self


class Partida(ContratoOrden):
    item: TextoNoVacio
    cantidad: CantidadPositiva
    unitario_usd: ImporteUSD


class Liquidacion(ContratoOrden):
    lista: str
    registro: RegistroComercial
    partidas: tuple[Partida, ...]
    monto_usd: ImporteUSD
    diferencias: tuple[str, ...]


def _horas_intervalo(duracion: timedelta) -> Decimal:
    segundos = Decimal(duracion.days * 86400 + duracion.seconds) + Decimal(duracion.microseconds).scaleb(-6)
    return segundos / Decimal(3600)


def _horas_fuera_de_turno(desde: datetime, hasta: datetime) -> Decimal:
    inicio, fin = desde.astimezone(_PIA), hasta.astimezone(_PIA)
    horas = _horas_intervalo(fin - inicio)
    dia = inicio.date()
    while dia <= fin.date():
        if dia.weekday() < 5:
            apertura = datetime.combine(dia, time(7), _PIA)
            cierre = datetime.combine(dia, time(19), _PIA)
            horas -= _horas_intervalo(max(timedelta(0), min(fin, cierre) - max(inicio, apertura)))
        dia += timedelta(days=1)
    return horas


def liquidar(plan: PlanPublicable, declaracion: DeclaracionCierre, registro: RegistroComercial) -> Liquidacion:
    if plan.ejecutor.tipo != "contratista" or plan.ejecutor.nombre.strip().casefold() not in {
        "servipat", "servipat s.a.", "servipat sa",
    }:
        raise CertificacionBloqueada("El ejecutor está fuera del contrato CT-SVP")
    inicio = registro.inicio_trabajo
    lista, _ = tarifa(inicio, "SVP-01")
    partidas, diferencias = [], []

    def agregar(item, cantidad=Decimal(1)):
        partidas.append(Partida(item=item, cantidad=cantidad, unitario_usd=tarifa(inicio, item)[1]))

    item_manual = registro.horas.item if registro.horas else None
    if "NO-ESTANDAR" in plan.tareas and item_manual is None:
        raise CertificacionBloqueada("La tarea manual requiere partida horaria autorizada para la revisión aprobada")
    items = tuple(item_manual if t == "NO-ESTANDAR" else _TAREAS.get(t, t) for t in plan.tareas)
    cerrados = set(items) & _HORAS_INCLUIDAS.keys()
    por_hora = set(items) & {"SVP-04", "SVP-05"}
    if set(items) - set(_ITEMS) or len(set(items)) != len(items):
        raise CertificacionBloqueada("La orden incluye tareas sin un ítem contractual inequívoco")
    if len(por_hora) > 1 or (por_hora and (cerrados or "SVP-03" in items)) or len(cerrados) > 1:
        raise CertificacionBloqueada("Falta un desglose acreditado de horas y tareas")
    for item in items:
        if item in cerrados or item == "SVP-07":
            agregar(item)
        if item == "SVP-03":
            equipos = registro.equipos_vibracion if plan.equipo == "PLANTA" else (plan.equipo,)
            if not equipos or (plan.equipo != "PLANTA" and registro.equipos_vibracion not in ((), equipos)):
                raise CertificacionBloqueada("La cantidad de equipos de la orden requiere acreditación")
            agregar(item, Decimal(len(equipos)))
        if item == "SVP-06" and (por_hora or lista == "CT-SVP-2022" and cerrados):
            agregar(item)
    if por_hora and registro.movilizacion_autorizada and "SVP-06" not in items:
        agregar("SVP-06")
    if declaracion.horas is None:
        raise CertificacionBloqueada("Faltan las horas declaradas")
    horas_registro = _horas_intervalo(registro.permanencia.duracion)
    reconocidas = min(horas_registro, declaracion.horas)
    if declaracion.horas > horas_registro:
        diferencias.append("Las horas declaradas superan el registro de ingreso y egreso")
    autorizacion = registro.horas
    if por_hora and (autorizacion is None or autorizacion.item not in por_hora):
        raise CertificacionBloqueada("El trabajo por hora requiere autorización previa")
    if por_hora or cerrados and autorizacion and autorizacion.item == "SVP-04":
        incluidas = sum((_HORAS_INCLUIDAS[i] for i in cerrados), Decimal(0))
        horas = min(max(reconocidas - incluidas, Decimal(0)), autorizacion.horas)
        # Redondear hacia abajo a la precisión de cantidades, sin acreditar tiempo adicional.
        horas = horas.quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
        if horas:
            agregar(autorizacion.item, horas)
            recargo = Decimal(0)
            if autorizacion.horas_recargo:
                fuera_de_turno = _horas_fuera_de_turno(inicio, registro.permanencia.hasta)
                if autorizacion.horas_recargo > fuera_de_turno:
                    diferencias.append("El recargo autorizado excede el tiempo posible fuera de turno")
                else:
                    recargo = min(horas, autorizacion.horas_recargo)
            if recargo:
                partidas.append(Partida(item=f"{autorizacion.item} recargo", cantidad=recargo,
                                        unitario_usd=tarifa(inicio, autorizacion.item)[1] / 2))
    previstos = {r.codigo: r for r in plan.repuestos}
    usados = {r.codigo: r for r in declaracion.repuestos}
    for repuesto in registro.repuestos_contratista:
        aprobado, usado = previstos.get(repuesto.codigo), usados.get(repuesto.codigo)
        if aprobado and usado and aprobado.unidad == usado.unidad:
            partidas.append(Partida(item=repuesto.codigo,
                                    cantidad=min(aprobado.cantidad, usado.cantidad, repuesto.cantidad),
                                    unitario_usd=(repuesto.costo_unitario_lista_usd * Decimal("1.10"))
                                    .quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)))
    if set(declaracion.conceptos) - {p.item for p in partidas}:
        diferencias.append("Se declaran conceptos fuera de la liquidación autorizada")
    monto = sum((p.cantidad * p.unitario_usd for p in partidas), Decimal(0)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP,
    )
    if declaracion.monto_declarado_usd not in (None, monto):
        diferencias.append("El importe declarado difiere de la liquidación contractual")
    if not partidas:
        raise CertificacionBloqueada("La orden carece de partidas certificables")
    return Liquidacion(lista=lista, registro=registro, partidas=tuple(partidas), monto_usd=monto,
                       diferencias=tuple(diferencias))
