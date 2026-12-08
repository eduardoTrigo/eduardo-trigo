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

## Fronteras
- Todos los servicios de planta: LAN oficial, label `academia.planta: pc`, proxy para salida externa; loopback compartido del worker de órdenes con PostgreSQL según Compose actual. No habilitar nube de inferencia.
- Seguridad y heartbeat no dependen del éxito de Ollama. Los callbacks MQTT deben delegar trabajo pesado a workers. SQLite conserva ingreso y outbox local; PostgreSQL conserva decisiones, revisiones, memoria y checkpoints. No fusionar almacenes por estética.
- Fuentes de consulta: API pública, historian, catálogos y manuales vigentes; datos de evaluación fuera de runtime. La liberación exige hechos operativos y vigencia, no solo veredicto LLM.
- E3 añade receptor externo no inferencial con cola persistida y acuse idempotente por proxy. El receptor no forma parte de la PC de planta; respetar red y aislamiento. E4 añade observabilidad y recuperación verificable sin cambiar arquitectura base.

Specs: [parte y detección](specs/PARTE_Y_DETECCION.md), [tools y RAG](specs/TOOLS_CONTEXTO_RAG.md), [órdenes y cierres](specs/ORDENES_Y_CIERRES.md), [continuidad y seguridad](specs/CONTINUIDAD_Y_SEGURIDAD.md).
