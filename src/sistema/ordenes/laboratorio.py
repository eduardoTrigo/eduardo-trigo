"""Entrada explícita del laboratorio de órdenes con fuentes controladas."""

import argparse
import json
from pathlib import Path
from typing import Annotated

import httpx
from pydantic import Field, model_validator

from sistema.contexto_diagnostico_lecturas import LecturasDiagnostico
from sistema.ordenes.acreditacion import AcreditadorOperativo, HechosOperativos, ResultadoAcreditacion, TrabajoAcreditacion
from sistema.ordenes.catalogo import cargar_catalogo_ordenes
from sistema.ordenes.configuracion_modelo import CONTROL_HISTORICO, ConfiguracionModeloLocal, cargar_configuracion
from sistema.ordenes.diagnostico import AdaptadorDiagnostico
from sistema.ordenes.diagnostico_ollama import DiagnosticoOllama
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.inbox import TraspasoB1
from sistema.ordenes.modelos import ContratoOrden, Identificador
from sistema.ordenes.persistencia import RepositorioOrdenes
from sistema.ordenes.recursos import InventarioOrdenes, SaldoApertura
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.ordenes.workflow_modelos import ContextoCaso, Diagnostico, LimitesWorkflow, Preparacion, RevisionCandidato
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres
from sistema.rag_embeddings import ErrorEmbedding


class CasoGuion(ContratoOrden):
    evento_id: Identificador
    contexto: ContextoCaso
    diagnostico: Diagnostico
    revision: RevisionCandidato
    diagnostico_corregido: Diagnostico | None = None
    revision_corregida: RevisionCandidato | None = None
    preparacion: Preparacion | None = None
    hechos_operativos: HechosOperativos | None = None


class GuionLaboratorio(ContratoOrden):
    casos: Annotated[tuple[CasoGuion, ...], Field(max_length=20)]
    limites: LimitesWorkflow = LimitesWorkflow()
    autoridad_operativa: Autoridad | None = None
    saldos: Annotated[tuple[SaldoApertura, ...], Field(max_length=100)] = ()

    @model_validator(mode="after")
    def sin_duplicados(self):
        if len({c.evento_id for c in self.casos}) != len(self.casos):
            raise ValueError("Identificadores duplicados en el guion")
        if len({(a.codigo, a.almacen) for a in self.saldos}) != len(self.saldos):
            raise ValueError("Saldos de apertura duplicados en el guion")
        return self


class AdaptadorGuion:
    def __init__(self, guion: GuionLaboratorio, lecturas: LecturasDiagnostico | None = None):
        self.casos = {c.evento_id: c for c in guion.casos}
        self.lecturas = lecturas

    def contextualizar(self, caso, evidencia, plazo):
        if self.lecturas:
            return self.lecturas.contextualizar(caso, evidencia, plazo)
        fixture = self.casos.get(caso.evento_id)
        return fixture.contexto if fixture else ContextoCaso(referencias=())

    def diagnosticar(self, caso, contexto, correccion, plazo):
        fixture = self.casos.get(caso.evento_id)
        if fixture is None:
            return Diagnostico(ruta="insuficiente", observado=caso.observado, motivo="Escalado sin guion")
        return (fixture.diagnostico_corregido if correccion else None) or fixture.diagnostico

    def revisar(self, caso, contexto, diagnostico, plazo):
        fixture = self.casos[caso.evento_id]
        corregida = fixture.revision_corregida if diagnostico == fixture.diagnostico_corregido else None
        return corregida or fixture.revision

    def preparar(self, caso, diagnostico, identidad, plazo):
        if self.lecturas:
            return None
        datos = self.casos[caso.evento_id].preparacion
        if datos is None:
            return None
        return datos.model_copy(update={"evaluacion": datos.evaluacion.model_copy(update={"identidad": identidad})})

    def consultar_hechos(self, trabajo: TrabajoAcreditacion, plazo: float) -> ResultadoAcreditacion:
        fixture = self.casos.get(trabajo.identidad.evento_ids[0])
        return ResultadoAcreditacion(trabajo_id=trabajo.id, revision_intento=trabajo.revision_intento,
                                     hechos=fixture.hechos_operativos if fixture else None)


