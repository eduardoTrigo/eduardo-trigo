"""Procesa un lote de mantenimiento separado del proceso de seguridad."""

import argparse
import logging
from math import isfinite
import os
import signal
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from sqlite3 import OperationalError as ErrorSQLite, SQLITE_BUSY, SQLITE_LOCKED
from threading import Event, Thread
from time import monotonic, sleep

from psycopg import OperationalError
from pydantic import AwareDatetime, model_validator

from sistema.auditoria import diario_desde_entorno
from sistema.b1_event_store import AlmacenEventosB1
from sistema.contexto_diagnostico_lecturas import LecturasDiagnostico
from sistema.execution_budget import CorteEjecucion
from sistema.note_latency import marca, registrar
from sistema.note_store import AlmacenNotas
from sistema.ollama_contratos import DIGEST, VENTANA_OPERATIVA
from sistema.ordenes.acreditacion import AcreditadorOperativo, AporteRegistrado, HechosOperativos, ResultadoAcreditacion
from sistema.ordenes.catalogo import cargar_catalogo_ordenes
from sistema.ordenes.checkpoint import RepositorioCheckpoints
from sistema.ordenes.certificacion import CertificacionBloqueada, tarifa
from sistema.ordenes.configuracion_modelo import cargar_configuracion
from sistema.ordenes.diagnostico import AdaptadorDiagnostico
from sistema.ordenes.diagnostico_ollama import DiagnosticoOllama
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.inbox import TraspasoB1
from sistema.ordenes.modelos import (
    AplicabilidadTareas, ContinuidadVerificada, ContratoOrden, Ejecutor, Fuente, Hecho, RequisitosMaterialesTarea,
)
from sistema.ordenes.persistencia import ConflictoOrden, RepositorioOrdenes, desde_jsonb, documento, huella
from sistema.ordenes.planta_operativa import admite_intervencion, validar_estado
from sistema.ordenes.recursos import InventarioOrdenes, SaldoApertura
from sistema.ordenes.reglas_aprobacion import RiesgoEstructural
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.part_store import AlmacenPartes
from sistema.plant_tool_http import LectorPlanta
from sistema.plant_tool_models import ErrorTool, Sha256
from sistema.postgres import (
    LOOPBACK_POSTGRES, SERVICIO_POSTGRES, ConfiguracionPostgres, ErrorConexionPostgres, resolver_postgres_interno,
)
from sistema.rag_corpus import MAX_ARCHIVO, leer_corpus, preparar_corpus
from sistema.rag_store import ingestar
from sistema.security_outbox import OutboxSeguridad
from sistema.vision_evidencia import analizar_fotos_locales
from sistema.vision_modelos import ConfiguracionVisionLocal
from sistema.vision_ollama import PRESUPUESTO_COMPACTO, OllamaVision


logger = logging.getLogger(__name__)
INTERVALO_PRECARGA = 30
PESOS_QWEN_2B_Q8 = "e8bf47d40c5ba68baf8f3e503ee36710da6e8641cb0a670a508cff5b3f0cfbf7"


class AutorizacionOperativa(ContratoOrden):
    trabajo_id: Sha256
    corte_de_planta: AwareDatetime
    hechos: HechosOperativos


class FuentesOperativas(ContratoOrden):
    autoridad: Autoridad | None = None
    saldos: tuple[SaldoApertura, ...] = ()
    autorizaciones: tuple[AutorizacionOperativa, ...] = ()

    @model_validator(mode="after")
    def hechos_con_responsable(self):
        if self.autoridad is None and (self.saldos or self.autorizaciones):
            raise ValueError("Los hechos operativos requieren autoridad del sistema")
        return self


def _fuentes(ruta):
    if ruta is None or not ruta.is_file():
        return FuentesOperativas()
    with ruta.open("rb") as archivo:
        datos = archivo.read(262_145)
    if len(datos) > 262_144:
        raise ValueError("Fuentes operativas demasiado grandes")
    return FuentesOperativas.model_validate_json(datos)


