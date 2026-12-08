# Informe técnico · PIA-3 · Entrega 1

**Estado de Entrega 2** · El informe siguiente conserva los resultados de Entrega 1. La auditoría E2 clasifica qué está integrado en código, qué se probó en laboratorio y qué queda por medir. La política de modelos locales y el protocolo fijan los insumos para el informe final E2 de acierto, tokens, latencia, memoria y costo por tarea. [Auditoría E2](docs/AUDITORIA_ENTREGA2.md) · [Protocolo local](docs/PROTOCOLO_MODELOS_LOCALES.md)

El Issue #69 incorpora un proveedor visual local experimental, vinculado a B1 y deshabilitado en el runtime estándar. Qwen3.5 2B Q4_K_M y Q8_0 procesaron la imagen de control sin producir una observación válida. La aceptación funcional sigue abierta y la promoción operativa permanece deshabilitada. El reconocimiento de daños y de las cinco clases, la operación durante el corte y la convivencia bajo cuota quedan pendientes. [Contrato visual](docs/SPEC_VISION_NVIDIA.md) · [Cierre de los ensayos](docs/VALIDACION_VISION_LOCAL.md#cierre-de-los-ensayos-y-alcance-de-publicación)

## 1. Resumen y objetivos

PIA-3 asiste al operador de recorrida. Convierte notas habladas en partes revisables, detecta desvíos de proceso y emite alertas de seguridad en la planta aunque falle el enlace. La entrega reúne un sistema reproducible con Docker Compose, evaluación de aciertos y latencias, consultas tipadas, memoria, recuperación documental y un flujo de validación en GitHub Actions. [Matriz de requisitos y evidencias](docs/TRAZABILIDAD_ENTREGA1.md)

## 2. Alcance y distribución

En la planta corren el agente, SQLite y PostgreSQL 16 con pgvector. El simulador, el broker, el proxy y los visores son servicios oficiales independientes. El agente y PostgreSQL suman límites de 3 CPU y 3 GiB en el Compose estándar. La red interna `planta-lan` transporta MQTT, HTTP de planta y conexiones de la base. El proxy `enlace:3128` permite observar el estado del enlace. La revisión, la CI y la preparación de dependencias y pesos se realizan fuera del flujo de operación.

El alcance comprende recorridas, tablet, fotos, B1, B2, heartbeat, persistencia, herramientas de consulta, MCP y RAG. El análisis completo de causa, la generación y aprobación de órdenes y la certificación pertenecen a entregas posteriores. [Arquitectura](docs/ARQUITECTURA.md) · [Matriz](docs/TRAZABILIDAD_ENTREGA1.md)

## 3. Parte por voz, seguridad y persistencia

MQTT entrega la nota al router. SQLite deduplica por ID antes de encolarla. El cliente restringe las rutas de audio y fotos. El STT valida WAV PCM mono de 16 kHz y transcribe en español con Whisper. El worker resuelve equipo, variable, valor y unidad, contrasta catálogo y historian, compone filas de `FilaParte` y publica el borrador a la tablet. Las dudas de equipo, unidad o rango piden aclaración. El operador puede confirmar, corregir o pedir revisión, con versiones y fotos enlazadas al parte. [Flujo del parte](docs/SPEC_PARTE_VOZ.md)

El detector de inseguridad opera en un circuito separado, usa reglas S1–S4 y reconoce negaciones. En la misma transacción conserva el evento y el aviso de radio para la outbox. B1 clasifica lecturas confirmadas y desvíos de sensores a partir de reglas, estados y límites de planta. La falta de corroboración puede dejar una decisión indeterminada. La outbox publica los payloads del contrato con QoS 1 y registra el acuse. El heartbeat publica estado y pendientes cada 30 s. [Seguridad y persistencia](docs/ARQUITECTURA.md) · [B1](docs/VALIDACION_B1_5D.md) · [Continuidad](docs/VALIDACION_CONTINUIDAD_OPERATIVA.md)

La memoria de conversación se proyecta de SQLite a PostgreSQL por revisiones. Se reconocen los cambios después del commit remoto y se descartan revisiones antiguas. El circuito operativo puede continuar si PostgreSQL se interrumpe y retomar la sincronización cuando vuelve. [Memoria conversacional y retención](docs/SPEC_MEMORIA_CONVERSACIONAL.md)

