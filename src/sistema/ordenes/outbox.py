"""Reclamo con fencing y bloqueo durable de envíos de resultado incierto."""

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from planta_contrato import OrdenSistema, Topicos
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, ValidationError

from sistema.note_latency import marca, registrar
from sistema.ordenes.checkpoint import RepositorioCheckpoints
from sistema.ordenes.estados import Autoridad, OrdenTrabajo
from sistema.ordenes.inbox import InboxOrdenes
from sistema.ordenes.modelos import ContratoOrden, Fuente, Identificador, Revision
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, bloquear, desde_jsonb, documento
from sistema.ordenes.proyeccion import proyectar_orden
from sistema.ordenes.recursos import motivo_despacho_bombas
from sistema.ordenes.reglas_aprobacion import EvaluacionAprobacion, riesgo_resuelto


ResultadoEnvio = Literal["ack", "sin_envio", "desconocido"]
_DESPACHO_DIFERIDO = ("ventana_intervencion_aun_no_iniciada", "ejecucion_anterior_sin_conciliar")


def _motivo_aprobacion(db, reclamo, payload, desde, hasta, documento_orden, snapshot, costo, instante):
    if not desde <= instante < hasta:
        return "autorizacion_fuera_de_vigencia"
    if snapshot is None:
        return "evidencia_despacho_no_acreditada"
    try:
        orden = desde_jsonb(OrdenTrabajo, documento_orden)
        entrada = desde_jsonb(EvaluacionAprobacion, snapshot)
    except ValidationError:
        return "evidencia_despacho_no_acreditada"
    decision = orden.evaluacion_aprobacion
    if decision is None or costo is None or costo != decision.costo_repuestos_usd:
        return "costo_aprobacion_no_acreditado"
    if (
        entrada.identidad != decision.identidad
        or entrada.instante.astimezone(timezone.utc) != decision.instante.astimezone(timezone.utc)
        or entrada.catalogo.revision != decision.referencia_catalogo
        or not orden.liberacion.fuente.vigente(instante)
        or payload != documento(proyectar_orden(orden))
    ):
        return "evidencia_despacho_no_acreditada"
    anterior = RepositorioOrdenes._snapshot(db, reclamo.orden_id, decision.identidad.revision)
    if not entrada.catalogo.compatible_con(anterior.catalogo):
        return "catalogo_incompatible"
    antecedentes = RepositorioOrdenes._antecedentes_graves(db, reclamo.orden_id, decision.identidad.revision)
    comando = orden.ultima_transicion.comando
    if not riesgo_resuelto(
        antecedentes, entrada, decision, automatico=comando.accion == "aprobar_automaticamente",
        acepta_incertidumbre=comando.confirmacion_ivib_sin_fotos is not None,
    ):
        return "riesgo_estructural_no_resuelto"
    if comando.confirmacion_ivib_sin_fotos:
        hilo = orden.identidad.correlation_id
        recibidas = InboxOrdenes.fijar_revision(db, hilo)
        corte = RepositorioCheckpoints._obtener(db, hilo)
        if (
            corte is None or corte.nodo != "aprobada" or comando.id not in corte.comandos_confirmados
            or corte.estado.get("caso", {}).get("recibidas") != recibidas
        ):
            return "evidencia_despacho_no_acreditada"
    reservados = db.execute("""
        SELECT codigo, cantidad FROM ordenes.reserva_material
        WHERE (orden_id, revision) = (%s, %s) AND liberada_en IS NULL FOR SHARE
    """, (reclamo.orden_id, reclamo.revision)).fetchall()
    if dict(reservados) != {r.codigo: r.cantidad for r in orden.plan.repuestos}:
        return "compromisos_material_no_confirmados"
    return motivo_despacho_bombas(db, reclamo.orden_id, reclamo.revision, entrada, decision, instante)


class Reclamo(ContratoOrden):
    orden_id: Identificador
    revision: Revision
    token: UUID


class PublicacionOrden(ContratoOrden):
    reclamo: Reclamo
    topico: Literal["sistema/ordenes"] = Topicos.ORDENES
    payload: OrdenSistema
    correlation_id: Identificador | None = None
    reintento: bool | None = None


class ConciliacionEnvio(ContratoOrden):
    id: Identificador
    orden_id: Identificador
    revision: Revision
    resultado: Literal["enviado", "sin_envio"]
    emisor_inactivo: Literal[True]
    autoridad: Autoridad
    evidencia: Fuente
    instante: AwareDatetime


