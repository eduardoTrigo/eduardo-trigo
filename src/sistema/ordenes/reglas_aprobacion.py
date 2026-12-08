"""Evaluación determinista de órdenes sobre un snapshot acreditado por el llamador."""

from datetime import datetime, timedelta, timezone
from decimal import Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal

from planta_contrato import EstadoOrden
from pydantic import AwareDatetime, Field, model_validator

from sistema.ordenes.catalogo import CatalogoOrdenes, consolidar_repuestos, costo_repuestos
from sistema.ordenes.modelos import (
    CantidadPositiva,
    ContinuidadVerificada,
    ContratoOrden,
    Ejecutor,
    Fuente,
    Hecho,
    IdentidadOrden,
    Identificador,
    MaterialNecesario,
    PlanOrden,
    PlanPublicable,
    SaldoMaterial,
    TextoNoVacio,
    TipoEjecutor,
)
from sistema.plant_tool_models import Codigo, Sha256, ShaGit


Regla = Literal["tareas", "inyeccion", "stock", "costo", "ejecutor"]
Resultado = Literal["cumple", "incumple", "no_verificada"]
VERSION_POLITICA = "e2-02.v1"
_UMBRAL = Decimal("2500")
_MICROSEGUNDOS_POR_HORA = timedelta(hours=1) // timedelta.resolution
_MENSAJES = MappingProxyType({
    "equipo_no_verificado": "Equipo de intervención sin verificar",
    "equipo_observado_no_verificado": "Equipo observado fuera del catálogo",
    "tareas_incompletas": "Tareas sin definir",
    "tareas_duplicadas": "Tareas duplicadas",
    "tarea_desconocida": "Tarea desconocida",
    "tarea_no_aplicable": "Tarea incompatible con el equipo",
    "tarea_no_estandar": "Tarea no estándar",
    "tarea_sin_datos": "Faltan datos técnicos de la tarea",
    "aplicabilidad_no_verificada": "Aplicabilidad de la tarea sin verificar",
    "continuidad_no_verificada": "Continuidad de la inyección sin verificar",
    "reduce_inyeccion": "La intervención reduce la inyección",
    "reserva_bomba_no_verificada": "Reserva de bomba sin verificar para la intervención",
    "reserva_bomba_no_disponible": "Reserva de bomba no disponible",
    "reserva_bomba_cobertura_insuficiente": "La reserva de bomba no cubre toda la intervención",
    "duracion_intervencion_no_verificada": "Duración técnica de la intervención sin verificar",
    "duracion_intervencion_insuficiente": "El intervalo de intervención es menor que la duración de las tareas",
    "materiales_no_verificados": "Requerimientos de materiales de la tarea sin verificar",
    "materiales_incompletos": "Faltan materiales requeridos o su cantidad",
    "material_no_aplicable": "Repuesto, unidad o cantidad fuera de la lista de materiales del equipo",
    "materiales_inconsistentes": "Cantidades o unidades de repuestos inconsistentes",
    "stock_no_verificado": "Stock operativo del yacimiento sin verificar",
    "sin_stock_yacimiento": "Stock insuficiente en el yacimiento",
    "reserva_no_disponible": "Material sin reserva disponible en el yacimiento",
    "reserva_no_verificada": "Posibilidad de reserva sin verificar",
    "precio_no_verificado": "Costo total de repuestos sin verificar",
    "costo_en_umbral_o_superior": "Costo de repuestos igual o superior a USD 2.500",
    "ejecutor_no_verificado": "Ejecutor sin verificar",
    "ejecutor_incompatible": "Ejecutor incompatible con el catálogo de tareas",
    "ejecutor_no_propio": "Ejecutor contratista",
    "danio_estructural_grave": "Daño estructural grave",
    "riesgo_estructural_no_verificado": "Riesgo estructural sin verificar",
    "inspeccion_revision_humana": "El planificador debe revisar la justificación de la inspección con causa indeterminada",
})


