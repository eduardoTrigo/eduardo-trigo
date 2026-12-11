"""Frontera transaccional de los comandos y la liberación de recursos de una orden."""

import logging
from datetime import datetime, timedelta, timezone
from typing import Literal

from planta_contrato import EstadoOrden
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import Field, ValidationError, model_validator

from sistema.auditoria import registrar_paso
from sistema.ordenes.checkpoint import RepositorioCheckpoints
from sistema.ordenes.certificacion import CertificacionBloqueada, fecha_planta, liquidar
from sistema.ordenes.cierre_modelos import DeclaracionCierre, DetalleCierre, conciliar
from sistema.ordenes.estados import (
    Autoridad, CierreVerificado, ComandoTransicion, HabilitaVerificada, LiberacionEjecucion,
    OrdenTrabajo, TransicionInvalida, aplicar_transicion, rol_accion,
)
from sistema.ordenes.inbox import InboxOrdenes
from sistema.ordenes.modelos import ContratoOrden, Fuente, Identificador, Revision, TextoNoVacio
from sistema.ordenes.persistencia import (
    ConflictoOrden, RepositorioOrdenes, VerificarOperacion, bloquear, desde_jsonb, documento, huella,
)
from sistema.ordenes.recursos import Almacen, capturar_recursos, conciliar_consumo_propio
from sistema.ordenes.reglas_aprobacion import (
    ConfirmacionIVIB, DecisionAutomatica, EvaluacionAprobacion, evaluar_aprobacion, riesgo_resuelto,
)
from sistema.plant_tool_models import Sha256


logger = logging.getLogger(__name__)
_APROBACIONES = ("aprobar", "aprobar_automaticamente")
VALIDACIONES_CIERRE = ("validar_cierre_propio", "validar_cierre_contratado", "rectificar_cierre_propio")


class LiberacionVencida(RuntimeError):
    """Una fuente de la liberación venció antes de confirmar el comando."""


class AprobacionSinPublicar(ConflictoOrden):
    """El cierre espera confirmación del despacho de la aprobación."""


class SolicitudComando(ContratoOrden):
    """Entrada del adaptador acreditado. La liberación se construye dentro de la transacción."""

    comando: ComandoTransicion
    autoridad: Autoridad
    evaluacion: EvaluacionAprobacion | None = None
    almacen: Almacen = "yacimiento"
    coordinacion: Fuente | None = None
    cierre: CierreVerificado | None = None
    habilita: HabilitaVerificada | None = None


class DecisionHumana(ContratoOrden):
    comando_id: Identificador
    correlation_id: Identificador
    revision_esperada: Revision
    accion: Literal["aprobar", "rechazar", "cerrar", "observar", "aclarar", "certificar",
                    "validar_cierre_propio", "validar_cierre_contratado", "rectificar_cierre_propio"]
    motivo: TextoNoVacio | None = None
    aclaracion: DeclaracionCierre | None = None
    referencia_aclaracion: TextoNoVacio | None = None
    nota_id: Identificador | None = None
    confirmacion_revision_inspeccion: Sha256 | None = Field(default=None, exclude_if=lambda valor: valor is None)
    confirmacion_ivib_sin_fotos: ConfirmacionIVIB | None = Field(default=None, exclude_if=lambda valor: valor is None)

    @model_validator(mode="after")
    def aclaracion_documentada(self):
        if self.confirmacion_revision_inspeccion is not None and (self.accion != "aprobar" or not self.motivo):
            raise ValueError("La confirmación de la revisión requiere una aprobación con motivo")
        if self.confirmacion_ivib_sin_fotos and not self.confirmacion_revision_inspeccion:
            raise ValueError("La confirmación de I-VIB requiere la huella de revisión")
        if (self.accion in VALIDACIONES_CIERRE) != (self.nota_id is not None):
            raise ValueError("La validación de procedencia requiere la identidad de NotaCierre")
        if self.accion in VALIDACIONES_CIERRE and not self.motivo:
            raise ValueError("La validación de procedencia requiere la evidencia consultada")
        if self.accion == "aclarar":
            if self.aclaracion is None or not self.referencia_aclaracion or not self.motivo:
                raise ValueError("La aclaración requiere declaración corregida, referencia y motivo")
        elif self.aclaracion is not None or self.referencia_aclaracion is not None:
            raise ValueError("Los campos de aclaración corresponden a la acción aclarar")
        return self


