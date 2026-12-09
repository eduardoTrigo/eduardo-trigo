# Informe técnico — PIA-3

Estado al 9/12/2026, base evaluada `ef375f4`. Informe incremental E1–E4, no declaración de cumplimiento completo. [Arquitectura](docs/ARQUITECTURA.md), [resultados](docs/EVALUACION.md), [plan](docs/PLAN.md).

## Hardware y distribución
Desarrollo histórico en PC Intel i5-8400, 24 GB de RAM, sin GPU; los ensayos de planta se limitan a 4 CPU/8 GB agregados y cero GPU mediante contenedores. Los límites nominales actuales son 4 CPU/7,4375 GiB. No confundir hardware anfitrión, cuota nominal y medición real. Todos los modelos corren localmente por aclaración EA-001; servicios externos futuros solo sincronizan datos. Versiones y configuración efectivas de cada corrida se registran al evaluarlas.

## Modelos y tareas
| Tarea | Modelo/proveedor/versión | Evidencia y estado |
|---|---|---|
| Transcripción de recorridas, respuestas y cierres | faster-whisper 1.2.1, Whisper small multilingüe (OpenAI, 244M parámetros), CPU INT8; artefacto preparado `small-536b066` | Recorridas acreditadas históricamente; cierre real histórico recibido y transcrito, con discrepancias pendientes. Base alternativa, no seleccionada. |
| Extracción residual, diagnóstico y reviewer | Qwen3.5 2B (1,88B según informe histórico), GGUF Q8_0, Ollama 0.40.19, digest `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a` | Perfil histórico-compacto y LangChain; recorrido parcial real. No generalizar resultados aislados. |
| Extracción de cierre | Whisper small + Qwen histórico según configuración de referencia; LangChain | Implementado; comprobar modelo efectivo y audio real en R04. |
| Visión | Qwen3.5 2B Q4_K_M y Q8_0 ensayados; 4B Q4_K_M inventariado | Ensayos negativos documentados; proveedor local no acreditado. Modelo final pendiente R03. |
| Embeddings | BAAI BGE-M3, 566.703.104 parámetros, GGUF F16, 1024 dimensiones, Ollama 0.9.6 en ensayo histórico, digest `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab` | 701 vectores en laboratorio; FTS es ruta operativa de diagnóstico, vectorial/híbrido evaluado. |
| Seguridad, B1, reglas, conciliación y cálculo contractual | Código determinista; sin LLM para decisiones de autoridad | Conserva trazabilidad y garantías del dominio. |

Qwen 2B Q4_K_M y 4B Q4_K_M evaluados con resultados insuficientes en diagnóstico/reviewer histórico. No repetir sin hipótesis. Seleccionar modelos por evidencia de utilidad, recursos y latencia; preservar continuidad del LLM E1 o justificar cambio. Ver [decisiones](docs/DECISIONES_TECNICAS.md).

## Métricas y costo
Histórico: Whisper small alerta S1 real 8,106 s en fuga sin enlace (E1); BGE-M3 indexó 701 entradas, 95.929 tokens en 1.687,666 s con 1 CPU y pico 1.469,44 MiB; Qwen Q8_0/Q4 y visión tienen resultados separados en archivo histórico. Estos valores no acreditan carga conjunta. E3 debe medir por tarea: aciertos, latencia p50/p95 cuando haya muestra suficiente, tokens entrada/salida reales o estimados marcados, RAM pico, CPU, tok/s y tiempo de arranque. Incluir costo por nota, orden, 1.000 notas. Costo de API de inferencia local = 0; costo operativo no necesariamente cero (energía, hardware). Si no hay vatímetro, estimar kWh = potencia media W × duración horas / 1000 y multiplicar por tarifa explícita; declarar supuestos y no inventar consumo. Incluir caching/reducción de contexto y degradación.

## Evaluación y conclusión provisional
Corrector `d361e2d`, base `ef375f4`: 74,2/100, aprobación automática parcial en cuatro escenarios, 88 de 93 puntos medidos y cero eliminatorias. F3/G1 sin datos en esta corrida; G1 y Observada disponen de evidencia histórica recuperada, G2 y certificación/habilita pendientes de datos autorizados. La recuperación no equivale a una nueva ejecución completa. E3 y E4 permanecen parciales. FTS presenta buena relación latencia/recall en los ensayos disponibles. Mantener stack y completar diagnóstico, visión, cierres y seguridad, luego matriz de capacidades, sincronización y producción. No seleccionar un modelo visual definitivo sin resultado real. Referencias a los originales: [informe E1](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/INFORME.md), [evaluación LLM](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/VALIDACION_LLM_LOCAL.md), [visión](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/VALIDACION_VISION_LOCAL.md).