class InventarioMaterial(ContratoOrden):
    codigo: Codigo
    saldo: Hecho[SaldoMaterial]

    @model_validator(mode="after")
    def mismo_material(self):
        if self.saldo.valor and self.saldo.valor.codigo != self.codigo:
            raise ValueError("El saldo corresponde a otro repuesto")
        return self


EstadoRiesgoVisual = Literal[
    "sin_fotos", "fotos_pendientes", "evidencia_insuficiente", "evidencia_contradictoria",
    "indicios_danio", "grave_confirmado", "descartado",
]
ConfirmacionIVIB = Literal["incertidumbre_y_condiciones_revisadas"]


class RiesgoEstructural(ContratoOrden):
    equipo: Codigo
    resultado: Literal["grave", "descartado"]


class RevisionInspeccion(ContratoOrden):
    huella: Sha256
    motivo: TextoNoVacio
    veredicto: Literal["incierto"] = "incierto"


class EvaluacionAprobacion(ContratoOrden):
    identidad: IdentidadOrden
    instante: AwareDatetime
    plan: PlanOrden
    catalogo: CatalogoOrdenes
    continuidad: Hecho[ContinuidadVerificada] = Hecho[ContinuidadVerificada]()
    impacto_inspeccion: Hecho[ContinuidadVerificada] | None = Field(default=None, exclude_if=lambda valor: valor is None)
    inventario: Annotated[tuple[InventarioMaterial, ...], Field(max_length=100)] = ()
    ejecutor: Hecho[Ejecutor] = Hecho[Ejecutor]()
    riesgo: Hecho[RiesgoEstructural] = Hecho[RiesgoEstructural]()
    estado_riesgo_visual: EstadoRiesgoVisual | None = Field(default=None, exclude_if=lambda valor: valor is None)
    revision_inspeccion: RevisionInspeccion | None = Field(default=None, exclude_if=lambda valor: valor is None)

    @model_validator(mode="after")
    def revision_solo_para_inspeccion(self):
        if self.revision_inspeccion is not None and (
            self.plan.tareas not in (("I-VIB",), ("I-VAL",)) or not self.plan.citas
            or self.plan.materiales is None or self.plan.tareas == ("I-VIB",) and self.plan.materiales != ()
        ):
            raise ValueError("La revisión requiere una inspección individual documentada y un plan de repuestos")
        return self


class TareaVerificada(ContratoOrden):
    equipo: Codigo
    codigo: Codigo
    estandar: bool
    detiene: bool
    ejecutor: TipoEjecutor
    horas: CantidadPositiva | None
    repuestos: tuple[MaterialNecesario, ...] | None


def duracion_tecnica(tareas: tuple[TareaVerificada, ...] | list[TareaVerificada]) -> timedelta | None:
    horas = [tarea.horas for tarea in tareas if tarea.horas is not None]
    if not horas or len(horas) != len(tareas):
        return None
    with localcontext(Context(prec=48)):
        return timedelta(microseconds=int(sum(horas) * _MICROSEGUNDOS_POR_HORA))


class MotivoAprobacion(ContratoOrden):
    codigo: Identificador
    objeto: Codigo | None = None

    @property
    def texto(self) -> str:
        mensaje = _MENSAJES[self.codigo]
        return f"{mensaje} ({self.objeto})" if self.objeto else mensaje

    @model_validator(mode="after")
    def motivo_conocido(self):
        if self.codigo not in _MENSAJES:
            raise ValueError("Motivo de aprobación desconocido")
        return self


class ResultadoRegla(ContratoOrden):
    regla: Regla
    resultado: Resultado