def _compatible(hechos, plano, estado, catalogo, corte):
    ts = validar_estado(estado)
    ahora = datetime.now(timezone.utc)
    continuidad = hechos.continuidad.leer(ahora, "planta")
    if (not corte <= ts <= corte + timedelta(minutes=10) or continuidad is None
            or (continuidad.equipo, continuidad.tareas) != (plano.equipo, plano.tareas)):
        return False
    return admite_intervencion(estado, continuidad, catalogo)


def _impacto_publico(propuesta, tareas, estado, planta, catalogo):
    equipo = propuesta.equipo
    bombas = {b["tag"]: b["estado"] for b in estado["bombas"]}
    fase = bombas.get(equipo)
    if (equipo in catalogo.bombas and fase is None) or any(t.detiene is None for t in tareas):
        return None
    detiene = any(t.detiene for t in tareas)
    reduce = False
    if detiene and fase == "marcha":
        trabajos = {t["equipo"] for t in estado["trabajos"]}
        activos = {tag for tag, fase_bomba in bombas.items() if fase_bomba == "marcha"} - trabajos - {equipo}
        capacidad = {e["tag"]: e.get("caudal_nominal_m3d") for e in planta["equipos"]}
        caudales = [capacidad.get(tag) for tag in activos]
        objetivo = estado["q_programada"]
        if any(type(q) not in (int, float) or not isfinite(q) or q <= 0 for q in [*caudales, objetivo]):
            return None
        reduce = sum(caudales) < objetivo
    return ContinuidadVerificada(equipo=equipo, tareas=propuesta.tareas, detiene_equipo=detiene,
                                 reduce_inyeccion=reduce, estado_bomba=fase)


