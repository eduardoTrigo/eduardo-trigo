# Arquitectura de PIA-3

## Despliegue
`Dockerfile` inicia `sistema.security_integrated`. Compose arranca los cinco servicios del alumno con cuotas por contenedor. El total es 4 CPU y 7,4375 GiB sin asignación de GPU.

| Servicio | CPU | Memoria |
|---|---:|---:|
| `agente-planta` | 2 | 2 GiB |
| `postgres` | 0,75 | 1 GiB |
| `ordenes-operativo` | 0,15 | 256 MiB |
| `central-ordenes` | 0,10 | 192 MiB |
| `ollama-llm` | 1 | 4 GiB |

El worker transfiere el ingreso B1 durante la precarga y los reintentos. El agente conserva el carril de seguridad y el heartbeat cuando Ollama está indisponible. La contingencia arranca el agente y PostgreSQL con 2,75 CPU y 3 GiB, con Whisper y el parte determinista. [Arranque y contingencia](../README.md#arranque-operativo).

```mermaid
flowchart TD
  SIM[Simulador oficial MQTT y HTTP] --> A[agente-planta: routing]
  A --> S[Seguridad local prioritaria]
  S --> MQTT[MQTT tablet y alerta]
  A --> P[Whisper y parte: reglas más LangChain residual]
  P --> B[Confirmación y B1 determinista]
  SIM --> B
  B --> DB[(SQLite durable)]
  DB --> W[ordenes-operativo: relay y workflow fijo]
  W --> PG[(PostgreSQL 16 y pgvector: memoria, RAG, órdenes, checkpoints)]
  W --> L[LangChain: diagnóstico y reviewer]
  L --> O[Ollama local]
  W --> R[ServicioOrdenes: reglas y reservas]
  R --> H[Central HITL autenticada]
  R --> MQTT2[Outbox y sistema/ordenes]
  H --> R
  MQTT2 --> SIM
  SIM --> C[NotaCierre: Whisper y LangChain]
  C --> R
```

El workflow fijo rutea, persiste, valida y transiciona. El núcleo agéntico interpreta evidencia y genera propuestas tipadas; nunca dispone de autoridad de aprobación. La Central aplica decisiones humanas según rol y revisión. RAG usa FTS en la ruta operativa; los índices vectoriales y proveedores experimentales tienen evidencia histórica separada. Visión local: contratos y evaluación existentes, no integración operativa acreditada. Sincronización externa: propuesta E3, no implementada.

## Evolución autorizada, todavía no implementada
- Simplificar el análisis general: Python recupera y organiza evidencia, LangChain/LLM prioriza causas con citas y faltantes, reviewer verifica, catálogo y reglas construyen y deciden la orden. Las rutas ya acreditadas se conservan.
- PostgreSQL es el destino preferido para carriles con contención SQLite demostrada. Migrar uno por vez, con pruebas de ingreso, idempotencia, recuperación y comportamiento cuando PostgreSQL no esté disponible. Mantener seguridad prioritaria y rollback. El diagrama anterior sigue describiendo el candidato actual, no esta evolución.
- Ollama se conserva. Qwen2.5-VL 3B Q4_K_M es candidato visual, no operativo ni acreditado; evaluar memoria, latencia, calidad y alternancia con el modelo textual antes de integrarlo.

## Fronteras
- Todos los servicios de planta usan la LAN oficial y el label `academia.planta: pc`. `ordenes-operativo` tiene su propio namespace de red y se comunica con el servicio `postgres` por `planta-lan`. El worker puede permanecer en ejecución mientras PostgreSQL arranca. Reintenta la ingesta idempotente del corpus y el registro de saldos ante fallos de conexión antes de procesar el lote. El relay y el workflow conservan sus almacenes durables.
- Al iniciar cada lote de órdenes se resuelve únicamente el alias fijo `postgres` y se exige una única IPv4 privada RFC 1918. Las conexiones usan la dirección resuelta en `hostaddr` y exigen SCRAM-SHA-256 con el rol de aplicación. La conexión para FTS usa libpq no bloqueante y respeta el plazo monotónico y `statement_timeout` sin resolver DNS durante la consulta. Para la ejecución local se siguen admitiendo `127.0.0.1` y `::1`. La planta mantiene el proxy de salida y la inferencia local.
- Seguridad y heartbeat no dependen del éxito de Ollama. Los callbacks MQTT delegan trabajo pesado a workers. Si SQLite bloquea la sincronización de generación MQTT en sensores B1, el worker reintenta con la misma muestra y la descarta si su generación quedó obsoleta. SQLite conserva ingreso y outbox local. PostgreSQL conserva decisiones, revisiones, memoria y checkpoints.
- Fuentes de consulta: API pública, historian, catálogos y manuales vigentes; datos de evaluación fuera de runtime. La liberación exige hechos operativos y vigencia, no solo veredicto LLM.
- E3 añade receptor externo no inferencial con cola persistida y acuse idempotente por proxy. El receptor no forma parte de la PC de planta; respetar red y aislamiento. E4 añade observabilidad y recuperación verificable sin cambiar arquitectura base.

Specs: [parte y detección](specs/PARTE_Y_DETECCION.md), [tools y RAG](specs/TOOLS_CONTEXTO_RAG.md), [órdenes y cierres](specs/ORDENES_Y_CIERRES.md), [continuidad y seguridad](specs/CONTINUIDAD_Y_SEGURIDAD.md).