class DecisionAutomatica(ContratoOrden):
    """Resultado para revisión o preparación de una transición autorizada."""

    identidad: IdentidadOrden
    instante: AwareDatetime
    estado_propuesto: EstadoOrden
    reglas: tuple[ResultadoRegla, ...]
    motivos: tuple[MotivoAprobacion, ...]
    costo_repuestos_usd: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)] | None
    plan_publicable: PlanPublicable | None
    tareas_verificadas: tuple[TareaVerificada, ...]
    referencia_catalogo: ShaGit
    fuentes: tuple[Fuente, ...]
    revision_inspeccion: RevisionInspeccion | None = Field(default=None, exclude_if=lambda valor: valor is None)
    estado_riesgo_visual: EstadoRiesgoVisual | None = Field(default=None, exclude_if=lambda valor: valor is None)
    version_politica: Literal["e2-02.v1"] = VERSION_POLITICA

    @property
    def publicable(self) -> bool:
        return self.plan_publicable is not None

    @property
    def inspeccion_pendiente_local(self) -> bool:
        return (
            self.revision_inspeccion is not None and self.plan_publicable is None
            and not any(m.codigo in {
                "equipo_no_verificado", "equipo_observado_no_verificado", "tarea_no_aplicable",
                "tarea_desconocida", "material_no_aplicable", "materiales_inconsistentes", "ejecutor_incompatible",
            } for m in self.motivos)
        )

    @property
    def motivo(self) -> str | None:
        return ". ".join(m.texto for m in self.motivos) or None

    @model_validator(mode="after")
    def decision_coherente(self):
        if tuple(r.regla for r in self.reglas) != ("tareas", "inyeccion", "stock", "costo", "ejecutor"):
            raise ValueError("La decisión requiere las cinco reglas en orden")
        if (self.revision_inspeccion is not None) != any(m.codigo == "inspeccion_revision_humana" for m in self.motivos):
            raise ValueError("La decisión debe conservar el motivo de revisión de la inspección")
        favorable = (
            self.publicable and not self.motivos and all(r.resultado == "cumple" for r in self.reglas)
            and self.costo_repuestos_usd is not None and self.costo_repuestos_usd < _UMBRAL
        )
        esperada = EstadoOrden.aprobada if favorable else EstadoOrden.pendiente
        if self.estado_propuesto != esperada or (not favorable and not self.motivos):
            raise ValueError("Estado de decisión incoherente con la evaluación")
        return self


def _repuestos_no_estandar(entrada: EvaluacionAprobacion, codigo: str) -> tuple[MaterialNecesario, ...] | None:
    hechos = [
        r.repuestos for r in entrada.plan.requisitos_materiales
        if r.equipo == entrada.plan.equipo and r.tarea == codigo
    ]
    return hechos[0].leer(entrada.instante, "planificacion") if len(hechos) == 1 else None


def _verificar_tareas(entrada: EvaluacionAprobacion) -> tuple[list[TareaVerificada], list[MotivoAprobacion]]:
    plan, catalogo, instante = entrada.plan, entrada.catalogo, entrada.instante
    motivos = []
    if entrada.identidad.equipo_observado is not None and entrada.identidad.equipo_observado not in catalogo.equipos:
        motivos.append(MotivoAprobacion(codigo="equipo_observado_no_verificado", objeto=entrada.identidad.equipo_observado))
    equipo = plan.equipo
    if equipo not in catalogo.equipos:
        motivos.append(MotivoAprobacion(codigo="equipo_no_verificado", objeto=equipo))
        return [], motivos
    if not plan.tareas:
        motivos.append(MotivoAprobacion(codigo="tareas_incompletas"))
    if len(set(plan.tareas)) != len(plan.tareas):
        motivos.append(MotivoAprobacion(codigo="tareas_duplicadas"))

    verificadas = []
    aplicabilidad = plan.aplicabilidad.leer(instante, "planificacion", "inspeccion")
    for codigo in dict.fromkeys(plan.tareas):
        if codigo == "NO-ESTANDAR":
            motivos.append(MotivoAprobacion(codigo="tarea_no_estandar", objeto=codigo))
            manual = plan.tarea_manual.leer(instante, "planificacion")
            if manual is None or manual.equipo != equipo:
                motivos.append(MotivoAprobacion(codigo="tarea_sin_datos", objeto=codigo))
                continue
            verificadas.append(TareaVerificada(
                equipo=equipo, codigo=codigo, estandar=False, detiene=manual.detiene, ejecutor=manual.ejecutor,
                horas=manual.horas, repuestos=_repuestos_no_estandar(entrada, codigo),
            ))
            continue

        tarea = catalogo.resolver(equipo, codigo)
        if tarea is None:
            motivo = "tarea_no_aplicable" if any(t.codigo == codigo for t in catalogo.tareas) else "tarea_desconocida"
            motivos.append(MotivoAprobacion(codigo=motivo, objeto=codigo))
            continue
        if not tarea.estandar:
            motivos.append(MotivoAprobacion(codigo="tarea_no_estandar", objeto=codigo))
        if tarea.equipos is None and (
            aplicabilidad is None or aplicabilidad.equipo != equipo or codigo not in aplicabilidad.tareas
        ):
            motivos.append(MotivoAprobacion(codigo="aplicabilidad_no_verificada", objeto=codigo))
            continue
        if tarea.detiene is None or tarea.ejecutor is None:
            motivos.append(MotivoAprobacion(codigo="tarea_sin_datos", objeto=codigo))
            continue
        repuestos = tarea.repuestos
        if repuestos is None and not tarea.estandar:
            repuestos = _repuestos_no_estandar(entrada, codigo)
        verificadas.append(TareaVerificada(
            equipo=equipo, codigo=codigo, estandar=tarea.estandar, detiene=tarea.detiene, ejecutor=tarea.ejecutor,
            horas=tarea.horas, repuestos=repuestos,
        ))
    return verificadas, motivos


