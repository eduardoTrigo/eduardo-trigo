"""Procesa un lote de mantenimiento separado del proceso de seguridad."""

import argparse
import logging
import os
from pathlib import Path

from sistema.contexto_diagnostico_lecturas import LecturasDiagnostico
from sistema.ordenes.diagnostico import AdaptadorDiagnostico
from sistema.ordenes.inbox import TraspasoB1
from sistema.ordenes.persistencia import RepositorioOrdenes
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.postgres import ConfiguracionPostgres


def ejecutar(ruta: Path, config: ConfiguracionPostgres, *, limite: int, destino_planta: str, transporte=None) -> None:
    if not ruta.is_file() or not 1 <= limite <= 100:
        raise ValueError("Se requiere un SQLite B1 existente y un límite entre 1 y 100")
    if config.host not in ("127.0.0.1", "::1"):
        raise ValueError("La consulta FTS acotada requiere PostgreSQL en loopback")
    lecturas = LecturasDiagnostico(config, transporte, destino_planta=destino_planta)
    flujo = WorkflowOrdenes(RepositorioOrdenes(config), AdaptadorDiagnostico(lecturas, None), solo_contexto=True)
    TraspasoB1(ruta, flujo.inbox.recibir).transferir_lote(limite)
    flujo.procesar(limite=limite)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", required=True, type=Path)
    parser.add_argument("--limite", default=20, type=int)
    opciones = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        ejecutar(opciones.sqlite, ConfiguracionPostgres.desde_entorno(), limite=opciones.limite,
                 destino_planta=os.getenv("PLANTA_API_URL", "http://sim:8100"))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
