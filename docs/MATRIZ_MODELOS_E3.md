# E3-R01 — Matriz de capacidades de modelos locales

Issue #99. Consolidacion documental del 10/12/2026.
Base: 5714985, con Entrega 2 versionada y PR #98 integrado.

## 1. Alcance y restricciones

El Anexo E3 exige comparar siete tareas mediante datasets,
acierto, latencia, costo y memoria. EA-001 establece inferencia
exclusivamente local. Se conserva el limite agregado de planta:
4 CPU, 8 GB y sin GPU.

Esta matriz consolida resultados historicos versionados.
No representa una nueva corrida integral ni un benchmark nuevo.

ND significa no disponible en la evidencia revisada.
Los tiempos aislados no equivalen a latencia extremo a extremo.
El costo de API de inferencia local es cero; energia,
amortizacion y mantenimiento no se consideran gratuitos.

## 2. Identidad y seleccion

| Componente | Identidad y configuracion | Decision |
|---|---|---|
| STT | faster-whisper 1.2.1, Whisper small, CPU INT8, small-536b066, espanol | Operativo |
| STT alternativo | Whisper base INT8 | Alternativa evaluada, no seleccionada |
| LLM principal | Qwen3.5 2B Q8_0, Ollama 0.40.19, llamacpp, CPU, contexto 4096, temperatura 0 | Perfil historico-compacto |
| LLM alternativo | Qwen3.5 2B Q4_K_M | Evaluado, no promovido |
| LLM alternativo | Qwen3.5 4B Q4_K_M | Evaluado, no promovido |
| Embeddings | BGE-M3 F16, 1024 dimensiones, Ollama 0.9.6 historico | Indice experimental |
| Recuperacion operativa | PostgreSQL 16.16, pgvector 0.8.7, FTS | Seleccionada |
| Vision | Qwen3.5 2B Q4_K_M y Q8_0 | No acreditada, deshabilitada |

Digest Qwen Q8_0:

`0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a`

Digest Qwen 2B Q4_K_M:

`1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7`

Digest Qwen 4B Q4_K_M:

`d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`

Digest BGE-M3:

`7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`

## 3. Matriz por tarea

Los resultados corresponden a muestras y revisiones historicas
diferentes. No deben compararse como una unica prueba simultanea.

| Tarea | Dataset o muestra | Calidad observada | Latencia | Memoria observada | Costo API | Estado |
|---|---|---|---|---|---|---|
| Transcripcion | #39, 22 audios reservados | 9/15 lecturas exactas con small D; WER/CER ND | STT p50 4,905 s; p95 5,837 s | RSS max. 816,9 MiB | 0 | Operativa |
| Extraccion del parte | #31, 13 notas y 22 filas; #37, cuatro transcripciones de referencia | #31: 20/22 valores y 21/22 unidades correctos en replay STT; #37: 4/4 filas por via determinista | #37 determinista p50 0,041 s; p95 0,045 s, sin STT | ND por tarea | 0 | Parcial |
| Interpretacion de respuestas | #39, WAV de aclaracion de tablet; #31 dialogos virtuales | Aclaracion "Era la tres" recuperada; 9 confirmaciones virtuales en replay de 13 notas | 4,043 s de STT en un WAV de 2,715 s | ND por tarea | 0 | Parcial |
| Alertas | #39, 7 positivos y 15 controles; fuga-sin-enlace | 7/7 positivos, 0/15 falsas alertas; B2 10/10 en escenario dirigido | S1 real 8,1058 s extremo a extremo | Pico de agente 864,2 MiB | 0 | Acreditada en alcance historico |
| Analisis | E2-06: 11 casos congelados; #65 y #94, ensayos dirigidos | 0/11 diagnosticos estructurados en benchmark antiguo; inspecciones I-VIB e I-VAL posteriores verificadas | E2-06 p95 60,017 s por timeout; I-VIB #65 12,893 s | E2-06: muestra 3,152 GiB | 0 | Parcial |
| Vision | #69, controles C01/C02 de acople | Ninguna observacion valida a plazo | Timeout operativo 15 s; Q4 45,212 s con JSON truncado; Q8 timeout 59,990 s | Q8: pico motor 3.135.332.352 B | 0 en ensayos | No acreditada |
| Cierre | E2-R04, WAV dirigido y NotaCierre real; #90 | Extraccion parcial; G1 y G2 historicos; certificacion G3 pendiente | STT con carga 12,501 s; extraccion Qwen 48,190 y 50,707 s en ensayos | ND por tarea | 0 | Parcial |
| Recuperacion documental | #67, 71 preguntas con citas esperadas | FTS Recall@5 0,697; MRR 0,665 | FTS p50 41,20 ms; p95 94,34 ms | PostgreSQL #67: pico cgroup 43.995.136 B, laboratorio | 0 | Operativa FTS |