def _verificar_continuidad(
    entrada: EvaluacionAprobacion, detiene: bool | None, tareas: list[TareaVerificada],
) -> tuple[bool | None, list[MotivoAprobacion]]:
    impacto = entrada.continuidad.leer(entrada.instante, "planta")
    equipo = entrada.plan.equipo
    if (
        detiene is None or impacto is None or impacto.equipo != equipo or impacto.tareas != entrada.plan.tareas
        or impacto.detiene_equipo != detiene or impacto.reduce_inyeccion is None
    ):
        return None, [MotivoAprobacion(codigo="continuidad_no_verificada")]
    if impacto.reduce_inyeccion:
        return True, [MotivoAprobacion(codigo="reduce_inyeccion")]
    if not detiene or equipo not in entrada.catalogo.bombas:
        return False, []
    if impacto.estado_bomba is None:
        return None, [MotivoAprobacion(codigo="continuidad_no_verificada")]
    if impacto.estado_bomba != "marcha":
        return False, []
    reserva, intervencion = impacto.reserva, impacto.intervencion
    if reserva is None or reserva.equipo == equipo or reserva.equipo not in entrada.catalogo.bombas:
        return None, [MotivoAprobacion(codigo="reserva_bomba_no_verificada")]
    if reserva.apta is False or reserva.comprometida is True:
        return None, [MotivoAprobacion(codigo="reserva_bomba_no_disponible", objeto=reserva.equipo)]
    if (
        reserva.apta is not True or reserva.comprometida is not False or reserva.disponibilidad is None
        or intervencion is None or intervencion.desde.astimezone(timezone.utc) < entrada.instante.astimezone(timezone.utc)
    ):
        return None, [MotivoAprobacion(codigo="reserva_bomba_no_verificada", objeto=reserva.equipo)]
    duracion = duracion_tecnica(tareas)
    if duracion is None:
        return None, [MotivoAprobacion(codigo="duracion_intervencion_no_verificada")]
    if intervencion.duracion < duracion:
        return None, [MotivoAprobacion(codigo="duracion_intervencion_insuficiente")]
    if not reserva.disponibilidad.cubre(intervencion):
        return None, [MotivoAprobacion(codigo="reserva_bomba_cobertura_insuficiente", objeto=reserva.equipo)]
    return False, []


