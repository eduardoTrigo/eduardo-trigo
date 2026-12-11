# Informe técnico — PIA-3

Estado al 10/12/2026. Base E3 funcional `82cf869`, instalación `b5f6768`; candidato funcional evaluado E2 `79514cf`, publicado en `v2.0.0-entrega2`. Informe incremental E1–E4, no declaración de cumplimiento completo. [Arquitectura](docs/ARQUITECTURA.md), [resultados](docs/EVALUACION.md), [plan](docs/PLAN.md).

## Hardware y distribución
Desarrollo histórico en PC Intel i5-8400, 24 GB de RAM, sin GPU; los ensayos de planta se limitan a 4 CPU/8 GB agregados y cero GPU mediante contenedores. Los límites nominales actuales son 4 CPU/7,4375 GiB. No confundir hardware anfitrión, cuota nominal y medición real. Todos los modelos corren localmente por aclaración EA-001; el receptor externo de E3 solo sincroniza metadatos. Versiones y configuración efectivas de cada corrida se registran al evaluarlas.

## Modelos y tareas
Consultar la [matriz consolidada E3](docs/MATRIZ_MODELOS_E3.md) para la comparación por tarea, datasets, latencias, memoria, costos de API y limitaciones de acreditación.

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
Corrector `d361e2d`: evaluación oficial de E2 76,6/100, cero eliminatorias en cuatro escenarios, 68,97 puntos obtenidos sobre 90 de 93 medidos. G1 y G2 cuentan con ensayos históricos, G3 sigue incompleto y F3 carece de acreditación integral. La visión local permanece deshabilitada.

E3: Referencia funcional E3 `82cf869`: 77,5/100 (69,72/90 de 93 puntos), cuatro escenarios, cero eliminatorias y 146 mensajes válidos. Instalación desde clon limpio `b5f6768`: preparación y arranque por Docker, reinicio sin build ni pull y corrector `fuga-sin-enlace` 73,4/100 (63 de 93 puntos medidos), 13 mensajes válidos. Las notas no son directamente comparables por su distinto alcance.

Sincronización real observada durante corte y recuperación en tormenta-perfecta; 49 eventos externos y 1364 trazas importadas. CPU máxima muestreada 2,89 núcleos y RAM máxima 3,99 GiB en 97 muestras completas; costo API local cero. Pendientes: visión local desactivada, F3 oficial 0% en la referencia por ausencia de orden pendiente previa al corte, G3 no acreditado integralmente, calidad por tarea y costo eléctrico completo sin medición suficiente. No se repitieron cuatro escenarios sobre el nuevo empaquetado; la validación limpia se hizo en el mismo host con caché normal Docker. [Evidencia consolidada](docs/EVALUACION.md#e3-r04--resultados-consolidados).
