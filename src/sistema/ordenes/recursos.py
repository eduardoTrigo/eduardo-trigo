"""Inventario acreditado y compromisos registrados bajo bloqueo transaccional."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

from psycopg.types.json import Jsonb
from psycopg.types.range import Range
from pydantic import model_validator

from sistema.ordenes.modelos import (
    Cantidad, ContratoOrden, Fuente, Hecho, Identificador, Intervalo, PlanPublicable, SaldoMaterial,
)
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, bloquear, desde_jsonb, documento
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion, InventarioMaterial
from sistema.plant_tool_models import Codigo, Unidad


Almacen = Literal["yacimiento", "central"]


class SaldoApertura(ContratoOrden):
    codigo: Codigo
    almacen: Almacen
    unidad: Unidad
    cantidad: Cantidad
    fuente: Fuente
    autorizacion: Identificador

    @model_validator(mode="after")
    def fuente_operativa(self):
        if self.fuente.origen != "inventario":
            raise ValueError("La apertura requiere evidencia de inventario operativo")
        return self


def _clave_material(almacen: str, codigo: str) -> str:
    return f"material:{almacen}:{codigo}"


class InventarioOrdenes:
    def __init__(self, repositorio: RepositorioOrdenes):
        self.repositorio = repositorio

    def registrar_apertura(self, apertura: SaldoApertura) -> None:
        """Recibir un saldo de un adaptador autorizado. La referencia de catálogo carece de esta autoridad."""
        apertura = SaldoApertura.model_validate(apertura)
        datos = documento(apertura)
        with self.repositorio.transaccion() as db:
            bloquear(db, _clave_material(apertura.almacen, apertura.codigo))
            db.execute("""
                INSERT INTO ordenes.saldo (codigo, almacen, unidad, cantidad, apertura)
                VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING
            """, (apertura.codigo, apertura.almacen, apertura.unidad, apertura.cantidad, Jsonb(datos)))
            anterior = db.execute("""
                SELECT apertura FROM ordenes.saldo WHERE codigo = %s AND almacen = %s
            """, (apertura.codigo, apertura.almacen)).fetchone()
            if anterior != (datos,):
                raise ConflictoOrden("El saldo de apertura ya tiene otra procedencia o valor")


@dataclass(frozen=True)
class Recursos:
    entrada: EvaluacionAprobacion
    materiales: tuple[SaldoApertura, ...]
    equipos: tuple[str, ...]
    intervalo: Intervalo | None
    faltantes: tuple[str, ...]

    def comprometer(self, db, plan: PlanPublicable, orden_id: str, revision: int) -> None:
        if self.faltantes:
            raise ConflictoOrden("Hay recursos sin acreditar")
        cantidades = {r.codigo: r.cantidad for r in plan.repuestos}
        for saldo in self.materiales:
            db.execute("""
                INSERT INTO ordenes.reserva_material (orden_id, revision, codigo, almacen, cantidad, fuente)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (orden_id, revision, saldo.codigo, saldo.almacen, cantidades[saldo.codigo], Jsonb(documento(saldo))))
        for equipo in self.equipos:
            db.execute("""
                INSERT INTO ordenes.reserva_bomba (orden_id, revision, equipo, ventana, fuente)
                VALUES (%s, %s, %s, %s, %s)
            """, (orden_id, revision, equipo, _ventana(self.intervalo), Jsonb(documento(self.entrada.continuidad))))


def _ventana(intervalo: Intervalo) -> Range:
    return Range(intervalo.desde, intervalo.hasta, bounds="[)")


def capturar_recursos(db, entrada: EvaluacionAprobacion, plan: PlanPublicable, almacen: Almacen) -> Recursos:
    """Acotar la aprobación a hechos actuales y compromisos que controla PostgreSQL."""
    instante = entrada.instante
    # Bajo READ COMMITTED la consulta posterior al bloqueo ve el commit del competidor anterior.
    claves = {(almacen, r.codigo) for r in plan.repuestos} | {("yacimiento", r.codigo) for r in plan.repuestos}
    for lugar, codigo in sorted(claves):
        bloquear(db, _clave_material(lugar, codigo))
    inventario = []
    materiales = []
    faltantes = []
    for repuesto in plan.repuestos:
        yacimiento, comprometido = _saldo(db, repuesto.codigo, "yacimiento", repuesto.unidad, instante)
        if yacimiento is not None:
            inventario.append(InventarioMaterial(
                codigo=repuesto.codigo, saldo=Hecho[SaldoMaterial](
                    valor=SaldoMaterial(codigo=repuesto.codigo, unidad=repuesto.unidad,
                                        yacimiento=yacimiento.cantidad, comprometido=comprometido, reservable=True),
                    fuente=yacimiento.fuente,
                ),
            ))
        elegido, usado = (yacimiento, comprometido) if almacen == "yacimiento" else _saldo(
            db, repuesto.codigo, almacen, repuesto.unidad, instante,
        )
        if elegido is None or elegido.cantidad - usado < repuesto.cantidad:
            faltantes.append(repuesto.codigo)
        else:
            materiales.append(elegido)

    continuidad = entrada.continuidad
    impacto = continuidad.leer(instante, "planta")
    equipos = ()
    intervalo = None
    if (
        impacto and impacto.equipo == plan.equipo and impacto.equipo in entrada.catalogo.bombas
        and plan.detiene_equipo and impacto.estado_bomba == "marcha" and impacto.reduce_inyeccion is False
        and impacto.reserva and impacto.intervencion
    ):
        equipos = tuple(sorted({impacto.equipo, impacto.reserva.equipo}))
        intervalo = impacto.intervencion
        for equipo in equipos:
            bloquear(db, f"bomba:{equipo}")
        ocupada = db.execute("""
            SELECT 1 FROM ordenes.reserva_bomba
            WHERE equipo = ANY(%s) AND liberada_en IS NULL AND ventana && %s::tstzrange LIMIT 1
        """, (list(equipos), _ventana(intervalo))).fetchone()
        if ocupada:
            faltantes.append("reserva_bomba")
            reserva = impacto.reserva.model_copy(update={"comprometida": True})
            continuidad = continuidad.model_copy(update={"valor": impacto.model_copy(update={"reserva": reserva})})
    entrada = entrada.model_copy(update={"inventario": tuple(inventario), "continuidad": continuidad})
    return Recursos(entrada, tuple(materiales), equipos, intervalo, tuple(faltantes))


def _saldo(
    db, codigo: str, almacen: Almacen, unidad: str, instante: datetime,
) -> tuple[SaldoApertura | None, Decimal]:
    fila = db.execute("""
        SELECT s.apertura, s.unidad, s.cantidad, COALESCE((
            SELECT sum(r.cantidad) FROM ordenes.reserva_material r
            WHERE (r.codigo, r.almacen) = (s.codigo, s.almacen) AND r.liberada_en IS NULL
        ), 0)
        FROM ordenes.saldo s WHERE s.codigo = %s AND s.almacen = %s
    """, (codigo, almacen)).fetchone()
    if fila is None or fila[1] != unidad:
        return None, Decimal(0)
    apertura = desde_jsonb(SaldoApertura, fila[0])
    if (apertura.codigo, apertura.almacen, apertura.unidad, apertura.cantidad) != (codigo, almacen, unidad, fila[2]):
        raise ConflictoOrden("El saldo y la evidencia de apertura son inconsistentes")
    if not apertura.fuente.vigente(instante):
        return None, Decimal(0)
    return apertura, fila[3]