def ejecutar_laboratorio(ruta: Path, guion: GuionLaboratorio, config: ConfiguracionPostgres, *, limite: int,
                         fixture_planta: Path | None = None, ollama_experimental: str | None = None,
                         inspeccion_breve: bool = False, acreditacion_operativa: bool = False,
                         modelo_config: ConfiguracionModeloLocal | None = None) -> None:
    if acreditacion_operativa:
        if fixture_planta or ollama_experimental or inspeccion_breve:
            raise ValueError("E2-08A requiere proveedores simulados en el guion")
        prefijo = "pia3_i61_"
    else:
        prefijo = "pia3_i55_" if ollama_experimental else "pia3_i53_" if fixture_planta else "pia3_i51_"
    if config.host not in ("127.0.0.1", "::1") or not config.base.startswith(prefijo):
        raise ValueError(f"El laboratorio requiere PostgreSQL en loopback y una base {prefijo}")
    if not ruta.is_file() or not 1 <= limite <= 100:
        raise ValueError("Se requiere un SQLite de ensayo existente y un límite entre 1 y 100")
    if ollama_experimental and (not fixture_planta or guion.casos):
        raise ValueError("La inferencia experimental requiere un fixture HTTP y un guion sin casos")
    if inspeccion_breve and not ollama_experimental:
        raise ValueError("La inspección breve requiere Ollama experimental")
    if modelo_config is not None and not ollama_experimental:
        raise ValueError("La configuración de modelo requiere Ollama experimental explícito")
    if acreditacion_operativa:
        if not ruta.resolve().name.startswith("pia3-i61-") or ruta.resolve().is_relative_to(Path("data_runtime").resolve()):
            raise ValueError("E2-08A requiere un SQLite de ensayo pia3-i61-* fuera de data_runtime")
        if guion.autoridad_operativa is None or guion.autoridad_operativa.rol != "sistema" or any(
            caso.preparacion is not None for caso in guion.casos
        ):
            raise ValueError("E2-08A requiere autoridad de sistema separada de los hechos")
    elif guion.autoridad_operativa or guion.saldos or any(c.hechos_operativos is not None for c in guion.casos):
        raise ValueError("La acreditación de hechos requiere el modo explícito de E2-08A")
    motor = DiagnosticoOllama(ollama_experimental, configuracion=modelo_config or CONTROL_HISTORICO) if ollama_experimental else None
    repo = RepositorioOrdenes(config)
    with repo.transaccion() as db:
        permitido, = db.execute("SELECT NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole FROM pg_roles "
                                "WHERE rolname = current_user").fetchone()
    if not permitido:
        raise ValueError("El laboratorio requiere un rol operativo PostgreSQL")
    lecturas = LecturasDiagnostico(config, transporte_fixture(fixture_planta)) if fixture_planta else None
    if motor is not None:
        adaptador = AdaptadorDiagnostico(lecturas, motor, inspeccion_breve=inspeccion_breve)
        limites = LimitesWorkflow(tiempo_activo_ms=motor.configuracion.tiempo_activo_ms)
    else:
        adaptador, limites = AdaptadorGuion(guion, lecturas), guion.limites
    acreditador = None
    if acreditacion_operativa:
        acreditador = AcreditadorOperativo(adaptador.consultar_hechos, guion.autoridad_operativa, cargar_catalogo_ordenes())
        if guion.saldos:
            InventarioOrdenes(repo).registrar_aperturas(guion.saldos)
    flujo = WorkflowOrdenes(repo, adaptador, limites=limites, acreditador=acreditador)
    relay = TraspasoB1(ruta, flujo.inbox.recibir)
    for _ in range(limite):
        if not relay.transferir_siguiente():
            break
    flujo.procesar(limite=limite)


def transporte_fixture(ruta: Path) -> httpx.MockTransport:
    with ruta.open("rb") as archivo:
        contenido = archivo.read(1024 * 1024 + 1)
    if len(contenido) > 1024 * 1024:
        raise ValueError("Fixture HTTP demasiado grande")
    respuestas = json.loads(contenido)
    if not isinstance(respuestas, dict):
        raise ValueError("El fixture HTTP debe ser un mapa de rutas")

    def responder(peticion):
        ruta = peticion.url.path
        equipo = peticion.url.params.get("equipo")
        clave = f"{ruta}?equipo={equipo}" if equipo else ruta
        if clave not in respuestas:
            return httpx.Response(404)
        return httpx.Response(200, json=respuestas[clave])

    return httpx.MockTransport(responder)


def cli(argumentos: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="sistema.security_integrated --laboratorio-ordenes")
    parser.add_argument("--sqlite", type=Path, required=True)
    parser.add_argument("--guion", type=Path)
    parser.add_argument("--limite", type=int, default=20)
    parser.add_argument("--planta-fixture", type=Path, help="Activa el contexto real con respuestas HTTP locales de ensayo")
    parser.add_argument("--ollama-experimental", metavar="URL", help="Activa E2-06 con Ollama en loopback")
    parser.add_argument("--modelo-config", metavar="historico|JSON", help="Perfil de diagnóstico y reviewer")
    parser.add_argument("--inspeccion-breve", action="store_true", help="Habilita el perfil de inspección de un solo equipo")
    parser.add_argument("--acreditacion-operativa", action="store_true", help="Ejecuta E2-08A con fuentes simuladas")
    opciones = parser.parse_args(argumentos)
    try:
        guion = GuionLaboratorio(casos=())
        if opciones.guion:
            with opciones.guion.open("rb") as archivo:
                contenido = archivo.read(256 * 1024 + 1)
            if len(contenido) > 256 * 1024:
                raise ValueError("Guion demasiado grande")
            guion = GuionLaboratorio.model_validate_json(contenido)
        elif not opciones.ollama_experimental:
            raise ValueError("Se requiere un guion para el laboratorio con dobles")
        ejecutar_laboratorio(opciones.sqlite, guion, ConfiguracionPostgres.desde_entorno(), limite=opciones.limite,
                             fixture_planta=opciones.planta_fixture, ollama_experimental=opciones.ollama_experimental,
                             inspeccion_breve=opciones.inspeccion_breve, acreditacion_operativa=opciones.acreditacion_operativa,
                             modelo_config=cargar_configuracion(opciones.modelo_config) if opciones.modelo_config else None)
    except ErrorConexionPostgres:
        parser.exit(1, "PostgreSQL de laboratorio no disponible. Se puede reanudar la misma ejecución.\n")
    except (OSError, ValueError, ErrorEmbedding):
        parser.error("Configuración, guion o SQLite de laboratorio inválido")