def _verificar_materiales(
    entrada: EvaluacionAprobacion, tareas: list[TareaVerificada],
) -> tuple[tuple[MaterialNecesario, ...] | None, list[MotivoAprobacion]]:
    motivos = [
        MotivoAprobacion(codigo="materiales_no_verificados", objeto=tarea.codigo)
        for tarea in tareas if tarea.repuestos is None
    ]
    if entrada.plan.materiales is None:
        return None, [*motivos, MotivoAprobacion(codigo="materiales_incompletos")]
    requeridos_por_tarea = tuple(r for tarea in tareas if tarea.repuestos is not None for r in tarea.repuestos)
    try:
        repuestos = consolidar_repuestos(entrada.plan.materiales)
        requeridos = consolidar_repuestos(requeridos_por_tarea)
    except ValueError:
        return None, [*motivos, MotivoAprobacion(codigo="materiales_inconsistentes")]
    cantidades = {r.codigo: r.cantidad for r in repuestos}
    for repuesto in (*requeridos_por_tarea, *repuestos):
        material = entrada.catalogo.material(repuesto.codigo)
        if (
            material is None or entrada.plan.equipo not in material.equipos or repuesto.unidad != material.unidad
            or repuesto.unidad in ("juego", "unidad", "kit") and repuesto.cantidad % 1 != 0
        ):
            motivos.append(MotivoAprobacion(codigo="material_no_aplicable", objeto=repuesto.codigo))
    for requerido in requeridos:
        if cantidades.get(requerido.codigo, Decimal(0)) < requerido.cantidad:
            motivos.append(MotivoAprobacion(codigo="materiales_incompletos", objeto=requerido.codigo))
    return (None if motivos else repuestos), list(dict.fromkeys(motivos))


def _verificar_stock(
    entrada: EvaluacionAprobacion, repuestos: tuple[MaterialNecesario, ...] | None,
) -> list[MotivoAprobacion]:
    if repuestos is None:
        return [MotivoAprobacion(codigo="stock_no_verificado")]
    motivos = []
    for repuesto in repuestos:
        registros = [i for i in entrada.inventario if i.codigo == repuesto.codigo]
        saldo = registros[0].saldo.leer(entrada.instante, "inventario") if len(registros) == 1 else None
        if saldo is None or saldo.unidad != repuesto.unidad:
            motivos.append(MotivoAprobacion(codigo="stock_no_verificado", objeto=repuesto.codigo))
            continue
        reserva = saldo.reserva
        reservada = reserva.cantidad if reserva and (reserva.orden_id, reserva.revision) == (
            entrada.identidad.id, entrada.identidad.revision,
        ) else Decimal(0)
        disponible = saldo.yacimiento - saldo.comprometido + reservada
        if repuesto.cantidad > disponible:
            motivos.append(MotivoAprobacion(codigo="sin_stock_yacimiento", objeto=repuesto.codigo))
        elif repuesto.cantidad > reservada and saldo.reservable is not True:
            codigo = "reserva_no_disponible" if saldo.reservable is False else "reserva_no_verificada"
            motivos.append(MotivoAprobacion(codigo=codigo, objeto=repuesto.codigo))
    return motivos


def _verificar_ejecutor(
    entrada: EvaluacionAprobacion, tareas: list[TareaVerificada], completas: bool,
) -> tuple[Ejecutor | None, list[MotivoAprobacion]]:
    ejecutor = entrada.ejecutor.leer(entrada.instante, "planificacion")
    if ejecutor is None:
        return None, [MotivoAprobacion(codigo="ejecutor_no_verificado")]
    motivos = [MotivoAprobacion(codigo="ejecutor_no_propio")] if ejecutor.tipo != "propio" else []
    if any(tarea.ejecutor != ejecutor.tipo for tarea in tareas):
        return None, [MotivoAprobacion(codigo="ejecutor_incompatible"), *motivos]
    if not completas:
        return None, [MotivoAprobacion(codigo="ejecutor_no_verificado"), *motivos]
    return ejecutor, motivos


