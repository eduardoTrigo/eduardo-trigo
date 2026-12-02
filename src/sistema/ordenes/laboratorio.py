"""Entrada explícita del laboratorio. Los adaptadores leen únicamente el guion local."""

import argparse
from pathlib import Path
from typing import Annotated

from pydantic import Field, model_validator

from sistema.ordenes.inbox import TraspasoB1
from sistema.ordenes.modelos import ContratoOrden, Identificador
from sistema.ordenes.persistencia import RepositorioOrdenes
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.ordenes.workflow_modelos import ContextoCaso, Diagnostico, LimitesWorkflow, Preparacion, RevisionCandidato
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres


class CasoGuion(ContratoOrden):
    evento_id: Identificador
    contexto: ContextoCaso
    diagnostico: Diagnostico
    revision: RevisionCandidato
    diagnostico_corregido: Diagnostico | None = None
    revision_corregida: RevisionCandidato | None = None
    preparacion: Preparacion | None = None


class GuionLaboratorio(ContratoOrden):
    casos: Annotated[tuple[CasoGuion, ...], Field(max_length=20)]
    limites: LimitesWorkflow = LimitesWorkflow()

    @model_validator(mode="after")
    def sin_duplicados(self):
        if len({c.evento_id for c in self.casos}) != len(self.casos):
            raise ValueError("Identificadores duplicados en el guion")
        return self


class AdaptadorGuion:
    def __init__(self, guion: GuionLaboratorio):
        self.casos = {c.evento_id: c for c in guion.casos}

    def contextualizar(self, caso, evidencia, plazo):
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
        datos = self.casos[caso.evento_id].preparacion
        if datos is None:
            return None
        return datos.model_copy(update={"evaluacion": datos.evaluacion.model_copy(update={"identidad": identidad})})


def ejecutar_laboratorio(ruta: Path, guion: GuionLaboratorio, config: ConfiguracionPostgres, *, limite: int) -> None:
    if config.host not in ("127.0.0.1", "::1") or not config.base.startswith("pia3_i51_"):
        raise ValueError("El laboratorio requiere PostgreSQL en loopback y una base pia3_i51_")
    if not ruta.is_file() or not 1 <= limite <= 100:
        raise ValueError("Se requiere un SQLite de ensayo existente y un límite entre 1 y 100")
    repo = RepositorioOrdenes(config)
    with repo.transaccion() as db:
        permitido, = db.execute("SELECT NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole FROM pg_roles "
                                "WHERE rolname = current_user").fetchone()
    if not permitido:
        raise ValueError("El laboratorio requiere un rol operativo PostgreSQL")
    flujo = WorkflowOrdenes(repo, AdaptadorGuion(guion), limites=guion.limites)
    relay = TraspasoB1(ruta, flujo.inbox.recibir)
    for _ in range(limite):
        if not relay.transferir_siguiente():
            break
    flujo.procesar(limite=limite)


def cli(argumentos: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="sistema.security_integrated --laboratorio-ordenes")
    parser.add_argument("--sqlite", type=Path, required=True)
    parser.add_argument("--guion", type=Path, required=True)
    parser.add_argument("--limite", type=int, default=20)
    opciones = parser.parse_args(argumentos)
    try:
        with opciones.guion.open("rb") as archivo:
            contenido = archivo.read(256 * 1024 + 1)
        if len(contenido) > 256 * 1024:
            raise ValueError("Guion demasiado grande")
        guion = GuionLaboratorio.model_validate_json(contenido)
        ejecutar_laboratorio(opciones.sqlite, guion, ConfiguracionPostgres.desde_entorno(), limite=opciones.limite)
    except ErrorConexionPostgres:
        parser.exit(1, "PostgreSQL de laboratorio no disponible. Se puede reanudar la misma ejecución.\n")
    except (OSError, ValueError):
        parser.error("Configuración, guion o SQLite de laboratorio inválido")
