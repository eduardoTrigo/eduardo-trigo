# Runtime del parte por voz · Issue #29

El Anexo de Entrega 1 exige condiciones de corte, presupuesto de pasos y tokens, timeout global por nota y salida estructurada validada a `FilaParte`. El núcleo del parte usa LangChain en las dos entradas de `WorkerPartes`, una nota transcrita y una respuesta persistida del operador. [Issue #29](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/29)

## Cadena y contratos

Cada entrada usa una `RunnableSequence` real. La primera etapa deriva candidatos y verifica las reglas de área, o interpreta una respuesta con las reglas de aclaración y corrección existentes. La segunda ensambla el contexto de una propuesta o pregunta. La tercera valida el `MensajeTablet` y admite una interfaz opcional de propuestas de extracción. Se reutilizan `extraer_parte`, `verificar_lectura`, `preguntar`, `resolver` e `interpretar_respuesta`. [Cadena del parte](../src/sistema/part_agent.py) · [RunnableLambda de LangChain](https://reference.langchain.com/python/langchain-core/runnables/base/RunnableLambda)

El Context Builder recibe el catálogo del turno y el historian ya consultado al verificar los candidatos. La caché del turno evita lecturas duplicadas. Se reutilizan los modelos y la paginación del catálogo y se preservan los metadatos de un historial incompleto. Las fuentes opcionales de memoria remota y RAG quedan fuera de este flujo. [Mini spec del contexto](SPEC_CONTEXT_BUILDER.md)

Las filas se validan estrictamente con el contrato oficial y se comprueban valores finitos y unicidad de equipo y variable. Una propuesta del adaptador debe coincidir con las filas fundamentadas por la extracción local. El estado, las dudas, el ID, el timestamp y el mensaje se determinan en código. Las fotos permanecen en la nota original y su asociación por fila sigue el alcance de la mini spec del parte. SQLite revalida el turno humano y confirma el parte junto con la evidencia B1. Las cadenas devuelven planes, y `AlmacenPartes` conserva la transacción de borrador y outbox.

## Presupuesto y deadline

| Control | Valor provisional |
| --- | --- |
| Tiempo activo acumulado por nota | 10 s |
| Margen de cierre | 250 ms |
| Pasos por nota | 48, con un paso reservado para cierre |
| Entrada de contexto | 4.200 tokens aproximados por contexto y 20.000 bytes |
| Entrada y salida acumuladas del adaptador | 16.800 y 3.600 tokens presupuestados |
| Reserva de salida por llamada | 900 tokens |
| Reintentos | 1 compartido por nota |
| Interacciones humanas | Límite persistido de 3 del flujo del parte |

`PresupuestoEjecucion` valida tipos y permite configurar los límites al crear el worker. Por turno se fija un deadline monotónico con el tiempo que restaba a la nota. Incluye selección SQLite, reserva, catálogo, historian, extracción, contexto, validaciones, preparación y la transacción final. Se comprueba el tiempo y el número de pasos antes de cada operación. El HTTP recibe el menor plazo entre 2 s y el tiempo disponible para lectura. El historian del parte usa un solo intento por llamada HTTP y el runtime controla su reintento. Una caída recuperable del historian conserva la evidencia de indisponibilidad para las reglas de dominio.

El contador del Context Builder mide una aproximación del JSON. La ruta determinista consume cero tokens de inferencia. Antes de solicitar una propuesta, el runtime descuenta la estimación de entrada y reserva la salida. Si el adaptador informa ambas cantidades reales, ajusta el asiento y comprueba los topes. Los intentos sin medición conservan el cargo provisional. El log distingue los tokens reales de estos cargos y registra costo nulo cuando se desconoce.

Una sola operación aislada por worker puede seguir en vuelo. Si deja de responder, el worker abandona la espera y descarta cualquier resultado tardío. Ese hilo carece de acceso a los métodos de persistencia del parte. Mientras siga ocupado, el runtime evita abrir otro hilo para suplirlo. Las lecturas HTTP también tienen límites propios. SQLite tiene espera por bloqueos acotada, un *progress handler* para la transacción normal y una comprobación previa al commit. El commit nativo puede terminar después de esa comprobación durante un bloqueo de E/S. El cierre seguro tiene un intento acotado de registrar revisión manual, incluso al agotar el tiempo de trabajo.

El límite no equivale a 10 s de latencia total de la recorrida. La cola previa, la descarga, la transcripción inicial y el STT de una respuesta de voz conservan sus propios mecanismos. Algunas dependencias síncronas y el cierre nativo no ofrecen cancelación forzosa. [Código de presupuesto](../src/sistema/execution_budget.py) · [SQLite y progress handler](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.set_progress_handler)

## Recuperación y estados

La tabla aditiva `ejecucion_partes` reserva el turno en SQLite antes de procesarlo. Identifica al dueño y bloquea dos ejecuciones concurrentes de la misma nota. El consumo y resultado se actualizan en el mismo commit del parte, la respuesta y el outbox. Una base previa comienza con sus interacciones operativas y sin consumo histórico medido. Una reversión conocida registra el consumo y permite recuperar la misma tarea con el presupuesto restante. Si vence la reserva de una ejecución interrumpida y su consumo exacto se desconoce, se agota el plazo restante y la nota pasa a revisión manual.

La espera humana queda como `espera_operador` entre turnos. La espera de STT tiene su estado separado. Los duplicados, mensajes desfasados y mensajes desconocidos se clasifican en SQLite y evitan invocar la cadena. Una propuesta válida produce borrador o aclaración pendiente. Los cortes, incluidos pasos, timeout, cancelación y salida inválida sin recuperación, llevan a `revision_manual`. `sin_contenido` conserva la clasificación del dominio.

El fallback reutiliza las filas deterministas solo después de verificar el tiempo y los pasos disponibles. Una salida con acciones o una propuesta sin evidencia se rechaza. El adaptador carece de acceso a herramientas y sus salidas carecen de campos de confirmación o escritura. El Enunciado requiere la lista cerrada de Novit. Los materiales consultados incluyen modelos de demostración y carecen de autorización verificable para el LLM del parte. El despliegue funcionó en modo determinista. La interfaz opcional se ejercitó con dobles de prueba.

## Seguridad y trazas

LangChain se carga en el worker de partes. Seguridad, STT, MQTT, heartbeat, B1 y outbox de alertas conservan sus workers e interfaces. El cliente HTTP del parte tiene su propia caché. La cadena deshabilita el tracing de LangSmith y registra eventos `parte_runtime` con nota, ejecución, etapa, modo, identidad del adaptador, herramientas y argumentos acotados, duración, consumo, reintentos, resultado, motivo y fallback. La traza omite el texto de la nota, prompts y salidas de un modelo. Las instrucciones confiables del Context Builder permanecen separadas de las fuentes externas.

## Ejecución de pruebas

```bash
python -m pytest -q tests/test_agent_runtime.py tests/test_part_workflow.py tests/test_part_clarification.py
```

La prueba temporal habilita S1 mientras una lectura queda bloqueada y confirma que la entrega tardía carece de efecto en el outbox de partes. La prueba de recuperación verifica que un rollback conserva el consumo y que un turno desconocido ya vencido se detiene sin reiniciar el trabajo. Las pruebas de concurrencia verifican una sola reserva y una única publicación.

Para reproducir el borrador aislado en PowerShell, reutiliza la imagen del agente y monta el código de este checkout. El ejemplo crea una nota de prueba y valida el mensaje de outbox. La prueba de la suite `test_cadena_real_persiste_consumo_y_requiere_operador` también envía la confirmación humana y verifica la reanudación.

```powershell
$src = (Resolve-Path src).Path
@'
from datetime import datetime, timezone
from planta_contrato import MensajeTablet, NotaRecorrida
from sistema.note_store import AlmacenNotas
from sistema.part_store import AlmacenPartes
from sistema.part_worker import WorkerPartes
from sistema.security_outbox import OutboxSeguridad
from sistema.security_transaction import completar_con_alertas

notas = AlmacenNotas("/tmp/parte-i29.sqlite3")
OutboxSeguridad(notas.ruta)
bandeja = OutboxSeguridad(notas.ruta, borradores=True)
partes = AlmacenPartes(notas, bandeja)
ts = datetime.now(timezone.utc)
nota = NotaRecorrida(id="NOTA-I29", ts=ts, operador="prueba", audio_url=None, recorrida_id="REC-I29")
catalogo = {"equipos": [{"tag": "B-102", "tipo": "bomba", "nombres": ["la dos"],
                        "manometro_local": {"unidad": "psi"}}], "sensores": []}
worker = WorkerPartes(partes, lambda: catalogo)
assert notas.guardar(nota) and notas.reclamar_siguiente() == nota
assert completar_con_alertas(notas, nota.id, [], None, transcripcion="La dos en 1640 de descarga")
assert worker.procesar_siguiente()
mensaje = MensajeTablet.model_validate_json(bandeja.reclamar()["payload"], strict=True)
assert mensaje.ts == ts and mensaje.espera_respuesta and mensaje.pantalla.filas[0].valor == 1640
assert partes.obtener(nota.id).estado == "borrador_pendiente"
print(partes.estado_ejecucion(nota.id).consumo.model_dump_json())
'@ | docker run -i --pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=32m `
  --cpus 0.5 --memory 512m --mount "type=bind,source=$src,target=/verificacion/src,readonly" `
  --env PYTHONPATH=/verificacion/src eduardo-trigo-agente-planta:latest python -
```

La comprobación Docker reutilizó la imagen habitual con `src/` montado en solo lectura, `--network none` y SQLite en tmpfs. Una nota de prueba produjo un borrador válido en el outbox. Una respuesta humana de prueba cerró el parte. La cadena fue `RunnableSequence` y el consumo registrado fue de 9 pasos, 493 ms activos, 571 tokens aproximados de contexto, cero tokens de inferencia y una interacción. Docker usó LangChain 1.5.2 y langchain-core 1.8.5. La suite local usó LangChain 1.5.2 y langchain-core 1.8.4. El contenedor de prueba tuvo límites de 0,5 CPU y 512 MiB. [Pruebas del runtime](../tests/test_agent_runtime.py)

La suite habitual con el corpus oficial dio 577 aprobados y 19 omitidos, incluidas 18 pruebas nuevas. PostgreSQL y memoria dieron 6 aprobados en la instancia aislada. Catálogo y MCP dieron 6 aprobados con el simulador y la imagen existentes. También pasaron `docker compose config --quiet` y `git diff --check`.

## Diagnóstico de mantenimiento E2-06

El workflow de órdenes usa un adaptador que comparte con el parte la verificación de identidad del motor y la lectura HTTP acotada. Gestiona sus propias cuotas, contratos y prompts de diagnóstico y revisión. Se invoca por el modo de laboratorio explícito. Las llamadas de mantenimiento quedan fuera del circuito de seguridad y del plazo por nota del parte. [Especificación E2-06](SPEC_DIAGNOSTICO_LLM.md) · [Mediciones](VALIDACION_LLM_LOCAL.md#evaluación-experimental-de-diagnóstico-e2-06)

## Experimento Ollama del Issue #37

El entrypoint `sistema.security_integrated` inyecta un proveedor experimental en `WorkerPartes` solo con `PIA3_LLM_EXPERIMENTAL=1`. El proveedor usa Ollama 0.40.19, imagen oficial fijada por digest, y únicamente `qwen3.5:2b`, manifiesto `sha256:0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a`. La autorización académica del modelo está pendiente. La preparación de los artefactos requiere una autorización de infraestructura separada.

El adaptador verifica la versión y el digest local antes de enviar datos a `POST /api/chat`. Envía una instrucción fija como mensaje de sistema y el contexto como mensaje de usuario. La sección de entrada actual contiene datos operativos. Los documentos, memoria y resultados de consulta son evidencia. Toda la entrada serializada se trata como datos. La solicitud usa JSON Schema con las filas de `SalidaModelo`, `stream=false`, `think=false`, temperatura cero, ventana de 8192 tokens, sin truncado ni desplazamiento de contexto, CPU y hasta 900 tokens de salida. El modelo solo propone filas. El agente valida el contrato, contrasta las filas con las mediciones fundamentadas y conserva la confirmación humana.

El presupuesto activo acumulado por nota sigue siendo 10 s, 48 pasos, 4200 tokens estimados de contexto, 16 800 de entrada acumulada, 3600 de salida acumulada, un reintento compartido y tres interacciones humanas. El tramo experimental usa como máximo 4 s por intento y deja 1 s adicional para el flujo determinista, además de la reserva existente de 250 ms para cierre. Un intento sin ambos contadores válidos conserva las reservas estimadas y su consumo real queda desconocido. La indisponibilidad puede agotar el reintento compartido. Una propuesta inválida, truncada, incompatible o fuera del presupuesto se descarta. El plazo global y la cancelación conservan la recuperación durable y la derivación a revisión.

La latencia integral se correlaciona por ID desde la emisión real del simulador hasta el PUBACK correspondiente durante la evaluación. El timestamp de la nota corresponde al dominio de la planta. Las duraciones en un proceso usan reloj monotónico. La espera humana se observa aparte y no consume tiempo activo. El plazo del agente corta el procesamiento automático del parte a partir de su turno transcrito y deja constancia persistente. La cola, el audio, el STT y el despacho MQTT tienen sus propios controles y se incluyen en la medición integral. La evaluación de S1–S4 usa su propio plazo oficial de 30 s reales y su ruta independiente. Las trazas incluyen identificadores, etapas, tiempos, presupuesto y resultado, sin audio, texto ni propuestas.

El perfil `llm-experimental` usa solo la red interna oficial, sin publicar puertos, y monta los pesos preparados en solo lectura. Tiene un modelo cargado, una inferencia concurrente y una plaza en la cola de carga. Ollama dispone como máximo de 1 CPU y 4 GiB. El total configurado con agente y PostgreSQL es 4 CPU y 7 516 192 768 bytes. La cancelación local descarta resultados tardíos. En el ensayo CPU, el motor recuperó el slot tras el timeout y el worker conservó el borrador fundamentado. La carga en caliente y el límite de generación se comprobaron con el ejecutable oficial. La generación de 64 tokens tardó 12,45 s con el motor caliente. Esta medición mantiene justificado el respaldo y el modo experimental desactivado. Se mantiene DT-05. [Validación y preparación](VALIDACION_LLM_LOCAL.md) · [Contrato de chat en la versión fijada](https://github.com/ollama/ollama/blob/v0.40.19/api/types.go) · [Modelo publicado](https://ollama.com/library/qwen3.5:2b)
