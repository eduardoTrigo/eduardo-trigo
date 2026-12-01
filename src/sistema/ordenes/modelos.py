"""Propuestas, identidad y hechos de órdenes. Las fuentes las acredita el llamador."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from sistema.plant_tool_models import Codigo, Unidad


Identificador = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Revision = Annotated[int, Field(ge=0)]
TextoNoVacio = Annotated[str, Field(max_length=4096, pattern=r"\S")]
Cantidad = Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=6, allow_inf_nan=False)]
CantidadPositiva = Annotated[Cantidad, Field(gt=0)]
ImporteUSD = Annotated[Decimal, Field(ge=0, le=10_000_000, decimal_places=6, allow_inf_nan=False)]
Origen = Literal["referencia", "inventario", "planta", "planificacion", "inspeccion", "vision_validada",
                 "identidad", "liberacion", "ejecucion", "certificacion"]
TipoEjecutor = Literal["propio", "contratista"]
T = TypeVar("T")


class ContratoOrden(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, revalidate_instances="always")


class IdentidadOrden(ContratoOrden):
    id: Identificador
    revision: Revision
    correlation_id: Identificador
    evento_ids: Annotated[tuple[Identificador, ...], Field(min_length=1, max_length=100)]
    equipo_observado: Codigo | None = None

    @model_validator(mode="after")
    def eventos_unicos(self):
        if len(set(self.evento_ids)) != len(self.evento_ids):
            raise ValueError("La orden contiene eventos duplicados")
        return self


class MaterialNecesario(ContratoOrden):
    codigo: Codigo
    unidad: Unidad
    cantidad: CantidadPositiva


class PropuestaOrden(ContratoOrden):
    """Datos sugeridos, sin capacidad de acreditar hechos o autorizar transiciones."""

    equipo: Codigo | None = None
    tareas: Annotated[tuple[Codigo, ...], Field(max_length=30)] = ()
    materiales: Annotated[tuple[MaterialNecesario, ...], Field(max_length=100)] | None = None
    justificacion: TextoNoVacio | None = None
    citas: Annotated[tuple[TextoNoVacio, ...], Field(max_length=40)] = ()


class Fuente(ContratoOrden):
    origen: Origen
    referencia: TextoNoVacio
    revision: TextoNoVacio
    observada_en: AwareDatetime
    vence_en: AwareDatetime

    @model_validator(mode="after")
    def intervalo_valido(self):
        if self.vence_en.astimezone(timezone.utc) <= self.observada_en.astimezone(timezone.utc):
            raise ValueError("La vigencia debe terminar después de la observación")
        return self

    def vigente(self, instante: datetime) -> bool:
        return (
            self.observada_en.astimezone(timezone.utc)
            <= instante.astimezone(timezone.utc)
            < self.vence_en.astimezone(timezone.utc)
        )


class Hecho(ContratoOrden, Generic[T]):
    valor: T | None = None
    fuente: Fuente | None = None
    contradictorio: bool = False

    @model_validator(mode="after")
    def valor_acreditable(self):
        if self.valor is not None and (self.fuente is None or self.contradictorio):
            raise ValueError("Un valor requiere procedencia y debe estar libre de contradicción")
        return self

    def leer(self, instante: datetime, *origenes: Origen) -> T | None:
        if self.fuente and self.fuente.origen in origenes and self.fuente.vigente(instante):
            return self.valor
        return None


class PrecioUSD(ContratoOrden):
    importe: ImporteUSD
    moneda: Literal["USD"] = "USD"


class ReservaMaterial(ContratoOrden):
    orden_id: Identificador
    revision: Revision
    cantidad: CantidadPositiva


class SaldoMaterial(ContratoOrden):
    codigo: Codigo
    unidad: Unidad
    yacimiento: Cantidad
    central: Cantidad | None = None
    comprometido: Cantidad
    reservable: bool | None = None
    reserva: ReservaMaterial | None = None

    @model_validator(mode="after")
    def cantidades_consistentes(self):
        if self.comprometido > self.yacimiento or (self.reserva and self.reserva.cantidad > self.comprometido):
            raise ValueError("Saldo y compromisos de inventario incompatibles")
        return self


class Ejecutor(ContratoOrden):
    tipo: TipoEjecutor
    nombre: TextoNoVacio

    @model_validator(mode="after")
    def nombre_consistente(self):
        if (self.tipo == "propio") != (self.nombre.strip().casefold() == "propio") or (
            self.tipo == "propio" and self.nombre != "propio"
        ):
            raise ValueError("El nombre y tipo de ejecutor son incompatibles")
        return self


class Intervalo(ContratoOrden):
    desde: AwareDatetime
    hasta: AwareDatetime

    @model_validator(mode="after")
    def orden_cronologico(self):
        if self.duracion <= timedelta(0):
            raise ValueError("Intervalo vacío o invertido")
        return self

    @property
    def duracion(self) -> timedelta:
        return self.hasta.astimezone(timezone.utc) - self.desde.astimezone(timezone.utc)

    def cubre(self, otro: "Intervalo") -> bool:
        return (
            self.desde.astimezone(timezone.utc) <= otro.desde.astimezone(timezone.utc)
            and self.hasta.astimezone(timezone.utc) >= otro.hasta.astimezone(timezone.utc)
        )


class ReservaOperativa(ContratoOrden):
    equipo: Codigo
    apta: bool | None = None
    comprometida: bool | None = None
    disponibilidad: Intervalo | None = None


class ContinuidadVerificada(ContratoOrden):
    equipo: Codigo
    tareas: Annotated[tuple[Codigo, ...], Field(min_length=1, max_length=30)]
    detiene_equipo: bool
    reduce_inyeccion: bool | None = None
    estado_bomba: Literal["marcha", "parada", "mantenimiento", "disparo"] | None = None
    intervencion: Intervalo | None = None
    reserva: ReservaOperativa | None = None


class TareaManual(ContratoOrden):
    equipo: Codigo
    descripcion: TextoNoVacio
    detiene: bool
    ejecutor: TipoEjecutor
    horas: CantidadPositiva | None = None


class AplicabilidadTareas(ContratoOrden):
    equipo: Codigo
    tareas: Annotated[tuple[Codigo, ...], Field(min_length=1, max_length=30)]


class RequisitosMaterialesTarea(ContratoOrden):
    """Requerimientos acreditados para una tarea cuyo catálogo no los declara."""

    equipo: Codigo
    tarea: Codigo
    repuestos: Hecho[Annotated[tuple[MaterialNecesario, ...], Field(max_length=100)]]


class PlanOrden(ContratoOrden):
    """Selección del plan recibida del lado confiable, con campos aún por verificar."""

    equipo: Codigo | None = None
    tareas: Annotated[tuple[Codigo, ...], Field(max_length=30)] = ()
    materiales: Annotated[tuple[MaterialNecesario, ...], Field(max_length=100)] | None = None
    requisitos_materiales: Annotated[tuple[RequisitosMaterialesTarea, ...], Field(max_length=30)] = ()
    tarea_manual: Hecho[TareaManual] = Hecho[TareaManual]()
    aplicabilidad: Hecho[AplicabilidadTareas] = Hecho[AplicabilidadTareas]()
    citas: Annotated[tuple[TextoNoVacio, ...], Field(max_length=40)] = ()


class PlanPublicable(ContratoOrden):
    """Campos obligatorios resueltos. Su presencia no autoriza ejecución."""

    equipo: Codigo
    tareas: Annotated[tuple[Codigo, ...], Field(min_length=1, max_length=30)]
    detiene_equipo: bool
    reduce_inyeccion: bool
    ejecutor: Ejecutor
    repuestos: Annotated[tuple[MaterialNecesario, ...], Field(max_length=100)]
    citas: Annotated[tuple[TextoNoVacio, ...], Field(max_length=40)] = ()

    @model_validator(mode="after")
    def sin_identidades_duplicadas(self):
        if len(set(self.tareas)) != len(self.tareas) or len({r.codigo for r in self.repuestos}) != len(
            self.repuestos
        ):
            raise ValueError("El plan publicable requiere tareas únicas y repuestos consolidados")
        return self
