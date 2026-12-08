"""Transiciones puras con evidencias aportadas por los servicios autorizados."""

from datetime import datetime, timezone
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Literal

from planta_contrato import EstadoOrden
from pydantic import AwareDatetime, Field, model_validator

from sistema.ordenes.certificacion import Liquidacion
from sistema.ordenes.cierre_modelos import DetalleCierre
from sistema.plant_tool_models import Sha256
from sistema.ordenes.modelos import (
    ContratoOrden,
    Fuente,
    IdentidadOrden,
    Identificador,
    ImporteUSD,
    Origen,
    PlanPublicable,
    Revision,
    TextoNoVacio,
)
from sistema.ordenes.reglas_aprobacion import (
    ConfirmacionIVIB, DecisionAutomatica, EvaluacionAprobacion, evaluar_aprobacion, riesgo_resuelto,
)


Rol = Literal["sistema", "planificador", "supervisor", "inspector"]
Accion = Literal[
    "enviar_revision", "reevaluar_pendiente", "aprobar_automaticamente", "aprobar", "rechazar", "registrar_ejecucion",
    "validar_cierre_propio", "validar_cierre_contratado", "cerrar", "observar", "conciliar_aclaracion",
    "aclarar", "certificar", "rectificar_cierre_propio",
]
_TRANSICIONES = MappingProxyType({
    "enviar_revision": (EstadoOrden.borrador, EstadoOrden.pendiente, "sistema"),
    "reevaluar_pendiente": (EstadoOrden.pendiente, EstadoOrden.pendiente, "sistema"),
    "aprobar_automaticamente": (EstadoOrden.borrador, EstadoOrden.aprobada, "sistema"),
    "aprobar": (EstadoOrden.pendiente, EstadoOrden.aprobada, "planificador"),
    "rechazar": (EstadoOrden.pendiente, EstadoOrden.rechazada, "planificador"),
    "registrar_ejecucion": (EstadoOrden.aprobada, EstadoOrden.ejecutada, "sistema"),
    "validar_cierre_propio": (EstadoOrden.aprobada, EstadoOrden.ejecutada, "supervisor"),
    "rectificar_cierre_propio": (EstadoOrden.ejecutada, EstadoOrden.ejecutada, "supervisor"),
    "validar_cierre_contratado": (EstadoOrden.aprobada, EstadoOrden.ejecutada, "inspector"),
    "cerrar": (EstadoOrden.ejecutada, EstadoOrden.cerrada, "supervisor"),
    "observar": (EstadoOrden.ejecutada, EstadoOrden.observada, "inspector"),
    "conciliar_aclaracion": (EstadoOrden.observada, EstadoOrden.ejecutada, "sistema"),
    "aclarar": (EstadoOrden.observada, EstadoOrden.ejecutada, "inspector"),
    "certificar": (EstadoOrden.ejecutada, EstadoOrden.certificada, "inspector"),
})


def rol_accion(accion: Accion) -> Rol:
    return _TRANSICIONES[accion][2]


class TransicionInvalida(ValueError):
    """El comando no satisface la autoridad o una guarda de negocio."""


class Autoridad(ContratoOrden):
    """Contexto entregado por un autenticador o un componente interno de confianza."""

    actor_id: Identificador
    rol: Rol
    acreditacion: Fuente

    def vigente(self, instante: datetime) -> bool:
        return self.acreditacion.origen == "identidad" and self.acreditacion.vigente(instante)


class ComandoTransicion(ContratoOrden):
    id: Identificador
    orden_id: Identificador
    revision_esperada: Revision
    ts: AwareDatetime
    accion: Accion
    motivo: TextoNoVacio | None = None
    confirmacion_revision_inspeccion: Sha256 | None = Field(default=None, exclude_if=lambda valor: valor is None)
    confirmacion_ivib_sin_fotos: ConfirmacionIVIB | None = Field(default=None, exclude_if=lambda valor: valor is None)

    @model_validator(mode="after")
    def confirmacion_ivib_autorizada(self):
        if self.confirmacion_ivib_sin_fotos and (
            self.accion != "aprobar" or not self.confirmacion_revision_inspeccion or not self.motivo
        ):
            raise ValueError("La confirmación requiere aprobación humana, huella y motivo")
        return self


class LiberacionEjecucion(ContratoOrden):
    """Confirmación del servicio que podrá comprometer los recursos de la revisión."""

    identidad: IdentidadOrden
    plan: PlanPublicable
    fuente: Fuente


