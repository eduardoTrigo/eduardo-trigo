# Especificación del workflow de órdenes · Entrega 2

Un evento `Escalado` inicia un proceso durable de diagnóstico, borrador, decisión y, si se ejecuta el trabajo, cierre. El workflow coordina pasos fijos y delega el análisis abierto y la revisión semántica a componentes agénticos con lectura acotada. El servicio de dominio valida y escribe las transiciones. El circuito local de seguridad tiene prioridad y completa sus publicaciones sin esperar contexto, fotos, modelo, aprobación ni PostgreSQL. Este documento especifica el diseño de E2-02 a E2-11. La implementación, migración, infraestructura y evaluación real quedan en el [roadmap](PLAN_ENTREGA2.md).

## Base durable y acreditación E2-08A

El laboratorio explícito `--acreditacion-operativa` usa una base `pia3_i61_*` en loopback con rol operativo y SQLite de ensayo. Reutiliza `TraspasoB1`, el inbox, el cursor, las reservas y el outbox. Diagnóstico, revisión y hechos se suministran por guion local. Las aperturas de stock se registran mediante `InventarioOrdenes`. La autoridad del sistema y el catálogo empaquetado se configuran en la composición del laboratorio. El resultado del proveedor solo contiene hechos y carece de campos de autoridad, plan alternativo o liberación. Los proveedores reales siguen fuera de este modo. [Persistencia](SPEC_PERSISTENCIA_ORDENES.md)

El trabajo de acreditación identifica la orden y revisión propuestas, la huella del caso y del candidato, la revisión del intento reservada en el checkpoint y su vencimiento. La identidad del trabajo es estable entre reintentos del mismo snapshot. El resultado devuelve identidad e intento. El cursor rechaza un resultado ajeno, tardío o superado por evidencia del inbox. El reclamo del cursor se libera al perder la sesión PostgreSQL. El intento y el presupuesto ya reservados se recuperan del checkpoint. Los incidentes elegibles salen en el orden existente del inbox.

