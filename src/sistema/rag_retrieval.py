"""Recuperación documental de solo lectura sobre un corpus PIA-3 identificado."""

import json
import logging
import os
import re
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from copy import copy
from datetime import date
from hashlib import sha256
from time import monotonic
from typing import Annotated, Literal, Protocol

import psycopg
from psycopg.types.json import Jsonb
from pydantic import Field, FiniteFloat, StringConstraints, field_validator

from sistema.plant_tool_models import Codigo, ErrorTool, Estricto, Sha256
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres, conectar_postgres
from sistema.rag_corpus import (
    ALCANCE_MBP, CITA_ALCANCE_MBP, CITAS_INSPECCION_MBP, CORPUS_PIA3, AlcanceInspeccion, Aplicabilidad,
    alcance_diagnostico, alcance_inspeccion_mbp, fila_manual,
)
from sistema.rag_embeddings import (
    ErrorEmbedding, ModeloEmbedding, PresupuestoEmbeddings, ProveedorEmbedding, TiempoEmbeddingAgotado,
    generar_vectores,
)


MAX_RESULTADOS = 20
MAX_CANDIDATOS = 100
MAX_TEXTO = 3000
TIMEOUT_SQL_MS = 2500
K_RRF = 60
PRESUPUESTO_CONSULTA = PresupuestoEmbeddings(lote=1, lote_s=8, total_s=8)
logger = logging.getLogger(__name__)
_CORPUS_ID = re.compile(r"[0-9a-f]{64}")
_CODIGOS = re.compile(r"(?<![\w-])(?:[a-z0-9]+(?:-[a-z0-9]+)+|f(?:0[1-9]|10))(?![\w-])", re.I | re.ASCII)
_CITAS = re.compile(r"\b([a-z0-9]+(?:-[a-z0-9]+)+)\s*§\s*((?:[a-z]|[0-9]+)(?:\.[0-9]+)*)(?!\w|\.[0-9])",
                    re.I | re.ASCII)
_OT = re.compile(r"ot-[0-9]{2}-[0-9]{4}")
_ALIAS = (
    (re.compile(r"\b(?:cbio|cambio)\b", re.I), "cbio cambio"),
    (re.compile(r"\b(?:empaq|empaquetadura)\b", re.I), "empaq empaquetadura"),
    (re.compile(r"\b(?:dp|Δp|delta\s+p|presi[oó]n\s+diferencial)\b", re.I), "ΔP presión diferencial"),
)
TipoDocumento = Literal["manual_fabricante", "manual_operadora", "contrato", "historial"]
DocumentoId = Codigo | Literal["historial"]
ModoBusqueda = Literal["textual", "semantica", "hibrida"]
ModoRecuperacion = Literal["textual_postgresql", "semantica_pgvector", "hibrida_rrf"]
MotivoFallback = Literal["espacio_no_disponible", "embedding_no_disponible", "tiempo_embedding_agotado"]


class FiltrosManuales(Estricto):
    equipo: Codigo | None = None
    fabricante: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    modelo: Codigo | None = None
    tipo_documento: TipoDocumento | None = None
    documento: DocumentoId | None = None
    vigencia: Literal["operativa", "vigente", "todas", "obsoleta"] = "operativa"
    aplicabilidad: Literal["confirmada", "indeterminada"] | None = None

    @field_validator("fabricante")
    @classmethod
    def validar_fabricante(cls, valor):
        if valor is not None and not valor.isprintable():
            raise ValueError("El fabricante debe ser texto imprimible")
        return valor


class ConsultaManuales(Estricto):
    consulta: Annotated[str, Field(min_length=1, max_length=400)]
    filtros: FiltrosManuales = Field(default_factory=FiltrosManuales)
    top_k: Annotated[int, Field(ge=1, le=MAX_RESULTADOS)] = 5
    modo: ModoBusqueda = "textual"
    fallback_textual: bool = False

    @field_validator("consulta")
    @classmethod
    def validar_consulta(cls, valor):
        if any(not c.isprintable() and c not in "\t\r\n" for c in valor) or not any(c.isalnum() for c in valor):
            raise ValueError("La consulta debe contener texto imprimible con letras o números")
        return " ".join(unicodedata.normalize("NFC", valor).split())