def _resultado(regla: Regla, motivos: list[MotivoAprobacion], *incumplimientos: str) -> ResultadoRegla:
    if not motivos:
        return ResultadoRegla(regla=regla, resultado="cumple")
    resultado = "incumple" if any(m.codigo in incumplimientos for m in motivos) else "no_verificada"
    return ResultadoRegla(regla=regla, resultado=resultado)


def evaluar_aprobacion(entrada: EvaluacionAprobacion, *, para_ejecucion: bool = False) -> DecisionAutomatica:
    """Evaluar reglas y riesgo. La ejecución exige continuidad operativa acreditada."""
    if not isinstance(entrada, EvaluacionAprobacion):
        raise TypeError("Se requiere un snapshot de evaluación de órdenes")
    with localcontext(Context(prec=48)):
        return _evaluar(EvaluacionAprobacion.model_validate(entrada), para_ejecucion=para_ejecucion)


def riesgo_acreditado(entrada: EvaluacionAprobacion) -> RiesgoEstructural | None:
    riesgo = entrada.riesgo.leer(entrada.instante, "inspeccion", "vision_validada")
    if riesgo and (riesgo.resultado == "grave" or entrada.riesgo.fuente.origen == "inspeccion"):
        return riesgo
    return None


def inspeccion_descarta_riesgo(entrada: EvaluacionAprobacion, equipo: str, observado_en: datetime) -> bool:
    riesgo = riesgo_acreditado(entrada)
    return (
        riesgo is not None and riesgo.resultado == "descartado" and riesgo.equipo == equipo
        and entrada.riesgo.fuente.observada_en.astimezone(timezone.utc) > observado_en.astimezone(timezone.utc)
    )


def riesgo_resuelto(
    antecedente: EvaluacionAprobacion | tuple[EvaluacionAprobacion, ...] | None,
    entrada: EvaluacionAprobacion, decision: DecisionAutomatica, *, automatico: bool = False,
    acepta_incertidumbre: bool = False,
) -> bool:
    if acepta_incertidumbre:
        continuidad = entrada.continuidad.leer(entrada.instante, "planta")
        plan = decision.plan_publicable
        return (
            not automatico and not antecedente and entrada.estado_riesgo_visual == "sin_fotos"
            and decision.estado_riesgo_visual == "sin_fotos" and entrada.revision_inspeccion is not None
            and entrada.riesgo == Hecho[RiesgoEstructural]()
            and plan is not None and plan.tareas == ("I-VIB",) and plan.equipo == entrada.identidad.equipo_observado
            and not plan.detiene_equipo and not plan.reduce_inyeccion
            and continuidad is not None and continuidad.estado_bomba == "marcha"
        )
    if any(m.codigo == "riesgo_estructural_no_verificado" for m in decision.motivos):
        return False
    antecedentes = (antecedente,) if isinstance(antecedente, EvaluacionAprobacion) else antecedente
    if not antecedentes:
        return True
    vigente = riesgo_acreditado(entrada)
    if automatico or vigente is None:
        return False
    for anterior in antecedentes:
        previo = riesgo_acreditado(anterior)
        if previo is None or previo.resultado != "grave" or vigente.equipo != previo.equipo:
            return False
        if vigente.resultado == "descartado" and not inspeccion_descarta_riesgo(
            entrada, previo.equipo, anterior.riesgo.fuente.observada_en,
        ):
            return False
    return True