La memoria del agente y la de PostgreSQL corresponden a
procesos o servicios completos de sus respectivos ensayos,
no al consumo incremental atribuible a una sola tarea.

## 4. Comparacion STT

Corpus reservado #39: 22 audios, siete positivos de seguridad
y quince controles. CPU INT8, 2 CPU, 2 GiB, sin red.

| Variante | Positivos | Falsas alertas | Lecturas exactas | STT p50/p95 (s) | RSS max. MiB |
|---|---:|---:|---:|---|---:|
| Base A | 5/7 | 1/15 | 7/15 | 1,604 / 1,752 | 383,6 |
| Base D | 6/7 | 1/15 | 7/15 | 1,600 / 2,760 | 383,6 |
| Base F | 7/7 | 1/15 | 7/15 | 2,048 / 2,548 | 385,3 |
| Small D | 7/7 | 0/15 | 9/15 | 4,905 / 5,837 | 816,9 |

Small D ofrece mejor resultado en seguridad en esta muestra.
No acredita generalizacion a todas las voces o ruidos.

## 5. Comparacion LLM

Ensayo historico con diagnostico.v2 de colmatacion:

| Perfil | Tiempo | Resultado |
|---|---:|---|
| Qwen 2B Q8_0 | 49,20 s | Insuficiente |
| Qwen 2B Q4_K_M | 29,39 s | Insuficiente |
| Qwen 4B Q4_K_M | 59,98 s | Timeout |

El JSON minimo historico con Q8_0, 2 CPU y 2 hilos,
tardo 5,11 s frente a 4,91 s de Q4_K_M.
Los reviewers experimentales tuvieron salidas invalidas,
inciertas o falsos favorables.

Se conserva Q8_0 por continuidad y evidencia posterior
de rutas compactas. La seleccion no implica superioridad
general demostrada ni diagnostico causal completo.

En una solicitud historica caliente de 64 tokens de salida,
Q8_0 registro 5,14 tokens/s de generacion. No es una tasa
medida del candidato compacto actual.

## 6. Recuperacion documental

Benchmark historico #67: 71 preguntas.

| Metodo | Hit@5 | Recall@5 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|
| BM25 | 0,845 | 0,664 | 0,573 | 0,52 | 0,78 |
| FTS | 0,831 | 0,697 | 0,665 | 41,20 | 94,34 |
| BGE-M3 coseno | 0,845 | 0,681 | 0,733 | 635,01 | 747,82 |
| FTS + BGE-M3 RRF | 0,859 | 0,704 | 0,709 | 710,51 | 822,75 |

BM25 se midio en memoria; las restantes variantes incluyen
sus respectivos recorridos de recuperacion.

BGE-M3 genero 701 vectores de 1024 dimensiones.
Su indice historico no acredita activacion vectorial operativa.
FTS conserva prioridad por latencia, citas exactas y resultados
de diagnostico. PostgreSQL permanece como persistencia principal.

## 7. Routing y degradacion

- Seguridad y clasificacion B1: carril determinista independiente.
- Partes: extraccion determinista primero; Qwen residual cuando
  existe una entrada elegible y presupuesto disponible.
- Diagnostico: contexto fundamentado, rutas compactas y reviewer.
- Cierre: extraccion local, contraste y autoridad humana.
- Vision: abstencion y revision humana mientras no exista un
  proveedor visual acreditado.
