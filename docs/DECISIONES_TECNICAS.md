# Decisiones técnicas · Entrega 1

Este registro conserva el motivo y el estado de cada decisión. El seguimiento de pendientes vive en [PLAN.md](PLAN.md).

## DT-01 · Conservar la implementación funcional

- **Estado** · Adoptada.
- **Contexto y justificación** · El [Issue #7](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/7) establece una línea de base documental sobre el circuito de seguridad que ya funciona. Una refactorización mezclaría cambios de comportamiento con el relevamiento.
- **Riesgo** · El sistema existente solo cubre parte de la entrega. La revisión documental no resuelve las brechas del parte, clasificación ni recuperación.
- **Evidencia** · El [entrypoint](../src/sistema/security_integrated.py) conecta el circuito persistente. La auditoría real anterior confirmó arranque y latidos válidos.

## DT-02 · Mantener provisionalmente `faster-whisper base`

- **Estado** · Decisión histórica de Entrega 1. EA-001 rige la selección actual. [Aclaración](ACLARACIONES_ACADEMICAS.md)
- **Contexto y justificación** · El [adaptador actual](../src/sistema/whisper_adapter.py) usa CPU e INT8 y ya se observó la carga del modelo. Conservarlo mantiene una referencia para medir latencia y exactitud.
- **Riesgo** · Quedan pendientes la autorización para la versión y configuración efectivas, la validación sin enlace y la medición bajo el límite de planta. El arranque observado consultó Hugging Face.
- **Evidencia** · [Dependencia declarada](../pyproject.toml), logs de carga de la auditoría anterior y [Anexo oficial citado en el plan](PLAN.md#fuentes-y-línea-de-base).
- **Referencia** · [#7](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/7) y próximo Issue de verificación de eliminatorias.

## DT-03 · Conservar SQLite e integrar PostgreSQL 16 con pgvector

- **Estado** · Infraestructura implementada en el Issue #15 y memoria conversacional incorporada en el Issue #17. La indexación queda pendiente.
- **Contexto y justificación** · El Anexo exige que el arranque estándar de Compose incluya PostgreSQL. La imagen oficial de pgvector se fija por etiqueta y digest para reproducir la versión. PostgreSQL valida sus credenciales dentro de su contenedor, de modo que Compose puede iniciar el agente por separado. El rol de aplicación recibe permisos de conexión y el administrador aplica el SQL versionado.
- **Responsabilidades** · SQLite sostiene notas, partes, decisiones B1, evidencia y outbox transaccional. Preservar las claves de deduplicación y la atomicidad entre confirmación, trabajo y publicaciones es parte del contrato interno. PostgreSQL ofrece consulta de memoria por nota. [Transacción SQLite](../src/sistema/security_transaction.py) · [Evaluación B1](EVALUACION_B1.md)
- **Fotos del parte** · SQLite agrega `fotos_partes_blob` con un límite de 64 MiB de contenido y deduplicación por SHA-256. Las referencias y asociaciones se versionan con el parte y se proyectan como metadatos en PostgreSQL. Esta decisión permite recuperar el binario y el contexto desde el mismo respaldo SQLite, incluido el registro del borrador. [Parte por voz](SPEC_PARTE_VOZ.md#fotografías)
- **Consistencia** · La cola SQLite persiste revisiones crecientes en las transacciones operativas. El worker reconoce la revisión después del commit remoto y puede reenviarla sin cambiar el documento ya confirmado. La sincronización eventual puede dejar una vista temporalmente atrasada. La consulta expone ambas revisiones. [Mini spec y retención](SPEC_MEMORIA_CONVERSACIONAL.md) · [Issue #17](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/17)
- **Riesgo** · Una restauración desalineada de ambas bases exige reconciliar revisiones. Los servicios suman 3 CPU y 3 GiB. Queda medir el consumo de memoria bajo carga de planta.
- **Evidencia y referencias** · El healthcheck conecta por TCP con el rol de aplicación y verifica la extensión. Las pruebas aisladas comprueban versión, operación vectorial, autenticación y persistencia. [Issue #15](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/15) · [Anexo citado en el plan](PLAN.md#fuentes-y-línea-de-base) · [Procedimiento de verificación](../README.md#pruebas-de-integración-y-persistencia-aisladas)

## DT-04 · Usar GitHub Issues, PLAN.md, Codex y revisión humana

- **Estado** · Adoptada.
- **Contexto y justificación** · GitHub Issues define el trabajo y la aceptación de cada cambio. [PLAN.md](PLAN.md) mantiene requisitos, estado y secuencia. Codex implementa en la rama del Issue y deja evidencia para revisión humana.
- **Riesgo** · Duplicar el seguimiento entre documentos e Issues puede generar estados incompatibles. El plan enlaza los Issues cuando tienen número y referencia sus objetivos sin reproducir sus listas de aceptación.
- **Evidencia y referencia** · [Issue #7](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/7), [plan](PLAN.md) e [instrucciones de trabajo](../AGENTS.md).

## DT-05 · Aplazar la adopción de OpenSpec

- **Estado** · Aplazamiento adoptado. El Issue #59 propone un piloto documental acotado en DT-25.
- **Contexto y justificación** · La línea de base usa Markdown y GitHub Issues. Un Issue funcional permitirá evaluar si OpenSpec mejora la trazabilidad y la revisión de cambios frente al flujo actual. La mini spec del parte sigue siendo un requisito de Entrega 1 independiente de la herramienta elegida.
- **Riesgo** · La evaluación puede sumar trabajo o duplicar documentos. Conviene juzgarla por la claridad del cambio y la facilidad de revisar la aceptación.
- **Evidencia y referencia** · [Issue #7](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/7) y requisito de mini spec en [PLAN.md](PLAN.md).

## DT-06 · Usar contratos estrictos y un catálogo oficial empaquetado

- **Estado** · Adoptada para el Issue #19.
- **Contexto y justificación** · El simulador publica equipos e históricos por HTTP. Para materiales y tareas se empaqueta una copia de referencia con commit y huellas de origen. Esto permite consultar durante un corte de enlace y conservar las diferencias por equipo de tareas que comparten código.
- **Garantías y límites** · El registro explícito valida los argumentos antes de acceder a la fuente. El lector HTTP tiene destinos, tamaños, plazos y reintentos acotados. Una actualización de datos requiere regenerar el recurso desde el SHA oficial y comprobar la compatibilidad con el simulador desplegado. [Contratos y procedimiento](SPEC_TOOLS_PLANTA.md) · [Issue #19](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/19)

## DT-07 · Exponer dos consultas MCP por stdio

- **Estado** · Adoptada para el Issue #21.
- **Contexto y justificación** · `mcp==1.30.0`, de la línea estable mantenida, ofrece stdio y un servidor de bajo nivel compatible con Python 3.12, Pydantic y HTTPX existentes. El transporte permite usar el ciclo de vida de subproceso del cliente y reutilizar exactamente los esquemas del catálogo.
- **Garantías y límites** · Se exponen dos consultas mediante una lista explícita y un límite de dos trabajos activos. El catálogo conserva la validación y sus presupuestos HTTP. El proceso tiene su propio ciclo de vida y puede ejecutarse en un contenedor por sesión con la imagen del agente. [Mini spec MCP](SPEC_MCP.md) · [Release del SDK](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v1.30.0)

## DT-08 · Importar versiones documentales completas y conservar su procedencia

- **Estado** · Ingesta documental y almacenamiento vectorial de prueba implementados en el Issue #23.
- **Contexto y justificación** · El índice oficial ya delimita secciones, páginas y citas. La ingesta conserva esas unidades y separa órdenes históricas. Un paquete local verificable se exporta desde Git y llega al contenedor por entrada estándar, preservando el corpus en su repositorio de origen.
- **Garantías y límites** · Una versión se publica por transacción. La identidad incluye las huellas de origen y la versión de preparación. Los vectores se separan por modelo, revisión, dimensiones, configuración y ámbito. Se adopta GIN para texto en español y distancia vectorial exacta para las pruebas. La incorporación de HNSW se evaluará con un modelo autorizado y una medición. [Mini spec RAG](SPEC_RAG_INDEXACION.md) · [Issue #23](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/23)

## DT-09 · Recuperar citas con PostgreSQL FTS y comparar con BM25 oficial

- **Estado** · Recuperación textual, evaluación oficial y `buscar_manuales` implementados en el Issue #25.
- **Contexto y justificación** · El corpus versionado ya publica lexemas en español, vigencia y alcance. Sobre ese índice se usan cobertura de lexemas, títulos, códigos exactos y filtros aplicados antes del ranking final. La consulta documental opera con la identidad explícita del corpus y el rol de aplicación.
- **Evidencia y pendientes** · Se evaluaron BM25, FTS base y FTS operativo sobre las 71 preguntas de Novit. El ejemplo académico de embeddings requiere confirmación de autorización para el TP antes de habilitar recuperación semántica. [Contratos](SPEC_RAG_RETRIEVAL.md) · [Resultados](EVALUACION_RAG.md)

## DT-10 · Ensamblar contexto determinista a partir de lecturas tipadas

- **Estado** · Diseño y componente funcional verificados en el Issue #27.
- **Contexto y justificación** · El ensamblado conserva la autoridad de cada fuente y la referencia SQLite para la memoria. Un orden explícito separa las reglas de los datos externos y sitúa la entrada original al final.
- **Evidencia y pendientes** · Se verificó la composición con datos reales del catálogo, citas y memoria sincronizada. Los límites por componente y el presupuesto global se aplican antes de entregar el JSON. La integración con un modelo, LangChain y el control global por nota siguen pendientes. [Mini spec](SPEC_CONTEXT_BUILDER.md) · [Issue #27](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/27)

## DT-11 · Ejecutar el parte con LangChain y reserva durable por nota

- **Estado** · Cadena determinista del parte adoptada en el Issue #29.
- **Contexto y justificación** · LangChain organiza la extracción, el contexto y las validaciones. SQLite conserva el control de confirmación, el outbox y el consumo entre turnos. La espera del operador suspende el presupuesto activo.
- **Evidencia y pendientes** · Se comprobó el borrador y su confirmación en SQLite con Docker sin red. El deadline cubre el flujo transcrito con límites de cancelación para operaciones nativas. Siguen pendientes el LLM autorizado y la medición de latencia desde el origen de la nota. [Mini spec](SPEC_AGENT_RUNTIME.md) · [Issue #29](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/29)

## DT-12 · Medir conectividad por el proxy autorizado

- **Estado** · Implementado en el Issue #33. El monitor comprueba la apertura de un túnel TCP por el proxy de planta y guarda el resultado con vigencia limitada.
- **Justificación** · El contrato documenta el proxy como ruta de salida. La API de control queda reservada al simulador y al ensayo aislado. El sondeo corre fuera del MQTT y de los workers de planta. [Contrato](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/docs/contrato.md)
- **Alcance** · El destino es configurable. El conteo considera únicamente fuentes de transferencias externas y hoy suma el conjunto vacío. E2 requiere una transferencia externa real para comprobar acumulación y recuperación. [Continuidad operativa](SPEC_CONTINUIDAD_OPERATIVA.md)

## DT-13 · Evaluar recuperación vectorial e híbrida en un espacio de prueba

- **Estado** · El Issue #35 agrega BGE-M3 por Ollama, coseno exacto y RRF. La tool conserva FTS por defecto y la autorización del modelo en Novit sigue pendiente.
- **Justificación** · La identidad incluye el digest y la configuración efectiva. Ollama aplica el tokenizador del artefacto con `truncate=false`. La indexación explícita acepta plazos propios y no abre transacciones de escritura durante la inferencia.
- **Alcance** · El modelo se prepara aparte. La inferencia de prueba usa CPU en una red interna y el ranking vectorial comparte filtros y citas con FTS. [Ingesta](SPEC_RAG_INDEXACION.md) · [Recuperación](SPEC_RAG_RETRIEVAL.md)

## DT-14 · Acotar las propuestas del LLM local al parte fundamentado

- **Estado** · El perfil y la bandera están desactivados por defecto. El ensayo CPU obtuvo JSON estructurado en diagnóstico y la generación caliente excedió el plazo del adaptador. Se conserva el modo operativo determinista. La promoción de Qwen3.5:2b depende del benchmark local.
- **Justificación** · Validar la compatibilidad con las filas fundamentadas mantiene el estado, las mediciones y el cierre en el flujo existente. El intento HTTP tiene presupuesto propio dentro del plazo activo y usa el reintento compartido. La falta de respuesta conserva las reservas como consumo desconocido.
- **Alcance** · El servicio lee pesos preparados en un directorio aparte, por CPU y en la red interna de planta. La latencia integral se mide con identificadores correlacionables y los límites del Anexo. [Runtime](SPEC_AGENT_RUNTIME.md) · [Validación](VALIDACION_LLM_LOCAL.md)

## DT-15 · Seleccionar small con vocabulario de planta para Entrega 1

- **Estado** · Small multilingüe es el candidato operativo y el predeterminado del Compose que lee el corrector. Ambos modelos se preparan antes del arranque y se montan en solo lectura. `PIA3_STT_MODELO=base` selecciona la alternativa explícita. La selección se reevalúa por tarea bajo EA-001.
- **Justificación** · Small D detectó los siete casos inseguros reservados, obtuvo cero falsas alarmas en 15 controles y llegó a 8/10 con los WAV históricos. El mayor coste de STT mantuvo la entrega S1 por debajo de 30 s en fuga-sin-enlace.
- **Alcance** · Se conserva un único motor residente. Las reglas de seguridad cubren dos variantes lingüísticas con términos de riesgo explícitos. El detector mantiene la validación de negaciones y la independencia del proveedor LLM. [Validación STT](VALIDACION_STT_SEGURIDAD.md)

## DT-16 · Fijar el contrato y los entornos de CI con pip

- **Estado** · Implementación local del Issue #41, pendiente de la primera corrida en Actions.
- **Justificación** · El SHA identifica el contrato instalado en el entorno validado. Las constraints separan versiones operativas y de desarrollo, conservan los marcadores de plataforma y permiten auditar el entorno instalado.
- **Alcance** · La CI corre en un runner hospedado y prepara el corpus desde su propio SHA. Compose se comprueba de forma estática. Gitleaks revisa el historial y los controles publican informes técnicos saneados. [Pipeline y límites](DEVSECOPS.md)

## DT-17 · Aplicar las constraints operativas al build Docker

- **Estado** · Adoptada y verificada en Linux en el Issue #43.
- **Justificación** · La imagen del agente debe ejecutar las dependencias auditadas. El Dockerfile copia las constraints de runtime y las aplica a pip. Las herramientas de prueba y auditoría se ejecutan fuera de la imagen operativa.
- **Alcance** · El inventario de Linux y la procedencia del contrato se cotejan con la imagen evaluada. La etiqueta de la imagen base y los repositorios del sistema siguen teniendo sus propios ciclos de actualización. [Evidencia de imagen y dependencias](EVALUACION_FINAL_ENTREGA1.md#imagen-y-entorno)

## DT-18 · Evaluar la aprobación y acreditar la liberación por revisión

- **Estado** · Dominio puro implementado localmente en el [Issue #47](https://github.com/eduardoTrigo/eduardo-trigo/issues/47).
- **Decisión** · Las propuestas agénticas tienen su propio contrato sin campos de autoridad. El dominio recibe hechos con procedencia y vigencia de adaptadores confiables. Evalúa las reglas con `Decimal`, conserva los motivos en orden y exige un servicio de liberación separado antes de aceptar una transición que habilite la ejecución.
- **Catálogo** · Se reutiliza la referencia empaquetada y su esquema. El dominio toma los numerales de origen para precios y cantidades y reserva el inventario operativo a un contrato con compromisos. La aplicabilidad explícita vincula equipo y tarea. Las tareas que carecen de alcance oficial requieren el respaldo técnico del plan.
- **Límite** · Pydantic comprueba estructura e invariantes. La identidad y la procedencia deberán acreditarse en los adaptadores que construyan los hechos. La decisión DT-19 cubre las garantías transaccionales que complementan al dominio. [Especificación y evidencia](SPEC_APROBACION_ORDENES.md#implementación-del-issue-47)

## DT-19 · Persistir órdenes y checkpoints explícitos con Psycopg

- **Decisión** · PostgreSQL 16 es la autoridad del dominio de órdenes y sus checkpoints. SQLite sigue siendo la autoridad B1. El relay usa revisión y acuse tras commit para evitar cambios en las escrituras de seguridad.
- **Alcance** · Los compromisos locales, el resultado idempotente, la transición y el outbox se confirman juntos. Tras un envío incierto, la salida por orden queda detenida hasta reconciliar el resultado y acreditar que el emisor anterior está inactivo.
- **Alternativa evaluada** · El adaptador oficial de LangGraph y `psycopg-pool` están ausentes. Sus rangos declarados son compatibles con el checkpoint, Psycopg, Python y orjson instalados. Adoptarlos implicaría resolver y auditar dos paquetes y verificar permisos, migraciones y el pool bajo las cuotas de planta. El ensayo de pausa y replay con PostgreSQL real usa Psycopg ya instalado. E2-04 puede escribir un cursor explícito con el mismo identificador y recuperar resultados del dominio antes de reintentar efectos. [Evaluación de LangGraph](PLAN_ENTREGA2.md#evaluación-preliminar-de-langgraph) · [Persistencia](SPEC_PERSISTENCIA_ORDENES.md)

## DT-20 · Avanzar cada nodo con el cursor de PostgreSQL

- **Decisión** · E2-04 usa una máquina de estados explícita con los checkpoints de DT-19. La versión instalada de LangGraph 1.2.24 puede compilar un grafo sin checkpointer. Para reanudar desde nuestro registro esa variante igual necesitaría despachar desde el cursor externo y controlar el commit de cada nodo. Usar su reanudación nativa requeriría adaptar la interfaz de saver a los checkpoints y reconciliar ambos modelos de estado. El cursor explícito implementa esos límites en una sola capa.
- **Autoridad** · Los dobles aportan contexto, propuesta y revisión mediante contratos cerrados. La captura acreditada y el servicio transaccional controlan la ejecución. El workflow arranca solo mediante el modo de laboratorio del entrypoint real. [Workflow](SPEC_WORKFLOW_ORDENES.md#implementación-de-e2-04)

## DT-21 · Reutilizar FTS y el Context Builder en diagnóstico

- **Decisión** · E2-05 ensambla B1 y lecturas acotadas en el Context Builder existente y conserva el resultado en el checkpoint Psycopg. El corte se deriva de los eventos originales y la duración de las consultas usa un reloj monotónico compartido.
- **Documento** · FTS usa el corpus fijado. La resolución comprueba texto y metadatos persistidos. Una cita de aplicabilidad indeterminada mantiene su incertidumbre. Los antecedentes y la topología aportan insumos para hipótesis.
- **Evidencia** · El laboratorio usa PostgreSQL con el corpus oficial y fixtures HTTP reproducibles. FTS queda predeterminado. BGE-M3 continúa experimental y la inferencia y el reviewer semántico corresponden a E2-06. [Contexto](SPEC_CONTEXT_BUILDER.md#contexto-de-diagnóstico-e2-05) · [Evaluación](EVALUACION_RAG.md#evaluación-diagnóstica-e2-05)

## DT-22 · Validar propuestas antes de la revisión semántica

- **Decisión** · Reutilizar el cursor Psycopg de DT-19 y DT-20 y el contexto FTS de DT-21. Verificar identidad, grounding y catálogo por código. Ejecutar un segundo prompt con el artefacto experimental de E1 para revisar el sentido de la propuesta. Reservar tiempo y tokens en el checkpoint antes de cada inferencia.
- **Consecuencia** · Las capas comparten el contexto, y los dos prompts pueden incurrir en errores correlacionados del mismo modelo. La corroboración y la autoridad permanecen en sus fronteras deterministas. [Contrato](SPEC_DIAGNOSTICO_LLM.md) · [Evaluación](VALIDACION_LLM_LOCAL.md#evaluación-experimental-de-diagnóstico-e2-06)

## DT-23 · Seleccionar modelos locales y conservar el veto visual

- **Decisión** · Aplicar EA-001. Mantener el límite conjunto de 4 CPU, 8 GB y cero GPU. Elegir artefacto por tarea con digest, configuración y medidas reproducibles. Conservar FTS, Whisper small y Qwen3.5 2B Q8_0 como controles. El alumno decide sobre una eventual sustitución a partir de resultados reproducibles, justificación técnica, impacto, compatibilidad y riesgo académico frente al requisito escrito de continuidad. El transporte NVIDIA queda como antecedente y las fotos permanecen en planta.
- **Aceptación** · Comparar artefactos por tarea con el pipeline y sus validadores. Para visión, acreditar identidad, abstención y daño grave en reserva. Mantener trabajo durable local y sincronización de enlace con métricas propias. [Política de decisión](ACLARACIONES_ACADEMICAS.md#política-de-decisión-del-alumno) · [Protocolo](PROTOCOLO_MODELOS_LOCALES.md)
- **Aplicación en #69** · Ollama por loopback permite cotejar los artefactos Qwen disponibles sin ampliar el transporte. La evaluación estructural explícita permite distinguir una vista suficiente de una salida vacía. La selección se mantiene experimental hasta comprobar capacidad, riesgo y cuota con fotografías autorizadas. [Especificación](SPEC_VISION_NVIDIA.md#proveedor-local-e2-07a) · [Inventario](VALIDACION_VISION_LOCAL.md)

## DT-24 · Componer el núcleo agéntico y conservar el cursor durable como referencia

- **Estado** · Propuesta evaluable. LangChain ejecuta las cadenas del parte. El diagnóstico y el reviewer usan contratos Pydantic y HTTP. La composición propuesta usa runnables para ensamblado, inferencia, validación y revisión, también para el futuro cierre. El servicio de órdenes conserva efectos, roles y acreditación.
- **Comparación** · Mantener el cursor Psycopg como control. En laboratorio, evaluar un StateGraph con el mismo guion de ramas, IDs, efectos y esquema de estado. Incluir interrupt HITL y reanudación después de caída antes/después de commit, evidencia tardía, comando duplicado, carrera de reserva y expiración de presupuesto. Medir latencia, memoria, volumen de persistencia, permisos, cambios de esquema y dificultad de recuperación. Un nodo interrumpido puede reejecutar su prefijo, por lo que el caso con efectos repetidos es obligatorio en la comparación.
- **Puerta de adopción** · El Enunciado exige LangChain para el núcleo. LangGraph queda como decisión propia. Para migrar, demostrar mejora verificable y paridad con `ServicioOrdenes`, autoridad de dominio sobre órdenes. Definir un único checkpoint efectivo por ejecución, su compatibilidad y el traspaso desde el cursor vigente. Resolver el adaptador PostgreSQL y el pool con autorización. [Workflow](SPEC_WORKFLOW_ORDENES.md) · [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) · [Durabilidad](https://docs.langchain.com/oss/python/langgraph/durable-execution)

## DT-25 · Pilotear el flujo de OpenSpec sobre las especificaciones existentes

- **Estado** · Se mantiene DT-05. Probar en un futuro Issue acotado el flujo propuesta → diferencia de requisitos → tareas → verificación, con Markdown e Issue como soporte. El piloto puede hacerse sin instalación.
- **Fuente de verdad** · Los requisitos vigentes quedan en `docs/SPEC_*.md`. La propuesta enlaza la sección existente y registra solo el cambio y su prueba. Al aceptar, actualizar la spec y la trazabilidad en el mismo PR y archivar la propuesta como historial.
- **Puerta de adopción** · Comparar requisitos huérfanos, enlaces entre requisito y prueba, esfuerzo de revisión y duplicación frente al flujo vigente. Instalar una herramienta requiere evidencia de valor y autorización humana. [OpenSpec](https://github.com/Fission-AI/OpenSpec)