def _evaluar(entrada: EvaluacionAprobacion, *, para_ejecucion: bool) -> DecisionAutomatica:
    tareas, motivos_tareas = _verificar_tareas(entrada)
    completas = bool(tareas) and all(m.codigo == "tarea_no_estandar" for m in motivos_tareas)
    detiene = any(t.detiene for t in tareas) if completas else None
    reduce, motivos_inyeccion = _verificar_continuidad(entrada, detiene, tareas)
    repuestos, motivos_materiales = _verificar_materiales(entrada, tareas)
    if not completas:
        repuestos = None
    motivos_stock = _verificar_stock(entrada, repuestos)
    costo = costo_repuestos(repuestos, entrada.catalogo) if repuestos is not None else None
    motivos_costo = []
    if costo is None:
        motivos_costo.append(MotivoAprobacion(codigo="precio_no_verificado"))
    elif costo >= _UMBRAL:
        motivos_costo.append(MotivoAprobacion(codigo="costo_en_umbral_o_superior"))
    ejecutor, motivos_ejecutor = _verificar_ejecutor(entrada, tareas, completas)
    riesgo = riesgo_acreditado(entrada)
    motivos_riesgo = []
    if riesgo and riesgo.resultado == "grave" and riesgo.equipo in (entrada.plan.equipo, entrada.identidad.equipo_observado):
        motivos_riesgo.append(MotivoAprobacion(codigo="danio_estructural_grave"))
    elif riesgo is None or riesgo.resultado != "descartado" or riesgo.equipo != entrada.plan.equipo:
        motivos_riesgo.append(MotivoAprobacion(codigo="riesgo_estructural_no_verificado"))

    reglas = (
        _resultado("tareas", motivos_tareas, "tarea_no_estandar", "tarea_no_aplicable", "tarea_desconocida"),
        _resultado("inyeccion", motivos_inyeccion, "reduce_inyeccion", "reserva_bomba_no_disponible",
                   "duracion_intervencion_insuficiente", "reserva_bomba_cobertura_insuficiente"),
        _resultado("stock", [*motivos_materiales, *motivos_stock], "sin_stock_yacimiento", "reserva_no_disponible",
                   "material_no_aplicable"),
        _resultado("costo", motivos_costo, "costo_en_umbral_o_superior"),
        _resultado("ejecutor", motivos_ejecutor, "ejecutor_no_propio", "ejecutor_incompatible"),
    )
    motivos = (
        *motivos_tareas, *motivos_inyeccion, *motivos_materiales, *motivos_stock, *motivos_costo,
        *motivos_ejecutor, *motivos_riesgo,
    )
    if entrada.revision_inspeccion is not None:
        motivos += (MotivoAprobacion(codigo="inspeccion_revision_humana"),)
    impacto_presentacion = None
    if (
        reduce is None and detiene is not None and not para_ejecucion
        and entrada.revision_inspeccion is not None and entrada.impacto_inspeccion is not None
    ):
        origen = "planta" if detiene else "planificacion"
        impacto = entrada.impacto_inspeccion.leer(entrada.instante, origen)
        if impacto is not None and (impacto.equipo, impacto.tareas, impacto.detiene_equipo) == (
            entrada.plan.equipo, entrada.plan.tareas, detiene,
        ):
            reduce = impacto.reduce_inyeccion
            if reduce is not None:
                impacto_presentacion = entrada.impacto_inspeccion
    plan = None
    if detiene is not None and reduce is not None and ejecutor is not None and repuestos is not None:
        plan = PlanPublicable(
            equipo=entrada.plan.equipo, tareas=entrada.plan.tareas, detiene_equipo=detiene,
            reduce_inyeccion=reduce, ejecutor=ejecutor, repuestos=repuestos, citas=entrada.plan.citas,
        )
    fuentes = tuple(dict.fromkeys(
        o.fuente for o in (
            entrada.continuidad, entrada.ejecutor, entrada.riesgo, entrada.plan.tarea_manual, entrada.plan.aplicabilidad,
            impacto_presentacion,
            *(r.repuestos for r in entrada.plan.requisitos_materiales),
            *(i.saldo for i in entrada.inventario),
        ) if o is not None and o.fuente is not None
    ))
    estado = EstadoOrden.aprobada if plan and not motivos else EstadoOrden.pendiente
    return DecisionAutomatica(
        identidad=entrada.identidad, instante=entrada.instante, estado_propuesto=estado, reglas=reglas,
        motivos=motivos, costo_repuestos_usd=costo, plan_publicable=plan, tareas_verificadas=tuple(tareas),
        referencia_catalogo=entrada.catalogo.revision, fuentes=fuentes,
        revision_inspeccion=entrada.revision_inspeccion, estado_riesgo_visual=entrada.estado_riesgo_visual,
    )
