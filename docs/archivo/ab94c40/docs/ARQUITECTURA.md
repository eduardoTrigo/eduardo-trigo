# Arquitectura de PIA-3

## Decisión y liberación de órdenes

El workflow conserva diagnóstico, revisión y corte de evidencia. ServicioOrdenes
registra las cinco reglas y las transiciones. PostgreSQL puede conservar una
inspección fundada pendiente de aprobación con campos operativos indeterminados.
La Central recibe aportes autenticados y el workflow reevalúa la misma orden.
El outbox proyecta las revisiones con plan completo al contrato oficial. La
aprobación exige evidencia vigente y una liberación capaz de reservar recursos.
[Workflow de órdenes](SPEC_WORKFLOW_ORDENES.md#composición-operativa)

## AS-IS · Despliegue y laboratorio

El diagrama corresponde al código del merge del PR #58. El contenedor activo conserva una imagen de cierre de E1 anterior a ese código. Ver el preflight y la matriz de componentes para distinguir la conexión en el entrypoint, las pruebas aisladas y la ejecución observada. [Auditoría](AUDITORIA_ENTREGA2.md)

```mermaid
flowchart LR
    M[MQTT local] --> I[Ingreso y SQLite]
    I --> S[STT y seguridad local]
    S --> O[Alertas, tablet y eventos B1]
    I --> P[Parte y confirmación]
    P --> B[Clasificación B1 y evidencia]
    M --> B
    B --> O
    H[Estado de planta y sonda de enlace] --> L[Latido]
    B -. relé de laboratorio .-> W[Inbox y cursor PostgreSQL]
    W --> C[Contexto B1, tools y FTS]
    C --> D[Diagnóstico y reviewer de laboratorio]
    D --> A[Acreditación bloqueada para contexto real]
    W -. hechos de ensayo .-> R[Servicio, reservas y outbox de órdenes]
```

La seguridad tiene su propio carril SQLite y outbox. El Context Builder limita y valida evidencias. Los servicios agénticos proponen y revisan. PostgreSQL conserva autoridad de negocio, identidad y revisiones en el laboratorio. `planta/cierres`, autenticación de HITL y sincronización externa real siguen pendientes. El contrato local y las guardas de persistencia se detallan en las especificaciones. [Workflow](SPEC_WORKFLOW_ORDENES.md) · [Persistencia](SPEC_PERSISTENCIA_ORDENES.md)

## TO-BE · Integración local propuesta

```mermaid
flowchart LR
    B[Escalado confirmado B1] --> I[Inbox y checkpoint por incidente]
    I --> Q[Trabajo durable con cuota]
    Q --> C[Contexto, tools y FTS]
    Q --> V[Visión local]
    C --> D[Diagnóstico y reviewer locales]
    V --> F[Procedencia, veto y hechos acreditados]
    D --> F
    F --> S[Reglas, ServicioOrdenes y reservas]
    H[Central por rol] --> S
    S --> O[Outbox de órdenes]
    M[Cierre MQTT y STT local] --> S
    X[Sincronización autorizada] --> L[Conteo de pendientes y latido]
```

Trabajo de inferencia y sincronización tienen elegibilidad y métricas propias. El worker coteja hash, revisión, validez y plazo antes de aceptar un resultado y concilia efectos confirmados al reanudar. La autoridad de stock, continuidad, ejecución y decisiones humanas exige fuentes vigentes y roles autenticados. La cola y el checkpoint extienden el flujo existente de PostgreSQL. La seguridad S1–S4 conserva el carril prioritario y debe acreditarse bajo carga, enlace caído y recuperación. LangChain compone el núcleo agéntico y el cursor explícito sigue como referencia para evaluar LangGraph. [EA-001](ACLARACIONES_ACADEMICAS.md) · [Roadmap](PLAN_ENTREGA2.md#roadmap)

## Contexto de diagnóstico en laboratorio

E2-06 suma dos llamadas aisladas a Ollama local. El analista recibe el contexto acotado y el reviewer recibe además su propuesta. Una verificación por código controla identidad, citas, catálogo y materiales antes de la llamada semántica. El workflow fijo gestiona cuotas, routing y checkpoints. La autorización y los efectos corresponden al dominio, y los casos con contexto real de diagnóstico conservan el bloqueo de acreditación. [Especificación E2-06](SPEC_DIAGNOSTICO_LLM.md)

Las referencias del inbox de órdenes apuntan a B1. El adaptador E2-05 obtiene lecturas de planta por los contratos de tools y recupera documentos con FTS. Un ensamblador puro selecciona evidencia, antecedentes y citas verificadas y registra la cobertura y los recortes. El workflow persiste el contexto en su checkpoint y reserva las decisiones al servicio de dominio. Este modo usa fixtures HTTP y dobles en laboratorio, con la acreditación bloqueada. [Context Builder](SPEC_CONTEXT_BUILDER.md#contexto-de-diagnóstico-e2-05) · [Workflow](SPEC_WORKFLOW_ORDENES.md#integración-de-e2-05-en-laboratorio)

## Circuito persistente de seguridad

El [Dockerfile](../Dockerfile) instala el proyecto con pip sobre Python 3.12 y ejecuta `python -m sistema.security_integrated`. El [entrypoint](../src/sistema/security_integrated.py) abre SQLite, carga Whisper, inicia el worker de notas, conecta MQTT y activa el monitor de estado y el heartbeat. Con `PIA3_ENABLE_OUTBOX=1`, valor del [Compose](../docker-compose.yml), inicia los publicadores persistentes. La imagen usa `0` como valor por defecto.

```mermaid
flowchart LR
    N["MQTT · planta/recorridas"] --> R["Validación NotaRecorrida"]
    R --> DB["SQLite · notas"]
    DB --> W["Worker persistente"]
    W --> H["HTTP · descarga del WAV"]
    H --> V["Validación WAV"]
    V --> S["STT local · Whisper small"]
    S --> D["Detector S1–S4"]
    D --> T["Transacción · completa nota y encola mensajes"]
    T --> O["SQLite · outbox"]
    O --> P["Worker outbox · MQTT QoS 1"]
    P --> M["sistema/eventos y sistema/tablet"]
```

### Entrada, procesamiento y contrato

1. [MQTT](../src/sistema/mqtt_client.py) se suscribe a `planta/recorridas` al conectarse. El [router](../src/sistema/nota_router.py) valida el JSON con `NotaRecorrida` y requiere `audio_url`. La [entrada persistente](../src/sistema/persistent_ingress.py) guarda el payload en SQLite. El [almacén](../src/sistema/note_store.py) deduplica por ID de nota.
2. El [worker de notas](../src/sistema/persistent_worker.py) reclama una nota elegible. El [procesador](../src/sistema/security_persistent_processor.py) llama al [pipeline](../src/sistema/security_pipeline.py). El [cliente de audio](../src/sistema/audio_service.py) consulta la ruta bajo `/media/audios/` en la API de planta, limita la lectura a 20 MiB y verifica la cabecera RIFF. El [servicio de transcripción](../src/sistema/transcription_service.py) exige WAV mono, 16 kHz y 16 bits y rechaza transcripciones vacías. El [adaptador Whisper](../src/sistema/whisper_adapter.py) transcribe en CPU, INT8 y español con vocabulario técnico para recorridas. El arranque carga un único modelo preparado para recorridas y tablet. Selecciona `small` por defecto y admite `base` por configuración explícita. [Validación STT](VALIDACION_STT_SEGURIDAD.md)
3. El [detector](../src/sistema/security_detector.py) normaliza y segmenta el texto, aplica patrones y trata negaciones. Detecta S1 (proyección de agua a presión), S2 (olor a gas), S3 (humo o fuego) y S4 (persona lesionada). La decisión se toma con reglas locales. El código de referencia recorre coincidencias posteriores y contempla negaciones coordinadas.
4. Los [mensajes de seguridad](../src/sistema/security_messages.py) generan un `EventoSistema` de tipo `AlertaSeguridad` por condición y un `MensajeTablet` por nota con hallazgos. El aviso pide aplicar el procedimiento de emergencia y avisar por radio al supervisor, con `espera_respuesta=False`. Conservan el timestamp y la referencia de la nota y usan IDs deterministas.

El paquete oficial `planta_contrato` se instala con pip desde la referencia de [pyproject.toml](../pyproject.toml). Los modelos Pydantic oficiales validan la nota entrante y construyen los eventos, avisos y latidos. Los tópicos se toman de `Topicos`.

### Persistencia, recuperación y publicaciones

El Compose monta `pia3_datos` sobre `/app/data_runtime`. Las notas y la [outbox](../src/sistema/security_outbox.py) comparten `seguridad.sqlite3`. La [transacción](../src/sistema/security_transaction.py) completa la nota e inserta los mensajes juntos. Ante un fallo se revierte la operación. Una nota sin condiciones de seguridad se completa sin generar mensajes.

Al iniciar, ambos workers recuperan filas con operaciones interrumpidas. Las notas y las publicaciones usan reintentos programados con un tope de tres intentos. La outbox expone una operación de reactivación de envíos agotados. El [worker de outbox](../src/sistema/outbox_worker.py) llama al [publicador](../src/sistema/outbox_publisher.py), que espera el acuse MQTT de QoS 1 antes de confirmar el envío en SQLite. Si falla la confirmación local después del acuse, puede haber un reenvío con el mismo ID. La suscripción de entrada usa QoS 0 por defecto.

El heartbeat publica `EstadoSistema` en `sistema/estado` con QoS 1 cada 30 s mientras MQTT esté conectado. En otro hilo, el monitor comprueba una ruta TCP a través de `enlace:3128`; el latido lee la captura vigente en memoria. La primera publicación depende de que termine la carga inicial de Whisper y se conecte MQTT. Puede preceder al primer sondeo. El contador suma transferencias externas aún sin confirmación y el conjunto de fuentes actual está vacío. Los carriles MQTT y la memoria PostgreSQL funcionan en la LAN. [Semántica y límites](SPEC_CONTINUIDAD_OPERATIVA.md)

### Red y recursos

`agente-planta` está solo en la red externa `planta-lan` y lleva la etiqueta `academia.planta: pc`. Usa `broker:1883` y `http://sim:8100` en esa red. El acceso externo usa `HTTP_PROXY` y `HTTPS_PROXY` en `http://enlace:3128`, con `NO_PROXY=broker,sim,localhost,127.0.0.1`. Compose monta los pesos STT preparados en `/modelos-stt` en solo lectura. El directorio del host persiste entre escenarios del corrector. El agente tiene 2 CPU y 2 GiB de memoria en Compose.

[main.py](../src/sistema/main.py), [security_runtime.py](../src/sistema/security_runtime.py), [security_worker.py](../src/sistema/security_worker.py), [security_processor.py](../src/sistema/security_processor.py), [security_publisher.py](../src/sistema/security_publisher.py) y los scripts de humo son puntos de entrada o rutas alternativas. El servicio de Compose usa el circuito persistente descrito arriba. La evidencia de auditoría y sus límites se registran en el [plan](PLAN.md).

## B1 en el Issue #13

El entrypoint de Compose suscribe lecturas de sensores y energía y entrega las tramas a un worker separado. Los partes confirmados generan un trabajo en la misma transacción que guarda la respuesta definitiva. Sensores y partes producen decisiones persistidas por equipo. El worker de eventos valida `EventoSistema` y guarda el payload y su evidencia mínima en una transacción SQLite. Los carriles de seguridad, tablet y B1 tienen publicadores independientes que confirman QoS 1 tras el ACK de MQTT. El enriquecimiento añade tendencias y fotos fuera de esa transacción. [Diseño B1](SPEC_CLASIFICACION_B1.md)

La corrida oficial obtuvo 75,0/100 y B1 5,83/10 en los dos escenarios obligatorios. Conservó B2, F1, F2 y las eliminatorias y registró dos bloqueos de SQLite en el procesamiento de sensores y el encolado B1. El ensayo con broker real y fuentes de planta controladas corroboró recuperación de episodios, evidencia y envío pendiente. La cobertura de alertas por voz bajo saturación sigue abierta. [Evaluación B1](EVALUACION_B1.md)

## PostgreSQL en el Issue #15

El arranque estándar de Compose incluye PostgreSQL 16 con pgvector 0.8.7, en `planta-lan` y con la etiqueta `academia.planta: pc`. El servicio usa `postgres:5432` dentro de la red de planta y tiene el volumen `pia3_postgres` en `/var/lib/postgresql/data`. Su límite de 1 CPU y 1 GiB deja el total de la solución en 3 CPU y 3 GiB, dentro del máximo de 4 CPU y 8 GB. [Compose](../docker-compose.yml)

El rol de administración crea la extensión `vector` y un rol de aplicación con permiso de conexión a `pia3` y acceso a la extensión. La inicialización 001 se ejecuta en un volumen nuevo y admite reaplicación como administrador. El healthcheck comprueba autenticación por TCP y presencia de la extensión. El cliente psycopg lee la configuración cuando un consumidor abre una conexión. El agente carece de una dependencia de arranque con PostgreSQL y la base valida sus credenciales en su propio entrypoint. [Inicialización 001](../infra/postgres/001-vector.sql) · [Cliente psycopg](../src/sistema/postgres.py)

SQLite sigue siendo la fuente de notas, partes, episodios, evidencia y outbox. PostgreSQL separa la vista conversacional por nota en `memoria.partes` de la ingesta documental en el esquema `rag`. [Decisión DT-03](DECISIONES_TECNICAS.md#dt-03--conservar-sqlite-e-integrar-postgresql-16-con-pgvector)

El worker de partes descarga fotos después de preparar el mensaje de tablet. El contexto del parte y sus versiones conservan los metadatos que se proyectan en memoria. Los binarios se deduplican por SHA-256 en SQLite y se guardan junto al parte y su outbox. La descarga tiene su propio aislamiento dentro del presupuesto del turno. [Parte por voz](SPEC_PARTE_VOZ.md#fotografías)

## Inferencia local experimental en el Issue #37

El `WorkerPartes` puede consultar Ollama por HTTP desde su cadena de LangChain después de derivar el plan fundamentado. El adaptador tiene un aislador propio y devuelve filas propuestas. El worker usa la misma persistencia transaccional y confirmación humana. La recepción MQTT, la detección S1–S4, la clasificación B1, el heartbeat y sus outboxes siguen sus flujos independientes.

El perfil `llm-experimental` conecta Ollama solo a `planta-lan`, con 1 CPU y 4 GiB. La bandera del agente se activa por separado en el laboratorio. Las marcas `latencia_nota` y `parte_runtime` enlazan recepción, cola, audio, STT, contexto, validación, persistencia y acuse del broker mediante IDs. En el ensayo con Qwen real, la nota clara cerró por fallback y un S4 independiente llegó al broker durante una generación diagnóstica. [Mini spec](SPEC_AGENT_RUNTIME.md#experimento-ollama-del-issue-37) · [Validación](VALIDACION_LLM_LOCAL.md)

## Memoria conversacional en el Issue #17

SQLite registra una revisión pendiente en la misma transacción que cambia la nota, el parte o una respuesta. Un hilo independiente extrae una captura consistente, cierra la lectura SQLite y escribe en PostgreSQL. El reconocimiento local sigue al commit remoto y las revisiones menores o repetidas se descartan en PostgreSQL. La consulta por ID devuelve el documento remoto y el estado de sincronización respecto de SQLite. [Mini spec y política de memoria](SPEC_MEMORIA_CONVERSACIONAL.md)

## Tools de consulta en el Issue #19

El registro valida los argumentos antes de llamar a los handlers y publica JSON Schema de entrada y salida. Cada consulta HTTP reutiliza `ClientePlanta` con un lector que restringe destino, ruta, tamaño, plazo y reintentos. Inventario, stock de referencia, materiales y tareas se leen del recurso oficial empaquetado. La ruta de consulta es independiente del arranque y de los consumidores actuales de `ClientePlanta`. [Mini spec y catálogo](SPEC_TOOLS_PLANTA.md)

## Servidor MCP en el Issue #21

El servidor stdio es un proceso que el cliente inicia por sesión. Publica `consultar_equipos` y `consultar_stock` con los esquemas exactos del registro y delega en el catálogo con dos trabajos simultáneos como máximo. Usa la misma imagen que el agente. El agente y PostgreSQL conservan su arranque independiente. [Mini spec MCP](SPEC_MCP.md)

## Ingesta documental en el Issue #23

Un operador exporta un paquete desde el SHA oficial y activa la ingesta con `python -m sistema.rag_ingest`. El proceso valida las fuentes, prepara un chunk por sección u orden, y publica una versión completa de forma atómica. PostgreSQL construye un índice textual en español y separa los vectores por corpus, identidad del modelo y ámbito de uso. Ollama prepara los embeddings experimentales de BGE-M3 por CPU antes de la transacción de escritura. La indexación y la inferencia de prueba se ejecutan fuera del arranque del agente. Los espacios operativos requieren autorización del modelo. [Mini spec RAG](SPEC_RAG_INDEXACION.md)

## Recuperación documental en el Issue #25

`buscar_manuales` reutiliza el catálogo de tools e inicia el recuperador PostgreSQL al recibir una consulta válida. La ruta predeterminada es FTS. Coseno y RRF comparten sus filtros y leen las citas del corpus en transacciones de solo lectura. La evaluación de Novit puede seleccionar explícitamente un espacio experimental desde su propio proceso. MCP conserva su allowlist de dos tools. [Contratos y ranking](SPEC_RAG_RETRIEVAL.md) · [Evaluación](EVALUACION_RAG.md)

## Context Builder en el Issue #27

El ensamblador recibe datos tipados ya obtenidos, selecciona fuentes y turnos por tarea, alcance y revisión, y coloca la nota original al final. Un resultado distingue instrucciones confiables, datos externos y decisiones de compactación. El módulo es independiente de los workers y admite un contador de tokens del futuro consumidor. [Contratos, autoridad y prueba Docker](SPEC_CONTEXT_BUILDER.md)

## Runtime del parte en el Issue #29

`WorkerPartes` ejecuta una `RunnableSequence` por turno con extracción o interpretación, Context Builder y validación estructurada. La cadena produce un plan y el worker entrega la persistencia al almacén existente. SQLite registra la reserva del turno, el consumo y el estado, junto con mensaje y outbox cuando corresponde. El circuito de seguridad conserva sus propios workers y el catálogo del parte tiene una caché independiente. [Mini spec y evidencia](SPEC_AGENT_RUNTIME.md)

## Dominio de órdenes en el Issue #47

El paquete [sistema.ordenes](../src/sistema/ordenes/) reúne propuestas sin autoridad, hechos tipados con procedencia, evaluación determinista, transiciones y proyección oficial. Usa el mismo catálogo empaquetado que las tools y lee directamente los numerales de precio y cantidad como decimales. El saldo y los compromisos llegan en un snapshot operativo separado. Una evaluación favorable informa una intención. La transición a Aprobada exige una liberación acreditada por el servicio responsable para esa revisión y ese plan.

El adaptador genera `OrdenSistema` con los modelos del paquete oficial. El laboratorio E2-04 conecta los escalados al dominio y al almacenamiento de órdenes. [Reglas y contratos](SPEC_APROBACION_ORDENES.md) · [Workflow](SPEC_WORKFLOW_ORDENES.md)

## Persistencia de órdenes en el Issue #49

SQLite conserva el escalado B1 y la entrega local. Un relay explícito transfiere su evento y evidencia por revisión a `ordenes` en PostgreSQL. El servicio de dominio controla la revisión, revalida los recursos, registra el resultado original de cada comando y confirma reservas y outbox junto con la transición. El checkpoint de ejecución usa el identificador del incidente y reanuda a partir de los comandos confirmados. [Persistencia, límites y migración](SPEC_PERSISTENCIA_ORDENES.md)

## Orquestación de órdenes en el Issue #51

El modo explícito de laboratorio de `sistema.security_integrated` lleva escalados B1 desde SQLite hasta un cursor PostgreSQL por incidente. Contexto, diagnóstico y reviewer son puertos tipados con dobles. La máquina de estados registra el próximo efecto antes del commit de negocio y reconcilia su resultado después. El arranque habitual de Docker ejecuta E1 y el modo de laboratorio verifica la salida en el outbox. [Workflow implementado](SPEC_WORKFLOW_ORDENES.md#implementación-de-e2-04)

## Validación de cambios

GitHub Actions ejecuta la suite habitual con dobles y con el corpus oficial verificado. Comprueba procedencia del contrato, analiza el código y las dependencias, examina el historial en busca de secretos y resuelve Compose con la plantilla de entorno. Los ensayos con servicios, modelos e infraestructura de la planta conservan sus entornos de ejecución dedicados. [Pipeline de CI](DEVSECOPS.md)

El build Docker aplica las mismas constraints operativas que la CI. La evaluación de Entrega 1 identifica la imagen, su inventario Linux y la revisión de la planta oficial. El laboratorio conserva los alias lógicos de red de los servicios y asigna nombres físicos y medios de almacenamiento propios. [Evaluación final](EVALUACION_FINAL_ENTREGA1.md)

## Arquitectura propuesta para completar Entrega 1

- **Parte de voz y tablet.** Seguir la validación de extracción, aclaraciones, fotos y confirmación sobre el flujo integrado. La latencia integral con voz de campo queda pendiente. [Evaluación del Issue #31](EVALUACION_PARTE_ISSUE31.md)
- **RAG semántico operativo.** Confirmar la autorización del modelo y seleccionar un espacio operativo para los consumidores que correspondan. El contexto del parte usa las lecturas de su propio flujo.

El análisis completo de las causas de un escalado y la generación de órdenes de trabajo corresponden a entregas posteriores.

Estos circuitos propuestos están pendientes en la implementación inspeccionada. El alcance y la secuencia se mantienen en [PLAN.md](PLAN.md).