class ResultadoManual(Estricto):
    documento: DocumentoId
    titulo_documento: str
    tipo_documento: TipoDocumento
    seccion: str | None
    titulo: str
    cita: Annotated[str, Field(min_length=1, max_length=160)]
    pagina: int | None
    texto: Annotated[str, Field(max_length=MAX_TEXTO)]
    texto_truncado: bool
    vigente: bool | None
    revision: str | None
    aplicabilidad: Aplicabilidad
    puntaje: FiniteFloat
    posicion: Annotated[int, Field(ge=1, le=MAX_RESULTADOS)]

    def huella_contenido(self) -> str:
        return sha256(self.model_dump_json(exclude={"posicion", "puntaje"}).encode()).hexdigest()


class ResultadoManuales(Estricto):
    modo: ModoRecuperacion
    corpus: Sha256
    resultados: Annotated[list[ResultadoManual], Field(max_length=MAX_RESULTADOS)]
    motivo_fallback: MotivoFallback | None = None


class ResolucionCita(Estricto):
    cita: Annotated[str, Field(min_length=1, max_length=160)]
    corpus: Sha256
    equipo: Codigo
    estado: Literal[
        "verificada", "inexistente", "inconsistente", "obsoleta", "no_aplicable", "indeterminada", "fuera_del_corte",
    ]
    sha_texto: Sha256 | None = None
    huella_contenido: Sha256 | None = None
    alcance_heredado: Aplicabilidad | None = Field(default=None, exclude_if=lambda valor: valor is None)
    inspeccion: AlcanceInspeccion | None = Field(default=None, exclude_if=lambda valor: valor is None)

    def aplica_a(self, item: ResultadoManual) -> bool:
        return self.estado == "verificada" and (
            item.aplicabilidad.estado == "confirmada"
            or self.corpus == CORPUS_PIA3 and self.alcance_heredado is not None
            and self.alcance_heredado == (
                alcance_inspeccion_mbp(item, self.equipo, self.inspeccion) if self.inspeccion
                else alcance_diagnostico(item, self.equipo)
            )
        )


class BuscadorDocumental(Protocol):
    def buscar(self, consulta: ConsultaManuales) -> ResultadoManuales: ...


class BuscadorSemantico(Protocol):
    """Recuperación explícita a partir de un espacio de prueba validado."""

    def buscar_experimental(self, consulta: ConsultaManuales) -> ResultadoManuales: ...


_FILAS = """
    c.documento_id, d.metadatos->>'titulo', d.metadatos->>'tipo',
    c.metadatos#>>'{seccion,numero}', c.metadatos->>'titulo', c.id,
    (c.metadatos->>'pagina')::int, left(c.texto, %(max_texto)s), length(c.texto) > %(max_texto)s,
    (c.metadatos->>'vigente')::boolean, d.metadatos->>'revision', c.metadatos->'aplicabilidad'
"""

_CITAS_PERSISTIDAS = f"""
SELECT {_FILAS}, 0::double precision, c.sha_texto,
       c.sha_texto = encode(sha256(convert_to(c.texto, 'UTF8')), 'hex'),
       (d.metadatos->>'vigente')::boolean,
       (d.metadatos->>'vigente_desde')::date,
       (c.metadatos->'equipos' ? %(equipo)s
         OR c.metadatos#>>'{{orden,equipo}}' = %(equipo)s
         OR (d.metadatos->>'tipo' IN ('manual_operadora', 'contrato')
             AND jsonb_array_length(d.metadatos->'equipos') = 0))
FROM rag.chunk c
JOIN rag.documento d ON (d.corpus_id, d.id) = (c.corpus_id, c.documento_id)
WHERE c.corpus_id = %(corpus)s AND c.id = ANY(%(citas)s)
"""  # nosec B608