def _hechos_publicos(trabajo, estado, planta, catalogo, ahora):
    propuesta = trabajo.propuesta
    equipo = propuesta.equipo
    ficha = next((e for e in planta["equipos"] if e["tag"] == equipo), None)
    if ficha is None:
        return HechosOperativos()
    tareas = tuple(catalogo.resolver(equipo, codigo) for codigo in propuesta.tareas)
    if not tareas or any(t is None for t in tareas):
        return HechosOperativos()
    corte = validar_estado(estado)
    if trabajo.corte_evidencia is None or corte < trabajo.corte_evidencia:
        return HechosOperativos()
    contemporaneo = corte <= trabajo.corte_evidencia + timedelta(hours=24)
    fuente_publica = Fuente(origen="planta", referencia="GET /api/estado y GET /api/planta",
                           revision=huella({"ts": corte.isoformat(), "catalogo": catalogo.revision}),
                           observada_en=ahora, vence_en=ahora + timedelta(minutes=2))
    continuidad = Hecho[ContinuidadVerificada]()
    impacto = _impacto_publico(propuesta, tareas, estado, planta, catalogo) if contemporaneo else None
    planta_disponible = (
        impacto is not None and estado["hay_energia"] is True and estado["pausado"] is False
        and not any(t["equipo"] == equipo for t in estado["trabajos"])
    )
    if impacto is not None:
        ya_detenida = planta_disponible and impacto.detiene_equipo and impacto.estado_bomba in ("parada", "disparo")
        if ya_detenida or admite_intervencion(estado, impacto, planta):
            continuidad = Hecho[ContinuidadVerificada](valor=impacto, fuente=fuente_publica)
    ejecutor = Hecho[Ejecutor]()
    aplicabilidad = Hecho[AplicabilidadTareas]()
    materiales = ()
    impacto_inspeccion = None
    inspeccion_tx350 = (
        propuesta.materiales in (None, ()) and equipo in catalogo.bombas and ficha.get("modelo") == "TX-350"
    )
    if (inspeccion_tx350 and propuesta.tareas == ("I-VIB",)
            and tareas[0].ejecutor == "contratista" and tareas[0].detiene is False):
        try:
            contrato, _ = tarifa(corte, "SVP-03")
        except CertificacionBloqueada:
            contrato = None
        if contrato == "CT-SVP-2025":
            fuente = fuente_publica.model_copy(update={
                "origen": "planificacion", "referencia": "MBP-4 §§13.2–13.3; TX350-D P-11; CT-SVP-2025 §§1.3, 2.1 y 2.4",
            })
            aplicabilidad = Hecho[AplicabilidadTareas](
                valor=AplicabilidadTareas(equipo=equipo, tareas=propuesta.tareas), fuente=fuente,
            )
            ejecutor = Hecho[Ejecutor](valor=Ejecutor(tipo="contratista", nombre="Servipat"), fuente=fuente)
            materiales = (RequisitosMaterialesTarea(equipo=equipo, tarea="I-VIB",
                                                    repuestos={"valor": (), "fuente": fuente}),)
            # La medición es sin parada. La marcha efectiva se acredita por separado para ejecutarla.
            impacto_inspeccion = Hecho[ContinuidadVerificada](valor=ContinuidadVerificada(
                equipo=equipo, tareas=propuesta.tareas, detiene_equipo=False, reduce_inyeccion=False,
            ), fuente=fuente)
    elif (inspeccion_tx350 and propuesta.tareas == ("I-VAL",)
            and tareas[0].ejecutor == "propio" and tareas[0].detiene is True):
        recambio = catalogo.resolver(equipo, "T-B-VAL")
        if recambio and recambio.repuestos and tuple(r.codigo for r in recambio.repuestos) == ("TX-VAL-KIT",):
            # P-09 exige juntas nuevas. El kit es la unidad de suministro del BOM e incluye las juntas (P-03 y §10.2).
            fuente = fuente_publica.model_copy(update={
                "origen": "planificacion", "referencia": "MBP-4 §§13.2–13.3; TX350-D P-09 y §10.2; BOM TX-VAL-KIT",
            })
            aplicabilidad = Hecho[AplicabilidadTareas](
                valor=AplicabilidadTareas(equipo=equipo, tareas=propuesta.tareas), fuente=fuente,
            )
            ejecutor = Hecho[Ejecutor](valor=Ejecutor(tipo="propio", nombre="propio"), fuente=fuente)
            materiales = (RequisitosMaterialesTarea(equipo=equipo, tarea="I-VAL",
                                                    repuestos={"valor": recambio.repuestos, "fuente": fuente}),)
            if planta_disponible and impacto.estado_bomba in ("marcha", "parada", "disparo"):
                impacto_inspeccion = Hecho[ContinuidadVerificada](valor=impacto, fuente=fuente_publica)
    elif contemporaneo and impacto is not None and all(t.estandar and t.ejecutor == "propio" for t in tareas):
        fuente = Fuente(origen="planificacion", referencia="Plan estándar de materiales.yaml",
                        revision=catalogo.revision, observada_en=ahora, vence_en=fuente_publica.vence_en)
        ejecutor = Hecho[Ejecutor](valor=Ejecutor(tipo="propio", nombre="propio"), fuente=fuente)
    return HechosOperativos(continuidad=continuidad, ejecutor=ejecutor, aplicabilidad=aplicabilidad,
                           requisitos_materiales=materiales, impacto_inspeccion=impacto_inspeccion)


def _aplicar_aportes(hechos, trabajo, aportes):
    plano = trabajo.propuesta
    if plano.tareas not in (("I-VIB",), ("I-VAL",)) or plano.materiales not in (None, ()):
        return hechos
    for dato in aportes:
        registro = desde_jsonb(AporteRegistrado, dato)
        aporte = registro.aporte
        origen = "inspeccion" if aporte.riesgo else "planificacion"
        fuente = Fuente(origen=origen, referencia=aporte.referencia, revision=aporte.id,
                        observada_en=registro.instante, vence_en=registro.instante + timedelta(hours=2))
        if aporte.riesgo:
            hechos = hechos.model_copy(update={"riesgo": Hecho[RiesgoEstructural](
                valor=RiesgoEstructural(equipo=plano.equipo, resultado=aporte.riesgo), fuente=fuente,
            )})
        elif plano.materiales == () and not any(r.repuestos.valor for r in hechos.requisitos_materiales):
            hechos = hechos.model_copy(update={
                "ejecutor": Hecho[Ejecutor](valor=aporte.ejecutor, fuente=fuente),
                "aplicabilidad": Hecho[AplicabilidadTareas](
                    valor=AplicabilidadTareas(equipo=plano.equipo, tareas=plano.tareas), fuente=fuente,
                ),
                "requisitos_materiales": (RequisitosMaterialesTarea(
                    equipo=plano.equipo, tarea=plano.tareas[0],
                    repuestos={"valor": (), "fuente": fuente},
                ),),
            })
    return hechos