El guion E2-08A declara `autoridad_operativa` y, si aplica, `saldos` de apertura con fuente y autorización. Cada caso usa `hechos_operativos` para continuidad, ejecutor y riesgo. El identificador del SQLite de ensayo empieza con `pia3-i61-` y el archivo está fuera de `data_runtime`. Ejecutar con `python -m sistema.security_integrated --laboratorio-ordenes --acreditacion-operativa --sqlite <sqlite> --guion <json>` y las credenciales del PostgreSQL aislado. El log de ese proceso registra cantidad y antigüedad de incidentes elegibles. El latido sigue reservado a transferencias externas reales. [Continuidad](SPEC_CONTINUIDAD_OPERATIVA.md#aceptación-de-la-cola-y-de-la-sincronización)

Antes de escribir borrador o ejecutar un comando, el flujo contrasta otra vez el snapshot y la vigencia de los hechos. La entrega de evidencia al inbox y las escrituras de ese incidente se serializan durante esta comprobación. Se concilian primero los efectos ya confirmados tras una interrupción. Solo `ServicioOrdenes` decide, compromete reservas y registra los efectos autorizados. Ante hechos insuficientes se conserva espera o revisión con motivo. Daño grave o incertidumbre relevante bloquean la aprobación automática. El outbox conserva sus reglas de despacho y vigencia. El proceso de mantenimiento queda fuera del carril de seguridad S1–S4.

## Diagnóstico y revisión E2-06

El modo de laboratorio incorpora diagnóstico y reviewer estructurados. El checkpoint conserva el análisis, su traza, la revisión inicial cuando hay corrección y el último veredicto. La huella del perfil de E2-06A fija artefacto, cuotas y modo de presentación para toda la vida del incidente, incluida la reapertura por evidencia nueva. Cada llamada reserva las cuotas del contrato elegido antes de ejecutar y la evidencia tardía conserva su consumo. La evaluación de grounding usa solo las fuentes del contexto persistido. Una intención favorable de reparar o inspeccionar pasa por el nodo de acreditación. El cierre F10 también requiere revisión semántica cuando usa el contrato estructurado. [Especificación E2-06](SPEC_DIAGNOSTICO_LLM.md)

### Integración local E2-08B

La invocación separada `python -m sistema.ordenes.operativo --sqlite <SQLite existente>` traspasa escalados B1 confirmados de parte y sensor a PostgreSQL y prepara el contexto con las lecturas autorizadas de planta y FTS. Usa `POSTGRES_*` y `PLANTA_API_URL`. La búsqueda FTS acotada requiere el acceso PostgreSQL por loopback que admite el cliente vigente. La invocación guarda el contexto en espera durable con `diagnostico_operativo_no_acreditado`. La evidencia nueva vuelve a habilitar el contexto en ese mismo modo respetando identidad y presupuesto. Retomar esos checkpoints con un perfil promovido requiere una transición explícita que conserve ambos. Este carril queda fuera del proceso S1–S4.

La composición del workflow con diagnóstico estructurado solo puede avanzar a hechos mediante una admisión explícita del perfil local acreditado y un `AcreditadorOperativo` confiable. Comprueba las trazas contra el perfil. Una reparación requiere veredicto semántico favorable. Una inspección compacta con veredicto `incierto` requiere reproducir las comprobaciones documentales y técnicas sobre el mismo corte y puede ir a `PendienteAprobacion`. Las fotos pertinentes exigen una inspección vigente estrictamente posterior al corte de la evidencia para descartar riesgo. Los hallazgos graves vinculados conservan su veto. E2-06B y E2-07A mantienen sus propias puertas de aceptación. El borrador, las reservas, la decisión y la proyección MQTT usan los contratos existentes de E2-08A. [Fuentes de aprobación](SPEC_APROBACION_ORDENES.md#fuentes-y-validación)

### Central local E2-09

La API de la Central escucha en loopback y reutiliza Starlette y Uvicorn de la instalación existente. Cada credencial Bearer identifica un actor y un rol con vigencia. El servidor carga las huellas de los tokens y las acreditaciones desde un archivo local al arrancar. Los tres roles consultan el listado paginado (`GET /api/ordenes?despues_de=<id>`) y el detalle (`GET /api/ordenes/{id}`), con revisión, motivos, evidencias y referencias del workflow asociado.

`POST /api/ordenes/{id}/decisiones` recibe `comando_id`, `correlation_id`, `revision_esperada`, `accion` y, si corresponde, `motivo`. El planificador usa `aprobar` o `rechazar` y el supervisor usa `cerrar` para trabajo propio ejecutado. El inspector usa `observar`, `aclarar` o `certificar` sobre trabajo contratado. El servicio toma el cierre de la orden persistida y, para aprobar, reevalúa al instante del servidor el snapshot acreditado de la revisión y los recursos de PostgreSQL. Las guardas de evidencia, stock, vigencia, riesgo y motivo siguen en el dominio. La coordinación para reducir inyección o usar stock central depende de una fuente acreditada aún sin conectar a la Central. [Cierre, conciliación y habilita](#cierre-conciliación-y-habilita)

El servicio aplica y audita la transición, registra el resultado idempotente y encola su proyección en una sola transacción. Una aprobación requiere una espera `planificador` cuyo comando confirmado sea el de la revisión pendiente actual y cuyo corte coincida con el inbox. El rechazo sigue disponible si falta ese corte o si la evidencia está en reevaluación. El rechazo consume el cursor asociado en la misma transacción y termina en `rechazada`. Las órdenes anteriores sin un corte verificable quedan bloqueadas para aprobar. Repetir una decisión registrada con el mismo actor, rol y contenido devuelve su resultado almacenado. Reutilizar su ID con otro contenido o enviar una revisión obsoleta devuelve `409`.

Evidencia nueva despierta una orden pendiente y reutiliza el carril de contexto, diagnóstico, revisión y acreditación con su presupuesto, identidad e historial. `ServicioOrdenes` revalida el corte del inbox y registra una nueva revisión `PendienteAprobacion`, aun si las reglas resultan favorables. El snapshot y la publicación se confirman con el comando. El cursor recupera ese resultado si hubo un corte después del commit. Sin acreditación vigente se conserva la orden anterior y se bloquea su aprobación. El detalle de la Central muestra las referencias del caso como pares de evento y revisión.

El responsable provisiona un token aleatorio por actor con `secrets.token_hex(32)` y entrega el token por un canal privado. El archivo local de acceso restringido contiene un arreglo de objetos con esta estructura. `huella` es el SHA-256 hexadecimal de los 64 caracteres del token. Ajustar las fechas a la ventana autorizada y reiniciar la Central al rotar o revocar una credencial.

```json
[{"huella":"<sha256>","autoridad":{"actor_id":"planificador-turno-a","rol":"planificador","acreditacion":{
  "origen":"identidad","referencia":"central-turno-a","revision":"1",
  "observada_en":"2026-12-06T15:00:00Z","vence_en":"2026-12-06T23:00:00Z"
}}}]
```

Con `POSTGRES_*` de la instancia autorizada y su migración 004 aplicada, iniciar `python -m sistema.ordenes.central --credenciales <archivo>`. El siguiente ejemplo PowerShell usa una orden pendiente obtenida del listado y `$token` suministrado por el responsable de identidad.

```powershell
$central = 'http://127.0.0.1:8183/api/ordenes'
$cabecera = @{ Authorization = "Bearer $token" }
Invoke-RestMethod $central -Headers $cabecera
$detalle = Invoke-RestMethod "$central/$ordenId" -Headers $cabecera
$decision = @{
    comando_id = [guid]::NewGuid().ToString()
    correlation_id = $detalle.orden.identidad.correlation_id
    revision_esperada = $detalle.orden.identidad.revision
    accion = 'rechazar'
    motivo = 'Se requiere revisar la ventana de intervención'
} | ConvertTo-Json
Invoke-RestMethod "$central/$ordenId/decisiones" -Headers $cabecera -Method Post -ContentType 'application/json' -Body $decision
```

El recorrido reproducible `test_central_decision_y_checkpoint_tras_reinicio` utiliza HTTP ASGI en proceso, dominio y PostgreSQL reales, con dobles de diagnóstico y hechos. Incluye un fallo antes del commit, reconstrucción de clientes y lectura del cursor desde un proceso nuevo. Ejecutar las pruebas `-k central` de `tests/test_ordenes/test_workflow_postgres.py` con `PIA3_WORKFLOW_INTEGRATION=1` y una base aislada `pia3_i51_*` preparada según la especificación de persistencia.

La integración aislada prueba escalados B1 en SQLite y la espera del contexto en PostgreSQL. En la frontera de decisión usa FTS sobre el corpus oficial, LangChain y el dominio reales, con dobles para las lecturas HTTP, la inferencia, los hechos operativos y el ACK MQTT. Verifica revisión por riesgo, rechazo de trazas y hechos insuficientes y replay sin duplicar efectos. La prueba valida `OrdenSistema` y el tópico del outbox. El despacho con un broker real y la aceptación funcional permanecen pendientes. [Ingreso B1](../tests/test_b1_publication.py) · [Workflow y proyección](../tests/test_ordenes/test_workflow_postgres.py)

## Integración de E2-05 en laboratorio

`ContextoCaso.diagnostico` almacena el contexto tipado en el checkpoint existente. El workflow comprueba identidad y alcance antes de avanzar. El inbox entrega las revisiones de referencia exactas. Un nuevo proceso lee el contexto ya persistido y la evidencia tardía sigue las reglas de reactivación de E2-04. El contexto conserva citas y extractos acotados, referencias de foto e identificadores de origen.

El modo `--laboratorio-ordenes --sqlite <ruta> --guion <ruta> --planta-fixture scripts/datos/planta_contexto_diagnostico.json` exige una base aislada `pia3_i53_*`, loopback y un rol sin permisos administrativos. La opción activa HTTP en memoria con datos de ensayo, consultas FTS reales a PostgreSQL y dobles para el diagnóstico y la revisión. La composición devuelve ausencia de acreditación. El workflow mantiene ese bloqueo para cualquier adaptador que entregue este contexto E2-05. Las reglas de recuperación de comandos preparados y efectos confirmados siguen en el cursor durable. [Entrada del laboratorio](../src/sistema/ordenes/laboratorio.py) · [Pruebas](../tests/test_contexto_diagnostico.py)

Si los datos obligatorios del contexto exceden el presupuesto después de compactar, el nodo guarda `bloqueado` con el motivo `contexto_presupuesto_insuficiente`, la cuota del intento ya reservada y las referencias del caso. El lote continúa con los demás incidentes. Este desenlace es terminal. Un timeout conserva el cursor `contexto` con los intentos ya consumidos y queda sujeto a la política de reintentos. Las entradas inválidas del ensamblador esperan evidencia. Si el escalado persistido impide construir el caso inicial, se guarda `bloqueado` con `entrada_invalida` y se conserva su correlación con el inbox. Los defectos internos, como un resultado inválido del contador de tokens, se propagan con el intento reservado.

## Implementación de E2-04

```mermaid
flowchart TD
    B1[Escalado confirmado en SQLite] --> I[Traspaso e inbox PostgreSQL]
    I --> C[Incidente y contexto]
    C --> D[Diagnóstico y routing]
    D -->|Candidato respaldado| R[Reviewer]
    D -->|F10 aislada| N[Sin orden por ahora]
    D -->|Faltan datos o hay una anomalía coexistente| E[Espera de evidencia]
    R -->|Una corrección por evidencia| D
    R -->|Favorable o inspección justificable para revisión humana| V[Acreditar evaluación y guardar solicitud]
    V --> B[Guardar borrador]
    B -->|Plan publicable| S[Servicio de órdenes]
    B -->|Datos obligatorios ausentes| E
    S --> A[Aprobada]
    S --> P[Pendiente de planificador]
    S -->|Bloqueo sin transición compatible| E
    E -->|Evidencia nueva| C
    E -->|Nuevos hechos autorizados para el trabajo| V
    N -->|Evidencia nueva| C
```

| Nodo | Responsabilidad |
| --- | --- |
| Contexto | Recuperar solo las referencias fijadas para la versión en curso. El adaptador recibe las capturas originales del inbox. |
| Diagnóstico y routing | Validar contrato y referencias. Un F09 requiere un hallazgo corroborado para el equipo raíz y conserva el equipo observado. Un F10 corroborado permite terminar sin orden para esa evidencia si está aislado. Una inspección exige una tarea propuesta y evidencia de aplicabilidad. |
| Reviewer | Aceptar o devolver un motivo. Hay una corrección por revisión de evidencia. La huella de ruta, plan y referencias detecta una propuesta técnicamente repetida. |
| Acreditación y borrador | El adaptador confiable entrega `EvaluacionAprobacion` y `Autoridad`. El workflow coteja identidad, equipo, tareas y materiales con el candidato. El repositorio valida el dominio y solo encola un borrador publicable. |
| Decisión | Solicitar la decisión de `ServicioOrdenes`. Si el automático no confirma y la evaluación acredita una pendiente publicable para el mismo plan, preparar un comando distinto `enviar_revision`. El servicio revalida al ejecutarlo. |

El entrypoint de Docker `sistema.security_integrated` mantiene el flujo E1 en su ejecución habitual. Recorridas, respuestas, sensores y energía conservan sus callbacks y QoS. En laboratorio el relay lee únicamente escalados B1 confirmados en SQLite, incluso antes del PUBACK, y acusa después del commit en PostgreSQL. `SinNovedad` y `AlertaSeguridad` carecen de ruta directa a órdenes. Con `PIA3_CIERRES=1`, la suscripción de cierres se ejecuta en otra sesión MQTT y el procesamiento usa su propio worker. [Entrypoint](../src/sistema/security_integrated.py) · [Contrato MQTT](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/docs/contrato.md)

`thread_id` conserva el `correlation_id` persistido. IDs de evento distintos permanecen separados aunque coincida el TAG, salvo una correlación suministrada explícitamente al inbox. La orden tiene un ID determinista por incidente en E2-04. Antes de escribir, el cursor guarda la entrada exacta del borrador o el `SolicitudComando` completo. El ID de comando deriva del contenido canónico que se va a ejecutar. Si hubo un corte, el orquestador consulta revisión y huella confirmadas antes de invocar de nuevo el efecto. Una sesión PostgreSQL independiente excluye pasos simultáneos sobre ese incidente. Checkpoint, borrador y comando conservan sus propios commits.

El contador de capturas únicas descubre incidentes sin checkpoint y despierta esperas cuando llega evidencia nueva. Las revisiones recibidas tarde se agregan al mismo incidente. Un borrador bloqueado o una orden pendiente se pueden reevaluar bajo el mismo ID y una revisión nueva. Una aprobación ya confirmada conserva su resultado. El fin sin orden por F10 se reevalúa al recibir evidencia nueva del mismo incidente para no perder una anomalía posterior.

Cada intento reserva consumo en PostgreSQL antes de ejecutar. Un corte consume la cuota reservada y un paso completado guarda la medición monotónica. Por defecto cada caso dispone de 32 pasos, 96 s activos, una cuota de hasta 3 s por paso, tres intentos por nodo y un plazo UTC de 24 h. Los adaptadores de solo lectura usan el aislador del runtime de partes. Las escrituras utilizan los timeouts de Psycopg y recuperan primero un resultado incierto. El checkpoint está limitado a 120 KiB y 100 referencias, con límites configurables en el guion. La espera se procesa por invocación explícita y evidencia nueva. No consume trabajo continuo.

El laboratorio se ejecuta contra una base aislada `pia3_i51_*` con `004`, rol operativo, acceso por loopback y un SQLite de ensayo. Inyecta dobles mediante un guion JSON. Cada caso del guion contiene el ID del escalado, `contexto`, `diagnostico`, `revision` y, cuando corresponde, una `preparacion` acreditada. La prueba del entrypoint genera ejemplos reproducibles para parte y sensor. [Prueba del entrypoint](../tests/test_b1_publication.py) · [Contratos del guion](../src/sistema/ordenes/laboratorio.py)

```bash
python -m sistema.security_integrated --laboratorio-ordenes \
  --sqlite /ruta/ensayo.sqlite3 --guion /ruta/guion.json --limite 20
```

Para repetir la matriz, usar dos bases frescas en el mismo laboratorio, por ejemplo `pia3_i51_flujo` y `pia3_i51_fixture`. Aplicar `001` a `004` en ambas y exponer el puerto de prueba con el puente de loopback. Configurar `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER` y `POSTGRES_PASSWORD` del laboratorio. [Preparación de PostgreSQL y puente](SPEC_PERSISTENCIA_ORDENES.md#ensayos-de-laboratorio)

```bash
POSTGRES_DB=pia3_i51_flujo PIA3_WORKFLOW_FIXTURE_DB=pia3_i51_fixture PIA3_WORKFLOW_INTEGRATION=1 \
  python -m pytest -q tests/test_ordenes/test_workflow.py tests/test_ordenes/test_workflow_postgres.py \
  tests/test_b1_publication.py tests/test_mqtt_client.py
```

El transporte de órdenes queda en el outbox persistido del laboratorio. Diagnóstico, contexto y reviewer usan dobles. D1, D2, E3 y F3 requieren evaluación posterior con los componentes reales.

## Diagrama

```mermaid
flowchart TD
    I["D · Validar y enrutar MQTT"] --> S["D · Seguridad local y aviso por radio"]
    I --> B["D · Parte, sensores y respuestas"]
    I --> L["D · Inbox de NotaCierre"]
    B --> E{"D · B1 persistido: Escalado"}
    E -->|No| N["D · Terminar ruta operativa"]
    E -->|Sí| P["D · Ingresar incidente y reunir evidencia"]
    P -->|Foto pertinente sin resultado vigente| V["D · Encolar trabajo visual"]
    V -->|Foto disponible, motor local, presupuesto y capacidad| M["M · Inferencia visual local"]
    V -->|Recurso indisponible o presupuesto agotado| U["D · Visión pendiente o contingencia segura"]
    M -->|Resultado vigente validado| P
    M -->|Fallo o resultado no verificable| U
    U --> A
    P --> A["A · Análisis y propuesta estructurada"]
    A --> H{"D · Clasificar resultado validado"}
    H -->|F10 corroborado| X["D · Registrar diagnóstico sin orden"]
    H -->|F09| F["D · Evidencia y equipo raíz"]
    H -->|Evidencia insuficiente| J["D · Inspección justificada o requerir evidencia"]
    H -->|Causa sustentada| R["A · Reviewer semántico"]
    F --> R
    J -->|Inspección válida| R
    J -->|Faltan datos mínimos| W["D · Espera durable y motivo"]
    W -->|Evidencia nueva| P
    R --> C{"D · Validar citas, BOM y candidato"}
    C -->|Corregible una vez| A
    C -->|Bloqueado| W
    C -->|Válido| D{"D · Borrador y política de aprobación"}
    D -->|Reglas cumplidas y riesgo resuelto| AP["D · Aprobada"]
    D -->|Riesgo grave o incierto, excepción o regla falla| PE["D · PendienteAprobacion y checkpoint"]
    PE --> Q{"H · Decisión del planificador"}
    Q -->|Rechazar| RE["D · Rechazada"]
    Q -->|Aprobar con condiciones verificadas| AP
    AP --> QT["La planta programa el trabajo"]
    QT -->|Publica cierre| L
    L --> K["M · STT local y extracción tipada"]
    K --> T["D · Conciliar cierre y orden · Ejecutada"]
    T --> SUP["H · Supervisor"]
    T --> INS["H · Inspector"]
    SUP --> Z["D · Cerrada"]
    INS --> OBS["D · Observada y solicitud de aclaración"]
    OBS -->|Corrección autenticada| L
    INS --> CF["D · Certificada y habilita"]
```

**D** corresponde a código determinista y **A** a pasos agénticos. **M** es inferencia encapsulada en un paso fijo y **H** es decisión humana autorizada. Cada cambio de negocio publicable genera su proyección MQTT por outbox. Una respuesta de visión actualiza evidencia por versión y despierta la espera correspondiente. Con una imagen ya resuelta se omite reencolar y se continúa a análisis.

## Entradas, routing y contratos

| Entrada / identidad | Ruta y comportamiento |
| --- | --- |
| `planta/recorridas` / `NotaRecorrida.id` | Ingreso persistente y STT local compartido. Si se reconoce S1–S4, `AlertaSeguridad` y aviso con `espera_respuesta=false` salen por su carril actual. Parte confirmado alimenta B1 con su revisión, fotos y mediciones. |
| `planta/sensores/{tag}/{variable}` / muestra y episodio B1 | Validar tópico y `LecturaSensor`, calidad y persistencia de anomalía. B1 produce su `EventoSistema` según clasificación y deduplicación existentes. |
| `planta/respuestas` / `RespuestaOperador.id` y `mensaje_id` | Resolver la conversación dueña del mensaje y una pregunta vigente. Mantener la confirmación del parte en su flujo. Las aclaraciones de mantenimiento solo aportan evidencia, con vinculación al incidente. |
| Evento B1 confirmado / `EventoSistema.id` | Desde SQLite y a partir de `Escalado`, con `ts`, equipo, origen, `parte_id`, `nota_ids`, resumen y evidencia interna. Excluir `SinNovedad` y `AlertaSeguridad` del disparo automático de una orden. Un hallazgo posterior puede generar su propio escalado y vincular la alerta/foto mediante evidencia trazable. |
| `planta/cierres` / `NotaCierre.id` y `orden_id` | Validar el modelo oficial, guardar el ingreso en SQLite y consultar la orden en PostgreSQL. `NotaCierre` trae `ts`, técnico, empresa, audio y fotos. Recuperar el audio de la API local de planta. La transición confirmada conserva el cierre en la revisión y su identidad en el registro de comandos. `audio_url=null`, una orden ausente o una discrepancia de identidad quedan visibles para resolución. |
| Central / comando autenticado | Planificador, supervisor e inspector, con idempotencia y revisión esperada. La tablet del operador conserva su función de conversación. `planta/energia` puede informar cambios operativos, y la recuperación se prueba con apagado abrupto. |

La proyección de salida usa el paquete `planta_contrato` tal como está instalado. `sistema/eventos` publica `EventoSistema`, `sistema/ordenes` publica `OrdenSistema` en cada transición válida, `sistema/estado` emite `EstadoSistema` y la tablet sigue usando `MensajeTablet`. `OrdenSistema` recibe `id`, `ts`, `estado`, `equipo`, `evento_ids`, `tareas`, `detiene_equipo`, `reduce_inyeccion`, `ejecutor`, `repuestos`, `motivo`, `habilita` y `monto_habilita_usd` según corresponda. Cada `Repuesto` solo transmite código y cantidad. Usar códigos reconocidos de tarea, incluidas inspecciones y tareas no estándar catalogadas, o `NO-ESTANDAR` para un trabajo manual sin código reconocido, conforme al Anexo. Validar en laboratorio qué tareas ejecuta el simulador, que resuelve y detiene por catálogo y trata una tarea desconocida como genérica.

El dominio conserva las citas y sus revisiones, causas probables, fuentes y huellas, adjuntos y sus IDs, disponibilidad y costo de material, decisiones y actor, correlation ID, versión de reglas y estado de ejecución. La Central muestra ese detalle interno. Si faltan campos obligatorios del mensaje como ejecutor o impacto verificado, conservar el borrador bloqueado con su motivo. Los booleanos de la proyección representan los hechos acreditados de esa revisión. [Contrato MQTT](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/contrato/planta_contrato/__init__.py) · [Integración](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/docs/contrato.md) · [Simulador](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/sim/planta_sim/simulador.py)

## Diagnóstico, revisión y corte

1. **Ingreso y contexto.** Tomar eventos escalados confirmados y sus revisiones, sin depender del PUBACK de B1. Preservar equipo observado y origen, partes aprobados por el operador, fotos verificadas por hash y asociación, y tendencia del historian con ventana, muestras, unidad, calidad, huecos y marcas de tiempo. Enriquecimiento B1 puede llegar después del evento. Leer evidencia disponible, registrar cobertura y despertar el caso con nuevas revisiones. Aplicar los rangos operativos de planta y filtrar revisiones y equipos del corpus.
2. **Retrieval.** Reutilizar `CatalogoToolsPlanta`, FTS de `RecuperadorPostgres` y extender `construir_contexto` para diagnóstico con datos tipados. Consultar el historial por equipo y ventana, cruzando trabajos y reincidencias. Casos de evaluación incluyen vibración de B-101 tras válvulas (acople), empaquetadura recurrente B-103 (émbolo), válvulas en dos bombas (cartucho de F-201B), cavitación de B-102 (filtro primario) y consumo de aceite B-102 (retén del piñón). Guardar cobertura de paginación, procedencia y ausencias. [Tools](SPEC_TOOLS_PLANTA.md) · [RAG](SPEC_RAG_RETRIEVAL.md) · [Context Builder](SPEC_CONTEXT_BUILDER.md)
3. **Paso agéntico.** Con el LLM autorizado y un conjunto acotado de tools de lectura, devolver causas ordenadas con equipo observado y raíz candidata, referencias a mediciones, fotos e historial, citas de manual vigentes y datos necesarios para confirmar. El esquema permite abstención y un candidato de tareas. El dominio determina sus atributos de material, detención, continuidad y ejecutor desde fuentes estructuradas.
4. **Routing del diagnóstico.** F09 conserva el evento de la bomba y evalúa filtro o tanque aguas arriba. Una orden de reparación se dirige al equipo raíz acreditado. Si falta confirmación, registrar una inspección aplicable y por qué. D2 mide el equipo registrado para la falla y puede omitir una orden correcta en otro equipo. F10 corroborado cierra el caso de diagnóstico sin orden obligatoria y mantiene la trazabilidad del evento. Una lectura contradictoria puede abrir revisión de instrumento sin cerrar otras anomalías coexistentes.
5. **Reviewer.** Obtener hallazgos estructurados sobre concordancia, actualidad y exactitud de las citas, relación entre causas, evidencias y tareas, y validez de repuestos. Un verificador determinista resuelve cada cita al corpus con revisión, sección y aplicabilidad, verifica códigos y cantidades contra BOM y catálogo, y bloquea salidas inválidas. Una reparación sin evidencia suficiente se sustituye por I-VIB o I-VAL si es una inspección aplicable y justificada. Si falta evidencia incluso para formularla, suspender con motivo. Una inspección compacta técnicamente justificada puede llegar al planificador con el veredicto `incierto` visible. La autoridad para liberar permanece en ServicioOrdenes y el planificador.
6. **Borrador y riesgo.** Un candidato validado se proyecta como `Borrador`, seguido de primera decisión por el servicio de dominio. El daño grave, la evidencia relevante de visión no procesada y los demás casos de decisión se tratan según la [spec de aprobación](SPEC_APROBACION_ORDENES.md). Las métricas del flujo capturan utilidad, latencia y decisiones de abstención. Los límites numéricos, ventanas y criterios de frescura operativa se fijarán con las fuentes y pruebas de E2-02/E2-05.

Clasificar errores como transitorios, bloqueos de datos o incumplimientos de esquema/autoridad. Reintentar con retroceso y jitter los transitorios, bajo límite por intento y deadline de tramo. Proponer una revisión correctiva por revisión de evidencia y dos reintentos transitorios por tramo como valores iniciales para medir. Controlar tiempo real con reloj monotónico, preservar consumos y fecha de expiración persistida al retomar y conservar `ts` de planta como dato de negocio. El presupuesto global limita pasos, tokens, tool calls y costo. La espera por enlace, decisión humana o nueva evidencia suspende consumo activo y conserva vencimiento de la evidencia. Detectar loop al repetir estado, argumentos normalizados y hash de evidencia sin progreso o agotar pasos. Tras agotamiento persistir motivo, conservar el caso visible y abrir una nueva ejecución solo con evidencia nueva o acción administrativa registrada.

## Estado, checkpoint y consistencia

| Responsabilidad | Datos y autoridad propuesta |
| --- | --- |
| Estado operativo de Entrega 1 | SQLite conserva decisiones B1, notas, partes, fotos, historial de tablet y outboxes. PostgreSQL mantiene la proyección de memoria por revisión y el corpus indexado. |
| Estado conversacional | Parte y respuestas mantienen sus identidades de nota y mensaje. Una aclaración de órdenes tiene una referencia propia, pregunta vigente y espera vinculada a incidente. El cierre del técnico ingresa por `NotaCierre`. |
| Estado de negocio | PostgreSQL registra incidente, orden, revisión monotónica, eventos asociados, reservas, decisiones, cierres y outbox. El servicio de dominio serializa cambios por orden y recursos compartidos. |
| Estado de ejecución | Checkpoint en PostgreSQL con `thread_id` estable por caso, versión de grafo y esquema, entrada de cada tramo, cursor, condición de espera, deadlines, intentos, resultado y referencias a evidencia. Persistir datos serializables pequeños, sin binarios ni secretos. |

**Correlación.** Generar una sola vez un `correlation_id` al registrar el incidente a partir de su primer evento y persistir el vínculo con `EventoSistema.id`. Asociar eventos relacionados mediante reglas de episodio temporal y causal con equipo raíz/observado. Una orden toma un ID persistente ligado a incidente y ámbito de intervención. Varios eventos podrán enriquecer una orden abierta si cubre el mismo episodio y tareas. Correspondencias dudosas se revisan antes de fusionar. F09 conserva ambos TAG. El cierre se correlaciona con `orden_id` y su ID de ingreso, y el checkpoint con la identidad de incidente. Un incidente nuevo puede generar otra orden después de cerrar el anterior. Las reparaciones, segundos intentos explícitos y nuevas órdenes guardan su relación de origen.

**Frontera SQLite/PostgreSQL.** E2-03 recupera escalados elegibles mediante un barrido reconciliable. El relay copia al inbox por evento y revisión y confirma localmente después del commit remoto. Un corte entre ambos repite la copia y deduplica el ingreso. La revisión inicial contiene el evento y las revisiones siguientes conservan evidencia de contexto. Respaldos de fechas distintas pasan por reconciliación de identificadores y revisiones antes de liberar efectos externos. [Detalle del relay](SPEC_PERSISTENCIA_ORDENES.md#autoridad-y-datos)

**Frontera dominio/checkpoint.** E2-03 asigna IDs globales de comando y vincula cada uno por huella con orden, revisión, acción, autoridad y evidencia. El servicio confirma decisión, reserva y outbox junto con el resultado. El checkpoint propio de Psycopg registra el cursor por separado. En replay el workflow consulta el resultado confirmado del comando y avanza desde ese estado con el mismo `thread_id`. La prueba de E2-03 interrumpe el proceso entre ambos commits. E2-04 debe mantener IDs de comando estables y acotar el número de conexiones y la espera de cada tramo. [Transacciones y recuperación](SPEC_PERSISTENCIA_ORDENES.md#transacciones-y-recuperación)

El workflow conserva la decisión que motivó la revisión humana y la evaluación que autorizó la ejecución. Tras el commit usa el costo confirmado para las revisiones posteriores y conserva la habilita como monto separado. Ante replay recupera el resultado original junto con la evaluación y la liberación autorizadas. [Aprobación y costos persistidos](SPEC_PERSISTENCIA_ORDENES.md#transacciones-y-recuperación)

**Frontera MQTT.** Por transición guardar en el outbox tópico, revisión, payload oficial validado e identidad estables. Un worker reclama con lease, publica con QoS 1 y confirma el envío tras PUBACK. Enviar en orden estricto por orden, sin retención de `sistema/ordenes`; preservar otra ejecución por orden con revisión, lease y exclusión. El PUBACK confirma al broker. Un corte antes de registrar el ACK puede reenviar el mismo payload. El simulador actual dispara con un cambio a `Aprobada` y deduplica un reenvío consecutivo del mismo estado. Una revisión vieja entre estados puede hacerlo retroceder o volver a disparar trabajo. Evitar reenvíos viejos una vez que avance el carril, reconciliar envíos ambiguos y probar sesión, concurrencia y recuperación en integración. El contrato carece de versión pública y ACK aplicacional de la cuadrilla. Un broker con sesión perdida tiene garantías distintas de un reinicio solo del agente.

El servicio promueve una propuesta al confirmar con hechos vigentes los compromisos que controla el dominio. Antes de cada envío de aprobación, el relay verifica con la hora de planta la vigencia, la ventana, el tiempo restante y las reservas que corresponden a esa revisión. Si la ventana aún no comienza o una ejecución anterior sobre el mismo equipo sigue sin conciliar, el relay difiere el envío. Si la autorización vence o ya no cabe la duración técnica, bloquea la aprobación. Un envío incierto conserva el estado y las reservas hasta una conciliación acreditada. Una compensación futura exige evidencia de que nunca se emitió y una transición auditada de invalidación y liberación. Habilitar el flujo en planta requiere verificar tiempos con el consumidor real y acreditar las fuentes externas. [Protocolo de entrega](SPEC_PERSISTENCIA_ORDENES.md#transacciones-y-recuperación)

## Estados y decisiones humanas

E2-02 implementa esta tabla con transiciones puras. E2-03 confirma la revisión, las reservas y la idempotencia entre procesos. Toda aprobación exige una liberación acreditada para el plan y la identidad completos. E2-09 debe autenticar a los actores. El cierre y la habilita llegan como evidencias tipadas del proceso que las produce. [Dominio](../src/sistema/ordenes/estados.py) · [Aprobación](SPEC_APROBACION_ORDENES.md#implementación-del-issue-47)

| Desde | Condición / autoridad | Hacia |
| --- | --- | --- |
| Escalado | Análisis corroborado F10, o candidato válido | Diagnóstico sin orden, o `Borrador` |
| `Borrador` | Verificación automática completa o regla/excepción/bloqueo con plan publicable | `Aprobada` o `PendienteAprobacion` |
| `PendienteAprobacion` | Planificador autenticado, comando válido para la revisión | `Aprobada` o `Rechazada` |
| `Aprobada` | Cierre vinculado, procesado y validado | `Ejecutada` |
| `Ejecutada`, personal propio | Supervisor con revisión de diferencias | `Cerrada` |
| `Ejecutada`, contratista | Inspector con evidencia. Diferencias sin resolver llevan motivo | `Certificada` u `Observada` |
| `Observada` | Aclaración autenticada como nueva evidencia, historial conservado y conciliación | `Ejecutada` para revisión del inspector |
| `Rechazada`, `Cerrada` o `Certificada` | Estados terminales | Consulta de historial |

La Central propia presenta el estado, evidencia, versión, motivos y consecuencias de la orden. Los comandos autentican el rol, validan revisión, persisten actor y motivo, y son idempotentes. El módulo de órdenes y su cola son locales para que revisar o consultar un caso no dependa de la conectividad externa. El rechazo es terminal. Un timeout, reinicio o mensaje duplicado conserva la orden y su estado durable. En `sin-luz` debe quedar demostrada la supervivencia de una orden ya pendiente, inclusive su reanudación, y ausencia de nuevas órdenes para el mismo trabajo.

## Visión y operación offline

Guardar trabajos por ventana y clave estable derivada de imagen, equipo, revisión de evidencia, configuración del motor, pesos y proyector. Conservar referencia a foto local validada, prioridad, estado, próximo intento, lease y resultado tipado. Procesar en orden de ingreso entre trabajos elegibles con foto disponible, motor local apto, plazo y capacidad, incluso durante un corte de Internet. E2-07A aporta el consumidor que verifica el snapshot y la versión del parte. E2-08B conecta ese resultado a la cola y revalida la correlación al acreditar y persistir efectos. La incertidumbre estructural relevante impide la aprobación automática. Una observación sin indicios graves carece de autoridad para resolver antecedentes. [Proveedor visual local](SPEC_VISION_NVIDIA.md#proveedor-local-e2-07a) · [Reglas de aprobación](SPEC_APROBACION_ORDENES.md)

Un worker de evidencia puede registrar después de la alerta las fotos pertinentes de la nota de seguridad y encolarlas aunque todavía no haya Escalado. El hallazgo visual abre una revisión de mantenimiento. La orden sigue requiriendo un escalado de mantenimiento fundado y la validación de dominio. Así, una fotografía de daño en `fuga-sin-enlace` puede llegar a revisión aunque el escenario solo publique la condición S1. La captura, la cola y su disponibilidad quedan fuera de la transacción y del plazo de la alerta.

Al recuperar motor o capacidad, reclamar trabajos locales con su identidad original. Validar vigencia y rechazar respuestas obsoletas por revisión, plazo o identidad. Una inferencia puede repetirse si el proceso se interrumpe antes de guardar la respuesta. La identidad y el checkpoint deduplican el resultado aceptado. Los ensayos con dobles acreditan esta cola y su recuperación. El equipo diseña en E2-08B la sincronización externa de un hecho real, con fuente, destino autorizado, transporte, identidad estable e idempotencia. Solo las transferencias externas durables sin confirmación alimentan `pendientes_sincronizar`. El flujo local puede avanzar mientras se define esa solución. El circuito S1–S4 opera independientemente y debe entregar alerta y aviso en menos de 30 segundos reales. [Continuidad](SPEC_CONTINUIDAD_OPERATIVA.md#aceptación-de-la-cola-y-de-la-sincronización)

## Cierre, conciliación y habilita

1. El ingreso usa `NotaCierre` oficial, QoS 1, sesión persistente y ACK después de SQLite. El identificador de sesión se deriva de `SISTEMA_NOMBRE`, que debe ser único por instancia. Un emisor desconectado puede omitir el cierre en origen. Una colisión de ID conserva ambas cargas y bloquea automáticamente la certificación desde la Central configurada. Audio nulo, medios inválidos o proveedores indisponibles dejan motivo durable. Las esperas por orden o despacho se reintentan sin volver a inferir si la extracción ya está guardada. [Ingreso](../src/sistema/ordenes/cierre_ingreso.py) · [Publicador oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/sim/planta_sim/app.py)
2. El worker contrasta empresa, nota y orden aprobada. Descarga WAV local de hasta 45 segundos y reutiliza el artefacto Whisper configurado para seguridad, `small-536b066` por defecto. Usa CPU INT8, un hilo y un motor separado. La cadena LangChain/Pydantic usa el Ollama local fijado para partes, Qwen3.5 2B Q8_0. Guarda texto, hash de audio, identidad del modelo, referencias a fotos y declaración tipada. MQTT anónimo aporta una declaración, cuya procedencia queda por verificar. La Central muestra el detalle disponible para cotejar con evidencia externa. El supervisor usa `validar_cierre_propio` y el inspector `validar_cierre_contratado`, con `nota_id`, revisión y motivo que documente el cotejo. La revisión confirmada guarda actor, evidencia, comando idempotente y salida MQTT en PostgreSQL. [Worker](../src/sistema/ordenes/cierre_runtime.py) · [Extracción](../src/sistema/ordenes/cierre_agente.py)
3. El supervisor cierra trabajo propio conciliado. El inspector registra la observación con motivo y documenta la respuesta mediante `aclarar`, con motivo, `referencia_aclaracion` y declaración corregida. Una prueba final fallida, indeterminada o ausente impide cierre definitivo y certificación. La Central conserva las revisiones y mantiene un corte de la SQLite de cierres durante la validación de procedencia y la certificación. El contrato fija cinco días hábiles para revisión y respuesta. Queda pendiente la acreditación de un calendario y del canal operativo de intercambio.
4. `--registros-comerciales` de la Central acepta un arreglo local de `RegistroComercial` bajo control del responsable, junto al SQLite de cierres. Cada registro vincula la revisión aprobada con la fecha de inicio, comprobante de ingreso/egreso y, cuando aplica, equipos de vibración de la orden y autorizaciones previas. La referencia del recargo debe acreditar el pedido de la operadora y las horas fuera de horario. La Central rechaza certificar con fuentes faltantes o diferencias pendientes. Ningún dato del simulador privado ni declaración de la contratista acredita horas o precios. [Contrato de datos](../src/sistema/ordenes/certificacion.py) · [CT-SVP-2025](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/datos/documentos/contrato/CT-SVP-2025.md)
5. La liquidación usa `Decimal` y la tarifa vigente al inicio en hora de planta. Excluye conceptos ajenos a la orden, movilización incluida, repuestos sin autorización y horas extra sin permiso. Reconoce por hora la menor cantidad entre registro, declaración y autorización. La movilización histórica sobre precio cerrado exige que figure en la orden, según el límite de alcance del §3.2. `HAB-AAAA-NNNN` se asigna por año de certificación local bajo bloqueo transaccional de PostgreSQL y se conserva junto con el desglose, número, importe y actor. `OT-24-0010` declara una bomba en el archivo de ejemplo y tiene importe de tres. La liquidación aplica USD 280 al equipo indicado, y deja el caso observado. [Casos oficiales](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/datos/documentos/contrato/cierres_ejemplo.json)

### Composición operativa

Con `PIA3_CIERRES=1`, el agente inicia una sesión MQTT de órdenes y un relay separado de la inferencia de cierres. El relay despacha las revisiones en orden, incluyendo `Aprobada`. Antes del envío coteja la liberación y las reservas en PostgreSQL, y verifica energía, disponibilidad, trabajos competidores y capacidad nominal con `GET /api/estado` y `GET /api/planta`. La SQLite de cierres es `cierres.sqlite3` y el carril de seguridad conserva su propio archivo.

El envío de órdenes está disponible con `PIA3_PUBLICAR_ORDENES=1`, incluso
cuando el ingreso de cierres está desactivado. Las órdenes pendientes con
plan completo se publican con su motivo. El catálogo y las fuentes citadas
en el plan permiten proyectar I-VIB y aprovisionar I-VAL en la TX-350.
La proyección conserva las guardas de riesgo, reserva y despacho.

Un cierre propio con diferencias preserva `Aprobada` y expone las diferencias
en la Central. Una nota posterior conciliada puede completar el proceso.
Para cierres propios ya registrados en `Ejecutada` con diferencias,
el supervisor puede rectificar con `rectificar_cierre_propio` sobre una
nota posterior y conciliada, con motivo y revisión esperada.

Los perfiles Compose `ordenes` y `llm-experimental` agregan el relay B1, el
workflow operativo, la Central y Ollama. El lote importa el corpus oficial
configurado por `PIA3_ORDENES_CORPUS`. La ruta `PIA3_ORDENES_CONFIG_DIR` se monta
en solo lectura. La Central usa sus huellas de credenciales e identidad humana.
El perfil operativo usa `historico-compacto` por defecto. Un ensayo emplea su
propio proyecto, red y volúmenes.

La evaluación usa planta y catálogo oficiales para corroborar equipo y alcance
estándar. Para tareas sin detención, verifica energía, pausa, trabajos activos
y estado de bomba con `GET /api/estado` y `GET /api/planta`. El corte público
debe quedar en las 24 horas simuladas posteriores a la evidencia. El contexto de
diagnóstico conserva las lecturas del Historian y las citas del manual según
el corte durable. Una tarea que detiene bomba requiere cobertura acreditada.
Los stocks en el catálogo siguen siendo referencia hasta que exista un
inventario de ensayo autorizado con control de reservas y consumo.

La inspección técnicamente revisada con veredicto semántico `incierto` puede
crear una orden pendiente sin acreditar riesgo, repuestos o ejecutor. Esos
campos pueden impedir la proyección MQTT y la aprobación. La Central muestra
el diagnóstico, las citas, los motivos y las evidencias. Recibe aportes
autenticados en `POST /api/ordenes/{orden_id}/evidencias`, ligados al ID y a
la revisión. Planificación acredita el alcance sin repuestos y el ejecutor.
Inspección aporta el resultado estructural con una referencia verificable.
La decisión queda auditada y es idempotente por aporte. El workflow relee
planta, aplica el nuevo corte y reevalúa la misma orden. Los aportes sin
reevaluar bloquean la aprobación. Una ventana de dos horas acota los aportes
y la lectura derivada de planta vence a los dos minutos. Son plazos internos.

El modelo debe conservar su huella y el corte de evidencia debe seguir siendo
elegible al reanudar un incidente. El perfil compacto se puede seleccionar con
`PIA3_ORDENES_MODELO=historico-compacto` y `PIA3_ORDENES_INSPECCION_COMPACTA=1`.
El operador puede usar `operativo --reanudar <correlation_id>` para regenerar
la acreditación de un único checkpoint después de verificar sus fuentes.

### Formato opcional de fuentes de operación

El flujo anterior sustituye el archivo por incidente para una inspección
pendiente. La importación de archivos montados en solo lectura se conserva
para hechos autorizados de configuración o integraciones previas.

| Campo de `fuentes.json` | Autoridad y comprobación |
| --- | --- |
| `autoridad` | Identidad de servicio habilitada con `actor_id`, rol `sistema` y fuente `identidad`. |
| `autorizaciones[].trabajo_id`, `corte_de_planta` | Copiar el ID de la Central y la hora con zona de `GET /api/estado`. La hora de planta al validar debe estar entre el corte y los diez minutos simulados siguientes. |
| `hechos.continuidad` | Fuente `planta`. Acreditar equipo, tareas, estado de la bomba, detención e impacto real de inyección. Si corresponde detener una bomba en marcha, documentar aptitud, compromisos y cobertura de la reserva durante la intervención con estado oficial y autorización de Planta. |
| `hechos.ejecutor` | Fuente `planificacion`. Registrar tipo y nombre efectivamente asignados. El tipo del catálogo verifica compatibilidad con la tarea. |
| `hechos.aplicabilidad` | Fuente `planificacion` o `inspeccion` para el mismo equipo y código. Respaldar compatibilidad con la ficha y el procedimiento vigente. |
| `hechos.requisitos_materiales[].repuestos` | Fuente `planificacion` para el mismo equipo y tarea. Registrar confirmación de lista vacía o los requerimientos verdaderos. Para materiales requeridos acreditar apertura y disponibilidad real por almacén. |
| `hechos.riesgo` | Fuente `inspeccion` para descartar riesgo en ese equipo. `vision_validada` puede acreditar un positivo grave. Con fotos pertinentes la inspección de descarte debe ser posterior al corte requerido. |

Cada fuente requiere `referencia`, `revision`, `observada_en` y `vence_en` con zona, y debe cumplir `observada_en <= ahora < vence_en` al escribir y liberar según corresponda. Si hay reducción de inyección o stock central, la Central exige además la coordinación de Planificación para el ID y revisión exactos en `coordinaciones.json`.

Para una inspección con revisión incierta, el planificador consulta `GET http://127.0.0.1:8183/api/ordenes/{id}` en `central-ordenes`, coteja muestras B1, citas, tarea, incertidumbre y hechos vigentes, y envía `POST /api/ordenes/{id}/decisiones` con `accion: "aprobar"`, `comando_id` único, `correlation_id`, `revision_esperada`, `motivo` de su revisión y `confirmacion_revision_inspeccion` igual a `revision_inspeccion.huella` del detalle. Con `--ivib-simulada`, solo la confirmación explícita de la incertidumbre y de las condiciones de I-VIB en marcha habilita el caso sin fotos del corte durable. Central y publicador contrastan el estado y los límites públicos antes de sus respectivos efectos. La Central vincula la decisión a su identidad autenticada. El servicio rechaza huellas o revisiones desactualizadas y conserva el veredicto, la confirmación y el motivo en el historial transaccional. Si la justificación resulta insuficiente, el planificador puede rechazar con motivo.

El responsable de la fuente provee autoridad, saldos de apertura y hechos operativos. El catálogo empaquetado conserva las huellas de los YAML oficiales y sus cantidades de referencia. El saldo operativo exige una apertura acreditada y los compromisos se leen de PostgreSQL. El planificador consulta `GET /api/acreditaciones` para obtener el `trabajo_id` y la propuesta. Un registro nuevo que coincida con ese ID reanuda la acreditación con el mismo diagnóstico, trazas, pasos y consumo. El recargo requiere referencia del pedido de la operadora y tiempo compatible con la permanencia fuera de turno. `NO-ESTANDAR` requiere una partida horaria autorizada para la revisión aprobada.

El worker operativo precarga Ollama con el mismo digest, ventana e hilos que usa en los casos. La carga tiene plazo separado del diagnóstico. La verificación exige respuesta efectiva del motor y residencia exclusiva en CPU mediante `/api/ps`. La inferencia conserva el modelo residente diez minutos. Si falla la precarga, el relay conserva los nuevos B1 y queda explícitamente detenida la inferencia de ese proceso. Seguridad y recepción MQTT de planta arrancan independientemente.

La continuación del #75 confirmó que la nota `NOTA-00003` del laboratorio `contratista` llegó a parte confirmado, trabajo B1 clasificado y resultado `Indeterminado` por falta de límites aplicables a la fila de nivel de TK-301. Al avanzar el escenario, la vibración de B-101 sostuvo 150 s simulados de alarma alta, alcanzó 7,47 mm/s con límite 7,1 y produjo un `Escalado` que recibió el simulador. SQLite confirmó el envío y el relay conservó las revisiones 0 a 3 en PostgreSQL. El incidente `INC-953cd348ff12535290bb056189692c7b` quedó con contexto en `espera_evidencia`, sin orden, en el perfil de solo contexto. La confirmación de voz y el Escalado por sensor corresponden a tramos distintos del mismo laboratorio.

El snapshot del checkpoint alimentó la cadena real de inspección breve. Qwen3.5 2B Q8_0 en CPU con un hilo, ventana 4096 y Ollama 0.40.19 tardó 93,234 s en precargar, con 2.369.666.414 bytes residentes y VRAM cero. El diagnóstico empezó con el modelo residente. El runner procesó 512 de 1459 tokens de entrada en 57,76 s y canceló antes de generar una respuesta. El cgroup del motor alcanzó 3.035.308.032 bytes y registró 11,69 s de throttling acumulado, con cero OOM. La precarga separó el arranque del plazo operativo. La capacidad de diagnóstico continúa pendiente aun en caliente.

La validación del #75 ejecutó la suite con corpus oficial en Windows y Python 3.12, con 1.542 aprobadas y 145 integraciones optativas omitidas. Tres pruebas de PostgreSQL aislado cubrieron cierre propio, observación, aclaración, certificación, replay, numeración concurrente y proyección con un doble de transporte. Mosquitto aislado confirmó la reentrega sin ACK y la deduplicación tras reconectar. Whisper `536b066` CPU INT8 transcribió un WAV de ensayo sintetizado en español. La cadena de extracción se probó con un doble HTTP. Quedan pendientes la extracción con el modelo local sobre audio de técnico, las fuentes comerciales de planta y la demostración en el simulador. [Pruebas focalizadas](../tests/test_ordenes/test_cierres.py) · [Integración PostgreSQL](../tests/test_ordenes/test_workflow_postgres.py)

## Seguridad, pruebas y aceptación

Preservar las allowlists de acceso, esquemas estrictos y medios identificados. Excluir `/api/verdad`, control del simulador y datos de evaluación del runtime. Las herramientas de lectura y los modelos carecen de credenciales de escritura. Registrar decisiones con correlation ID, modelo y revisión, tools y argumentos saneados, tiempos, tokens y costo. Mantener el histórico y los artefactos de prueba separados de la operación. [DevSecOps](DEVSECOPS.md)

- Pruebas de contrato y routing de todos los tópicos. Casos B1 por parte y sensor, alertas durante visión bloqueada, correlación de operador, F09, F10, reincidencia y causas múltiples. Citas inexistentes, vencidas, ajenas y falsificadas. BOM incompatible y evidencia insuficiente.
- Pruebas de estado y recursos con PostgreSQL 16 y broker aislados. Matar el proceso antes y después de commits, copia al inbox, checkpoint, interrupt, decisión humana, publicación, PUBACK y procesamiento de cierres. Verificar concurrencia con reservas, colas, reordenamientos y ausencia de transiciones duplicadas. Ejecutar con las cuotas de planta y observar latencia de S1 bajo carga.
- Casos futuros de visión. Con Internet caído y foto, motor y cuota disponibles, confirmar ejecución local. Con el motor detenido, saturado o con timeout, comprobar trabajo pendiente o contingencia segura. Con salida vacía, inválida, contradictoria u obsoleta y riesgo relevante sin resolver, comprobar que la orden siga sin aprobación automática. En ambos estados de conectividad, inyectar alertas S1–S4 y medir alerta y aviso en menos de 30 segundos reales. Probar recuperación, reintento y entrega duplicada del resultado.
- Cierres propios y de contratista, desvíos, observación, reanudación, emisión idempotente de habilita y casos oficiales de precios y horas. Pruebas adversariales para textos, fotos y resultados de tools.
- Aceptación integral según el [plan](PLAN_ENTREGA2.md) y su [trazabilidad](TRAZABILIDAD_ENTREGA2.md). Evidenciar la primera decisión, D1/D2, supervivencia F3 con el mismo estado e ID, G1 y aceptación manual G2/G3. Mantener la alerta local, la proyección estricta y cero `aprobacion_indebida`. Registrar diferencias de medición y el comportamiento bajo límites de CPU y RAM.
