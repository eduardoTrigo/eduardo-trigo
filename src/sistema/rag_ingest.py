"""Ingesta documental explícita, estadísticas y verificación del corpus PIA-3."""

import argparse
import json
import logging
import re
import sys
from pathlib import Path
from time import monotonic

import psycopg

from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres
from sistema.rag_corpus import MAX_ARCHIVO, ErrorCorpus, leer_corpus, preparar_corpus
from sistema.rag_embeddings import ErrorEmbedding, PresupuestoEmbeddings
from sistema.rag_ollama import EmbeddingOllama, verificar_almacen_bge
from sistema.rag_store import consultar_estado, ingestar


def _id_corpus(texto: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", texto):
        raise argparse.ArgumentTypeError("Se requiere una identidad de corpus SHA-256")
    return texto


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)
    carga = comandos.add_parser("ingestar", help="Importar una versión documental")
    carga.add_argument("--corpus", required=True, help="Paquete ZIP o - para leer stdin")
    carga.add_argument("--embeddings-ollama", action="store_true", help="Generar BGE-M3 en un espacio de prueba")
    carga.add_argument("--lote", type=int, default=8, help="Entradas por lote de indexación (1 a 32)")
    carga.add_argument("--plazo-lote", type=int, default=60, help="Segundos por lote de indexación")
    carga.add_argument("--plazo-total", type=int, default=1800, help="Segundos totales para los embeddings")
    verificacion = comandos.add_parser("verificar", help="Recalcular huellas y comprobar integridad")
    verificacion.add_argument("--id", type=_id_corpus, required=True)
    artefacto = comandos.add_parser("verificar-modelo", help="Cotejar manifiestos y blobs locales de BGE-M3")
    artefacto.add_argument("--almacen", type=Path, required=True)
    artefacto.add_argument("--digest", type=_id_corpus, required=True)
    estadisticas = comandos.add_parser("stats", help="Consultar estadísticas por corpus y espacio")
    estadisticas.add_argument("--id", type=_id_corpus)
    args = parser.parse_args()
    inicio = monotonic()
    try:
        if args.comando == "verificar-modelo":
            blobs = verificar_almacen_bge(args.almacen, args.digest)
            print(json.dumps({"digest": args.digest, "blobs_verificados": blobs}))
            return 0
        config = ConfiguracionPostgres.desde_entorno()
        if args.comando == "ingestar":
            if args.corpus == "-":
                raw = sys.stdin.buffer.read(MAX_ARCHIVO + 1)
            else:
                with Path(args.corpus).open("rb") as archivo:
                    raw = archivo.read(MAX_ARCHIVO + 1)
            corpus = preparar_corpus(leer_corpus(raw))
            opciones = {}
            if args.embeddings_ollama:
                logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
                presupuesto = PresupuestoEmbeddings(args.lote, args.plazo_lote, args.plazo_total)
                proveedor = EmbeddingOllama.desde_entorno()
                opciones = {"proveedor": proveedor, "modelo": proveedor.modelo, "presupuesto": presupuesto}
            cambios = ingestar(config, corpus, **opciones)
            resultado = {"corpus": corpus.identidad, "cambios": cambios, "chunks": len(corpus.chunks)}
            if opciones:
                resultado.update(espacio=proveedor.modelo.identidad, modelo=proveedor.modelo.model_dump(mode="json"))
        else:
            resultado = {"corpus": consultar_estado(config, args.id, verificar=args.comando == "verificar")}
    except (ErrorConexionPostgres, ErrorCorpus, ErrorEmbedding, ValueError) as error:
        parser.exit(1, f"{error}\n")
    except OSError:
        parser.exit(1, "No se pudo leer el paquete documental\n")
    except psycopg.Error as error:
        parser.exit(1, f"Falló una operación RAG en PostgreSQL ({error.sqlstate or 'sin SQLSTATE'})\n")
    resultado["segundos"] = round(monotonic() - inicio, 3)
    print(json.dumps(resultado, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