class CierreVerificado(ContratoOrden):
    identidad: IdentidadOrden
    nota_id: Identificador
    diferencias_pendientes: bool
    fuente: Fuente
    detalle: DetalleCierre | None = None

    @model_validator(mode="after")
    def diferencias_coherentes(self):
        if self.detalle is not None and bool(self.detalle.diferencias) != self.diferencias_pendientes:
            raise ValueError("La marca de diferencias debe coincidir con el cierre detallado")
        return self


class HabilitaVerificada(ContratoOrden):
    identidad: IdentidadOrden
    nota_id: Identificador
    numero: Annotated[str, Field(pattern=r"^HAB-[0-9]{4}-[0-9]{4}$")]
    monto_usd: ImporteUSD
    fuente: Fuente
    liquidacion: Liquidacion | None = None

    @model_validator(mode="after")
    def importe_coherente(self):
        if self.liquidacion is not None and (
            self.liquidacion.monto_usd != self.monto_usd or self.liquidacion.diferencias
            or self.liquidacion.registro.orden_id != self.identidad.id
        ):
            raise ValueError("La habilita requiere una liquidación conciliada de la misma orden")
        return self


class RegistroTransicion(ContratoOrden):
    origen: EstadoOrden
    destino: EstadoOrden
    comando: ComandoTransicion
    autoridad: Autoridad