def _consultar(ruta, destino, trabajo, plazo, catalogo=None, aportes=()):
    hechos = HechosOperativos() if catalogo is not None else None
    autorizaciones = []
    try:
        fuentes = _fuentes(ruta)
        autorizaciones = [a for a in fuentes.autorizaciones if a.trabajo_id == trabajo.id]
    except (OSError, ValueError) as error:
        # Una fuente auxiliar inválida no impide consultar las fuentes públicas.
        logger.warning("Fuentes operativas auxiliares indisponibles: %s", type(error).__name__)
    if (catalogo is not None or len(autorizaciones) == 1) and plazo > monotonic():
        try:
            leer = LectorPlanta(destino, plazo=plazo)
            estado = leer(f"{destino}/api/estado", None)
            planta = leer(f"{destino}/api/planta", None)
            if catalogo is not None:
                hechos = _hechos_publicos(trabajo, estado, planta, catalogo, datetime.now(timezone.utc))
            if len(autorizaciones) == 1:
                autorizada, = autorizaciones
                if _compatible(autorizada.hechos, trabajo.propuesta, estado, planta, autorizada.corte_de_planta):
                    hechos = autorizada.hechos
        except (ErrorTool, KeyError, TypeError, OSError, ValueError) as error:
            logger.warning("Fuentes públicas o contraste operativo indisponibles: %s", type(error).__name__)
    if aportes and hechos is not None:
        hechos = _aplicar_aportes(hechos, trabajo, aportes)
    return ResultadoAcreditacion(trabajo_id=trabajo.id, revision_intento=trabajo.revision_intento, hechos=hechos)


def _revision_autorizada(ruta, trabajo_id):
    try:
        autorizaciones = [a for a in _fuentes(ruta).autorizaciones if a.trabajo_id == trabajo_id]
    except (OSError, ValueError):
        return None
    return huella(documento(autorizaciones[0])) if len(autorizaciones) == 1 else None


def _autoridad_runtime(ahora):
    return Autoridad(actor_id="ordenes-operativo", rol="sistema", acreditacion=Fuente(
        origen="identidad", referencia="Proceso local ordenes-operativo", revision="1",
        observada_en=ahora, vence_en=ahora + timedelta(days=1),
    ))


def _intentar_precarga(motor: DiagnosticoOllama) -> bool:
    inicio = marca()
    try:
        residencia = motor.precargar()
    except CorteEjecucion as error:
        logger.warning("Precarga de Ollama fallida: %s. El ingreso B1 continúa disponible", error.motivo)
        registrar(None, "precarga_ollama", inicio=inicio, resultado=error.motivo)
        return False
    logger.info("Residencia de Ollama comprobada: %s", residencia)
    cfg = getattr(motor, "configuracion", None)
    identidad = {campo: valor for campo, atributo in (("modelo", "etiqueta"), ("revision_modelo", "digest"),
                 ("version_runtime", "version_runtime")) if isinstance(valor := getattr(cfg, atributo, None), str)}
    registrar(None, "precarga_ollama", inicio=inicio, **identidad)
    return True


def _precargar_en_continuo(motor: DiagnosticoOllama, disponible: Event, detener: Event) -> None:
    while not detener.is_set():
        if _intentar_precarga(motor):
            disponible.set()
            return
        detener.wait(INTERVALO_PRECARGA)