## 4. Tools, MCP y contexto

Las tools consultan equipos, stock de referencia, historial y otras fuentes autorizadas. Pydantic valida entradas y salidas. El servidor MCP stdio publica dos consultas, `consultar_equipos` y `consultar_stock`, a partir del mismo registro. El Context Builder selecciona fuentes y turnos dentro de un presupuesto, distingue instrucciones de datos externos y preserva la nota actual y la procedencia de cada dato. [Tools](docs/SPEC_TOOLS_PLANTA.md) · [MCP](docs/SPEC_MCP.md) · [Context Builder](docs/SPEC_CONTEXT_BUILDER.md)

La cadena LangChain del parte realiza extracción, construcción del contexto y validación. Un control por nota limita pasos, tiempo activo, reintentos y uso del adaptador opcional. El resultado se valida contra las filas fundamentadas antes de persistir. El diálogo conserva confirmación humana y una ejecución vencida pasa a revisión manual. En la ruta estándar, la extracción y la validación son deterministas. [Runtime LangChain](docs/SPEC_AGENT_RUNTIME.md)

## 5. RAG y recuperación

El corpus oficial se exporta por SHA de Git y conserva procedencia, revisión, vigencia y citas. La ingesta textual publica 701 chunks de siete documentos en PostgreSQL. `buscar_manuales` usa FTS con filtros de metadatos. Coseno en pgvector y Reciprocal Rank Fusion se evaluaron en un espacio explícito de prueba con 701 vectores de 1024 dimensiones.

| Variante en las 71 preguntas oficiales | Hit@5 | Recall@5 | MRR | Latencia p50/p95 |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 0,845 | 0,664 | 0,573 | 0,517 / 1,014 ms |
| FTS base | 0,493 | 0,378 | 0,313 | 24,321 / 64,713 ms |
| FTS operativo | 0,831 | 0,697 | 0,665 | 75,523 / 152,675 ms |
| BGE-M3 coseno | 0,845 | 0,681 | 0,733 | 671,338 / 842,586 ms |
| FTS + BGE-M3 RRF | 0,859 | 0,704 | 0,709 | 674,858 / 830,255 ms |

FTS operativo evitó anteponer la Rev. C a la D en la medición y ofrece menor latencia que las dos variantes semánticas. Las latencias de FTS y de las variantes semánticas incluyen la consulta PostgreSQL. La inferencia semántica se midió con el modelo precargado. [Ingesta](docs/SPEC_RAG_INDEXACION.md) · [Protocolo, distractores y métricas](docs/EVALUACION_RAG.md)

## 6. Modelos por tarea

| Tarea y modelo | Proveedor, artefacto y motor | Configuración y hardware de evaluación | Resultado y estado |
| --- | --- | --- | --- |
| STT de recorridas y tablet · Whisper `small` multilingüe, 244 M | OpenAI, conversión Systran `536b0662742c02347bc0e980a01041f333bce120`. faster-whisper 1.2.1 y CTranslate2 4.9.0 en la imagen final. | CPU INT8, español, beam 1 y VAD desactivado. Vocabulario de recorrida y presupuesto breve separado para respuestas. Intel Core i5-8400, contenedor de 2 CPU y 2 GiB. | Predeterminado. En el Issue #39, STT p50/p95 de 4,905/5,837 s, CPU máxima 198,7 % y 816,9 MiB. Detectó 7/7 casos inseguros reservados, con 0 alarmas en 15 controles. |
| STT alternativo · Whisper `base` multilingüe, 74 M | OpenAI, conversión Systran `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66`. Mismo motor CTranslate2. | CPU INT8, español, beam 1, sin VAD y vocabulario general. Mismo límite de laboratorio. | Alternativa explícita. La referencia de latencia p50/p95 de la muestra de 22 casos fue 2,048/2,548 s, con 196,8 % CPU y 385,3 MiB. Su menor latencia se contrapone a la mayor cobertura de small en la muestra histórica. |
| Embeddings experimentales · BGE-M3, 566.703.104 parámetros | BAAI, GGUF F16, `sha256:7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`, Ollama 0.9.6 en el ensayo del Issue #35. | CPU i5-8400, 1 CPU, un hilo, 3 GiB, sin GPU, dimensión 1024, contexto 8192 y `truncate=false`. | 701 entradas y 95.929 tokens en 1.687,666 s. Pico observado de Ollama 101,90 % y 1.469,44 MiB. Espacio de prueba. |
| Propuesta estructurada experimental · Qwen3.5:2b, 1,88 B | Qwen, GGUF Q8_0, `sha256:0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a`, Ollama 0.40.19 y runner llama.cpp. | CPU i5-8400, 1 CPU, 4 GiB, contexto 8192, salida JSON y plazo de 4 s en el adaptador. | Diagnóstico caliente 13,009 s. Pico 99,40 % CPU y 2,874 GiB en muestras. El turno real agotó el plazo y cerró por fallback. Se conserva desactivado por defecto. |

