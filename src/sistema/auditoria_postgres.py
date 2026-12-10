"""Importa el diario de auditoría y consulta la réplica PostgreSQL por CLI."""

import argparse
import json
import sys
from datetime import datetime
from itertools import islice
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb
from sistema.auditoria import MAX_LINEA, PasoAuditoria
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres, conectar_postgres


def leer_diario(ruta, descartadas):
    with ruta.open("rb") as archivo:
        while linea := archivo.readline(MAX_LINEA + 1):
            if not linea.endswith(b"\n"):
                # No interpretar un fragmento de una escritura o un registro sobredimensionado.
                while linea and not linea.endswith(b"\n"):
                    linea = archivo.readline(MAX_LINEA + 1)
                descartadas[0] += 1
                continue
            if not linea.strip():
                continue
            try:
                paso = PasoAuditoria.model_validate_json(linea)
                if linea != paso.serializar() + b"\n":
                    raise ValueError("Registro no canónico")
            except ValueError:
                descartadas[0] += 1
                continue
            yield paso


def importar(config, rutas: list[Path]) -> dict:
    leidas = insertadas = 0
    descartadas = [0]
    for ruta in rutas:
        pasos = leer_diario(ruta, descartadas)
        while lote := list(islice(pasos, 100)):
            filas = [(p.identificador(), p.nota_id, p.correlation_id, p.etapa, p.ts_utc,
                      Jsonb(p.model_dump(mode="json", exclude_none=True))) for p in lote]
            with conectar_postgres(config, timeout_sentencia_ms=3000) as db, db.cursor() as cursor:
                cursor.executemany("""
                    INSERT INTO auditoria.paso (id, nota_id, correlation_id, etapa, ts_utc, detalle)
                    VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING
                """, filas)
                insertadas += cursor.rowcount
            leidas += len(filas)
    return {"leidas": leidas, "insertadas": insertadas, "repetidas": leidas - insertadas,
            "descartadas": descartadas[0]}


def consultar(config, *, nota_id=None, correlation_id=None, etapa=None, desde=None, hasta=None, limite=100):
    if not 1 <= limite <= 1000 or desde and hasta and desde >= hasta:
        raise ValueError("Límite o intervalo inválido")
    with conectar_postgres(config, timeout_sentencia_ms=3000) as db:
        filas = db.execute("""
            SELECT id, detalle FROM auditoria.paso
            WHERE (%(nota_id)s::text IS NULL OR nota_id = %(nota_id)s)
              AND (%(correlation_id)s::text IS NULL OR correlation_id = %(correlation_id)s)
              AND (%(etapa)s::text IS NULL OR etapa = %(etapa)s)
              AND (%(desde)s::timestamptz IS NULL OR ts_utc >= %(desde)s)
              AND (%(hasta)s::timestamptz IS NULL OR ts_utc < %(hasta)s)
            ORDER BY ts_utc, id LIMIT %(limite)s
        """, {"nota_id": nota_id, "correlation_id": correlation_id, "etapa": etapa,
              "desde": desde, "hasta": hasta, "limite": limite}).fetchall()
    return [{"id": identificador, **detalle} for identificador, detalle in filas]


def fecha(valor):
    instante = datetime.fromisoformat(valor)
    if instante.utcoffset() is None:
        raise argparse.ArgumentTypeError("Usa una fecha ISO 8601 con zona horaria")
    return instante


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)
    ingesta = comandos.add_parser("importar")
    ingesta.add_argument("rutas", nargs="+", type=Path)
    consulta = comandos.add_parser("consultar")
    consulta.add_argument("--nota-id")
    consulta.add_argument("--correlation-id")
    consulta.add_argument("--etapa")
    consulta.add_argument("--desde", type=fecha)
    consulta.add_argument("--hasta", type=fecha)
    consulta.add_argument("--limite", type=int, default=100)
    argumentos = vars(parser.parse_args())
    comando = argumentos.pop("comando")
    try:
        config = ConfiguracionPostgres.desde_entorno()
        resultado = importar(config, **argumentos) if comando == "importar" else consultar(config, **argumentos)
    except (OSError, ValueError, ErrorConexionPostgres, psycopg.Error) as error:
        print(f"Operación de auditoría incompleta ({type(error).__name__})", file=sys.stderr)
        return 1
    print(json.dumps(resultado, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
