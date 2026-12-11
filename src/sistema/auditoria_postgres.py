"""Importa el diario de auditoría y consulta la réplica PostgreSQL por CLI."""

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from sistema.auditoria import MAX_LINEA, PasoAuditoria
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres, conectar_postgres
from sistema.sincronizacion import ColaExterna


_INTERVALO = sql.SQL("""
    (%(desde)s::timestamptz IS NULL OR ts_utc >= %(desde)s)
    AND (%(hasta)s::timestamptz IS NULL OR ts_utc < %(hasta)s)
""")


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


def _intervalo(desde, hasta):
    if any(t is not None and t.utcoffset() is None for t in (desde, hasta)):
        raise ValueError("El intervalo requiere fechas con zona horaria")
    if desde is not None and hasta is not None and desde >= hasta:
        raise ValueError("Intervalo inválido")
    return {"desde": desde, "hasta": hasta}


def consultar(config, *, nota_id=None, correlation_id=None, orden_id=None, etapa=None, desde=None, hasta=None,
              limite=100):
    filtros = _intervalo(desde, hasta)
    if not 1 <= limite <= 1000:
        raise ValueError("Límite inválido")
    with conectar_postgres(config, timeout_sentencia_ms=3000) as db:
        filas = db.execute(sql.SQL("""
            SELECT id, detalle FROM auditoria.paso
            WHERE (%(nota_id)s::text IS NULL OR nota_id = %(nota_id)s
                   OR (detalle->'notas_relacionadas') ? %(nota_id)s)
              AND (%(correlation_id)s::text IS NULL OR correlation_id = %(correlation_id)s)
              AND (%(orden_id)s::text IS NULL OR detalle->>'orden_id' = %(orden_id)s)
              AND (%(etapa)s::text IS NULL OR etapa = %(etapa)s)
              AND {intervalo}
            ORDER BY ts_utc, id LIMIT %(limite)s
        """).format(intervalo=_INTERVALO), filtros | {"nota_id": nota_id, "correlation_id": correlation_id,
                "orden_id": orden_id, "etapa": etapa, "limite": limite}).fetchall()
    return [{"id": identificador, **detalle} for identificador, detalle in filas]


def resumir(config, *, desde=None, hasta=None, sqlite=None):
    filtros = _intervalo(desde, hasta)
    with conectar_postgres(config, timeout_sentencia_ms=3000) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        etapas = db.execute(sql.SQL("""
            SELECT etapa, count(*),
                   count(*) FILTER (WHERE detalle->>'estado' = 'ok'),
                   count(*) FILTER (WHERE detalle->>'estado' = 'error'),
                   count(*) FILTER (WHERE detalle->>'estado' = 'timeout'),
                   count(*) FILTER (WHERE detalle->>'estado' = 'abstencion'),
                   count(detalle->>'duracion_ms'),
                   percentile_cont(ARRAY[0.5, 0.95]::float8[]) WITHIN GROUP (ORDER BY (detalle->>'duracion_ms')::float8),
                   count(detalle->>'tokens_entrada_reales'), sum((detalle->>'tokens_entrada_reales')::bigint),
                   count(detalle->>'tokens_salida_reales'), sum((detalle->>'tokens_salida_reales')::bigint),
                   count(detalle->>'reintento'), sum((detalle->>'reintento')::boolean::integer)
            FROM auditoria.paso
            WHERE {intervalo} AND etapa NOT IN ('estado_circuito', 'transicion_circuito')
            GROUP BY etapa ORDER BY etapa
        """).format(intervalo=_INTERVALO), filtros).fetchall()
        transiciones = db.execute(sql.SQL("""
            SELECT detalle->>'circuito_anterior' AS anterior, detalle->>'circuito' AS actual, count(*)
            FROM auditoria.paso WHERE {intervalo} AND etapa = 'transicion_circuito'
            GROUP BY anterior, actual ORDER BY anterior, actual
        """).format(intervalo=_INTERVALO), filtros).fetchall()
        circuito = db.execute(sql.SQL("""
            SELECT ts_utc, detalle->>'circuito', (detalle->>'fallos_consecutivos')::bigint
            FROM auditoria.paso WHERE {intervalo} AND detalle->>'circuito' IS NOT NULL
            ORDER BY ts_utc DESC, id DESC LIMIT 1
        """).format(intervalo=_INTERVALO), filtros).fetchone()

    acumuladas = {}
    for (etapa, total, ok, errores, timeouts, abstenciones, n_ms, percentiles,
         n_entrada, entrada, n_salida, salida, n_reintento, reintentos) in etapas:
        p50, p95 = percentiles if percentiles is not None else (None, None)
        acumuladas[etapa] = {
            "operaciones_registradas": total, "por_estado": {
                "ok": ok, "error": errores, "timeout": timeouts, "abstencion": abstenciones,
            },
            "latencia_ms": {"muestras": n_ms, "p50": p50, "p95": p95},
            "tokens_entrada_reales": {"muestras": n_entrada, "total": int(entrada) if entrada is not None else None},
            "tokens_salida_reales": {"muestras": n_salida, "total": int(salida) if salida is not None else None},
            "reintentos": {"muestras": n_reintento, "total": reintentos},
        }
    pendientes = {"cantidad": None, "observado_en": None, "motivo": "sin_fuente"}
    if sqlite is not None:
        try:
            cantidad = ColaExterna(sqlite).pendientes()
        except (OSError, sqlite3.Error):
            pendientes["motivo"] = "fuente_no_disponible"
        else:
            pendientes = {"cantidad": cantidad, "observado_en": datetime.now(timezone.utc).isoformat(), "motivo": None}
    return {
        "intervalo": {clave: valor.isoformat() if valor is not None else None for clave, valor in filtros.items()},
        "acumuladas": acumuladas,
        "historicas": {
            "transiciones_circuito": [
                {"anterior": anterior, "actual": actual, "cantidad": cantidad}
                for anterior, actual, cantidad in transiciones
            ],
            "ultima_observacion_circuito": (
                {"observado_en": circuito[0].isoformat(), "estado": circuito[1], "fallos_consecutivos": circuito[2]}
                if circuito is not None else None
            ),
        },
        "instantaneas": {"pendientes_sincronizacion": pendientes},
    }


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
    consulta.add_argument("--orden-id")
    consulta.add_argument("--etapa")
    consulta.add_argument("--limite", type=int, default=100)
    resumen = comandos.add_parser("resumir")
    resumen.add_argument("--sqlite", type=Path, help="SQLite local para medir pendientes en el instante de la consulta")
    for comando in (consulta, resumen):
        comando.add_argument("--desde", type=fecha)
        comando.add_argument("--hasta", type=fecha)
    argumentos = vars(parser.parse_args())
    comando = argumentos.pop("comando")
    try:
        config = ConfiguracionPostgres.desde_entorno()
        operacion = {"importar": importar, "consultar": consultar, "resumir": resumir}[comando]
        resultado = operacion(config, **argumentos)
    except (OSError, ValueError, ErrorConexionPostgres, psycopg.Error) as error:
        print(f"Operación de auditoría incompleta ({type(error).__name__})", file=sys.stderr)
        return 1
    print(json.dumps(resultado, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