Los recursos de la tabla corresponden a ensayos identificados, con 100 % de CPU equivalente a un núcleo. Las cifras de STT excluyen cola, descarga y publicación. Las cantidades de parámetros de Whisper corresponden a la familia publicada por OpenAI. [Modelos Whisper](https://github.com/openai/whisper#available-models-and-languages) · [Mediciones STT](docs/VALIDACION_STT_SEGURIDAD.md) · [BGE-M3](docs/EVALUACION_RAG.md#issue-35--reproducción-de-las-cinco-variantes) · [Qwen](docs/VALIDACION_LLM_LOCAL.md)

El adaptador STT solicita cuatro hilos y un worker dentro de la cuota de dos núcleos. Para respuestas de tablet conserva beam 1, temperatura cero, plazo de 5 s y límite de 48 tokens. El límite de decodificación es una configuración de inferencia. [Adaptador Whisper](src/sistema/whisper_adapter.py)

## 7. Tokens y costo

El modelo Whisper opera localmente. El runtime conserva configuración y plazos de decodificación, pero carece de telemetría de tokens para STT. FTS y las reglas deterministas carecen de llamadas a un LLM. Los 95.929 tokens de BGE-M3 corresponden a la ingesta experimental medida, no a cada consulta. Qwen reportó 209 tokens de entrada y 64 de salida en el diagnóstico caliente y frío. En el turno cancelado, el consumo real quedó desconocido y el registro conservó el presupuesto reservado.

Los modelos medidos no facturaron llamadas a una API externa. El uso de CPU, RAM y almacenamiento es un costo del equipo. Quedan sin estimación monetaria el costo energético y las operaciones sin telemetría suficiente. [Medición de Fase B](docs/VALIDACION_LLM_LOCAL.md) · [Ingesta y recursos](docs/EVALUACION_RAG.md)

## 8. Evaluación, precisión y recursos

La evaluación de cierre obtuvo **75,1/100** en `martes-tranquilo` y `fuga-sin-enlace`, con **47,33 puntos de 63 medidos** y ambas eliminatorias superadas. El antecedente comparable del Issue #13 obtuvo 75,0/100. La alerta S1 y el aviso de radio llegaron en aproximadamente 7,09 s. El último borrador acertó 16 de 22 valores numéricos esperados. El pico de memoria del agente fue 876,20 MiB. El ensayo del Issue #39 aporta evidencia de seguridad para un solo escenario y conserva ese alcance. [Evaluación final](docs/EVALUACION_FINAL_ENTREGA1.md) · [Issue #13](docs/EVALUACION_B1.md)

## 9. DevSecOps, límites y conclusión

La CI ejecuta Pytest con identidad de corpus verificada, Ruff, Bandit, pip-audit, Gitleaks y resolución de Compose. El build aplica las constraints operativas auditadas. Se registran el inventario instalado, `pip check` y la identidad de la imagen evaluada. [Controles y política de revisión](docs/DEVSECOPS.md)

Small prioriza la cobertura de frases de seguridad dentro del presupuesto probado. El pipeline determinista reduce variabilidad en la operación y permite revisar las decisiones con el operador. La recuperación textual ofrece citas y latencia moderada. Persisten la evidencia limitada de S2–S4 con voz real, las lecturas no estructuradas que terminan en revisión manual y la demostración integral de transferencias externas del contador E2. Los modelos experimentales conservan su carácter de laboratorio. La aptitud técnica y el resultado del corrector se documentan con su alcance. [Trazabilidad](docs/TRAZABILIDAD_ENTREGA1.md) · [Guía de demostración](docs/GUIA_DEMO_ENTREGA1.md)