_FILTROS_OPERATIVOS = """
    AND c.metadatos#>>'{aplicabilidad,estado}' <> 'no_aplicable'
    AND (%(aplicabilidad)s::text IS NULL OR c.metadatos#>>'{aplicabilidad,estado}' = %(aplicabilidad)s)
    AND (%(vigencia)s = 'todas'
         OR (%(vigencia)s = 'operativa' AND (d.metadatos->>'vigente')::boolean IS DISTINCT FROM false)
         OR (%(vigencia)s = 'vigente' AND (d.metadatos->>'vigente')::boolean)
         OR (%(vigencia)s = 'obsoleta' AND NOT (d.metadatos->>'vigente')::boolean))
    AND (%(tipo_documento)s::text IS NULL OR d.metadatos->>'tipo' = %(tipo_documento)s)
    AND (%(documento)s::text IS NULL OR c.documento_id = %(documento)s)
    AND (%(fabricante)s::text IS NULL OR lower(d.metadatos->>'fabricante') = lower(%(fabricante)s))
    AND (%(modelo)s::text IS NULL OR c.metadatos->'modelos' ? %(modelo)s)
    AND (%(fecha_corte)s::date IS NULL OR (d.metadatos->>'vigente_desde')::date <= %(fecha_corte)s)
    AND (%(equipo)s::text IS NULL OR c.metadatos->'equipos' ? %(equipo)s
         OR c.metadatos#>>'{orden,equipo}' = %(equipo)s
         OR (d.metadatos->>'tipo' IN ('manual_operadora', 'contrato')
             AND jsonb_array_length(d.metadatos->'equipos') = 0))
"""

# Solo se interpolan fragmentos SQL constantes. Las consultas usan parámetros del driver.
_FTS_BASE = f"""
WITH consulta AS (
    SELECT coalesce(string_agg(quote_literal(lexema), ' | ' ORDER BY lexema), '')::tsquery AS q
    FROM unnest(tsvector_to_array(to_tsvector('pg_catalog.spanish', %(texto)s))) AS t(lexema)
)
SELECT {_FILAS}, ts_rank_cd(c.texto_busqueda, q, 32)::double precision AS puntaje
FROM rag.chunk c
JOIN rag.documento d ON (d.corpus_id, d.id) = (c.corpus_id, c.documento_id)
CROSS JOIN consulta
WHERE c.corpus_id = %(corpus)s AND c.texto_busqueda @@ q
ORDER BY puntaje DESC, c.id COLLATE "C" LIMIT %(top_k)s
"""  # nosec B608

_FTS_OPERATIVA = f"""
WITH codigos_falla AS MATERIALIZED (
    SELECT c.id, dato->>'codigo_fabricante' AS fabricante, dato->>'falla' AS falla
    FROM rag.chunk c
    CROSS JOIN LATERAL jsonb_array_elements(c.metadatos->'codigos_falla') AS dato
    WHERE c.corpus_id = %(corpus)s
      AND (dato->>'codigo_fabricante' = ANY(%(codigos)s) OR dato->>'falla' = ANY(%(codigos)s))
), lexemas AS MATERIALIZED (
    SELECT lexema, quote_literal(lexema)::tsquery AS t
    FROM unnest(tsvector_to_array(to_tsvector(
        'pg_catalog.spanish', %(texto)s || ' ' ||
        coalesce((SELECT string_agg(fabricante || ' ' || falla, ' ') FROM codigos_falla), '')
    ))) AS l(lexema)
), consulta AS (
    SELECT coalesce(string_agg(quote_literal(lexema), ' | ' ORDER BY lexema), '')::tsquery AS q
    FROM lexemas
), pesos AS MATERIALIZED (
    SELECT t, log(1.0 + %(n)s / (1.0 + (
        SELECT count(*) FROM rag.chunk c WHERE c.corpus_id = %(corpus)s AND c.texto_busqueda @@ t
    ))) AS peso
    FROM lexemas
), candidatos AS MATERIALIZED (
    SELECT c.id,
           CASE WHEN lower(c.id) = ANY(%(citas)s) THEN 100.0 ELSE 0 END
           + CASE WHEN lower(c.documento_id) = ANY(%(codigos_min)s) THEN 6.0 ELSE 0 END
           + CASE WHEN c.id IN (SELECT id FROM codigos_falla) THEN 4.0 ELSE 0 END
           + 3.0 * (SELECT count(*) FROM unnest(%(patrones)s::text[]) AS p(patron)
                    WHERE lower(c.texto) ~ patron)
           + COALESCE((SELECT sum(peso * (CASE WHEN c.texto_busqueda @@ t THEN 1.0 ELSE 0 END
                                   + CASE WHEN titulos.v @@ t THEN 0.35 ELSE 0 END))
                       FROM pesos), 0.0)
           + ts_rank_cd(c.texto_busqueda, q, 32) AS puntaje
    FROM rag.chunk c
    JOIN rag.documento d ON (d.corpus_id, d.id) = (c.corpus_id, c.documento_id)
    CROSS JOIN consulta
    CROSS JOIN LATERAL (SELECT to_tsvector('pg_catalog.spanish', c.metadatos->>'titulo') AS v) AS titulos
    WHERE c.corpus_id = %(corpus)s
      AND (c.texto_busqueda @@ q OR lower(c.id) = ANY(%(citas)s)
           OR lower(c.documento_id) = ANY(%(codigos_min)s) OR c.id IN (SELECT id FROM codigos_falla))
    {_FILTROS_OPERATIVOS}
    ORDER BY puntaje DESC, c.id COLLATE "C" LIMIT %(candidatos)s
)
SELECT {_FILAS}, ca.puntaje::double precision
FROM candidatos ca
JOIN rag.chunk c ON c.corpus_id = %(corpus)s AND c.id = ca.id
JOIN rag.documento d ON (d.corpus_id, d.id) = (c.corpus_id, c.documento_id)
ORDER BY ca.puntaje DESC, c.id COLLATE "C" LIMIT %(top_k)s
"""  # nosec B608