def _visualizador(ruta, motor, almacen):
    if (motor is None or (motor.configuracion.digest, motor.configuracion.ventana, motor.configuracion.hilos)
            != (DIGEST, VENTANA_OPERATIVA, 1)):
        raise ValueError("La visión operativa requiere el mismo perfil compacto de Qwen Q8_0 que el carril de partes")
    configuracion = ConfiguracionVisionLocal(
        proveedor="ollama", endpoint=motor.url, motor=motor.configuracion, pesos=PESOS_QWEN_2B_Q8,
        prompt="vision-local.compacta.v1", residencia_s=600,
    )
    try:
        proveedor = OllamaVision(configuracion, almacen, red_compose=True)
    except (OSError, ValueError) as error:
        logger.warning("Visión local indisponible por verificación del almacén: %s", type(error).__name__)
        return None
    partes = AlmacenPartes(AlmacenNotas(ruta), OutboxSeguridad(ruta, borradores=True))
    eventos = AlmacenEventosB1(OutboxSeguridad(ruta, b1=True))
    return partial(analizar_fotos_locales, proveedor, partes=partes, eventos=eventos, presupuesto=PRESUPUESTO_COMPACTO)


def _reanudar(flujo, correlation_id):
    if flujo.checkpoints.obtener(correlation_id) is None:
        raise ValueError("No existe el checkpoint que se pidió reanudar")
    paso = flujo.avanzar(correlation_id, reanudar_acreditacion=True)
    while paso is not None and paso.espera is None and paso.intentos == 0:
        if paso.nodo in ("aprobada", "rechazada", "sin_orden", "bloqueado"):
            break
        paso = flujo.avanzar(correlation_id)
    if paso is not None:
        logger.info("Reanudación correlation_id=%s nodo=%s orden=%s motivo=%s", correlation_id, paso.nodo,
                    paso.estado.get("orden_id"), paso.estado.get("motivo"))


