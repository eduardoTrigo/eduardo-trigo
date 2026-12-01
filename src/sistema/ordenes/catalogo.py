"""Adaptador del catálogo empaquetado y operaciones exactas sobre sus materiales."""

import json
from decimal import Context, Decimal, localcontext
from importlib.resources import files

from pydantic import model_validator

from sistema.ordenes.modelos import (
    CantidadPositiva,
    ContratoOrden,
    MaterialNecesario,
    PrecioUSD,
    TipoEjecutor,
)
from sistema.plant_tool_models import Codigo, ReferenciaPlanta, ShaGit, Unidad


class MaterialCatalogo(ContratoOrden):
    codigo: Codigo
    unidad: Unidad
    equipos: tuple[Codigo, ...]
    precio: PrecioUSD | None


class TareaCatalogo(ContratoOrden):
    codigo: Codigo
    equipos: tuple[Codigo, ...] | None
    estandar: bool
    detiene: bool | None
    ejecutor: TipoEjecutor | None
    horas: CantidadPositiva | None
    repuestos: tuple[MaterialNecesario, ...] | None


class CatalogoOrdenes(ContratoOrden):
    revision: ShaGit
    equipos: tuple[Codigo, ...]
    bombas: tuple[Codigo, ...]
    materiales: tuple[MaterialCatalogo, ...]
    tareas: tuple[TareaCatalogo, ...]

    @model_validator(mode="after")
    def referencias_consistentes(self):
        equipos = set(self.equipos)
        codigos = {m.codigo for m in self.materiales}
        if (
            len(equipos) != len(self.equipos) or not set(self.bombas) <= equipos
            or len(codigos) != len(self.materiales)
            or any(not set(m.equipos) <= equipos for m in self.materiales)
        ):
            raise ValueError("Catálogo con equipos o materiales inconsistentes")
        claves = set()
        for tarea in self.tareas:
            alcance = set(tarea.equipos) if tarea.equipos is not None else equipos
            nuevas = {(equipo, tarea.codigo) for equipo in alcance}
            if (
                not alcance <= equipos or claves & nuevas
                or any(repuesto.codigo not in codigos for repuesto in tarea.repuestos or ())
            ):
                raise ValueError("Catálogo con tareas ambiguas o referencias no válidas")
            claves.update(nuevas)
        return self

    def resolver(self, equipo: str, codigo: str) -> TareaCatalogo | None:
        if equipo not in self.equipos:
            return None
        return next((
            tarea for tarea in self.tareas
            if tarea.codigo == codigo and (tarea.equipos is None or equipo in tarea.equipos)
        ), None)

    def material(self, codigo: str) -> MaterialCatalogo | None:
        return next((material for material in self.materiales if material.codigo == codigo), None)

    def compatible_con(self, anterior: "CatalogoOrdenes") -> bool:
        return set(self.bombas) == set(anterior.bombas) and (self.revision != anterior.revision or self == anterior)


def _decimal_catalogo(numero: int | Decimal) -> Decimal:
    if type(numero) not in (int, Decimal):
        raise ValueError("El catálogo requiere números decimales")
    return Decimal(numero)


def cargar_catalogo_ordenes() -> CatalogoOrdenes:
    """Leer los numerales del mismo recurso de las tools, antes de convertir a float."""
    recurso = files("sistema").joinpath("recursos", "catalogo_planta.json")
    datos = json.loads(recurso.read_bytes(), parse_float=Decimal)
    referencia = ReferenciaPlanta.model_validate(datos)
    materiales = tuple(
        MaterialCatalogo(
            codigo=item["codigo"],
            unidad=item["unidad"],
            equipos=tuple(equipo for equipo, lista in referencia.lista_materiales.items() if item["codigo"] in lista),
            precio=PrecioUSD(importe=_decimal_catalogo(item["costo_usd"])),
        )
        for item in datos["repuestos"]
    )
    unidades = {material.codigo: material.unidad for material in materiales}
    tareas = tuple(
        TareaCatalogo(
            codigo=item["codigo"],
            equipos=tuple(item["equipos"]) if "equipos" in item else None,
            estandar=estandar,
            detiene=item.get("detiene"),
            ejecutor=item.get("ejecutor"),
            horas=_decimal_catalogo(item["horas"]) if "horas" in item else None,
            repuestos=tuple(
                MaterialNecesario(
                    codigo=r["codigo"], unidad=unidades[r["codigo"]], cantidad=_decimal_catalogo(r["cantidad"]),
                )
                for r in item["repuestos"]
            ) if "repuestos" in item else None,
        )
        for estandar, clave in ((True, "tareas_estandar"), (False, "tareas_no_estandar"))
        for item in datos[clave]
    )
    # La referencia de PIA-3 identifica las bombas por sus sensores de succión y descarga.
    bombas = tuple(
        equipo for equipo, sensores in referencia.equipos.items()
        if {"presion_succion", "presion_descarga"} <= sensores.keys()
    )
    return CatalogoOrdenes(
        revision=referencia.sha, equipos=tuple(referencia.equipos), bombas=bombas, materiales=materiales, tareas=tareas,
    )


def consolidar_repuestos(repuestos: tuple[MaterialNecesario, ...]) -> tuple[MaterialNecesario, ...]:
    cantidades: dict[str, Decimal] = {}
    unidades: dict[str, str] = {}
    with localcontext(Context(prec=48)):
        for r in repuestos:
            if unidades.setdefault(r.codigo, r.unidad) != r.unidad:
                raise ValueError("Unidades incompatibles para el mismo repuesto")
            cantidades[r.codigo] = cantidades.get(r.codigo, Decimal(0)) + r.cantidad
    return tuple(
        MaterialNecesario(codigo=codigo, unidad=unidades[codigo], cantidad=cantidades[codigo])
        for codigo in sorted(cantidades)
    )


def costo_repuestos(repuestos: tuple[MaterialNecesario, ...], catalogo: CatalogoOrdenes) -> Decimal | None:
    """Costo de cantidades consolidadas y compatibles con el catálogo."""
    with localcontext(Context(prec=48)):
        total = Decimal(0)
        for repuesto in repuestos:
            material = catalogo.material(repuesto.codigo)
            if material is None or material.precio is None or material.unidad != repuesto.unidad:
                return None
            total += repuesto.cantidad * material.precio.importe
        return total