_COSENO = f"""
SELECT {_FILAS}, 1.0 - (e.vector OPERATOR(public.<=>) %(vector)s::public.vector) AS puntaje
FROM rag.embedding e
JOIN rag.chunk c ON (c.corpus_id, c.id) = (e.corpus_id, e.chunk_id)
JOIN rag.documento d ON (d.corpus_id, d.id) = (c.corpus_id, c.documento_id)
WHERE c.corpus_id = %(corpus)s AND e.espacio = %(espacio)s AND e.dimensiones = %(dimensiones)s
{_FILTROS_OPERATIVOS}
ORDER BY puntaje DESC, c.id COLLATE "C" LIMIT %(top_k)s
"""  # nosec B608

_ESPACIO = """
SELECT c.chunks
FROM rag.indice i JOIN rag.corpus c ON c.id = i.corpus_id
WHERE i.corpus_id = %s AND i.espacio = %s AND i.ambito = %s
  AND i.dimensiones = %s AND i.modelo = %s
  AND c.chunks = (SELECT count(*) FROM rag.embedding e
                  WHERE e.corpus_id = i.corpus_id AND e.espacio = i.espacio
                    AND e.dimensiones = i.dimensiones)
  AND c.chunks = (SELECT count(*) FROM rag.chunk h WHERE h.corpus_id = i.corpus_id)
"""


def _parametros(consulta: ConsultaManuales, corpus: str, n: int, fecha_corte: date | None = None) -> dict:
    texto = consulta.consulta
    codigos = sorted({m.group().upper() for m in _CODIGOS.finditer(texto)})
    citas = {f"{doc.lower()} §{numero.lower()}" for doc, numero in _CITAS.findall(texto)}
    citas.update(f"historial {c.lower()}" for c in codigos if _OT.fullmatch(c.lower()))
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    expansion = " ".join(variantes for patron, variantes in _ALIAS if patron.search(texto))
    return {
        **consulta.filtros.model_dump(), "corpus": corpus, "n": n,
        "texto": f"{texto} {sin_tildes} {expansion}", "codigos": codigos,
        "citas": sorted(citas), "codigos_min": [c.lower() for c in codigos],
        "patrones": [f"(?<![[:alnum:]_-]){c.lower()}(?![[:alnum:]_-])" for c in codigos],
        "candidatos": MAX_CANDIDATOS, "top_k": consulta.top_k, "max_texto": MAX_TEXTO, "fecha_corte": fecha_corte,
    }


