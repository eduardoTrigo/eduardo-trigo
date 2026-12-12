# Informe técnico — PIA-3

Estado al 12/12/2026. El candidato E4 `e305e47cae98e849ee48fa8c235e19afa5a33a33` quedó aprobado por el corrector oficial con **72,6/100**. Los requisitos manuales conservan acreditación parcial. [Arquitectura](docs/ARQUITECTURA.md) · [Evaluación final](docs/EVALUACION.md#e4-r04--evaluación-y-cierre-documental) · [Trazabilidad](docs/TRAZABILIDAD.md)

## Hardware y distribución

El host de desarrollo se documentó con Intel i5-8400, 24 GB de RAM y sin GPU. Las cuotas de los seis servicios evaluados en E4 fueron 4.000 mCPU y 8.053.063.680 bytes (7,5 GiB), sin GPU. Por EA-001, la inferencia es local. La planta conserva alertas y partes durante cortes de enlace. El receptor externo solo sincroniza metadatos de eventos.

## Modelos y tareas
Consultar la [matriz consolidada E3](docs/MATRIZ_MODELOS_E3.md) para la comparación por tarea, datasets, latencias, memoria, costos de API y limitaciones de acreditación.

| Tarea | Modelo/proveedor/versión | Evidencia y estado |
|---|---|---|
| Transcripción de recorridas, respuestas y cierres | faster-whisper 1.2.1, Whisper small multilingüe (OpenAI, 244M parámetros), CPU INT8; artefacto preparado `small-536b066` | Recorridas acreditadas históricamente; cierre real histórico recibido y transcrito, con discrepancias pendientes. Base alternativa, no seleccionada. |
| Extracción residual, diagnóstico y reviewer | Qwen3.5 2B (1,88B según informe histórico), GGUF Q8_0, Ollama 0.40.19, digest `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a` | Perfil histórico-compacto y LangChain; recorrido parcial real. No generalizar resultados aislados. |
| Extracción de cierre | Whisper small + Qwen histórico según configuración de referencia, con LangChain | Implementada y ensayada históricamente. La campaña E4 quedó sin datos de G1. |
| Visión | Qwen3.5 2B Q4_K_M y Q8_0 ensayados, 4B Q4_K_M inventariado | Implementación desactivada y sin acreditación. |
| Recuperación documental | PostgreSQL FTS operativo. BGE-M3 de 1.024 dimensiones en ensayos históricos experimentales | Campaña FTS real sobre 71 preguntas y 701 fragmentos, con MRR 0,665 para el perfil operativo. |
| Seguridad, B1, reglas, conciliación y cálculo contractual | Código determinista; sin LLM para decisiones de autoridad | Conserva trazabilidad y garantías del dominio. |

Los ensayos históricos de diagnóstico y revisor con Qwen 2B y 4B Q4_K_M dieron resultados insuficientes. La campaña E4 usó el perfil compacto Q8_0 con contexto 4096 y temperatura 0. [Decisiones técnicas](docs/DECISIONES_TECNICAS.md)

## Métricas y costo

En la campaña E4 se registraron 84 transcripciones exitosas con mediana de 7,28 s y 77 primeras respuestas medidas con p50 de 10,75 s y p95 de 30,42 s. Cinco primeras respuestas quedaron sin medición. Alerta y aviso en fuga se observaron a los 11,744 s. El p95 de primera respuesta de la campaña superó el objetivo interno de 30 s. La disponibilidad y los SLO de 24 h quedan sin acreditar.

Las 437 muestras dieron RAM máxima de 4,15 GiB y CPU p95 de 2,30 núcleos. Una muestra registró 15,22 núcleos y se conserva como anomalía. El máximo de las otras 436 fue de aproximadamente 2,995 núcleos. La inferencia tuvo costo de API externa cero. El costo eléctrico y la calidad desagregada por tarea siguen incompletos. [Métricas y alcance](docs/EVALUACION.md#observabilidad-y-slo)

## Evaluación y conclusión

El corrector oficial `d361e2d` devolvió código 0 con 65,37 puntos sobre 90 medidos de 93 activos, cero eliminatorias y 242 mensajes válidos, todos los observados. La campaña cubrió los siete escenarios, incluido `libre` durante 48 h simuladas. La imagen se construyó desde un clon limpio en 86,4 s y la evaluación duró 2.432 s. La reproducción se verificó en el mismo host. La preparación inicial requiere Internet y el puntaje puede variar en otro equipo.

F3 obtuvo 0 % al faltar una orden pendiente previa al corte. El ensayo de recuperación dirigido conserva su propia evidencia. B1 obtuvo 46,5 % y D2, 25 %. G1 quedó sin datos y G2/G3 estaban inactivos en el corrector. Los ensayos históricos y sintéticos de cierres se conservan. Siguen abiertos los recorridos humanos integrales y la visión habilitada. Las credenciales de ensayo vencen 24 h desde su generación. Su renovación completa queda sin acreditar. [Alcance y release](docs/EVALUACION.md#alcance-manual-y-release) · [Renovación](README.md#renovación-de-credenciales-de-ensayo)

### Referencias históricas E2 y E3

La campaña E2 con el corrector `d361e2d` obtuvo 76,6/100 y cero eliminatorias en cuatro escenarios, con 68,97 puntos sobre 90 medidos de 93 activos. El candidato E2 `79514cf` se publicó en `v2.0.0-entrega2`.

E3: Referencia funcional E3 `82cf869`: 77,5/100 (69,72/90 de 93 puntos), cuatro escenarios, cero eliminatorias y 146 mensajes válidos. Instalación desde clon limpio `b5f6768`: preparación y arranque por Docker, reinicio sin build ni pull y corrector `fuga-sin-enlace` 73,4/100 (63 de 93 puntos medidos), 13 mensajes válidos. Las notas no son directamente comparables por su distinto alcance.

Sincronización real observada durante corte y recuperación en tormenta-perfecta; 49 eventos externos y 1364 trazas importadas. CPU máxima muestreada 2,89 núcleos y RAM máxima 3,99 GiB en 97 muestras completas; costo API local cero. Pendientes: visión local desactivada, F3 oficial 0% en la referencia por ausencia de orden pendiente previa al corte, G3 no acreditado integralmente, calidad por tarea y costo eléctrico completo sin medición suficiente. No se repitieron cuatro escenarios sobre el nuevo empaquetado; la validación limpia se hizo en el mismo host con caché normal Docker. [Evidencia consolidada](docs/EVALUACION.md#e3-r04--resultados-consolidados).