class OrdenTrabajo(ContratoOrden):
    identidad: IdentidadOrden
    ts: AwareDatetime
    estado: EstadoOrden = EstadoOrden.borrador
    plan: PlanPublicable | None = None
    evaluacion: DecisionAutomatica | None = None
    reevaluacion_pendiente: DecisionAutomatica | None = Field(default=None, exclude_if=lambda v: v is None)
    evaluacion_aprobacion: DecisionAutomatica | None = None
    historial: tuple[RegistroTransicion, ...] = ()
    liberacion: LiberacionEjecucion | None = None
    cierre: CierreVerificado | None = None
    habilita: HabilitaVerificada | None = None

    @property
    def ultima_transicion(self) -> RegistroTransicion | None:
        return self.historial[-1] if self.historial else None

    @property
    def revision_inspeccion(self):
        decision = self.reevaluacion_pendiente or self.evaluacion
        return decision.revision_inspeccion if decision is not None else None

    @property
    def costo_repuestos_usd(self) -> Decimal | None:
        decision = self.evaluacion_aprobacion or self.reevaluacion_pendiente or self.evaluacion
        return decision.costo_repuestos_usd if decision is not None else None

    @property
    def motivo(self) -> str | None:
        if self.estado == EstadoOrden.pendiente and self.evaluacion:
            decision = self.reevaluacion_pendiente or self.evaluacion
            return decision.motivo or "La orden sigue sujeta a decisión del planificador"
        if self.estado in (EstadoOrden.rechazada, EstadoOrden.observada) and self.ultima_transicion:
            return self.ultima_transicion.comando.motivo
        return None

    @model_validator(mode="after")
    def historial_coherente(self):
        estado, ts = EstadoOrden.borrador, None
        revision = self.identidad.revision - len(self.historial)
        ids = set()
        for registro in self.historial:
            cmd = registro.comando
            instante = cmd.ts.astimezone(timezone.utc)
            if (
                revision < 0 or registro.origen != estado or cmd.id in ids or cmd.orden_id != self.identidad.id
                or cmd.revision_esperada != revision or ts is not None and instante < ts
                or (registro.origen, registro.destino, registro.autoridad.rol) != _TRANSICIONES[cmd.accion]
                or not registro.autoridad.vigente(cmd.ts)
            ):
                raise ValueError("Historial de orden incoherente")
            ids.add(cmd.id)
            estado, ts = registro.destino, instante
            revision += 1
        if estado != self.estado or (ts is not None and ts != self.ts.astimezone(timezone.utc)):
            raise ValueError("Estado o fecha sin transición registrada")
        self._validar_evidencias()
        return self

    def _validar_evidencias(self):
        if self.historial:
            inicial = self.historial[0]
            identidad = self.identidad.model_copy(update={"revision": inicial.comando.revision_esperada})
            if (
                self.evaluacion is None or self.evaluacion.identidad != identidad
                or self.evaluacion.instante.astimezone(timezone.utc) != inicial.comando.ts.astimezone(timezone.utc)
                or self.evaluacion.estado_propuesto != inicial.destino
                or self.evaluacion.plan_publicable is None and not (
                    inicial.destino == EstadoOrden.pendiente and self.evaluacion.inspeccion_pendiente_local
                )
                or self.reevaluacion_pendiente is None and self.evaluacion.plan_publicable != self.plan
            ):
                raise ValueError("La decisión inicial requiere una evaluación de la misma orden y revisión")
        elif self.evaluacion:
            if (
                self.evaluacion.identidad != self.identidad
                or self.evaluacion.instante.astimezone(timezone.utc) != self.ts.astimezone(timezone.utc)
                or self.evaluacion.plan_publicable != self.plan
            ):
                raise ValueError("El borrador requiere evaluación de su propio plan y revisión")
        elif self.plan is not None:
            raise ValueError("El borrador necesita una evaluación para presentar un plan publicable")

        reevaluacion = next((r.comando for r in reversed(self.historial) if r.comando.accion == "reevaluar_pendiente"), None)
        vigente = self.reevaluacion_pendiente
        if (reevaluacion is None) != (vigente is None) or vigente is not None and (
            vigente.identidad != self.identidad.model_copy(update={"revision": reevaluacion.revision_esperada})
            or vigente.instante != reevaluacion.ts or vigente.plan_publicable != self.plan
        ):
            raise ValueError("Reevaluación incompatible con la revisión pendiente")

        aprobacion = next((r for r in self.historial if r.destino == EstadoOrden.aprobada), None)
        if not self._respalda(aprobacion, self.liberacion, "liberacion") or (
            self.liberacion and self.liberacion.plan != self.plan
        ):
            raise ValueError("Liberación ausente o incompatible con la aprobación")
        autorizada = self.evaluacion_aprobacion
        if aprobacion is None and autorizada is not None:
            raise ValueError("Una evaluación de autorización requiere una aprobación registrada")
        if aprobacion is not None:
            cmd = aprobacion.comando
            if (
                autorizada is None
                or autorizada.identidad != self.identidad.model_copy(update={"revision": cmd.revision_esperada})
                or autorizada.instante.astimezone(timezone.utc) != cmd.ts.astimezone(timezone.utc)
                or autorizada.plan_publicable != self.plan
                or cmd.accion == "aprobar_automaticamente" and autorizada != self.evaluacion
                or autorizada.revision_inspeccion != self.revision_inspeccion
            ):
                raise ValueError("Evaluación de autorización incompatible con la aprobación y su liberación")
            if cmd.confirmacion_ivib_sin_fotos and autorizada.estado_riesgo_visual != "sin_fotos":
                raise ValueError("La aprobación de I-VIB requiere un corte confirmado sin fotos")
            if self.revision_inspeccion is not None and (
                cmd.accion != "aprobar" or cmd.confirmacion_revision_inspeccion != self.revision_inspeccion.huella
                or cmd.motivo is None
            ):
                raise ValueError("La aprobación carece de la confirmación humana de la inspección")
        if (
            aprobacion and aprobacion.comando.accion == "aprobar"
            and any(m.codigo == "danio_estructural_grave" for m in (*self.evaluacion.motivos, *autorizada.motivos))
            and not aprobacion.comando.motivo
        ):
            raise ValueError("La autorización ante daño estructural grave requiere motivo")
        if any(r.destino in (EstadoOrden.observada, EstadoOrden.certificada) for r in self.historial):
            if self.plan.ejecutor.tipo != "contratista":
                raise ValueError("La revisión de inspector requiere trabajo de contratista")
        if self.estado == EstadoOrden.cerrada and self.plan.ejecutor.tipo != "propio":
            raise ValueError("El cierre de supervisor requiere trabajo propio")
        ultima_ejecucion = next((r for r in reversed(self.historial) if r.destino == EstadoOrden.ejecutada), None)
        if not self._respalda(ultima_ejecucion, self.cierre, "ejecucion"):
            raise ValueError("El cierre no respalda la orden ejecutada")
        certificacion = self.ultima_transicion if self.estado == EstadoOrden.certificada else None
        if not self._respalda(certificacion, self.habilita, "certificacion") or (
            self.habilita and (self.cierre.diferencias_pendientes or self.habilita.nota_id != self.cierre.nota_id)
        ):
            raise ValueError("La certificación requiere habilita y cierre conciliado de la misma orden")
        if self.estado in (EstadoOrden.pendiente, EstadoOrden.rechazada, EstadoOrden.observada) and not self.motivo:
            raise ValueError("El estado requiere un motivo")

    def _respalda(self, registro, evidencia, origen: Origen) -> bool:
        if registro is None:
            return evidencia is None
        cmd = registro.comando
        identidad = self.identidad.model_copy(update={"revision": cmd.revision_esperada})
        return (
            evidencia is not None and evidencia.identidad == identidad
            and evidencia.fuente.origen == origen and evidencia.fuente.vigente(cmd.ts)
        )