class RecuperadorPostgres:
    def __init__(self, config: ConfiguracionPostgres, corpus: str, *, proveedor: ProveedorEmbedding | None = None,
                 plazo: float | None = None, revision: str | None = None, cantidad_chunks: int | None = None,
                 fecha_corte: date | None = None):
        if not _CORPUS_ID.fullmatch(corpus):
            raise ErrorTool("configuracion_invalida", "Se requiere un SHA-256 explícito para el corpus RAG")
        self._config = config
        self.corpus = corpus
        self._proveedor = proveedor
        self._modelo = proveedor.modelo.model_copy(deep=True) if proveedor is not None else None
        self._plazo = plazo
        self._revision = revision
        self._cantidad_chunks = cantidad_chunks
        self._fecha_corte = fecha_corte
        self._db_en_lote = None
        self._vectores_en_lote: dict[tuple[str, str, str], tuple[int, str]] | None = None

    @classmethod
    def desde_entorno(cls) -> "RecuperadorPostgres":
        corpus = os.getenv("PIA3_RAG_CORPUS_ID", "")
        if not _CORPUS_ID.fullmatch(corpus):
            raise ErrorTool("configuracion_invalida", "Configura PIA3_RAG_CORPUS_ID con la identidad del corpus")
        try:
            config = ConfiguracionPostgres.desde_entorno()
        except ValueError:
            raise ErrorTool("configuracion_invalida", "Configuración PostgreSQL incompleta o inválida") from None
        return cls(config, corpus)

    @contextmanager
    def _lectura(self) -> Iterator[psycopg.Connection]:
        timeout = self._restante()
        if self._db_en_lote is not None:
            yield self._db_en_lote
            return
        opciones = {} if self._plazo is None else {"plazo": self._plazo}
        try:
            with conectar_postgres(self._config, timeout_sentencia_ms=timeout, **opciones) as db:
                self._restante()
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                yield db
        except TimeoutError:
            raise ErrorTool("tiempo_agotado", "Plazo de conexión PostgreSQL agotado") from None

    @contextmanager
    def lote_lectura(self) -> Iterator["RecuperadorPostgres"]:
        """Comparte una instantánea de solo lectura entre búsquedas y la resolución de citas."""
        try:
            with self._lectura() as db:
                buscador = copy(self)
                buscador._db_en_lote = db
                buscador._vectores_en_lote = {}
                try:
                    yield buscador
                finally:
                    buscador._db_en_lote = None
                    buscador._vectores_en_lote = None
            self._restante()
        except (psycopg.Error, ErrorConexionPostgres) as error:
            raise _error_postgres(error) from None

    def _restante(self) -> int:
        restante = TIMEOUT_SQL_MS if self._plazo is None else int((self._plazo - monotonic()) * 1000)
        if restante < 1:
            raise ErrorTool("tiempo_agotado", "Plazo documental agotado")
        return min(TIMEOUT_SQL_MS, restante)

    def _acotar_sql(self, db) -> None:
        if self._plazo is not None:
            db.execute("SELECT set_config('statement_timeout', %s, true)", (str(self._restante()),))

    def _comprobar_corpus(self, db) -> int:
        self._acotar_sql(db)
        if self._revision is None:
            fila = db.execute("SELECT chunks FROM rag.corpus WHERE id = %s", (self.corpus,)).fetchone()
        else:
            fila = db.execute("""
                SELECT chunks FROM rag.corpus r
                WHERE r.id = %s AND r.manifiesto->>'sha_simulador' = %s AND r.chunks = %s
                  AND r.chunks = (SELECT count(*) FROM rag.chunk WHERE corpus_id = r.id)
            """, (self.corpus, self._revision, self._cantidad_chunks)).fetchone()
        if fila is None:
            raise ErrorTool("corpus_no_disponible", "El corpus indicado no está disponible con la identidad solicitada")
        return fila[0]

    def resolver_citas(self, lote: ResultadoManuales, equipo: str) -> tuple[ResolucionCita, ...]:
        """Comprueba integridad y elegibilidad documental. El puntaje no acredita una conclusión."""
        if lote.corpus != self.corpus:
            raise ErrorTool("corpus_incorrecto", "Las citas pertenecen a otro corpus")
        citas = [r.cita for r in lote.resultados]
        if self.corpus == CORPUS_PIA3 and any(
            r.documento == "MBP-4" or r.cita in ("FC48-3 §7.1", "FC48-3 §9.5") for r in lote.resultados
        ):
            citas.append(CITA_ALCANCE_MBP)
        por_cita = self._leer_citas(equipo, citas)
        ancla = por_cita.get(CITA_ALCANCE_MBP)
        alcance = False
        if self.corpus == CORPUS_PIA3 and ancla is not None:
            seccion = _resultado(ancla[:13], 1)
            alcance = (seccion.revision == "4" and ALCANCE_MBP in seccion.texto
                       and self._resolver(seccion, ancla, equipo).estado == "verificada")
        return tuple(self._resolver(r, por_cita.get(r.cita), equipo, alcance=alcance) for r in lote.resultados)

    def buscar_inspeccion(self, equipo: str, alcance: AlcanceInspeccion):
        """Resuelve juntas las filas de umbral, tarea y procedimiento del manual de planta."""
        if self.corpus != CORPUS_PIA3 or self._fecha_corte is None:
            return ()
        filas = self._leer_citas(equipo, [CITA_ALCANCE_MBP, *CITAS_INSPECCION_MBP])
        if filas.keys() != {CITA_ALCANCE_MBP, *CITAS_INSPECCION_MBP}:
            return ()
        ancla = filas[CITA_ALCANCE_MBP]
        doc = _resultado(ancla[:13], 1)
        planta = fila_manual(doc.texto, ("Planta", "Bombas", "Filtración", "Inyección programada"), "PIA-3")
        if (doc.revision != "4" or doc.tipo_documento != "manual_operadora" or doc.texto_truncado or not planta
                or not any(alcance.modelo in campo.split() for campo in planta[1:3])
                or self._resolver(doc, ancla, equipo).estado != "verificada"):
            return ()
        resultados = []
        for posicion, cita in enumerate(CITAS_INSPECCION_MBP, 1):
            fila = filas[cita]
            item = _resultado(fila[:13], posicion)
            resuelta = self._resolver(item, fila, equipo, inspeccion=alcance)
            if resuelta.inspeccion is None or not resuelta.aplica_a(item):
                return ()
            resultados.append((item, resuelta))
        return tuple(resultados)

    def buscar_secciones(self, equipo: str, citas: tuple[str, ...]):
        if self._fecha_corte is None:
            return ()
        filas = self._leer_citas(equipo, list(citas))
        resultados = tuple(_resultado(filas[cita][:13], i)
                           for i, cita in enumerate(citas, 1) if cita in filas)
        lote = ResultadoManuales(corpus=self.corpus, modo="textual_postgresql", resultados=list(resultados))
        return tuple((item, resuelta)
                     for item, resuelta in zip(resultados, self.resolver_citas(lote, equipo), strict=True)
                     if resuelta.estado == "verificada" and resuelta.aplica_a(item))

    def _leer_citas(self, equipo, citas):
        try:
            with self._lectura() as db:
                self._comprobar_corpus(db)
                self._acotar_sql(db)
                filas = db.execute(_CITAS_PERSISTIDAS, {
                    "corpus": self.corpus, "equipo": equipo, "max_texto": MAX_TEXTO,
                    "citas": citas,
                }).fetchall()
        except (psycopg.Error, ErrorConexionPostgres) as error:
            raise _error_postgres(error) from None
        self._restante()
        return {fila[5]: fila for fila in filas}

    def _resolver(self, resultado, fila, equipo, *, alcance=False, inspeccion=None):
        estado, sha, huella = "inexistente", None, None
        heredado = None
        if fila is not None:
            *datos, sha_persistido, integra, vigente, desde, coincide = fila
            original = _resultado(datos, resultado.posicion)
            if not integra or original.huella_contenido() != resultado.huella_contenido():
                estado = "inconsistente"
            else:
                sha, huella = sha_persistido, original.huella_contenido()
                if vigente is False or original.vigente is False:
                    estado = "obsoleta"
                elif not coincide or original.aplicabilidad.estado == "no_aplicable":
                    estado = "no_aplicable"
                elif self._fecha_corte is not None and desde is not None and desde > self._fecha_corte:
                    estado = "fuera_del_corte"
                elif original.vigente is not True or self._fecha_corte is not None and desde is None:
                    estado = "indeterminada"
                else:
                    if inspeccion is not None:
                        heredado = alcance_inspeccion_mbp(original, equipo, inspeccion)
                    elif alcance:
                        heredado = alcance_diagnostico(original, equipo)
                    estado = "verificada" if original.aplicabilidad.estado == "confirmada" or heredado else "indeterminada"
        return ResolucionCita(cita=resultado.cita, corpus=self.corpus, equipo=equipo, estado=estado,
                              sha_texto=sha, huella_contenido=huella, alcance_heredado=heredado,
                              inspeccion=inspeccion if heredado else None)

    def buscar(self, consulta: ConsultaManuales) -> ResultadoManuales:
        if consulta.modo == "textual":
            return self._buscar(consulta, base=False)
        return self._buscar_con_fallback(consulta, "operativo")

    def buscar_experimental(self, consulta: ConsultaManuales) -> ResultadoManuales:
        """Entrada explícita de evaluación. La tool usa buscar(), que exige ámbito operativo."""
        if consulta.modo == "textual":
            return self._buscar(consulta, base=False)
        return self._buscar_con_fallback(consulta, "prueba")

    def buscar_base(self, consulta: ConsultaManuales) -> ResultadoManuales:
        """Variante FTS sin filtros para el comparador fuera del runtime."""
        return self._buscar(consulta, base=True)

    def _buscar(self, consulta, *, base):
        for intento in range(2):
            try:
                with self._lectura() as db:
                    parametros = _parametros(consulta, self.corpus, self._comprobar_corpus(db), self._fecha_corte)
                    if base:
                        parametros["texto"] = consulta.consulta
                    self._acotar_sql(db)
                    filas = db.execute(_FTS_BASE if base else _FTS_OPERATIVA, parametros).fetchall()
                self._restante()
                resultados = [_resultado(fila, pos) for pos, fila in enumerate(filas, 1)]
                lote = ResultadoManuales(modo="textual_postgresql", corpus=self.corpus, resultados=resultados)
                self._restante()
                return lote
            except (psycopg.errors.SerializationFailure, psycopg.errors.DeadlockDetected):
                if intento == 1 or self._db_en_lote is not None:
                    raise ErrorTool("fuente_no_disponible", "PostgreSQL no pudo completar la lectura") from None
            except (psycopg.Error, ErrorConexionPostgres) as error:
                raise _error_postgres(error) from None

    def verificar_espacio_semantico(self, modelo: ModeloEmbedding) -> None:
        """Valida un espacio operativo sin generar embeddings."""
        self._verificar_espacio(modelo, "operativo")

    def _verificar_espacio(self, modelo, ambito):
        if modelo is None or modelo.ambito != ambito:
            raise _error_espacio(ambito)
        try:
            with self._lectura() as db:
                self._chunks_espacio(db, modelo, ambito)
            self._restante()
        except (psycopg.Error, ErrorConexionPostgres) as error:
            raise _error_postgres(error) from None

    def _chunks_espacio(self, db, modelo, ambito):
        self._acotar_sql(db)
        fila = db.execute(_ESPACIO, (self.corpus, modelo.identidad, ambito, modelo.dimensiones,
                                    Jsonb(modelo.model_dump(mode="json")))).fetchone()
        if fila is None:
            raise _error_espacio(ambito)
        return fila[0]

    def _buscar_con_fallback(self, consulta, ambito):
        try:
            return self._buscar_vectorial(consulta, ambito)
        except ErrorTool as error:
            if not consulta.fallback_textual or error.codigo not in (
                "espacio_no_disponible", "embedding_no_disponible", "tiempo_embedding_agotado",
            ):
                raise
            self._restante()
            return self._buscar(consulta, base=False).model_copy(update={"motivo_fallback": error.codigo})

    def _vector_consulta(self, db, modelo, ambito, texto):
        try:
            identidad = modelo.identidad
            compatible = self._proveedor.modelo.identidad == identidad
        except ErrorEmbedding:
            compatible = False
        if not compatible:
            raise ErrorTool("embedding_no_disponible", "El proveedor cambió de espacio vectorial")
        clave = (self.corpus, identidad, texto)
        vectores = self._vectores_en_lote
        if vectores is not None and clave in vectores:
            cantidad, vector = vectores[clave]
            return cantidad, vector, 0.0

        cantidad = self._chunks_espacio(db, modelo, ambito)
        self._restante()
        inicia_embedding = monotonic()
        try:
            (vector,) = generar_vectores(
                self._proveedor, modelo, [texto], para_consultas=True, presupuesto=PRESUPUESTO_CONSULTA,
                plazo=self._plazo,
            )
        except TiempoEmbeddingAgotado:
            raise ErrorTool("tiempo_embedding_agotado", "El proveedor de embeddings excedió el plazo") from None
        except ErrorEmbedding:
            raise ErrorTool("embedding_no_disponible", "El proveedor de embeddings no completó la consulta") from None
        embedding_ms = (monotonic() - inicia_embedding) * 1000
        serializado = json.dumps(vector)
        self._restante()
        if vectores is not None:
            vectores[clave] = (cantidad, serializado)
        return cantidad, serializado, embedding_ms

    def _buscar_vectorial(self, consulta, ambito):
        modelo = self._modelo
        if modelo is None or modelo.ambito != ambito:
            raise _error_espacio(ambito)
        inicio = monotonic()
        hibrida = consulta.modo == "hibrida"
        try:
            with self._lectura() as db:
                cantidad, vector, embedding_ms = self._vector_consulta(db, modelo, ambito, consulta.consulta)
                parametros = _parametros(consulta, self.corpus, cantidad, self._fecha_corte)
                parametros.update(espacio=modelo.identidad, vector=vector, dimensiones=modelo.dimensiones)
                if hibrida:
                    parametros["top_k"] = MAX_CANDIDATOS
                self._acotar_sql(db)
                vectoriales = db.execute(_COSENO, parametros).fetchall()
                if hibrida:
                    self._acotar_sql(db)
                    textuales = db.execute(_FTS_OPERATIVA, parametros).fetchall()
                    filas = _fusion_rrf(textuales, vectoriales)[:consulta.top_k]
                else:
                    filas = vectoriales
        except (psycopg.Error, ErrorConexionPostgres) as error:
            raise _error_postgres(error) from None
        self._restante()
        logger.debug("Recuperación vectorial | embedding_ms=%.3f postgres_ms=%.3f",
                     embedding_ms, (monotonic() - inicio) * 1000 - embedding_ms)
        lote = ResultadoManuales(
            modo="hibrida_rrf" if hibrida else "semantica_pgvector", corpus=self.corpus,
            resultados=[_resultado(fila, pos) for pos, fila in enumerate(filas, 1)],
        )
        self._restante()
        return lote