- Sin enlace: inferencia local sin dependencia de servicios cloud.
- Sincronizacion externa: metadatos por proxy oficial, PR #98.
  La sincronizacion no ejecuta inferencia ni autoriza ordenes.

E3-R02 conserva estas rutas. El perfil compacto comparte contexto de 4096 tokens y `keep_alive: 30m` entre partes, diagnóstico y cierre. Las lecturas del parte reutilizan el catálogo y las series consultadas dentro de cada turno. El diagnóstico limita el contexto por presupuesto y usa FTS en la ruta operativa. En #94 se observaron 18,024 s y 1,788 s para dos abstenciones con contexto compatible con caché. Esa observación corresponde a un ensayo dirigido, con efecto incremental de caché ND. [Evidencia de #94](EVALUACION.md#e2-r02-y-r05--ensayos-dirigidos-del-issue-94)

## 8. Evidencias y reproducibilidad

Fuentes historicas versionadas, conservadas sin modificaciones:

- [STT y seguridad](archivo/ab94c40/docs/VALIDACION_STT_SEGURIDAD.md).
- [LLM local](archivo/ab94c40/docs/VALIDACION_LLM_LOCAL.md).
- [Partes y respuestas](archivo/ab94c40/docs/EVALUACION_PARTE_ISSUE31.md).
- [RAG](archivo/ab94c40/docs/EVALUACION_RAG.md).
- [Vision](archivo/ab94c40/docs/VALIDACION_VISION_LOCAL.md).
- [Aclaracion EA-001](archivo/ab94c40/docs/ACLARACIONES_ACADEMICAS.md).
- [Evaluaciones actuales e historicas](EVALUACION.md).

Los documentos originales identifican muestras, configuraciones,
resultados, comandos y rutas de evidencia privada.
La disponibilidad actual de todos los archivos privados no se
ha comprobado en esta consolidacion.

Dataset de diagnostico versionado:
`../scripts/datos/evaluacion_llm_diagnostico.json`.

Dataset de contexto versionado:
`../scripts/datos/evaluacion_contexto_diagnostico.json`.

## 9. Pendientes de acreditacion

- Memoria y calidad desagregadas por tarea cuando figuran ND.
- WER/CER y cobertura suficiente de respuestas y cierres.
- Tokens/s, recursos agregados y arranque del candidato actual.
- Energía y costos completos por nota, orden y 1.000 notas con potencia y tarifa verificadas.
- Verificación de la migración y del recorrido de auditoría hasta PostgreSQL en laboratorio aislado.
- Integracion oficial de sincronizacion, corte y recuperacion.
- Reconocimiento visual local valido.

E3-R02 concentra las mediciones y trazas faltantes.
E3-R04 concentra la evaluacion integral.
Los resultados negativos no se convierten en aprobaciones.

Issue #99: matriz y selección consolidadas. El issue #101 agrega la instrumentación y el procedimiento de medición.

## 10. Recursos y costos E3-R02

| Medición | Evidencia histórica disponible | Candidato #101 |
|---|---|---|
| CPU y RAM de planta | Cuota de 4 CPU y 7.616 MiB sin GPU. Una muestra agregada de aproximadamente 3,95 GiB para los cinco servicios en E2-R01. CPU consumida ND. | Cuotas conservadas en Compose. Consumo agregado ND. |
| Latencia por nota | STT de 22 audios p50 4,905 s y p95 5,837 s. Alerta S1 de extremo a extremo 7,680 s en una muestra de E2-R01. | Recepción, STT, salida del parte y PUBACK registrados. Distribución real ND. |
| Tokens de generación | Qwen Q8_0, una solicitud caliente de 64 tokens a 5,14 tok/s. F07 dirigido, dos inferencias de 18,500 y 19,258 s de solicitud. | Captura de `eval_count` y `eval_duration` en extracción, diagnóstico, reviewer y cierre. Tasa con inferencia real ND. |
| Carga y recuperación | Precarga de 32,629 s desde volumen Docker en E2-R01. Recuperación dirigida de estado e identidad en F3 de #94. Tiempo de arranque tras apagón ND. | Marcas de carga de Whisper, precarga de Ollama y workers iniciados. Medición conjunta y tras apagón ND. |

