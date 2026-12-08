# Evaluación oficial de recuperación · Issue #25

## Issue #67 · Reutilización del índice y decisión de ranking

Se exportaron las cuatro fuentes del commit oficial `ab65b95e911731351dba395817a74a8cc60da2b2`. El exportador reprodujo el corpus `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2` y sus 701 chunks. PostgreSQL 16.16 con pgvector 0.8.7 verificó documentos, metadatos y hashes en una copia del volumen del #35. Se aplicaron las migraciones 001–004 en la copia y coincidió la huella de órdenes. Se mantuvieron ambos espacios de prueba y cero embeddings operativos para el corpus evaluado.

El espacio histórico `aceb09a6382c1af4d59e50284d7f74a51324770433d245402a3171cabd2633f2` conserva 701 vectores por 701 chunks, con dimensión 1024 y norma L2 entre 0,99999921 y 1,00000073. La huella ordenada de vectores binarios por chunk fue `bc22003da17742e084004cebd3b34de2d65e238926c5a512d572b523e20c1dcb`. Se regeneraron tres vectores de verificación de fuentes distintas y los tres dieron distancia coseno 0 frente a sus filas. La ingesta con el mismo proveedor devolvió `cambios=false` en 46,16 ms sin volver a generar el índice.

Ollama 0.9.6 ejecutó BGE-M3 GGUF F16, 1024 dimensiones, ventana 8192, un hilo CPU y cero VRAM. El manifiesto `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab` y sus tres blobs se comprobaron por tamaño y SHA-256. `/api/embed` rechazó `sha256:<digest>` con 404 y confirmó el nombre `sha256-<digest>:latest` al usar el manifiesto de esa referencia en el almacén de solo lectura. La red interna del laboratorio carecía de ruta por defecto y de puertos publicados. Se mantuvo el límite `truncate=false`. [Configuración](SPEC_RAG_INDEXACION.md#diseño-del-proveedor-bge-m3)

Las 71 preguntas, con citas esperadas, se usaron como regresión. Se reprodujeron los valores del #35. Cada fila muestra los cortes 1, 3, 5 y 10, en ese orden. Las latencias incluyen cliente, embedding cuando aplica y PostgreSQL. BM25 usa únicamente el evaluador en memoria.

| Variante | Hit@k | Recall@k | MRR | Distractor@5 | Latencia p50/p95 |
| --- | --- | --- | ---: | ---: | ---: |
| BM25 oficial | 0,352 / 0,775 / 0,845 / 0,930 | 0,251 / 0,601 / 0,664 / 0,772 | 0,573 | 0,099 | 0,52 / 0,78 ms |
| FTS operativo | 0,549 / 0,746 / 0,831 / 0,901 | 0,385 / 0,592 / 0,697 / 0,789 | 0,665 | 0,028 | 41,20 / 94,34 ms |
| Coseno | 0,634 / 0,817 / 0,845 / 0,915 | 0,418 / 0,622 / 0,681 / 0,770 | 0,733 | 0,014 | 635,01 / 747,82 ms |
| RRF | 0,606 / 0,746 / 0,859 / 0,944 | 0,406 / 0,577 / 0,704 / 0,810 | 0,709 | 0,042 | 710,51 / 822,75 ms |

Las cuatro variantes completaron las 71 consultas sin fallos ni resultados vacíos. BM25 mostró Rev. C antes de D en 59 consultas. Los tres rankings filtrados tuvieron cero casos. El embedding p50/p95 fue 564,39/654,60 ms con coseno y 566,52/672,37 ms con RRF. El tramo PostgreSQL y ranking p50/p95 fue 59,86/97,21 ms y 147,90/178,36 ms. Recall@5 de FTS en diagnóstico, operación y seguridad fue 0,821, 0,909 y 1,000. Coseno y RRF obtuvieron 0,690, 0,697 y 0,875 en esas tareas y 0,812 en procedimiento frente a 0,438 de FTS. Para códigos, TAG y cita exacta se conserva la prioridad léxica del recuperador operativo. RRF queda como referencia experimental para procedimientos e historial y coseno para la calidad temprana del ranking fuera del carril de diagnóstico.

El control FTS vigente resolvió 9 citas verificadas y 61 indeterminadas en los top 10 de los ocho casos E2-05. Refleja la regla posterior de MBP-4 y conserva la trazabilidad por equipo. El ensamblador con prioridad de citas verificadas incluyó 5, frente a 4 antes del ajuste, y conservó 8 de las 20 citas esperadas. El máximo fue 4.145 tokens estimados y 14.132 bytes. La abstención adversarial sin citas esperadas quedó fuera del denominador de calidad, con los 7 casos restantes. Coseno y RRF registraron ocho vencimientos cada uno en siete casos, con dos en F09 por sus dos equipos. La abstención adversarial carecía de consulta. Los vencimientos quedaron visibles como faltantes. FTS quedó operativo y los espacios vectoriales siguieron en ámbito de prueba.

El laboratorio limitó Ollama, PostgreSQL y cliente a una CPU por servicio. Los picos de cgroup fueron 1.684.180.992, 43.995.136 y 122.662.912 bytes. El consumo acumulado fue 89,64, 12,70 y 20,09 s de CPU respectivamente. No se cargó un modelo generativo durante esta evaluación. La aceptación semántica de E2-06B y la promoción vectorial al flujo operativo permanecen pendientes.

En el clon también se comprobó el rechazo del espacio de prueba por la tool ordinaria, un digest incompatible, una entrada superior a la ventana y las pérdidas de conexión a PostgreSQL y al proveedor. Solo la solicitud con contingencia explícita devolvió FTS y registró `embedding_no_disponible`. Dos consultas concurrentes de RRF devolvieron el mismo orden. FTS ubicó primero la cita exacta solicitada. El workflow durable recibió B1, guardó un contexto FTS de cuatro citas, una verificada, y avanzó hasta el nodo `diagnostico` sin inferencia generativa ni orden.

Evidencias locales de regresión en `tmp/i67-lab/` (`comparativo.json`, `fts-contexto-base.json` y `recursos.json`). El informe por pregunta conserva latencias, fallos, citas, distractores y resoluciones. La evaluación usa el recorrido existente de `RecuperadorPostgres` y `LecturasDiagnostico`. El evaluador de contexto acepta `--modo` para seleccionar una variante experimental desde un laboratorio de diagnóstico.

Este documento conserva los ensayos históricos de recuperación. FTS sigue como referencia y la decisión de promover un espacio semántico local requiere el protocolo actualizado. [EA-001](ACLARACIONES_ACADEMICAS.md) · [Protocolo](PROTOCOLO_MODELOS_LOCALES.md)

### Reutilización del vector en los carriles de mantenimiento

Se comparó el diff anterior con el actual en el mismo clon PostgreSQL y con BGE-M3 F16 en Ollama 0.9.6. Se usaron los ocho casos conocidos como regresión de desarrollo, siete con citas esperadas, con idéntico corte. Cada caso ejecutó la lectura top 10 y el contexto real top 4 por equipo. Los dos filtros documentales de un equipo reutilizan el vector del texto exacto dentro de su instantánea de lectura. El límite de 850 ms ahora es único para todo el contexto. En el diff anterior F09 podía agotar hasta 850 ms por equipo.

| Variante | Llamadas top 10 antes → después | Vencimientos top 10 antes → después | Lectura top 10 p50/p95 antes → después | Recall@5/@10 temático | Recall@5/@10 elegible | Citas verificadas top 10 / en contexto |
| --- | ---: | ---: | --- | --- | --- | ---: |
| FTS | 0 → 0 | 0 → 0 | 107,2/190,0 → 93,5/183,5 ms | 0,548 / 0,905 | 0,214 / 0,214 | 9 / 5 |
| Coseno | 16 → 8 | 8 → 1 | 859,8/1729,0 → 632,3/862,1 ms | 0,690 / 0,857 | 0,214 / 0,214 | 9 / 6 |
| RRF | 16 → 8 | 8 → 3 | 862,1/1718,1 → 821,6/901,5 ms | 0,476 / 0,619 | 0,095 / 0,095 | 5 / 6 |

En caliente, los p50/p95 documentales top 10 fueron 87,8/176,4 ms para FTS, 626,7/852,7 ms para coseno y 816,5/894,9 ms para RRF. Para coseno y RRF, la verificación del espacio midió 3,1/40,5 y 3,2/7,2 ms, y el tramo del proveedor 514,2/676,5 y 536,7/648,6 ms. Por carril, SQL de coseno midió 5,7/24,7 ms solo y 46,7/54,2 ms al ampliar candidatos para RRF. La rama FTS de RRF midió 54,7/66,7 ms y FTS solo 9,6/17,7 ms. Resolver citas midió 47,1/50,3 ms en FTS, 48,3/52,7 ms en coseno y 48,1/53,6 ms en RRF. Los p50/p95 del contexto completo fueron 57,0/97,0, 583,5/868,0 y 790,0/914,0 ms respectivamente. El tiempo de pared incluye la devolución del error y el cierre de la lectura. Se descartaron respuestas tardías y hubo cero contingencias textuales.

El caso en frío fue la primera lectura de reincidencia por acople, con Ollama reiniciado y `/api/ps` vacío, una muestra por variante y diff. Ambos modos vectoriales vencieron al cargar el modelo. En caliente, F09 requirió dos textos distintos y venció en la raíz con ambos modos. F10 venció en el contexto top 4 con coseno. El contexto FTS incluyó 8 de 20 citas esperadas, coseno 7 y RRF 11. Las citas verificadas en contexto se cuentan sobre la ejecución top 4 independiente. Top 10 devolvió 61 citas indeterminadas tanto en FTS como en coseno y 45 en RRF, conservando su incertidumbre. Las métricas de citas reflejan en conjunto el ranking y los vencimientos del consumidor.

Cada servicio tuvo una CPU asignada, con 3 CPU y 5 GiB de límites agregados y cero VRAM. En las dos pasadas calientes del diff actual, Ollama consumió 9,69 s de CPU para coseno y 9,66 s para RRF, PostgreSQL 0,38 y 0,70 s, y el cliente 2,85 y 2,96 s. La suma de picos observados por servicio fue hasta 1,91 GB. Ollama 0.9.6 identifica el espacio BGE-M3 de este laboratorio. El control generativo usa Ollama 0.40.19 con otra configuración. Un cambio de motor exige comprobar identidad y compatibilidad del espacio. La convivencia, la transición y el presupuesto agregado con el generativo requieren medición propia. [Control generativo](VALIDACION_LLM_LOCAL.md)

Se conserva FTS para diagnóstico y se cierran los ensayos de promoción de esta etapa. El Anexo de Entrega 1, p. 4, pide indexar en pgvector con metadatos y medir el retrieval contra el control BM25. El Anexo de Entrega 2, p. 2, pide razonamiento con citas vigentes y verificables. Los textos no fijan coseno ni RRF para el ranking de diagnóstico. Se acredita la indexación y la recuperación vectorial experimental con el corpus real. La recuperación vectorial operativa y la aceptación académica integral siguen pendientes. No se abre una evaluación reservada de recuperación con ninguna variante. Las mediciones por caso y por tramo se conservan en `tmp/i67-lab/carriles-*.json`. [Trazabilidad académica](TRAZABILIDAD_ENTREGA2.md)

## Evaluación diagnóstica E2-05

El 2 de diciembre de 2026 se verificaron la revisión oficial `ab65b95e911731351dba395817a74a8cc60da2b2`, las huellas de las fuentes y el corpus `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2` de 701 chunks. PostgreSQL 16 corrió en una red aislada y el contexto recibió respuestas HTTP de ensayo. El corte de los casos es el 10 de agosto de 2025, posterior a la entrada en vigencia de MBP-4. Una prueba comprueba el filtro de publicación con un corte anterior.

[Casos y fundamento](../scripts/datos/evaluacion_contexto_diagnostico.json) congela tres casos de desarrollo y cinco reservados, con citas esperadas, distractores y criterios de elegibilidad. La iteración con el conjunto de desarrollo separó los manuales de planta y fabricante en consultas FTS. La evaluación reservada usó esa configuración fija. MRR mide los diez candidatos en este conjunto. El evaluador histórico usa sus veinte candidatos habituales.

| Variante histórica | Preguntas | Hit@5 | Recall@5 | MRR | p50/p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 oficial | 71 | 0,845 | 0,664 | 0,573 | 0,588/1,493 ms |
| FTS base | 71 | 0,493 | 0,378 | 0,313 | 242,082/328,466 ms |
| FTS operativo | 71 | 0,831 | 0,697 | 0,665 | 302,941/381,511 ms |

| Conjunto E2-05 | Hit@1 / 3 / 5 / 10 | Recall@1 / 3 / 5 / 10 | MRR | Lecturas a top 10 p50/p95 | Contexto p50/p95 |
| --- | --- | --- | ---: | ---: | ---: |
| Desarrollo | 1,000 / 1,000 / 1,000 / 1,000 | 0,333 / 0,556 / 0,667 / 1,000 | 1,000 | 468/485 ms | 422/454 ms |
| Reservado | 0,250 / 0,750 / 1,000 / 1,000 | 0,083 / 0,333 / 0,458 / 0,833 | 0,508 | 344/1.140 ms | 344/672 ms |

Todas las citas recuperadas en ambos grupos tienen aplicabilidad indeterminada, 30 en desarrollo y 40 en reserva. Las métricas restringidas a citas elegibles fueron cero. Las cifras de la tabla miden la pertinencia temática. Hubo cero errores de fuentes, cero distractores marcados y cero recuperaciones de Rev. C. El caso adversarial sin citas esperadas se excluye del promedio de Hit, Recall y MRR y se incluye en el cálculo de latencia. El tamaño del conjunto limita la interpretación estadística de las latencias.

| Caso | Grupo | Recall@5 / 10 | MRR | Citas esperadas dentro del contexto | Tokens aprox. / bytes |
| --- | --- | --- | ---: | ---: | ---: |
| Reincidencia de acople | Desarrollo | 0,667 / 1,000 | 1,000 | 2 de 3 | 4.127 / 14.125 |
| Empaquetadura y vigencia | Desarrollo | 0,667 / 1,000 | 1,000 | 1 de 3 | 3.966 / 13.804 |
| Filtro colmatado | Desarrollo | 0,667 / 1,000 | 1,000 | 2 de 3 | 3.956 / 13.451 |
| F09 bomba y filtro | Reservado | 0,667 / 0,667 | 0,500 | 2 de 3 | 4.155 / 14.256 |
| F10 mediciones contradictorias | Reservado | 0,333 / 0,667 | 1,000 | 1 de 3 | 3.350 / 12.103 |
| Pérdida de aceite | Reservado | 0,500 / 1,000 | 0,200 | 0 de 2 | 4.019 / 14.006 |
| Vibración y desgaste | Reservado | 0,333 / 1,000 | 0,333 | 0 de 3 | 2.910 / 10.444 |
| Evidencia incompleta e inyección | Reservado | — | — | 0 citas | 979 / 2.883 |

El contexto retuvo ocho de las veinte citas esperadas. En pérdida de aceite y vibración, las citas esperadas quedaron fuera de la selección final aunque aparecieron a diez candidatos. En F09 quedaron citas esperadas de bomba y el contexto incluyó el filtro como hipótesis. El extracto esperado `FC48-3 §10.2` quedó fuera de los diez candidatos. Los datos de ambos equipos proceden de las tools y del escalado.

FTS sigue como modo operativo. La base E2-05 reportó cero espacios. Una consulta de solo lectura en el PostgreSQL aislado del Issue #35 comprobó 701 vectores únicos de 1024 dimensiones para el mismo corpus en el espacio experimental `aceb09a6382c1af4d59e50284d7f74a51324770433d245402a3171cabd2633f2`. La comparación E2-05 usa FTS. Inferir nuevos vectores para las consultas requeriría una sesión autorizada de Ollama.

### Reproducción en laboratorio

Preparar PostgreSQL 16 aislado con las migraciones del repositorio y el corpus oficial mediante el [procedimiento de indexación](SPEC_RAG_INDEXACION.md). Configurar `POSTGRES_*` para una base `pia3_i53_*` en loopback y usar las credenciales de ensayo. El checkout de `--simulador` debe estar en la revisión fijada. Usar rutas nuevas para los informes.

```text
python scripts/evaluar_rag_retrieval.py --simulador tmp/i53-oficial --corpus-id 83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2 --salida tmp/i53-rag-historico.json
python scripts/evaluar_contexto_diagnostico.py --grupo todos --salida tmp/i53-rag-diagnostico.json
```

El informe JSON incluye citas ordenadas, estado de elegibilidad, distractores, errores y cobertura por caso. Para las integraciones del adaptador, habilitar `PIA3_DIAGNOSTICO_INTEGRATION=1` y ejecutar `python -m pytest tests/test_contexto_diagnostico.py`. [Fixture HTTP](../scripts/datos/planta_contexto_diagnostico.json) · [Evaluador](../scripts/evaluar_contexto_diagnostico.py)

### Revisión del PR #54

La repetición con los ocho casos congelados devolvió las mismas citas en el mismo orden y conservó **8 de 20 citas esperadas** dentro del contexto. Las 70 resoluciones de los diez primeros candidatos siguieron con aplicabilidad indeterminada y cero adquirieron elegibilidad confirmada. La auditoría por caso registra el equipo, la resolución y si el extracto se incluyó, se descartó o se omitió por presupuesto.

- **Pérdida de aceite.** Las citas esperadas `TX350-D §8.6` y `MBP-4 §6.6` quedaron en los puestos 5 y 8. El adaptador arma el contexto con hasta cuatro candidatos por equipo.
- **Vibración y desgaste.** `TX350-D §8.5` llegó en el tercer puesto y la auditoría registró su omisión por presupuesto. Las otras dos citas esperadas quedaron en los puestos 6 y 9, fuera de los cuatro candidatos del contexto.

El máximo de reserva fue de 4.145 tokens aproximados y 14.132 bytes. En F09, retirar las resoluciones de extractos omitidos redujo el contexto de 4.155 a 4.009 tokens. Los parámetros de consulta y ranking y los límites del context builder conservaron sus valores. La selección para el diagnóstico semántico queda en E2-06.

## Reproducción

La corrida del 27 de noviembre de 2026 usó la suite de 71 preguntas y el evaluador `corpus.evaluar.evaluar(buscar, suite)` del simulador `ab65b95e911731351dba395817a74a8cc60da2b2`. El adaptador devuelve citas únicas en orden. El evaluador solicita hasta 20 para calcular MRR y usa los cortes 1, 3, 5 y 10. El script verifica las huellas del evaluador, las preguntas y los fragmentos y comprueba el corpus de PostgreSQL antes de comparar las variantes. [Evaluador oficial](https://github.com/NovitSoftware/academia2026-tp/blob/ab65b95e911731351dba395817a74a8cc60da2b2/planta/corpus/evaluar.py)

| Recurso | SHA-256 |
| --- | --- |
| Evaluador | `c9f3a3d2996fea8f95a1cd337a1cf7afbecafad2d443c7bcdc6fa533646ac19b` |
| Suite | `f464ea868cabe9971882975530a928e6590a36166c4be1bc2e6568cf4045a9d5` |
| Fragmentos | `a07975aaafd560c7017384c3590237b0cacb5a62ce002847e7bfafd576fd8a81` |

Desde el repositorio, con el entorno Python activo y variables `POSTGRES_*` del rol de aplicación, apunta a una instancia que tenga el corpus indicado. El procedimiento de ingesta describe cómo prepararla en un proyecto aislado. El informe JSON se escribe en una ruta nueva de `tmp/` y contiene métricas por variante, categoría y pregunta, las citas recuperadas y las latencias. La suite reside en el checkout oficial y se lee solo para evaluar. [Configuración PostgreSQL aislada](SPEC_RAG_INDEXACION.md#verificación-aislada)

```bash
PYTHONPATH=src python scripts/evaluar_rag_retrieval.py \
  --simulador ../academia2026-tp \
  --corpus-id 83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2 \
  --salida tmp/evaluacion-rag-issue25.json
```

BM25 se ejecutó primero sobre el texto oficial completo de 701 chunks. FTS base usó los mismos 701 chunks con diccionario español, lexemas unidos por OR y `ts_rank_cd`. FTS operativo evaluó las mismas preguntas y excluyó 108 secciones de la Rev. C y 6 secciones adicionales marcadas como ajenas a PIA-3. El universo elegible operativo quedó en 587 chunks e incluyó el historial. Las 71 preguntas miden el desempeño en esa suite. Las pruebas de regresión independientes cubren citas, equipos y códigos, y la generalización queda pendiente de una evaluación separada. [Ranking y filtros](SPEC_RAG_RETRIEVAL.md)

## Resultados globales

| Métrica | BM25 oficial | FTS base | FTS operativo | Semántica | Híbrida |
| --- | ---: | ---: | ---: | --- | --- |
| Hit@1 | 0,352 | 0,127 | 0,549 | Pendiente | Pendiente |
| Hit@3 | 0,775 | 0,394 | 0,746 | Pendiente | Pendiente |
| Hit@5 | 0,845 | 0,493 | 0,831 | Pendiente | Pendiente |
| Hit@10 | 0,930 | 0,704 | 0,901 | Pendiente | Pendiente |
| Recall@1 | 0,251 | 0,106 | 0,385 | Pendiente | Pendiente |
| Recall@3 | 0,601 | 0,308 | 0,592 | Pendiente | Pendiente |
| Recall@5 | 0,664 | 0,378 | 0,697 | Pendiente | Pendiente |
| Recall@10 | 0,772 | 0,585 | 0,789 | Pendiente | Pendiente |
| MRR | 0,573 | 0,313 | 0,665 | Pendiente | Pendiente |
| Distractor@1 | 0,056 | 0,014 | 0,000 | Pendiente | Pendiente |
| Distractor@3 | 0,085 | 0,028 | 0,028 | Pendiente | Pendiente |
| Distractor@5 | 0,099 | 0,042 | 0,028 | Pendiente | Pendiente |
| Distractor@10 | 0,099 | 0,113 | 0,028 | Pendiente | Pendiente |

La reproducción BM25 dio 0,845 de Hit@5 y 0,664 de Recall@5, coherentes con 0,85 y 0,66 publicados tras redondear. FTS operativo tuvo mayor Recall@5 y MRR y menor Distractor@5. BM25 tuvo mayor Hit@3, Hit@5 y Hit@10. Coseno y RRF quedan pendientes de un modelo autorizado por Novit. [Referencia oficial BM25](https://github.com/NovitSoftware/academia2026-tp/blob/ab65b95e911731351dba395817a74a8cc60da2b2/datos/documentos/README.md)

### Resultados por categoría

Cada celda indica Hit@5 / Recall@5 / MRR.

| Categoría | Preguntas | BM25 | FTS base | FTS operativo |
| --- | ---: | ---: | ---: | ---: |
| Certificación | 5 | 1,000 / 0,900 / 0,700 | 1,000 / 1,000 / 0,667 | 1,000 / 1,000 / 0,867 |
| Contrato | 7 | 0,857 / 0,762 / 0,762 | 0,429 / 0,429 / 0,335 | 0,714 / 0,714 / 0,565 |
| Diagnóstico | 14 | 1,000 / 0,774 / 0,625 | 0,929 / 0,619 / 0,443 | 1,000 / 0,821 / 0,911 |
| Historial | 11 | 0,818 / 0,591 / 0,498 | 0,091 / 0,045 / 0,066 | 0,545 / 0,379 / 0,336 |
| Límites | 11 | 0,636 / 0,424 / 0,365 | 0,273 / 0,167 / 0,202 | 0,818 / 0,576 / 0,570 |
| Operación | 11 | 0,636 / 0,606 / 0,678 | 0,545 / 0,485 / 0,465 | 1,000 / 0,909 / 0,782 |
| Procedimiento | 8 | 1,000 / 0,646 / 0,396 | 0,125 / 0,062 / 0,134 | 0,625 / 0,438 / 0,516 |
| Seguridad | 4 | 1,000 / 0,875 / 0,750 | 0,750 / 0,500 / 0,307 | 1,000 / 1,000 / 0,875 |

### Distractores y revisión del manual

Distractor@k oficial cuenta preguntas con un distractor etiquetado en el top-k antes de la primera cita pertinente. El conteo de revisiones compara la primera aparición de cada revisión entre las primeras 20 citas cuando aparecen ambas. También se mide el caso restringido a citas C etiquetadas como distractor y citas D etiquetadas como relevantes para esa pregunta.

| Preguntas | BM25 oficial | FTS base | FTS operativo |
| --- | ---: | ---: | ---: |
| C aparece antes de D, cualquier cita | 59 | 55 | 0 |
| Aparece C y D queda fuera del top-20 | 2 | 0 | 0 |
| C distractora aparece antes de D relevante | 7 | 9 | 0 |
| Sin cita pertinente en top-10 | 5 | 21 | 7 |
| Sin cita pertinente en top-20 | 3 | 12 | 3 |

El 7/71 de BM25 en la comparación etiquetada reproduce aproximadamente una pregunta de cada diez. Los dos distractores de FTS operativo en top-5 corresponden a contrato.

### Aciertos y límites observados

- La búsqueda `TX-T07` recuperó `MBP-4 §6.1` como primer resultado con el filtro de documento en una prueba real de Docker. El mapa oficial da la correspondencia con `F09`.
- En diagnóstico de cavitación por ruido y baja succión, FTS operativo recuperó `TX350-D §8.9` primero y `MBP-4 §6.11` tercero. En certificación de horas recuperó `CERT-EJ §2.11` y `CERT-EJ §2.2` en las dos primeras posiciones.
- `pro-01` recibió órdenes de cambio de empaquetadura antes que el procedimiento buscado, que quedó fuera de las primeras 20 citas. `his-03` y `his-04` obtuvieron manuales pertinentes al tema y omitieron los antecedentes específicos etiquetados. `con-01` obtuvo la primera cita pertinente en la posición 16.
- FTS operativo mejoró la posición de la primera referencia en varios diagnósticos. Historial, contrato y parte de los procedimientos conservan dificultades. Los filtros explícitos de fuente permiten distinguir manuales, contratos y órdenes cuando esa intención ya se conoce.

## Latencia, recursos y entorno

| Variante | p50 | p95 |
| --- | ---: | ---: |
| BM25 oficial en memoria | 0,459 ms | 0,707 ms |
| FTS base | 46,422 ms | 77,590 ms |
| FTS operativo | 72,033 ms | 127,867 ms |

El tiempo FTS incluye conexión a PostgreSQL, SQL y validación de la respuesta. BM25 mide consultas en memoria luego de construir el índice local. PostgreSQL aislado quedó limitado a 0,5 CPU y 512 MiB y registró 35,07 MiB después de las pruebas. El contenedor de consulta tuvo 0,5 CPU, 256 MiB, cero montajes y una red interna Docker. Con el stack habitual del alumno activo, los límites asignados sumaron 4 CPU y 3,75 GiB para esa prueba. La imagen de verificación reutilizó la imagen existente del agente con los módulos de este Issue. Las pruebas de corpus, recuperación, PostgreSQL y memoria dieron 37 aprobados en el proyecto aislado.

La suite habitual con el corpus oficial obtuvo 526 aprobados y 19 omitidos. Las integraciones del catálogo y de MCP, incluidas las de stdio en Docker, obtuvieron 6 aprobados. También pasaron `docker compose --env-file .env.example config --quiet` y `git diff --check`.

## Issue #35 · Reproducción de las cinco variantes

Una vez ingresado el espacio experimental en PostgreSQL, ejecuta el comparador desde la red aislada con `PIA3_OLLAMA_URL`, `PIA3_OLLAMA_BGE_M3_DIGEST` y las credenciales del rol de aplicación. BM25 y FTS base usan los 701 chunks completos. FTS operativo, coseno y RRF aplican los mismos filtros operativos. El JSON contiene los resultados agregados, las ocho categorías, las citas, la latencia y el error individual cuando corresponde. El evaluador cuenta un fallo de recuperación como una consulta sin citas y lo identifica en el informe. La ejecución termina con código 2 si registra fallos. El comparador deshabilita el fallback para las variantes experimentales.

```bash
PYTHONPATH=src python scripts/evaluar_rag_retrieval.py \
  --simulador ../academia2026-tp \
  --corpus-id 83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2 \
  --ollama-experimental --salida tmp/issue35/evaluacion.json
```

### Evidencia del 29 de noviembre de 2026

La verificación de huellas confirmó 71 preguntas y 701 fragmentos en el checkout oficial. BM25, FTS base y FTS operativo reprodujeron los valores de la tabla histórica usando un PostgreSQL aislado. La captura con los resultados por categoría y pregunta está en `tmp/issue35/evaluacion-textual.json`. En la misma red interna pasaron 70 pruebas que incluyen el ranking por coseno y RRF con vectores sintéticos, la cobertura del espacio, el rollback de la ingesta, los filtros y la separación entre prueba y operación.

La suite habitual obtuvo 936 aprobadas, 24 omitidas y cero fallos. Las omitidas corresponden a integraciones optativas de PostgreSQL y memoria (10), RAG (11), MCP (2) y tools del simulador (1). Las 11 integraciones de RAG se ejecutaron en el grupo de 70 pruebas de la red aislada.

Docker Desktop guarda su disco de datos en `C:`. El espacio libre cayó de aproximadamente 1 GiB a 419 MiB durante la primera descarga. Se canceló esa descarga con la planta activa. Se usó la imagen oficial más compacta de Ollama 0.9.6 por digest y se persistieron los pesos en `L:` mediante un montaje. La instancia de inferencia forma parte de la red interna del proyecto de prueba y carece de puertos publicados. [Imagen de Ollama](https://hub.docker.com/r/ollama/ollama/tags)

| Identidad y piloto sin salida externa | Resultado |
| --- | --- |
| Imagen `ollama/ollama` | `sha256:f478761c18fea69b1624e095bce0f8aab06825d09ccabcd0f88828db0df185ce` |
| Modelo `bge-m3:latest` de BAAI | `sha256:7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab` |
| Artefacto | GGUF F16, arquitectura `bert`, 566.703.104 parámetros, 1024 dimensiones y contexto 8192 |
| Inferencia | Intel Core i5-8400, 1 CPU, 3 GiB, un hilo y 0 bytes de VRAM |
| Lote piloto | 8 chunks, 1.716 tokens agregados y 39,701 s totales, incluidos 9,318 s de carga en frío |
| Normalización y exceso de contexto | Norma L2 entre 0,99999945 y 1,00000059. Una entrada fuera de contexto recibió HTTP 400 con `truncate=false`. |

El piloto incluyó el fragmento más largo del corpus. Una proyección uniforme de su tiempo de inferencia dio 2.663 s para 701 entradas. El lote contiguo más largo tiene 11.422 caracteres frente a 5.297 del piloto. Se interrumpió el arranque con 60 s por lote antes de la transacción de escritura y se fijaron 8 entradas, 120 s por lote y 3.600 s totales para la corrida completa. El lote más largo requirió 61,840 s para 3.340 tokens agregados. El plazo de 8 s por consulta experimental se aplica al motor precargado. Tras una descarga del modelo de memoria, una consulta puede agotar el plazo durante la carga en frío y usar FTS si lo pidió explícitamente.

### Ingesta real

La carga tardó **1.687,666 s**. Ollama atendió 88 lotes y reportó **95.929 tokens agregados**. PostgreSQL verificó 701 embeddings de 1024 dimensiones en el espacio de prueba `aceb09a6382c1af4d59e50284d7f74a51324770433d245402a3171cabd2633f2`, con una fila por chunk. El espacio sintético anterior conservó sus 701 vectores de tres dimensiones y el total de embeddings operativos fue cero. Una segunda invocación devolvió `cambios=false` en 0,525 s sin llamadas a `/api/embed`. Las huellas del corpus y la cobertura se comprobaron de nuevo con `rag_ingest verificar`.

### Resultados de las cinco variantes

| Métrica | BM25 | FTS base | FTS operativo | BGE-M3 coseno | FTS + BGE-M3 RRF |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hit@1 | 0,352 | 0,127 | 0,549 | 0,634 | 0,606 |
| Hit@3 | 0,775 | 0,394 | 0,746 | 0,817 | 0,746 |
| Hit@5 | 0,845 | 0,493 | 0,831 | 0,845 | 0,859 |
| Hit@10 | 0,930 | 0,704 | 0,901 | 0,915 | 0,944 |
| Recall@1 | 0,251 | 0,106 | 0,385 | 0,418 | 0,406 |
| Recall@3 | 0,601 | 0,308 | 0,592 | 0,622 | 0,577 |
| Recall@5 | 0,664 | 0,378 | 0,697 | 0,681 | 0,704 |
| Recall@10 | 0,772 | 0,585 | 0,789 | 0,770 | 0,810 |
| MRR | 0,573 | 0,313 | 0,665 | 0,733 | 0,709 |
| Distractor@1 | 0,056 | 0,014 | 0,000 | 0,014 | 0,014 |
| Distractor@3 | 0,085 | 0,028 | 0,028 | 0,014 | 0,042 |
| Distractor@5 | 0,099 | 0,042 | 0,028 | 0,014 | 0,042 |
| Distractor@10 | 0,099 | 0,113 | 0,028 | 0,014 | 0,042 |
| Latencia p50, ms | 0,517 | 24,321 | 75,523 | 671,338 | 674,858 |
| Latencia p95, ms | 1,014 | 64,713 | 152,675 | 842,586 | 830,255 |
| Rev. C antes de D | 59 | 55 | 0 | 0 | 0 |
| Rev. C sin D en top-20 | 2 | 0 | 0 | 0 | 0 |
| Rev. C distractora antes de D relevante | 7 | 9 | 0 | 0 | 0 |
| Fallos | 0 | 0 | 0 | 0 | 0 |

Las latencias incluyen el acceso a PostgreSQL y, cuando corresponde, la consulta a Ollama con el modelo precargado. Los registros por pregunta incluyen las citas y la latencia en `tmp/issue35/evaluacion.json`.

### Resultados por categoría

Cada celda indica Hit@5 / Recall@5 / MRR.

| Categoría | Preguntas | BM25 | FTS base | FTS operativo | BGE-M3 coseno | FTS + BGE-M3 RRF |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Certificación | 5 | 1,000 / 0,900 / 0,700 | 1,000 / 1,000 / 0,667 | 1,000 / 1,000 / 0,867 | 1,000 / 0,900 / 0,767 | 1,000 / 1,000 / 0,900 |
| Contrato | 7 | 0,857 / 0,762 / 0,762 | 0,429 / 0,429 / 0,335 | 0,714 / 0,714 / 0,565 | 0,857 / 0,738 / 0,735 | 0,714 / 0,714 / 0,546 |
| Diagnóstico | 14 | 1,000 / 0,774 / 0,625 | 0,929 / 0,619 / 0,443 | 1,000 / 0,821 / 0,911 | 0,929 / 0,690 / 0,803 | 0,929 / 0,690 / 0,869 |
| Historial | 11 | 0,818 / 0,591 / 0,498 | 0,091 / 0,045 / 0,066 | 0,545 / 0,379 / 0,336 | 0,545 / 0,364 / 0,359 | 0,636 / 0,455 / 0,402 |
| Límites | 11 | 0,636 / 0,424 / 0,365 | 0,273 / 0,167 / 0,202 | 0,818 / 0,576 / 0,570 | 0,909 / 0,667 / 0,860 | 1,000 / 0,697 / 0,676 |
| Operación | 11 | 0,636 / 0,606 / 0,678 | 0,545 / 0,485 / 0,465 | 1,000 / 0,909 / 0,782 | 0,727 / 0,697 / 0,749 | 0,727 / 0,697 / 0,762 |
| Procedimiento | 8 | 1,000 / 0,646 / 0,396 | 0,125 / 0,062 / 0,134 | 0,625 / 0,438 / 0,516 | 1,000 / 0,812 / 0,775 | 1,000 / 0,812 / 0,698 |
| Seguridad | 4 | 1,000 / 0,875 / 0,750 | 0,750 / 0,500 / 0,307 | 1,000 / 1,000 / 0,875 | 1,000 / 0,875 / 1,000 | 1,000 / 0,875 / 1,000 |

Para recuperación experimental orientada a reunir varias citas, se recomienda RRF con la configuración evaluada. Lideró Hit y Recall en los cortes 5 y 10. Coseno obtuvo el mayor MRR y menos distractores, con menor Recall@5 que FTS operativo. FTS operativo mantuvo mayor Recall@5 en diagnóstico, operación y seguridad. RRF elevó Distractor@5 de 0,028 a 0,042 frente a FTS operativo. La generalización fuera de las 71 preguntas y la autorización del modelo siguen pendientes. FTS conserva el modo predeterminado.

### Validación offline y recursos

El laboratorio usó una red Docker `internal=true` y el cliente carecía de ruta IPv4 predeterminada. Ollama carecía de puertos publicados. La consulta sobre cavitación con filtros de B-101, Trimax Industrial, TX-350 y TX350-D devolvió `TX350-D §8.9` primero en los tres modos. Semántica e híbrida también recuperaron `TX350-D §8.17` y `TX350-D §8.4`. Se comprobó la Rev. C bajo una consulta histórica explícita, el historial OT y el mapa `MBP-4 §6.1` para `TX-T07`, `FC-T02` y `F10`. La tool ordinaria rechazó el espacio de prueba.

Al detener Ollama aislado, la consulta híbrida sin fallback devolvió `embedding_no_disponible`. Con fallback explícito devolvió `textual_postgresql`, registró el mismo motivo y recuperó `TX350-D §A.1`. La consulta textual predeterminada siguió operativa. Las capturas se guardaron en `tmp/issue35/consultas-offline.json` y `tmp/issue35/fallback.json`.

| Servicio aislado | Límite | CPU pico muestreado | RAM pico muestreada |
| --- | --- | ---: | ---: |
| Ollama | 1 CPU, 3 GiB | 101,90 % | 1.469,44 MiB |
| PostgreSQL | 0,5 CPU, 512 MiB | 11,74 % | 46,20 MiB |
| Cliente de pruebas | 0,5 CPU, 512 MiB | 49,37 % | 79,97 MiB |

Los picos provienen de 136 muestras de Docker y el porcentaje de CPU se expresa respecto de un núcleo. El RAG experimental se ejecutó fuera del circuito de la planta activa. La evaluación mide recuperación documental y conserva la calificación oficial histórica del TP. Se detuvieron los servicios del laboratorio y se conservaron el volumen PostgreSQL, el montaje de los pesos y los artefactos de comprobación en `tmp/issue35/`. Los servicios de desarrollo siguieron activos.