class OutboxOrdenes:
    def __init__(self, repositorio: RepositorioOrdenes, *, solo_cierre: bool = False):
        self.repositorio = repositorio
        self.solo_cierre = solo_cierre

    def reclamar(self, *, lease_s: int = 15) -> Reclamo | None:
        if type(lease_s) is not int or not 1 <= lease_s <= 60:
            raise ValueError("El plazo de reclamo debe estar entre 1 y 60 segundos")
        token = uuid4()
        with self.repositorio.transaccion() as db:
            fila = db.execute("""
                WITH siguiente AS (
                    SELECT p.orden_id, p.revision FROM ordenes.outbox p
                    WHERE p.estado = 'pendiente' AND p.proximo_intento <= clock_timestamp()
                      AND (NOT %s OR p.payload ->> 'estado' IN ('Ejecutada', 'Observada', 'Cerrada', 'Certificada'))
                      AND NOT EXISTS (
                          SELECT 1 FROM ordenes.outbox anterior
                          WHERE anterior.orden_id = p.orden_id AND anterior.revision < p.revision
                            AND anterior.estado <> 'enviado'
                      )
                    ORDER BY p.proximo_intento, p.creado_en, p.orden_id, p.revision
                    LIMIT 1 FOR UPDATE OF p SKIP LOCKED
                )
                UPDATE ordenes.outbox p SET estado = 'reclamado', reclamo = %s,
                    lease_hasta = clock_timestamp() + make_interval(secs => %s)
                FROM siguiente s WHERE (p.orden_id, p.revision) = (s.orden_id, s.revision)
                RETURNING p.orden_id, p.revision
            """, (self.solo_cierre, token, lease_s)).fetchone()
        return Reclamo(orden_id=fila[0], revision=fila[1], token=token) if fila else None

    def empezar(self, reclamo: Reclamo, instante_planta: datetime) -> PublicacionOrden | None:
        if instante_planta.utcoffset() is None:
            raise ValueError("El despacho exige hora de planta con zona")
        ahora = instante_planta.astimezone(timezone.utc)
        with self.repositorio.transaccion() as db:
            fila = db.execute("""
                SELECT p.payload, p.valido_desde, p.valido_hasta, r.documento, r.snapshot, r.costo_usd,
                       o.correlation_id, p.intentos
                FROM ordenes.outbox p JOIN ordenes.revision r USING (orden_id, revision)
                JOIN ordenes.orden o ON o.id = p.orden_id
                WHERE p.orden_id = %s AND p.revision = %s AND p.estado = 'reclamado'
                  AND p.reclamo = %s AND p.lease_hasta > clock_timestamp()
                FOR UPDATE OF p
            """, (reclamo.orden_id, reclamo.revision, reclamo.token)).fetchone()
            if fila is None:
                return None
            payload, desde, hasta, orden, snapshot, costo, correlation_id, intentos = fila
            motivo = None
            if hasta is not None:
                motivo = _motivo_aprobacion(db, reclamo, payload, desde, hasta, orden, snapshot, costo, ahora)
            diferido = motivo in _DESPACHO_DIFERIDO
            estado = "enviando" if motivo is None else ("pendiente" if diferido else "bloqueado")
            enviando = estado == "enviando"
            # Registrar la frontera durable de envío incierto antes de entregar el payload al transporte.
            cambio = db.execute("""
                UPDATE ordenes.outbox SET estado = %s, motivo = %s,
                    reclamo = CASE WHEN %s THEN reclamo END,
                    lease_hasta = CASE WHEN %s THEN lease_hasta END,
                    intentos = intentos + %s,
                    proximo_intento = CASE WHEN %s THEN clock_timestamp() + interval '2 seconds' ELSE proximo_intento END
                WHERE (orden_id, revision) = (%s, %s) AND estado = 'reclamado'
                  AND reclamo = %s AND lease_hasta > clock_timestamp()
            """, (estado, motivo, enviando, enviando, int(enviando), diferido, reclamo.orden_id, reclamo.revision,
                  reclamo.token))
            if cambio.rowcount != 1 or not enviando:
                return None
            return PublicacionOrden(reclamo=reclamo, payload=desde_jsonb(OrdenSistema, payload),
                                    correlation_id=correlation_id, reintento=intentos > 0)

    def confirmar(self, reclamo: Reclamo) -> bool:
        with self.repositorio.transaccion() as db:
            cambio = db.execute("""
                UPDATE ordenes.outbox
                SET estado = 'enviado', enviado_en = clock_timestamp(), reclamo = NULL, lease_hasta = NULL, motivo = NULL
                WHERE orden_id = %s AND revision = %s AND estado = 'enviando'
                    AND reclamo = %s AND lease_hasta > clock_timestamp()
            """, (reclamo.orden_id, reclamo.revision, reclamo.token))
            return cambio.rowcount == 1

    def fallar(self, reclamo: Reclamo, *, sin_envio: bool) -> bool:
        with self.repositorio.transaccion() as db:
            cambio = db.execute("""
                UPDATE ordenes.outbox SET estado = CASE WHEN NOT %s THEN 'ambiguo'
                    WHEN intentos >= 8 THEN 'bloqueado' ELSE 'pendiente' END,
                    motivo = CASE WHEN %s THEN 'sin_envio_confirmado' ELSE 'entrega_incierta' END,
                    proximo_intento = clock_timestamp() + make_interval(secs => least(60, power(2, least(intentos, 6)))),
                    reclamo = NULL, lease_hasta = NULL
                WHERE orden_id = %s AND revision = %s AND estado = 'enviando'
                    AND reclamo = %s AND lease_hasta > clock_timestamp()
            """, (sin_envio, sin_envio, reclamo.orden_id, reclamo.revision, reclamo.token))
            return cambio.rowcount == 1

    def recuperar(self) -> int:
        with self.repositorio.transaccion() as db:
            cambio = db.execute("""
                UPDATE ordenes.outbox SET estado = CASE WHEN estado = 'reclamado' THEN 'pendiente' ELSE 'ambiguo' END,
                    motivo = CASE WHEN estado = 'reclamado' THEN 'reclamo_vencido' ELSE 'envio_interrumpido' END,
                    reclamo = NULL, lease_hasta = NULL
                WHERE lease_hasta <= clock_timestamp()
                  AND (NOT %s OR payload ->> 'estado' IN ('Ejecutada', 'Observada', 'Cerrada', 'Certificada'))
            """, (self.solo_cierre,))
            return cambio.rowcount

    def conciliar(self, decision: ConciliacionEnvio) -> None:
        decision = ConciliacionEnvio.model_validate(decision)
        if (
            decision.autoridad.rol != "planificador" or not decision.autoridad.vigente(decision.instante)
            or decision.evidencia.origen != "ejecucion" or not decision.evidencia.vigente(decision.instante)
        ):
            raise ConflictoOrden("La conciliación requiere autoridad y evidencia del transporte vigentes")
        datos = documento(decision)
        with self.repositorio.transaccion() as db:
            bloquear(db, f"conciliacion:{decision.id}")
            guardada = db.execute("""
                SELECT documento FROM ordenes.conciliacion WHERE id = %s
            """, (decision.id,)).fetchone()
            if guardada:
                if guardada != (datos,):
                    raise ConflictoOrden("Identificador de conciliación reutilizado con otro contenido")
                return
            cambio = db.execute("""
                UPDATE ordenes.outbox SET estado = CASE WHEN %s THEN 'enviado' ELSE 'pendiente' END,
                    enviado_en = CASE WHEN %s THEN clock_timestamp() END,
                    proximo_intento = clock_timestamp(), motivo = 'conciliado'
                WHERE orden_id = %s AND revision = %s AND estado = 'ambiguo'
            """, (decision.resultado == "enviado", decision.resultado == "enviado", decision.orden_id,
                  decision.revision))
            if cambio.rowcount != 1:
                raise ConflictoOrden("La publicación no está en conciliación")
            db.execute("INSERT INTO ordenes.conciliacion VALUES (%s, %s, %s, %s)",
                       (decision.id, decision.orden_id, decision.revision, Jsonb(datos)))


class RelayOrdenes:
    """Adaptador inactivo hasta que un llamador le proporcione un transporte con plazo acotado."""

    def __init__(self, outbox: OutboxOrdenes, enviar: Callable[[PublicacionOrden], ResultadoEnvio]):
        self.outbox = outbox
        self.enviar = enviar

    def publicar_siguiente(self, instante_planta: datetime) -> bool:
        reclamo = self.outbox.reclamar(lease_s=15)
        if reclamo is None:
            return False
        publicacion = self.outbox.empezar(reclamo, instante_planta)
        if publicacion is None:
            return True
        inicio = marca()
        resultado = "error"
        try:
            try:
                envio = self.enviar(publicacion)
            except OSError as error:
                resultado = type(error).__name__
                envio = "desconocido"
            else:
                resultado = envio
            if envio == "ack":
                resultado = "error"
                resultado = "ok" if self.outbox.confirmar(reclamo) else "sin_confirmacion_durable"
            else:
                self.outbox.fallar(reclamo, sin_envio=envio == "sin_envio")
        finally:
            registrar(None, "publicacion_orden", inicio=inicio, resultado=resultado, orden_id=reclamo.orden_id,
                      correlation_id=publicacion.correlation_id, reintento=publicacion.reintento)
        return True