def _evaluar_transicion(orden, cmd, evaluacion, destino) -> DecisionAutomatica:
    if (
        not isinstance(evaluacion, EvaluacionAprobacion) or evaluacion.identidad != orden.identidad
        or evaluacion.instante.astimezone(timezone.utc) != cmd.ts.astimezone(timezone.utc)
    ):
        raise TransicionInvalida("La decisión requiere una evaluación de esta revisión en el instante del comando")
    decision = evaluar_aprobacion(evaluacion, para_ejecucion=destino == EstadoOrden.aprobada)
    if cmd.accion != "reevaluar_pendiente" and decision.revision_inspeccion != orden.revision_inspeccion:
        raise TransicionInvalida("La evaluación cambió la revisión de la inspección")
    pendiente_local = cmd.accion == "enviar_revision" and decision.inspeccion_pendiente_local
    if (
        decision.plan_publicable is None and not pendiente_local
        or cmd.accion != "reevaluar_pendiente" and decision.plan_publicable != orden.plan
        or cmd.accion not in ("aprobar", "reevaluar_pendiente") and decision.estado_propuesto != destino
    ):
        raise TransicionInvalida("La decisión evaluada no autoriza este plan y transición")
    if destino == EstadoOrden.aprobada and decision.costo_repuestos_usd is None:
        raise TransicionInvalida("La aprobación requiere el costo vigente acreditado")
    if (cmd.accion == "aprobar_automaticamente" and orden.evaluacion
            and any(m.codigo == "danio_estructural_grave" for m in orden.evaluacion.motivos)):
        raise TransicionInvalida("El antecedente de daño estructural grave requiere revisión humana")
    if cmd.accion == "aprobar" and not riesgo_resuelto(
        (), evaluacion, decision, acepta_incertidumbre=cmd.confirmacion_ivib_sin_fotos is not None,
    ):
        raise TransicionInvalida("La aprobación requiere una evaluación vigente del riesgo estructural")
    return decision


def crear_borrador(entrada: EvaluacionAprobacion) -> OrdenTrabajo:
    """Conservar la evaluación del candidato con su plan proyectable, si existe."""
    decision = evaluar_aprobacion(entrada)
    return OrdenTrabajo(
        identidad=decision.identidad, ts=decision.instante, plan=decision.plan_publicable, evaluacion=decision,
    )