def ejecutar(ruta: Path, config: ConfiguracionPostgres, *, limite: int, destino_planta: str, transporte=None,
             perfil=None, fuentes=None, continuo=False, precargar=False, inspeccion_compacta=False,
             reanudar=None, almacen_vision: Path | None = None, corpus: Path | None = None) -> None:
    if not 1 <= limite <= 100 or ((not continuo or reanudar is not None) and not ruta.is_file()):
        raise ValueError("Se requiere un SQLite B1 existente y un límite entre 1 y 100")
    if config.host not in LOOPBACK_POSTGRES and config.host != SERVICIO_POSTGRES:
        raise ValueError("La consulta FTS acotada requiere loopback o el servicio interno postgres")
    corpus_pendiente = None
    if corpus is not None:
        with corpus.open("rb") as archivo:
            corpus_pendiente = preparar_corpus(leer_corpus(archivo.read(MAX_ARCHIVO + 1)))
    lecturas = LecturasDiagnostico(config, transporte, destino_planta=destino_planta,
                                  inspeccion_compacta=inspeccion_compacta)
    repo = RepositorioOrdenes(config)
    motor = DiagnosticoOllama(os.getenv("PIA3_LLM_URL", "http://ollama-llm:11434"),
                             configuracion=perfil, red_compose=True) if perfil else None
    acreditador = None
    saldos_pendientes = ()
    if perfil is not None:
        iniciales = _fuentes(fuentes)
        ahora = datetime.now(timezone.utc)
        autoridad = iniciales.autoridad or _autoridad_runtime(ahora)
        if autoridad.rol != "sistema" or not autoridad.vigente(ahora):
            raise ValueError("La ejecución requiere autoridad del sistema vigente")
        saldos_pendientes = iniciales.saldos
        catalogo = cargar_catalogo_ordenes()
        checkpoints = RepositorioCheckpoints(repo)
        acreditador = AcreditadorOperativo(
            lambda trabajo, plazo: _consultar(fuentes, destino_planta, trabajo, plazo, catalogo,
                                              checkpoints.aportes(trabajo.id)),
            autoridad, catalogo, lambda ident: huella({
                "politica": "fuentes-publicas-v2", "archivo": _revision_autorizada(fuentes, ident),
                "aportes": checkpoints.aportes(ident),
            }),
        )
    adaptador = AdaptadorDiagnostico(lecturas, motor, revision_acotada=perfil is not None,
                                    inspeccion_compacta=inspeccion_compacta)
    visualizar = _visualizador(ruta, motor, almacen_vision) if almacen_vision is not None else None
    flujo = WorkflowOrdenes(repo, adaptador, solo_contexto=motor is None, acreditador=acreditador,
                           modelo_acreditado=perfil if acreditador else None, visualizar=visualizar)
    relay = None
    disponible, detener = Event(), Event()
    requiere_precarga = motor is not None and precargar
    if not requiere_precarga:
        disponible.set()
    if continuo and requiere_precarga:
        Thread(target=_precargar_en_continuo, args=(motor, disponible, detener),
               name="pia3-precarga-ollama", daemon=True).start()
    try:
        while True:
            try:
                if config.host == SERVICIO_POSTGRES:
                    # La dirección puede cambiar entre lotes. Las consultas del lote usan hostaddr.
                    repo.config = lecturas.config = resolver_postgres_interno(config)
                if corpus_pendiente is not None:
                    cambios = ingestar(repo.config, corpus_pendiente)
                    logger.info("Corpus operativo %s cambios=%s chunks=%d", corpus_pendiente.identidad, cambios,
                                len(corpus_pendiente.chunks))
                    corpus_pendiente = None
                if saldos_pendientes:
                    InventarioOrdenes(repo).registrar_aperturas(saldos_pendientes)
                    saldos_pendientes = ()
                if reanudar is not None:
                    _reanudar(flujo, reanudar)
                    return
                if relay is None:
                    if not ruta.is_file():
                        sleep(2)
                        continue
                    relay = TraspasoB1(ruta, flujo.inbox.recibir)
                relay.transferir_lote(limite)
                if not continuo and requiere_precarga and _intentar_precarga(motor):
                    disponible.set()
                if disponible.is_set():
                    flujo.procesar(limite=limite)
            except ErrorSQLite as error:
                if (not continuo or reanudar is not None
                        or getattr(error, "sqlite_errorcode", 0) & 0xff not in (SQLITE_BUSY, SQLITE_LOCKED)):
                    raise
                logger.warning("SQLite B1 ocupado; se reintentará el lote sin perder el ingreso", exc_info=True)
            except (OperationalError, ErrorConexionPostgres, ConflictoOrden) as error:
                if not continuo or reanudar is not None or (saldos_pendientes and isinstance(error, ConflictoOrden)):
                    raise
                logger.warning("Lote de órdenes suspendido con evidencia durable", exc_info=True)
            if not continuo:
                return
            sleep(2)
    finally:
        detener.set()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", required=True, type=Path)
    parser.add_argument("--limite", default=20, type=int)
    parser.add_argument("--modelo-config")
    parser.add_argument("--corpus", type=Path, help="Prepara e ingesta el corpus oficial antes de procesar órdenes")
    parser.add_argument("--fuentes", type=Path)
    parser.add_argument("--continuo", action="store_true")
    parser.add_argument("--precargar", action="store_true")
    parser.add_argument("--inspeccion-compacta", action="store_true")
    parser.add_argument("--almacen-vision", type=Path, help="Habilita visión local con el almacén existente de solo lectura")
    parser.add_argument("--reanudar", help="Avanza únicamente un incidente ya persistido")
    opciones = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        ejecutar(opciones.sqlite, ConfiguracionPostgres.desde_entorno(), limite=opciones.limite,
                 destino_planta=os.getenv("PLANTA_API_URL", "http://sim:8100"),
                 perfil=cargar_configuracion(opciones.modelo_config) if opciones.modelo_config else None,
                 fuentes=opciones.fuentes, continuo=opciones.continuo, precargar=opciones.precargar,
                 inspeccion_compacta=opciones.inspeccion_compacta, reanudar=opciones.reanudar,
                 almacen_vision=opciones.almacen_vision, corpus=opciones.corpus)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with diario_desde_entorno():
        try:
            main()
        except KeyboardInterrupt:
            pass