La tasa de salida es `eval_count × 10⁹ / eval_duration` con duración positiva en ns. Se conserva como ND si falta un contador. Latencia HTTP, validación y tiempo de carga son otras medidas. Para un ensayo se informan muestras, errores y timeouts por ruta, versión/digest del modelo e ID de imagen.

El costo de API de inferencia local es **0** por nota, por orden y para 1.000 notas. Para energía usar `costo = P × t × T / 3.600.000`, con `P` potencia media en W, `t` duración en s y `T` tarifa en moneda por kWh. Para 1.000 notas de mezcla conocida se multiplica por 1.000 el costo medio de esa mezcla. La estimación siguiente conserva `P` y `T` como parámetros porque la evidencia no contiene vatímetro ni tarifa aplicable.

| Unidad | Duración de referencia | Energía de referencia (kWh) | Costo energético de referencia |
|---|---|---|---|
| Una nota S1 | 7,680 s en E2-R01 | `0,0000021333 × P_nota` | `0,0000021333 × P_nota × T` |
| Una orden F07, solo inferencias | 18,500 + 19,258 = 37,758 s en #94 | `0,0000104883 × P_orden` | `0,0000104883 × P_orden × T` |
| 1.000 notas con la misma duración S1 | 7.680 s proyectados | `0,0021333 × P_nota` | `0,0021333 × P_nota × T` |

La proyección de 1.000 notas supone ejecución secuencial, potencia media constante y la duración de una única muestra. El costo energético de una orden completa queda ND. Con medición de potencia incremental restar la potencia de reposo; si solo se dispone de potencia total, declarar qué servicios y tiempo en espera incluye. Hardware, mano de obra y mantenimiento quedan fuera de esta estimación de energía. [Procedimiento y evidencia](EVALUACION.md#e3-r02--auditoría-y-medición)

## 11. Mediciones conjuntas E3-R04

Referencia `82cf869`, cuatro escenarios oficiales. 97 muestras completas de cinco
servicios: CPU máxima 2,887 núcleos, RAM máxima 3,987 GiB. No equivalen a
picos instantáneos ni a memoria desagregada por tarea. 1364 trazas importadas
sin descartes y 49 eventos externos. El corte y drenaje fueron observados en
tormenta-perfecta. Instalación limpia `b5f6768`: Whisper 4,749 s, arranque
interno 5,995 s, Qwen residente en CPU con ventana 4096. Costo API = 0;
costo eléctrico completo ND. Se mantienen los pendientes por tarea y visión
descritos en la matriz. [Resultados consolidados](EVALUACION.md#e3-r04--resultados-consolidados).

## 12. Medición final E4-R04

El candidato `e305e47` registró 84 transcripciones exitosas con mediana STT de 7,28 s y 77 primeras respuestas medidas (p50 10,75 s, p95 30,42 s, cinco sin medición). El caso de alerta y aviso local en fuga tomó 11,744 s. El muestreo de los seis servicios dio RAM máxima de 4,15 GiB y CPU p95 de 2,30 núcleos en 437 muestras, con una muestra anómala de 15,22 núcleos. El máximo de las restantes fue aproximadamente 2,995 núcleos. Las cuotas fueron 4.000 mCPU, 7,5 GiB y sin GPU. [Observabilidad y SLO](EVALUACION.md#observabilidad-y-slo)

FTS operativo, sobre 71 preguntas oficiales y 701 fragmentos en PostgreSQL aislado, obtuvo MRR 0,665, Recall@10 0,789 y p95 de 180,291 ms. BGE-M3 conserva carácter experimental y visión permanece desactivada. El costo de API externa de inferencia fue cero. No hay medición suficiente para desagregar la calidad y el costo eléctrico por tarea. [Comparación FTS y limitaciones](EVALUACION.md#recuperación-documental-fts)