def aplicar_transicion(
    orden: OrdenTrabajo, comando: ComandoTransicion, autoridad: Autoridad, *,
    evaluacion: EvaluacionAprobacion | None = None, liberacion: LiberacionEjecucion | None = None,
    cierre: CierreVerificado | None = None, habilita: HabilitaVerificada | None = None,
) -> OrdenTrabajo:
    """Validar un comando y devolver la siguiente revisión sin escribir ni publicar."""
    if not isinstance(autoridad, Autoridad):
        raise TransicionInvalida("Se requiere un contexto de autoridad acreditado")
    if any(e is not None and not isinstance(e, tipo) for e, tipo in (
        (liberacion, LiberacionEjecucion), (cierre, CierreVerificado), (habilita, HabilitaVerificada),
    )):
        raise TransicionInvalida("Las evidencias requieren un contrato del servicio responsable")
    orden = OrdenTrabajo.model_validate(orden)
    comando = ComandoTransicion.model_validate(comando)
    autoridad = Autoridad.model_validate(autoridad)
    accion = comando.accion
    origen, destino, rol = _TRANSICIONES[accion]
    if orden.estado != origen or autoridad.rol != rol or not autoridad.vigente(comando.ts):
        raise TransicionInvalida("Estado de origen o autoridad inválidos")
    if (comando.orden_id, comando.revision_esperada) != (orden.identidad.id, orden.identidad.revision):
        raise TransicionInvalida("El comando corresponde a otra orden o revisión")
    if comando.ts.astimezone(timezone.utc) < orden.ts.astimezone(timezone.utc) or any(
        r.comando.id == comando.id for r in orden.historial
    ):
        raise TransicionInvalida("Instante anterior o comando ya aplicado")
    if orden.plan is None and not (
        orden.evaluacion and orden.evaluacion.inspeccion_pendiente_local
        and accion in ("enviar_revision", "reevaluar_pendiente", "rechazar")
    ):
        raise TransicionInvalida("La orden todavía carece de un plan publicable")
    revision_inspeccion = orden.revision_inspeccion
    if accion == "aprobar_automaticamente" and revision_inspeccion is not None:
        raise TransicionInvalida("La inspección requiere revisión humana")
    confirmacion = comando.confirmacion_revision_inspeccion
    if accion == "aprobar" and revision_inspeccion is not None:
        if confirmacion != revision_inspeccion.huella or comando.motivo is None:
            raise TransicionInvalida("Confirma la revisión de la justificación de esta inspección e indica tu motivo")
    elif confirmacion is not None:
        raise TransicionInvalida("La confirmación no corresponde a esta decisión")

    decision, autorizada = orden.evaluacion, orden.evaluacion_aprobacion
    reevaluacion = orden.reevaluacion_pendiente
    if origen == EstadoOrden.borrador:
        decision = _evaluar_transicion(orden, comando, evaluacion, destino)
    if accion == "reevaluar_pendiente":
        reevaluacion = _evaluar_transicion(orden, comando, evaluacion, destino)
    if destino == EstadoOrden.aprobada:
        autorizada = decision if origen == EstadoOrden.borrador else _evaluar_transicion(orden, comando, evaluacion, destino)
    requiere_motivo = accion in ("rechazar", "observar") or (
        accion == "aprobar" and any(m.codigo == "danio_estructural_grave" for m in (*decision.motivos, *autorizada.motivos))
    )
    if requiere_motivo and comando.motivo is None:
        raise TransicionInvalida("La decisión requiere un motivo explícito")
    if accion == "cerrar" and orden.plan.ejecutor.tipo != "propio":
        raise TransicionInvalida("El supervisor cierra únicamente trabajos de personal propio")
    if accion in ("validar_cierre_propio", "validar_cierre_contratado"):
        tipo = "propio" if accion == "validar_cierre_propio" else "contratista"
        if orden.plan.ejecutor.tipo != tipo or not comando.motivo or cierre is None or cierre.detalle is None:
            raise TransicionInvalida("La validación requiere constatar la procedencia del cierre del ejecutor")
    if accion == "rectificar_cierre_propio" and (
        orden.plan.ejecutor.tipo != "propio" or orden.cierre is None or not orden.cierre.diferencias_pendientes
        or orden.cierre.detalle is None or cierre is None or cierre.detalle is None or cierre.diferencias_pendientes
        or cierre.nota_id == orden.cierre.nota_id or cierre.detalle.ts_nota <= orden.cierre.detalle.ts_nota
        or not comando.motivo
    ):
        raise TransicionInvalida("La rectificación exige un nuevo cierre propio posterior y conciliado")
    if accion == "cerrar" and (orden.cierre is None or orden.cierre.diferencias_pendientes):
        raise TransicionInvalida("El cierre definitivo requiere una ejecución conciliada")
    if accion in ("observar", "certificar") and orden.plan.ejecutor.tipo != "contratista":
        raise TransicionInvalida("El inspector decide únicamente sobre trabajos de contratista")
    if accion in ("conciliar_aclaracion", "aclarar") and cierre and orden.cierre and (
        cierre.nota_id, cierre.fuente.referencia, cierre.fuente.revision
    ) == (orden.cierre.nota_id, orden.cierre.fuente.referencia, orden.cierre.fuente.revision):
        raise TransicionInvalida("La observación requiere nueva evidencia de cierre")

    registro = RegistroTransicion(origen=origen, destino=destino, comando=comando, autoridad=autoridad)
    try:
        return OrdenTrabajo(
            identidad=orden.identidad.model_copy(update={"revision": orden.identidad.revision + 1}),
            ts=comando.ts, estado=destino, plan=reevaluacion.plan_publicable if reevaluacion else orden.plan,
            evaluacion=decision, reevaluacion_pendiente=reevaluacion, historial=(*orden.historial, registro),
            evaluacion_aprobacion=autorizada,
            liberacion=liberacion if destino == EstadoOrden.aprobada else orden.liberacion,
            cierre=cierre if destino == EstadoOrden.ejecutada else orden.cierre,
            habilita=habilita if destino == EstadoOrden.certificada else None,
        )
    except ValueError as error:
        raise TransicionInvalida("Falta evidencia válida para aplicar la transición") from error
