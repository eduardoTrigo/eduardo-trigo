# Recuperación documental y buscar_manuales

El Issue #25 agrega un recuperador léxico de solo lectura y la octava tool de `CatalogoToolsPlanta`. Cada consulta apunta al SHA-256 de un corpus ingresado. La tool obtiene la configuración PostgreSQL cuando se invoca. Los consumidores también pueden inyectar un `BuscadorDocumental` por el constructor. MCP publica `consultar_equipos` y `consultar_stock` mediante su allowlist. [Issue #25](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/25)

## Lectura diagnóstica E2-05

El adaptador fija el corpus de 701 chunks y su revisión histórica. Construye consultas FTS con términos técnicos, variables oficiales y antecedentes delimitados al corte. El TAG y la vigencia actúan como filtros. Se consulta el manual de planta y el del fabricante en carriles separados. Fabricante y modelo se aplican cuando coinciden con la identidad oficial del equipo. Se restringen las revisiones por su fecha de vigencia en el reloj de planta. Los contratos siguen disponibles en la tool original y los antecedentes del incidente se obtienen como órdenes estructuradas.

`RecuperadorPostgres.resolver_citas` resuelve IDs exactos y compara el documento, la sección, revisión, aplicabilidad, equipo, vigencia y texto recuperado con lo persistido. Comprueba el hash de texto de PostgreSQL y calcula una huella del resultado que vincula su contenido con la resolución. Las citas indeterminadas conservan extracto y condición de incertidumbre. Las citas inexistentes, obsoletas, ajenas o inconsistentes quedan fuera de los extractos. La existencia acredita procedencia. La evaluación semántica de conclusiones corresponde a E2-06. [Código](../src/sistema/rag_retrieval.py) · [Evaluación](EVALUACION_RAG.md#evaluación-diagnóstica-e2-05)

En el corpus oficial fijado, `resolver_citas` puede registrar `alcance_heredado` para apartados 6.3 a 6.11 de MBP-4. Resuelve el ancla `MBP-4 §1.1` en la misma lectura, valida su revisión, vigencia y huella y coteja la declaración de alcance PIA-3. Cada apartado debe tener una única fila de equipos compatible con el TAG y un texto íntegro. Referencias a otras plantas o modelos y una exclusión explícita de aplicabilidad en el título o texto bloquean la herencia. La regla de lectura versiona el fundamento con el código. Conserva el mismo corpus, hashes de origen, índice, ranking y embeddings. Los filtros de búsqueda por aplicabilidad siguen consultando los metadatos almacenados. [Regla de alcance](../src/sistema/rag_corpus.py) · [Corpus oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/datos/documentos/README.md)

## Consulta, ranking y citas

PostgreSQL 16 ejecuta Full Text Search con el diccionario `spanish` y el `tsvector` de `rag.chunk` que soporta el GIN existente. La consulta se normaliza a NFC. PostgreSQL convierte el texto en lexemas y construye una unión OR a partir de esos lexemas escapados. El comparador FTS base puntúa con `ts_rank_cd(..., 32)` sobre los 701 chunks completos. BM25 oficial es otra variante léxica ejecutada por el evaluador Novit. Utiliza su tokenización, IDF y saturación por frecuencia y longitud. [PostgreSQL 16 y búsqueda de texto](https://www.postgresql.org/docs/16/textsearch-controls.html) · [Evaluación reproducible](EVALUACION_RAG.md)

La variante operativa combina cobertura de términos ponderada por frecuencia documental, coincidencia en títulos y `ts_rank_cd`. Agrega variantes sin tildes y un mapa acotado de abreviaturas técnicas, como `empaq` y `ΔP`. Prioriza citas exactas, IDs de órdenes, documentos, TAG y códigos que aparecen como unidades completas. Las correspondencias de fabricante y F01–F10 se leen de los metadatos persistidos de MBP-4 §6.1. Una consulta por `TX-T07` puede recuperar esa tabla y secciones vinculadas con `F09`. La recuperación conserva el texto y la cita publicados. [Corpus oficial](https://github.com/NovitSoftware/academia2026-tp/tree/ab65b95e911731351dba395817a74a8cc60da2b2/datos/documentos)

El ranking se ordena por puntaje descendente y por cita con colación `C` en empates. El filtro opera antes del recorte. Se conservan hasta 100 candidatos ordenados para recuperar los datos de salida, con un máximo de 20 resultados. La clave `(corpus_id, id)` de `rag.chunk` y el ID oficial usado como cita garantizan unicidad.

## Contrato de la tool

`consulta` admite de 1 a 400 caracteres con letras o números. `top_k` admite enteros de 1 a 20 y vale 5 por defecto. `modo` admite `textual`, `semantica` o `hibrida`. El modo predeterminado es `textual`. El argumento booleano `fallback_textual` vale `false` por defecto. Los argumentos y filtros usan Pydantic estricto y rechazan campos extra. Los filtros activos se combinan con AND.

| Filtro | Comportamiento |
| --- | --- |
| `equipo` | TAG documental o de orden histórica. Incluye manuales de operadora y contratos de alcance general que carecen de TAG declarados. |
| `fabricante`, `modelo` | Fabricante documental sin distinción de mayúsculas y modelo de aplicación por código. |
| `tipo_documento`, `documento` | `manual_fabricante`, `manual_operadora`, `contrato` o `historial`. Admite ID exacto de documento. |
| `vigencia` | `operativa` incluye revisiones vigentes y órdenes. `vigente` incluye solo documentos vigentes. `obsoleta` recupera revisiones reemplazadas. `todas` permite ambas revisiones y el historial. |
| `aplicabilidad` | Permite exigir `confirmada` o `indeterminada`. Con cualquier filtro de vigencia se descartan secciones documentadas como `no_aplicable` a PIA-3. |

El historial devuelve la cita `historial OT-…`, el tipo `historial` y valores nulos en página, sección, revisión y vigencia. Las menciones comparativas conservan su aplicabilidad declarada. Las celdas indeterminadas mantienen esa marca y no adquieren confirmación por mencionar un equipo.

La salida contiene `modo`, `corpus` y `resultados`. El modo efectivo puede ser `textual_postgresql`, `semantica_pgvector` o `hibrida_rrf`. Si se usa fallback, también incluye `motivo_fallback`. Cada resultado contiene documento, tipo y título, sección, cita, página, texto, revisión, vigencia, aplicabilidad con evidencia cuando existe, puntaje y posición. Se devuelven hasta 3.000 caracteres de texto por resultado y `texto_truncado` indica el recorte. Una búsqueda válida sin coincidencias devuelve una lista vacía. Los límites operativos se consultan en `consultar_equipos`. Las cantidades de referencia se consultan en `consultar_stock`.

## Operación y fallos

Configura `PIA3_RAG_CORPUS_ID` con el SHA-256 devuelto por la ingesta en el entorno que invoca la tool. Usa las credenciales PostgreSQL del rol de aplicación. En el servicio Compose actualizado, una consulta puntual puede indicar la identidad con `exec -e`.

```bash
docker compose exec -T \
  -e PIA3_RAG_CORPUS_ID=83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2 \
  agente-planta python -c \
  'import json; from sistema.plant_tools import CatalogoToolsPlanta; print(json.dumps(CatalogoToolsPlanta().ejecutar("buscar_manuales", {"consulta": "TX-T07", "top_k": 1, "filtros": {"documento": "MBP-4"}}), ensure_ascii=False))'
```

La consulta abre una conexión mediante `ConfiguracionPostgres` y `conectar_postgres`. PostgreSQL ejecuta una transacción `REPEATABLE READ READ ONLY` con `statement_timeout` de 2,5 s y parámetros enlazados. Un error de serialización o interbloqueo admite un reintento. Para un timeout de sentencia, una conexión inaccesible o un error SQL permanente, la consulta termina con un error controlado. [Transacciones de solo lectura en PostgreSQL 16](https://www.postgresql.org/docs/16/sql-set-transaction.html)

| Código | Causa |
| --- | --- |
| `argumentos_invalidos` | Entrada incompatible con el esquema. |
| `configuracion_invalida` | Identidad de corpus o configuración PostgreSQL inválida. |
| `corpus_no_disponible` | Corpus seleccionado ausente de PostgreSQL. |
| `fuente_no_disponible` | Conexión fallida o error transitorio agotado. |
| `tiempo_agotado` | PostgreSQL canceló la sentencia por plazo. |
| `error_retrieval` | PostgreSQL rechazó la consulta. |
| `espacio_no_disponible` | Espacio ausente, incompleto, incompatible o con ámbito distinto del requerido. |
| `embedding_no_disponible` | El proveedor de embeddings falló o devolvió datos inválidos. |
| `tiempo_embedding_agotado` | El proveedor superó el plazo de 8 s para una consulta. |

## Estado semántico

FTS, coseno y RRF aplican el mismo corte temporal y los filtros de consulta antes de recortar. El plazo absoluto del consumidor limita la verificación de espacio, el lote de embeddings, el ranking SQL y cualquier contingencia textual. Una respuesta posterior al plazo se descarta. El evaluador puede seleccionar recuperación experimental en el adaptador de mantenimiento mediante la misma tool y el mismo recuperador. El ámbito de prueba queda fuera del recorrido operativo ordinario.

Para promover una variante se exige cero admisiones prohibidas, cero fallos y consultas dentro del presupuesto del consumidor. Se comparan Recall@5 y MRR temáticos, citas elegibles incluidas y distractores frente a FTS con los mismos corpus, filtros y cortes. Una pérdida en diagnóstico, códigos técnicos o cita exacta conserva FTS para esa tarea. Las pruebas históricas se usan como regresión y la generalización requiere una evaluación separada.

El Issue #35 incorpora búsqueda vectorial exacta por coseno en pgvector y recuperación híbrida por Reciprocal Rank Fusion. Se verifica la identidad, configuración, dimensión, ámbito y cobertura del espacio más el corpus antes de consultar. Las dos ramas del ranking comparten los filtros de metadatos previos al recorte. Las citas y el texto provienen de las filas originales. Se conserva la selección explícita de revisiones históricas dentro de los filtros actuales.

Dentro de un lote de lectura, las consultas con el mismo texto de embeddings pueden reutilizar el vector validado y la comprobación de su espacio en la misma instantánea de PostgreSQL. La clave incluye el corpus, la identidad del espacio (modelo, revisión, configuración, dimensión y ámbito) y el texto exacto. El proveedor debe conservar esa identidad. Cada carril vuelve a ejecutar su ranking con sus propios filtros y `top_k`. La reutilización caduca al cerrar el lote y solo guarda vectores válidos recibidos a tiempo.

RRF suma `1 / (60 + posición)` por rama y considera hasta 100 candidatos de cada una, con posiciones desde 1. Fusiona por ID de chunk, desempata por ID y aplica el `top_k` al final. La rama FTS conserva los códigos y referencias técnicas. Una rama sin coincidencias aporta cero a la fusión.

`buscar_manuales` conserva FTS como modo predeterminado. El recuperador permite invocar coseno y RRF con un espacio de prueba mediante una selección explícita para evaluación. El consumidor ordinario exige un espacio operativo al solicitar esas variantes. La degradación textual es optativa y devuelve el modo realmente usado. La evaluación ejecuta cada variante sin degradación y conserva los fallos por pregunta. BGE-M3 sigue pendiente de autorización oficial. [Mini spec de la ingesta](SPEC_RAG_INDEXACION.md) · [Resultados de evaluación](EVALUACION_RAG.md)

```python
import os

from sistema.postgres import ConfiguracionPostgres
from sistema.rag_ollama import EmbeddingOllama
from sistema.rag_retrieval import ConsultaManuales, FiltrosManuales, RecuperadorPostgres

buscador = RecuperadorPostgres(
    ConfiguracionPostgres.desde_entorno(),
    os.environ["PIA3_RAG_CORPUS_ID"],
    proveedor=EmbeddingOllama.desde_entorno(),
)
consulta = ConsultaManuales(
    consulta="¿Cómo diagnosticar cavitación por baja succión?",
    modo="hibrida",
    filtros=FiltrosManuales(equipo="B-101", documento="TX350-D"),
)
resultado = buscador.buscar_experimental(consulta)
print(resultado.modo, [fila.cita for fila in resultado.resultados])
```