class CoordinacionAcreditada(ContratoOrden):
    orden_id: Identificador
    revision: Revision
    almacen: Almacen = "yacimiento"
    fuente: Fuente


class ResultadoComando(ContratoOrden):
    orden: OrdenTrabajo
    evaluacion: DecisionAutomatica | None = None
    bloqueo: Literal[
        "plan_cambio", "evaluacion_pendiente", "recursos_no_confirmados", "coordinacion_no_acreditada",
        "precio_no_acreditado", "riesgo_estructural_no_resuelto", "catalogo_incompatible", "condiciones_ivib_no_confirmadas",
        "cierre_propio_no_conciliado", "plan_operativo_incompleto",
    ] | None = None
    recursos_faltantes: tuple[str, ...] = ()
    diferencias_cierre: tuple[TextoNoVacio, ...] = Field(default=(), exclude_if=lambda valor: not valor)

    @model_validator(mode="after")
    def aprobacion_coherente(self):
        if self.orden.estado == EstadoOrden.aprobada and self.evaluacion != self.orden.evaluacion_aprobacion:
            raise ValueError("El resultado debe conservar la evaluación utilizada para autorizar la ejecución")
        return self


class ServicioOrdenes:
    def __init__(self, repositorio: RepositorioOrdenes, *, registros_comerciales=(), estado_ingreso=None,
                 coordinaciones=(), verificar_ivib_simulada=None):
        self.verificar_ivib_simulada = verificar_ivib_simulada
        self.repositorio = repositorio
        self.estado_ingreso = estado_ingreso
        self.registros_comerciales = {(r.orden_id, r.revision_aprobada): r for r in registros_comerciales}
        if len(self.registros_comerciales) != len(registros_comerciales):
            raise ValueError("Hay registros comerciales duplicados para la misma aprobación")
        self.coordinaciones = {(c.orden_id, c.revision): c for c in coordinaciones}
        if len(self.coordinaciones) != len(coordinaciones):
            raise ValueError("Hay coordinaciones duplicadas para la misma revisión")

    def registrar_cierre(self, nota, detalle: DetalleCierre, *, reloj=None) -> ResultadoComando:
        """Confirma una NotaCierre y su efecto en la misma transacción de órdenes."""
        reloj = reloj or (lambda: datetime.now(timezone.utc))
        comando_id = f"CIERRE-{huella(nota.id)}"
        firma = huella(documento(nota))
        with self.repositorio.transaccion() as db:
            bloquear(db, f"comando:{comando_id}")
            anterior = self._confirmado(db, comando_id, firma)
            if anterior is not None:
                return anterior
            bloquear(db, f"orden:{nota.orden_id}")
            actual = self.repositorio._obtener(db, nota.orden_id)
            if actual is None or actual.estado != EstadoOrden.aprobada:
                raise ConflictoOrden("El cierre requiere una orden aprobada")
            self._verificar_nota(actual, nota, detalle)
            instante = reloj()
            comando = ComandoTransicion(id=comando_id, orden_id=nota.orden_id, ts=instante,
                                        accion="registrar_ejecucion", revision_esperada=actual.identidad.revision)
            autoridad = Autoridad(actor_id="ingreso-cierres", rol="sistema",
                                  acreditacion=self._fuente("identidad", comando))
            cierre = self._cierre(actual, nota.id, detalle, comando)
            resultado = self._aplicar_y_registrar(
                db, actual, SolicitudComando(comando=comando, autoridad=autoridad, cierre=cierre), firma, None,
            )
        self._registrar_confirmacion(resultado, comando, nota_id=nota.id)
        return resultado

    def recuperar_cierre(self, nota) -> ResultadoComando | None:
        with self.repositorio.transaccion() as db:
            return self._confirmado(db, f"CIERRE-{huella(nota.id)}", huella(documento(nota)))

    @staticmethod
    def _verificar_nota(actual, nota, detalle, *, rectificar=False):
        estado = EstadoOrden.ejecutada if rectificar else EstadoOrden.aprobada
        if (actual.estado != estado or actual.identidad.id != nota.orden_id
                or actual.plan.ejecutor.nombre.strip().casefold() != nota.empresa.strip().casefold()
                or (detalle.tecnico, detalle.empresa, detalle.ts_nota, detalle.audio_url, detalle.fotos)
                != (nota.tecnico, nota.empresa, nota.ts, nota.audio_url, tuple(nota.fotos))
                or detalle.declaracion.orden_mencionada not in (None, nota.orden_id)):
            raise TransicionInvalida("El cierre no coincide con la identidad de la orden o de la nota")
        if not detalle.declaracion.tareas:
            raise TransicionInvalida("El cierre carece de tareas ejecutadas identificadas")

    @staticmethod
    def _fuente(origen, comando):
        return Fuente(origen=origen, referencia=comando.id, revision=str(comando.revision_esperada),
                      observada_en=comando.ts, vence_en=comando.ts + timedelta(seconds=1))

    def _cierre(self, actual, nota_id, detalle, comando):
        diferencias = conciliar(actual.plan, actual.identidad.id, detalle.declaracion)
        return CierreVerificado(identidad=actual.identidad, nota_id=nota_id, diferencias_pendientes=bool(diferencias),
                                fuente=self._fuente("ejecucion", comando),
                                detalle=detalle.model_copy(update={"diferencias": diferencias}))

    def _habilita(self, db, actual, comando):
        if actual.estado != EstadoOrden.ejecutada or actual.cierre is None or actual.cierre.detalle is None:
            raise TransicionInvalida("La certificación requiere un cierre de contratista documentado")
        if actual.cierre.diferencias_pendientes:
            raise TransicionInvalida("El cierre tiene diferencias técnicas pendientes")
        if self.estado_ingreso is not None and self.estado_ingreso(actual.cierre.nota_id) != "completada":
            raise TransicionInvalida("El ingreso del cierre requiere conciliación")
        aprobada = next(r.comando.revision_esperada + 1 for r in actual.historial if r.destino == EstadoOrden.aprobada)
        registro = self.registros_comerciales.get((actual.identidad.id, aprobada))
        detalle = actual.cierre.detalle
        if registro is None or registro.permanencia.hasta > detalle.ts_nota:
            raise TransicionInvalida("Falta el registro autorizado de ingreso y egreso para esta aprobación")
        try:
            liquidacion = liquidar(actual.plan, detalle.declaracion, registro)
        except CertificacionBloqueada as error:
            raise TransicionInvalida(str(error)) from error
        except ValidationError:
            raise TransicionInvalida("La liquidación excede los límites del contrato de datos") from None
        if liquidacion.diferencias:
            raise TransicionInvalida(". ".join(liquidacion.diferencias))
        prefijo = f"HAB-{fecha_planta(comando.ts).year:04d}-"
        bloquear(db, f"habilita:{prefijo}")
        ultimo, = db.execute("""
            SELECT max(documento #>> '{habilita,numero}') FROM ordenes.revision
            WHERE estado = 'Certificada' AND documento #>> '{habilita,numero}' LIKE %s
        """, (prefijo + "%",)).fetchone()
        numero = int(ultimo[-4:]) + 1 if ultimo else 1
        if numero > 9999:
            raise TransicionInvalida("Numeración anual de habilitas agotada")
        return HabilitaVerificada(identidad=actual.identidad, nota_id=actual.cierre.nota_id,
                                  numero=f"{prefijo}{numero:04d}", monto_usd=liquidacion.monto_usd,
                                  fuente=self._fuente("certificacion", comando), liquidacion=liquidacion)

    def recuperar(self, solicitud: SolicitudComando) -> ResultadoComando | None:
        """Consultar un efecto incierto por identidad y huella sin volver a ejecutarlo."""
        solicitud = SolicitudComando.model_validate(solicitud)
        with self.repositorio.transaccion() as db:
            return self._confirmado(db, solicitud.comando.id, self._firma(solicitud))

    @staticmethod
    def _firma(solicitud):
        datos = documento(solicitud)
        for campo, clave_nueva in (("cierre", "detalle"), ("habilita", "liquidacion")):
            if datos[campo] is not None and datos[campo][clave_nueva] is None:
                del datos[campo][clave_nueva]
        return huella(datos)

    def decidir(self, orden_id: str, decision: DecisionHumana, autoridad: Autoridad, *, reloj=None,
                ingreso_cierre=None) -> ResultadoComando:
        """Aplica una decisión de la Central con hechos durables y hora del servidor."""
        decision = DecisionHumana.model_validate(decision)
        autoridad = Autoridad.model_validate(autoridad)
        reloj = reloj or (lambda: datetime.now(timezone.utc))
        if autoridad.rol != rol_accion(decision.accion) or not autoridad.vigente(reloj()):
            raise TransicionInvalida("La decisión requiere una autoridad vigente para la acción")
        comando_id = f"HITL-{huella(decision.comando_id)}"
        datos = documento(decision)
        if decision.nota_id is None:
            datos.pop("nota_id")
        if decision.accion != "aclarar":
            datos.pop("aclaracion")
            datos.pop("referencia_aclaracion")
        firma = huella({"orden_id": orden_id, "decision": datos,
                        "actor": autoridad.actor_id, "rol": autoridad.rol})

        def verificar(_db):
            ahora = reloj()
            if not autoridad.vigente(ahora):
                raise TransicionInvalida("La acreditación de identidad venció durante la decisión")
            return ahora

        with self.repositorio.transaccion() as db:
            bloquear(db, f"comando:{comando_id}")
            verificar(db)
            anterior = self._confirmado(db, comando_id, firma)
            if anterior is not None:
                return anterior
            if autoridad.rol == "planificador":
                db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 51))", (decision.correlation_id,))
            actual = self._revisar_actual(db, orden_id, decision.revision_esperada)
            if actual.identidad.correlation_id != decision.correlation_id:
                raise ConflictoOrden("La correlación no coincide con la orden")
            checkpoints = RepositorioCheckpoints(self.repositorio)
            recibidas = None
            if decision.accion == "aprobar":
                recibidas = InboxOrdenes(self.repositorio).fijar_revision(db, decision.correlation_id)
            espera = checkpoints.espera_planificador(db, actual, aprobar=decision.accion == "aprobar") if (
                autoridad.rol == "planificador"
            ) else None
            if recibidas is not None and espera.estado["caso"]["recibidas"] != recibidas:
                raise ConflictoOrden("La evidencia del incidente cambió desde la revisión humana")
            instante = verificar(db)
            comando = ComandoTransicion(id=comando_id, orden_id=orden_id, ts=instante, accion=decision.accion,
                                        revision_esperada=decision.revision_esperada, motivo=decision.motivo,
                                        confirmacion_revision_inspeccion=decision.confirmacion_revision_inspeccion,
                                        confirmacion_ivib_sin_fotos=decision.confirmacion_ivib_sin_fotos)
            entrada = None
            coordinacion = None
            if decision.accion == "aprobar":
                snapshot = self.repositorio._snapshot(db, orden_id, decision.revision_esperada)
                entrada = snapshot.model_copy(update={"identidad": actual.identidad, "instante": instante})
                coordinacion = self.coordinaciones.get((orden_id, decision.revision_esperada))
            cierre = habilita = None
            if decision.accion in VALIDACIONES_CIERRE:
                if ingreso_cierre is None or ingreso_cierre[2] != "espera_confirmacion":
                    raise TransicionInvalida("La procedencia requiere un ingreso elegible")
                nota, detalle, _ = ingreso_cierre
                if nota.id != decision.nota_id:
                    raise TransicionInvalida("La validación referencia otra NotaCierre")
                self._verificar_nota(actual, nota, detalle, rectificar=decision.accion == "rectificar_cierre_propio")
                cierre = self._cierre(actual, nota.id, detalle, comando)
            if decision.accion == "aclarar":
                if actual.estado != EstadoOrden.observada or actual.cierre is None or actual.cierre.detalle is None:
                    raise TransicionInvalida("La aclaración requiere un cierre documentado y observado")
                if decision.referencia_aclaracion == actual.cierre.detalle.referencia_aclaracion:
                    raise TransicionInvalida("La aclaración requiere una nueva referencia documental")
                detalle = actual.cierre.detalle.model_copy(update={
                    "declaracion": decision.aclaracion, "referencia_aclaracion": decision.referencia_aclaracion,
                })
                cierre = self._cierre(actual, actual.cierre.nota_id, detalle, comando)
            if decision.accion == "certificar":
                habilita = self._habilita(db, actual, comando)
            solicitud = SolicitudComando(comando=comando, autoridad=autoridad, evaluacion=entrada,
                                         cierre=cierre, habilita=habilita,
                                         almacen=coordinacion.almacen if coordinacion else "yacimiento",
                                         coordinacion=coordinacion.fuente if coordinacion else None)
            resultado = self._aplicar_y_registrar(db, actual, solicitud, firma, verificar)
            if resultado.bloqueo is None and espera is not None:
                checkpoints.resolver_planificador(db, espera, comando_id, aprobada=decision.accion == "aprobar")
                self._verificar_vigencia(resultado, comando, verificar(db))
        self._registrar_confirmacion(resultado, comando, nota_id=cierre.nota_id if cierre else None)
        return resultado

    def aportar_inspeccion(self, orden_id, aporte, autoridad, *, reloj):
        from sistema.ordenes.acreditacion import AporteRegistrado

        rol = "inspector" if aporte.riesgo is not None else "planificador"
        if autoridad.rol != rol:
            raise TransicionInvalida("La evidencia requiere la autoridad correspondiente")
        with self.repositorio.transaccion() as db:
            orden = self.repositorio._obtener(db, orden_id)
            if orden is None:
                raise ConflictoOrden("Orden inexistente")
            hilo = orden.identidad.correlation_id
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 51))", (hilo,))
            bloquear(db, f"orden:{orden_id}")
            checkpoints = RepositorioCheckpoints(self.repositorio)
            bloquear(db, f"checkpoint:{hilo}")
            previo = checkpoints._obtener(db, hilo)
            instante = reloj()
            if not autoridad.vigente(instante):
                raise TransicionInvalida("La identidad venció durante el aporte")
            if previo is None or previo.estado.get("orden_id") != orden_id:
                raise ConflictoOrden("La orden carece de una revisión asociada al workflow")
            for anterior in previo.aportes_inspeccion:
                if anterior["aporte"]["id"] == aporte.id:
                    if anterior["aporte"] == documento(aporte) and anterior["autoridad"]["actor_id"] == autoridad.actor_id:
                        return
                    raise ConflictoOrden("El identificador del aporte ya tiene otra evidencia")
            orden = self._revisar_actual(db, orden_id, aporte.revision_esperada)
            if (
                previo.nodo != "pendiente" or not previo.estado.get("id_acreditacion")
                or orden.estado != EstadoOrden.pendiente or orden.revision_inspeccion is None
                or len(previo.aportes_inspeccion) >= 20
            ):
                raise ConflictoOrden("La revisión actual no admite aportes de inspección")
            registro = AporteRegistrado(aporte=aporte, autoridad=autoridad, instante=instante)
            siguiente = previo.model_copy(update={
                "revision": previo.revision + 1,
                "aportes_inspeccion": (*previo.aportes_inspeccion, documento(registro)),
            })
            checkpoints._guardar(db, siguiente, previo)

    @staticmethod
    def _confirmado(db, comando_id: str, firma: str) -> ResultadoComando | None:
        anterior = db.execute("SELECT huella, resultado FROM ordenes.comando WHERE id = %s", (comando_id,)).fetchone()
        if anterior is None:
            return None
        if anterior[0] != firma:
            raise ConflictoOrden("El identificador de comando pertenece a otra solicitud")
        return desde_jsonb(ResultadoComando, anterior[1])

    def ejecutar(self, solicitud: SolicitudComando, *, verificar: VerificarOperacion | None = None) -> ResultadoComando:
        if not isinstance(solicitud, SolicitudComando):
            raise TypeError("Se requiere una solicitud del adaptador acreditado")
        solicitud = SolicitudComando.model_validate(solicitud)
        cmd, autoridad = solicitud.comando, solicitud.autoridad
        if cmd.confirmacion_revision_inspeccion is not None or cmd.confirmacion_ivib_sin_fotos is not None:
            raise TransicionInvalida("La confirmación se recibe como decisión humana en la Central")
        if not autoridad.vigente(cmd.ts):
            raise TransicionInvalida("Autoridad no acreditada para el instante del comando")
        if cmd.accion == "reevaluar_pendiente" and verificar is None:
            raise TransicionInvalida("La reevaluación requiere un corte de evidencia acreditado")
        firma = self._firma(solicitud)
        with self.repositorio.transaccion() as db:
            bloquear(db, f"comando:{cmd.id}")
            anterior = self._confirmado(db, cmd.id, firma)
            if anterior is not None:
                return anterior

            actual = self._revisar_actual(db, cmd.orden_id, cmd.revision_esperada)
            resultado = self._aplicar_y_registrar(db, actual, solicitud, firma, verificar)
        self._registrar_confirmacion(resultado, cmd, nota_id=solicitud.cierre.nota_id if solicitud.cierre else None)
        return resultado

    def _revisar_actual(self, db, orden_id, revision_esperada):
        bloquear(db, f"orden:{orden_id}")
        actual = self.repositorio._obtener(db, orden_id)
        if actual is None or actual.identidad.revision != revision_esperada:
            raise ConflictoOrden("La orden o su revisión esperada ya no está disponible")
        return actual

    def _aplicar_y_registrar(self, db: Connection, actual: OrdenTrabajo, solicitud: SolicitudComando,
                             firma: str, verificar: VerificarOperacion | None) -> ResultadoComando:
        cmd = solicitud.comando
        if cmd.ts.astimezone(timezone.utc) < actual.ts.astimezone(timezone.utc):
            raise TransicionInvalida("El comando es anterior a la revisión actual")
        vigente_en = verificar(db) if verificar is not None else None
        resultado = self._ejecutar(db, actual, solicitud, vigente_en)
        db.execute("""
            INSERT INTO ordenes.comando
                (id, orden_id, revision_esperada, revision_resultado, accion, actor,
                 correlation_id, ts, huella, resultado)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (cmd.id, cmd.orden_id, cmd.revision_esperada, resultado.orden.identidad.revision,
              cmd.accion, solicitud.autoridad.actor_id, actual.identidad.correlation_id, cmd.ts, firma,
              Jsonb(documento(resultado))))
        if verificar is not None:
            self._verificar_vigencia(resultado, cmd, verificar(db))
        return resultado

    @staticmethod
    def _verificar_vigencia(resultado, cmd, ahora):
        liberacion = resultado.orden.liberacion
        if cmd.accion in _APROBACIONES and liberacion is not None and not liberacion.fuente.vigente(ahora):
            raise LiberacionVencida

    @staticmethod
    def _registrar_confirmacion(resultado, comando, *, nota_id=None):
        identidad = resultado.orden.identidad
        registrar_paso(orden_id=identidad.id, correlation_id=identidad.correlation_id, nota_id=nota_id,
                       comando_id=comando.id, etapa=f"decision_{comando.accion}", clase="determinista",
                       resultado=resultado.bloqueo or resultado.orden.estado.value,
                       estado="abstencion" if resultado.bloqueo else "ok")

    def _ejecutar(self, db, actual: OrdenTrabajo, solicitud: SolicitudComando,
                  vigente_en: datetime | None = None) -> ResultadoComando:
        cmd = solicitud.comando
        entrada = solicitud.evaluacion
        aprobacion = cmd.accion in _APROBACIONES
        if aprobacion:
            esperado = (
                (EstadoOrden.borrador, "sistema", "yacimiento")
                if cmd.accion == "aprobar_automaticamente" else (EstadoOrden.pendiente, "planificador", solicitud.almacen)
            )
            if (actual.estado, solicitud.autoridad.rol, solicitud.almacen) != esperado:
                raise TransicionInvalida("Estado, almacén o autoridad de aprobación inválidos")
        reevaluar = cmd.accion == "reevaluar_pendiente"
        if aprobacion and actual.plan is None:
            return ResultadoComando(orden=actual, bloqueo="plan_operativo_incompleto")
        if aprobacion or cmd.accion == "enviar_revision" or reevaluar:
            if (
                entrada is None or entrada.identidad != actual.identidad
                or entrada.instante.astimezone(timezone.utc) != cmd.ts.astimezone(timezone.utc)
            ):
                raise TransicionInvalida("Se necesita una evaluación para el plan, revisión e instante actuales")
            anterior = self.repositorio._snapshot(db, cmd.orden_id, cmd.revision_esperada)
            if not entrada.catalogo.compatible_con(anterior.catalogo):
                return ResultadoComando(orden=actual, bloqueo="catalogo_incompatible")
            plan = actual.plan
            if reevaluar:
                if actual.estado != EstadoOrden.pendiente or solicitud.autoridad.rol != "sistema":
                    raise TransicionInvalida("La reevaluación requiere una orden pendiente y autoridad del sistema")
                preliminar = evaluar_aprobacion(entrada)
                plan = preliminar.plan_publicable
                if plan is None:
                    return ResultadoComando(orden=actual, evaluacion=preliminar, bloqueo="evaluacion_pendiente")
            if plan is None:
                decision = evaluar_aprobacion(entrada)
            else:
                recursos = capturar_recursos(
                    db, entrada, plan, solicitud.almacen, vigente_en, para_ejecucion=aprobacion,
                )
                entrada, decision = recursos.entrada, recursos.decision
            if reevaluar and decision.plan_publicable is None:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="evaluacion_pendiente")
        else:
            if entrada is not None:
                raise TransicionInvalida("Esta transición no admite reevaluación de aprobación")
            decision = None

        liberacion = None
        if aprobacion:
            if recursos.faltantes:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="recursos_no_confirmados",
                                        recursos_faltantes=recursos.faltantes)
            if decision.plan_publicable != actual.plan:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="plan_cambio")
            if cmd.accion == "aprobar_automaticamente" and decision.estado_propuesto != EstadoOrden.aprobada:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="evaluacion_pendiente")
            if decision.costo_repuestos_usd is None:
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="precio_no_acreditado")
            antecedentes = self.repositorio._antecedentes_graves(db, cmd.orden_id, cmd.revision_esperada)
            acepta_incertidumbre = cmd.confirmacion_ivib_sin_fotos is not None
            if not riesgo_resuelto(
                antecedentes, entrada, decision, automatico=cmd.accion == "aprobar_automaticamente",
                acepta_incertidumbre=acepta_incertidumbre,
            ):
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="riesgo_estructural_no_resuelto")
            if acepta_incertidumbre and (
                self.verificar_ivib_simulada is None
                or not self.verificar_ivib_simulada(entrada.continuidad.valor)
            ):
                return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="condiciones_ivib_no_confirmadas")
            if antecedentes and cmd.motivo is None:
                raise TransicionInvalida("La decisión requiere un motivo explícito por el antecedente estructural")
            fuentes = [entrada.continuidad.fuente, entrada.ejecutor.fuente, solicitud.autoridad.acreditacion,
                       *(saldo.fuente for saldo in recursos.materiales), *(f for f in decision.fuentes if f.vigente(cmd.ts))]
            if cmd.accion == "aprobar" and (actual.plan.reduce_inyeccion or solicitud.almacen == "central"):
                coordinacion = solicitud.coordinacion
                if coordinacion is None or coordinacion.origen != "planificacion" or not coordinacion.vigente(cmd.ts):
                    return ResultadoComando(orden=actual, evaluacion=decision, bloqueo="coordinacion_no_acreditada")
                fuentes.append(coordinacion)

            vigente_hasta = min(f.vence_en.astimezone(timezone.utc) for f in fuentes if f is not None)
            liberacion = LiberacionEjecucion(
                identidad=actual.identidad, plan=actual.plan, fuente=Fuente(
                    origen="liberacion", referencia=cmd.id, revision=str(cmd.revision_esperada),
                    observada_en=cmd.ts, vence_en=vigente_hasta,
                ),
            )
        if cmd.accion in ("registrar_ejecucion", "validar_cierre_propio") and (
            actual.plan is not None and actual.plan.ejecutor.tipo == "propio"
            and solicitud.cierre is not None and solicitud.cierre.diferencias_pendientes
        ):
            return ResultadoComando(orden=actual, evaluacion=actual.evaluacion_aprobacion,
                                    bloqueo="cierre_propio_no_conciliado",
                                    diferencias_cierre=solicitud.cierre.detalle.diferencias if solicitud.cierre.detalle else ())
        siguiente = aplicar_transicion(
            actual, cmd, solicitud.autoridad, evaluacion=entrada, liberacion=liberacion,
            cierre=solicitud.cierre, habilita=solicitud.habilita,
        )
        if siguiente.habilita is not None:
            numero = siguiente.habilita.numero
            bloquear(db, f"habilita:{numero[:-4]}")
            if db.execute("""
                SELECT 1 FROM ordenes.revision WHERE estado = 'Certificada'
                AND documento #>> '{habilita,numero}' = %s
            """, (numero,)).fetchone() is not None:
                raise ConflictoOrden("El número de habilita ya pertenece a una certificación")
        self.repositorio._avanzar(db, actual, siguiente, documento(entrada) if entrada is not None else None)
        if aprobacion:
            recursos.comprometer(db, siguiente.plan, cmd.orden_id, siguiente.identidad.revision)
        if cmd.accion in ("registrar_ejecucion", *VALIDACIONES_CIERRE):
            envio = db.execute("""
                SELECT estado FROM ordenes.outbox
                WHERE orden_id = %s AND payload ->> 'estado' = 'Aprobada'
            """, (cmd.orden_id,)).fetchone()
            if envio != ("enviado",):
                raise AprobacionSinPublicar("La publicación de la aprobación requiere conciliación antes del cierre")
            db.execute("""
                UPDATE ordenes.reserva_bomba SET liberada_en = %s WHERE orden_id = %s AND liberada_en IS NULL
            """, (cmd.ts, cmd.orden_id))
        if cmd.accion == "cerrar" and siguiente.plan.repuestos:
            if siguiente.cierre.detalle is not None:
                conciliar_consumo_propio(db, siguiente)
            else:
                logger.warning("Cierre sin declaración documentada: reservas materiales conservadas")
        if siguiente.plan is not None:
            self.repositorio._encolar(db, siguiente)
        return ResultadoComando(orden=siguiente, evaluacion=siguiente.evaluacion_aprobacion if aprobacion else decision)
