"""Inventario acreditado y compromisos registrados bajo bloqueo transaccional."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from psycopg.types.json import Jsonb
from psycopg.types.range import Range
from pydantic import model_validator

from sistema.ordenes.modelos import (
    Cantidad, ContratoOrden, Fuente, Hecho, Identificador, Intervalo, PlanPublicable, SaldoMaterial,
)
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, bloquear, desde_jsonb, documento
from sistema.ordenes.reglas_aprobacion import (
    DecisionAutomatica, EvaluacionAprobacion, InventarioMaterial, duracion_tecnica, evaluar_aprobacion,
)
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
        self.registrar_aperturas((apertura,))

    def registrar_aperturas(self, aperturas: tuple[SaldoApertura, ...]) -> None:
        verificadas = sorted((SaldoApertura.model_validate(a) for a in aperturas), key=lambda a: (a.almacen, a.codigo))
        with self.repositorio.transaccion() as db:
            for apertura in verificadas:
                datos = documento(apertura)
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
class CompromisoBombas:
    intervenida: str
    reemplazo: str | None
    ventana: Intervalo
    duracion: timedelta

    @property
    def equipos(self) -> tuple[str, ...]:
        return tuple(sorted((self.intervenida, self.reemplazo))) if self.reemplazo else (self.intervenida,)


@dataclass(frozen=True)
class Recursos:
    entrada: EvaluacionAprobacion
    decision: DecisionAutomatica
    materiales: tuple[SaldoApertura, ...]
    bombas: CompromisoBombas | None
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
        if self.bombas is not None:
            ventana = _ventana(self.bombas.ventana)
            fuente = Jsonb(documento(self.entrada.continuidad))
            for equipo in self.bombas.equipos:
                db.execute("""
                    INSERT INTO ordenes.reserva_bomba (orden_id, revision, equipo, ventana, fuente)
                    VALUES (%s, %s, %s, %s, %s)
                """, (orden_id, revision, equipo, ventana, fuente))


def _ventana(intervalo: Intervalo) -> Range:
    return Range(intervalo.desde, intervalo.hasta, bounds="[)")


def _compromiso_bombas(
    entrada: EvaluacionAprobacion, plan: PlanPublicable, decision: DecisionAutomatica,
) -> tuple[CompromisoBombas | None, str | None]:
    if not plan.detiene_equipo or plan.equipo not in entrada.catalogo.bombas:
        return None, None
    impacto = entrada.continuidad.leer(entrada.instante, "planta")
    if (
        impacto is None or impacto.estado_bomba is None or not impacto.detiene_equipo
        or (impacto.equipo, impacto.tareas, impacto.reduce_inyeccion) != (plan.equipo, plan.tareas, plan.reduce_inyeccion)
    ):
        return None, "bomba_intervenida_no_acreditada"

    ventana = impacto.intervencion
    if ventana is None:
        return None, "ventana_intervencion_no_acreditada"
    if ventana.desde.astimezone(timezone.utc) < entrada.instante.astimezone(timezone.utc):
        return None, "ventana_intervencion_iniciada"
    duracion = duracion_tecnica(decision.tareas_verificadas)
    if duracion is None:
        return None, "duracion_intervencion_no_acreditada"
    if duracion > ventana.duracion:
        return None, "duracion_intervencion_insuficiente"

    reemplazo = None
    if impacto.estado_bomba == "marcha" and not plan.reduce_inyeccion:
        # La política comprueba equipo distinto, aptitud, disponibilidad y cobertura.
        if impacto.reserva is None or decision.plan_publicable != plan:
            return None, "bomba_reemplazo_no_acreditada"
        reemplazo = impacto.reserva.equipo
    return CompromisoBombas(plan.equipo, reemplazo, ventana, duracion), None


def _bloquear_bombas(db, compromiso: CompromisoBombas) -> None:
    for equipo in compromiso.equipos:
        bloquear(db, f"bomba:{equipo}")


def capturar_recursos(db, entrada: EvaluacionAprobacion, plan: PlanPublicable, almacen: Almacen,
                      vigente_en: datetime | None = None, *, para_ejecucion: bool = True) -> Recursos:
    """Acotar la aprobación a hechos actuales y compromisos que controla PostgreSQL."""
    instante = max(entrada.instante, vigente_en) if vigente_en is not None else entrada.instante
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

    entrada = entrada.model_copy(update={"inventario": tuple(inventario)})
    decision = evaluar_aprobacion(entrada, para_ejecucion=para_ejecucion)
    bombas, motivo = _compromiso_bombas(entrada, plan, decision)
    if motivo:
        faltantes.append(motivo)
    if bombas:
        _bloquear_bombas(db, bombas)
        ocupadas = {equipo for (equipo,) in db.execute("""
            SELECT equipo FROM ordenes.reserva_bomba
            WHERE equipo = ANY(%s) AND liberada_en IS NULL AND ventana && %s::tstzrange
        """, (list(bombas.equipos), _ventana(bombas.ventana))).fetchall()}
        if bombas.intervenida in ocupadas:
            faltantes.append(f"bomba_intervenida_ocupada:{bombas.intervenida}")
        if bombas.reemplazo in ocupadas:
            faltantes.append(f"bomba_reemplazo_ocupada:{bombas.reemplazo}")
            impacto = entrada.continuidad.valor
            reserva = impacto.reserva.model_copy(update={"comprometida": True})
            continuidad = entrada.continuidad.model_copy(update={"valor": impacto.model_copy(update={"reserva": reserva})})
            entrada = entrada.model_copy(update={"continuidad": continuidad})
            decision = evaluar_aprobacion(entrada, para_ejecucion=para_ejecucion)
    return Recursos(entrada, decision, tuple(materiales), bombas, tuple(faltantes))


def motivo_despacho_bombas(
    db, orden_id: str, revision: int, entrada: EvaluacionAprobacion, decision: DecisionAutomatica, instante: datetime,
) -> str | None:
    bombas, motivo = _compromiso_bombas(entrada, decision.plan_publicable, decision)
    if bombas is None:
        return motivo

    _bloquear_bombas(db, bombas)
    ventana = _ventana(bombas.ventana)
    equipos = tuple(equipo for (equipo,) in db.execute("""
        SELECT equipo FROM ordenes.reserva_bomba WHERE (orden_id, revision) = (%s, %s)
        AND ventana = %s::tstzrange AND liberada_en IS NULL ORDER BY equipo
    """, (orden_id, revision, ventana)).fetchall())
    if equipos != bombas.equipos:
        return "compromisos_bomba_no_confirmados"

    ahora = instante.astimezone(timezone.utc)
    if ahora > bombas.ventana.hasta.astimezone(timezone.utc) - bombas.duracion:
        return "ventana_intervencion_insuficiente_al_despacho"
    if ahora < bombas.ventana.desde.astimezone(timezone.utc):
        return "ventana_intervencion_aun_no_iniciada"
    anterior = db.execute("""
        SELECT 1 FROM ordenes.reserva_bomba r
        JOIN ordenes.outbox o USING (orden_id, revision)
        WHERE r.equipo = ANY(%s) AND r.liberada_en IS NULL AND upper(r.ventana) <= %s
        AND o.estado IN ('enviando', 'ambiguo', 'enviado') LIMIT 1
    """, (list(equipos), bombas.ventana.desde)).fetchone()
    return "ejecucion_anterior_sin_conciliar" if anterior else None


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