def _error_espacio(ambito):
    return ErrorTool("espacio_no_disponible", f"Se requiere un espacio {ambito}, completo y compatible")


def _fusion_rrf(textuales, vectoriales):
    filas = {}
    puntajes = {}
    for ranking in (textuales, vectoriales):
        vistos = set()
        for posicion, fila in enumerate(ranking, 1):
            cita = fila[5]  # ID del chunk en _FILAS.
            if cita not in vistos:
                vistos.add(cita)
                filas[cita] = fila
                puntajes[cita] = puntajes.get(cita, 0.0) + 1 / (K_RRF + posicion)
    orden = sorted(puntajes, key=lambda cita: (-puntajes[cita], cita))
    return [(*filas[cita][:-1], puntajes[cita]) for cita in orden]


def _error_postgres(error: Exception) -> ErrorTool:
    if isinstance(error, psycopg.errors.QueryCanceled):
        return ErrorTool("tiempo_agotado", "La consulta documental superó el plazo de PostgreSQL")
    if isinstance(error, (ErrorConexionPostgres, psycopg.OperationalError)):
        return ErrorTool("fuente_no_disponible", "PostgreSQL no está disponible para la consulta documental")
    return ErrorTool("error_retrieval", "PostgreSQL rechazó la consulta documental")


def _resultado(fila, posicion):
    doc, titulo_doc, tipo, seccion, titulo, cita, pagina, texto, truncado, vigente, revision, aplicable, puntaje = fila
    return ResultadoManual(
        documento=doc, titulo_documento=titulo_doc, tipo_documento=tipo, seccion=seccion, titulo=titulo,
        cita=cita, pagina=pagina, texto=texto, texto_truncado=truncado, vigente=vigente, revision=revision,
        aplicabilidad=Aplicabilidad.model_validate_json(json.dumps(aplicable)), puntaje=puntaje, posicion=posicion,
    )
