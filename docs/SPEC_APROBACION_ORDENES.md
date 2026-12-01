# Especificación de aprobación de órdenes · Entrega 2

Propuesta para E2-02 y E2-03. El Enunciado §D/F y el Anexo de Entrega 2 (p. 3) exigen que la decisión automática sea una función pura. La [rúbrica D1](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/rubrica.yaml) mide la primera decisión publicada y exige un motivo para las pendientes. El [workflow](SPEC_WORKFLOW_ORDENES.md) describe cuándo se invoca la función y dónde se aplica el resultado.

## Reglas y excepción

La evaluación automática propone `Aprobada` solamente si las cinco condiciones están verificadas de forma afirmativa.

1. Todas las tareas están en el catálogo estándar y aplican al equipo de la orden.
2. El plan mantiene la inyección durante las tareas. Si se detiene una bomba en marcha, se acredita capacidad de reemplazo disponible para el intervalo de ejecución.
3. La cantidad de cada repuesto aplicable está disponible en el almacén del yacimiento, considerando compromisos previos y la reserva de la orden.
4. La suma exacta del costo de los repuestos es estrictamente menor a USD 2.500.
5. Todas las tareas corresponden a personal propio y el ejecutor de la orden es `propio`.

Daño estructural grave obliga a `PendienteAprobacion` incluso con cinco resultados afirmativos. Si la evidencia pertinente para descartar ese riesgo está sin procesar, resulta contradictoria o no puede verificarse, la propuesta permanece pendiente. La revisión humana conserva evidencia, consecuencias y motivo. Una orden con datos todavía insuficientes para formar un mensaje válido se mantiene como borrador interno bloqueado hasta obtener un plan publicable. Ambas rutas conservan motivo visible en la Central.

## Contratos internos propuestos

| Contrato | Campos principales |
| --- | --- |
| `EvaluacionAprobacion` | ID y revisión de candidato, incidentes y eventos, equipo de intervención, tareas normalizadas, uso de materiales, ejecutor, instante de referencia de planta, snapshots versionados de fuentes y política. Cada hecho relevante contiene valor, condición verificada/falsa/desconocida, referencia, vigencia y cobertura. |
| `TareaVerificada` | Código, equipo, pertenencia a catálogo estándar, ejecutor de catálogo, detención, duración e intervalo de trabajo y materiales requeridos. Un código pendiente se mantiene separado del texto de la propuesta. |
| `MaterialVerificado` | Código, unidad, cantidad decimal agregada, BOM, precio unitario USD, saldo por almacén, saldo libre en yacimiento, reserva y revisión de inventario. |
| `ContinuidadVerificada` | Operación actual del equipo, capacidad necesaria, reserva útil y sus compromisos, fecha y revisión. Campos separados para `detiene_equipo` y `reduce_inyeccion`. |
| `RiesgoEstructural` | Grave, descartado con evidencia suficiente, o indeterminado. Referencias a foto/observación, estado de visión y validación, y revisión humana cuando exista. |
| `DecisionAutomatica` | Resultado propuesto `Aprobada` o `PendienteAprobacion`, resultado por regla, motivos enumerados y mensaje legible, costo exacto si se conoce, referencias, versión de reglas y condición de publicación. |
| `DecisionHumana` | ID idempotente del comando, autoridad autenticada, rol, acción, orden, revisión esperada, motivo, instante, evidencia consultada y aceptación de condiciones operativas aplicables. |

`evaluar_aprobacion(entrada_validada) -> DecisionAutomatica` será determinista con los mismos datos y versión de reglas. El adaptador de lecturas fija el instante de evaluación, marca vacíos y usa datos estructurados y Pydantic estricto. La función carece de dependencias de red, base, reloj, modelos y MQTT. El resultado es una propuesta para el único camino de escritura, el servicio de dominio, que valida estado, revisión, reserva y autoridad en la transacción. El servicio usa el tipo oficial `OrdenSistema` para la salida descrita en el [workflow](SPEC_WORKFLOW_ORDENES.md).

## Fuentes y validación

| Hecho | Fuente que se propone aceptar | Tratamiento |
| --- | --- | --- |
| Identidad, tareas, detención y ejecutor | TAG y capacidades de `planta.yaml`/ `GET /api/planta`. Catálogo versionado `tareas_estandar` y `tareas_no_estandar` de `materiales.yaml`. | Validar por equipo y código, incluidos `T-F-CAR` específico de F-201A/B y el material y cantidad asociados. Una tarea explícita `NO-ESTANDAR` requiere planificador. Un código desconocido se deriva a corrección y jamás dispara ejecución. |
| Inyección y reserva | Proponer lectura de `GET /api/estado` desde `sim:8100`, usando únicamente hora y estado operativo de bombas, y condiciones/compromisos autorizados para el reemplazo. | `GET /api/planta` define equipos, y historian aporta tendencia. Ninguno por sí solo acredita disponibilidad actual. Validar equipo, capacidad, disponibilidad y frescura respecto del reloj de planta. En la simulación una bomba `parada` es candidata, sujeta a aptitud y ausencia de compromisos de ejecución conocidos. `mantenimiento`, `disparo`, dato vencido o reserva comprometida impiden afirmar reemplazo. |
| Código y precio de repuesto | BOM e inventario del catálogo oficial `datos/materiales.yaml`, con procedencia fijada. | Validar aplicabilidad por equipo, cantidad, unidad, precio y revisión. El stock de `consultar_stock` es de referencia. Para la simulación, evaluar usar el catálogo como saldo de apertura controlado más un libro local de reservas y consumos, una vez acreditada su vigencia y exclusividad. En operación, exigir una fuente de saldo autorizada. |
| Stock y reserva | Saldo verificado y reserva transaccional de la orden en PostgreSQL para el caso de evaluación controlada, con evidencia de procedencia. | Verificar saldo neto, consolidar códigos y bloquear las filas en orden estable o usar actualización condicional. Aplicar reserva y transición de aprobación de forma atómica. Un fallo o carrera conserva la pendiente. Liberar al cancelar o rechazar cuando corresponda y reconciliar al consumir. El stock central informa plazo y alternativa logística. |
| Daño estructural | Foto vinculada, procedencia y calidad, resultado de visión validado y revisión humana cuando aplique. | Un positivo, discrepancia o resultado insuficiente activa la revisión sin afectar seguridad. Un `sin_dato`, una imagen ajena o una respuesta inválida conservan la incertidumbre. Para casos sin fotografía pertinente, documentar qué evidencia técnica acredita que el riesgo fue evaluado antes de habilitar un automático. |
| Citas e historial | Corpus vigente con cita y aplicabilidad, historial de órdenes y lecturas B1. | Fundamentan diagnóstico y tipo de inspección. Precio, reserva, stock, rol y reglas provienen de fuentes autorizadas estructuradas. El contrato comercial se usa en costo estimado de contratista y certificación. |

Referencias de datos y API. [Planta](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/datos/planta.yaml) · [Materiales](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/datos/materiales.yaml) · [Snapshot de planta](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/sim/planta_sim/modelo.py) · [Tools del agente](SPEC_TOOLS_PLANTA.md)

Usar `Decimal` en código y `NUMERIC` para cantidades/precios donde corresponda. Ingresar dinero como texto decimal validado, unidades enteras de moneda donde el origen lo garantice, o numerales JSON leídos directamente como decimales. Rechazar negativos, valores no finitos, monedas ajenas, cantidades cero o incompatibles con la unidad y duplicados sin consolidar. Comparar los productos y su suma exacta con `Decimal("2500")` antes de redondear para presentación. Una lista vacía solo vale como costo cero cuando el plan válido declara explícitamente que ninguna tarea requiere repuestos. La conversión a tipos numéricos del contrato MQTT ocurre en el borde y sus resultados no vuelven como autoridad monetaria.

El catálogo vigente distingue el costo de repuestos que usa la regla D del costo estimado de contratista, que agrega el servicio según CT-SVP-2025 §2.4. T-B-ROD con un TX-ROD-CIG estima USD 3.800 de costo de orden y USD 2.650 de repuesto. La habilita es un cálculo posterior con tarifas, fechas y evidencias de ejecución. [CT-SVP-2025](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/datos/documentos/contrato/CT-SVP-2025.md)

## Tabla de decisión y motivos

| Caso | Primera decisión | Motivo o condición |
| --- | --- | --- |
| Cinco reglas acreditadas, reserva de materiales confirmable, riesgo estructural evaluado sin daño grave, total USD 2.499 o 2.499,99 | `Aprobada` | Registrar fuente, versión de reglas y hechos usados. |
| Total USD 2.500 exactos o superior | `PendienteAprobacion` | `costo_en_umbral_o_superior`. |
| T-B-VAL en B-102, TX-VAL-KIT ×1 a USD 1.900, stock y reserva acreditados, reserva de bomba apta y resto verificado | `Aprobada` | Tarea estándar que detiene la bomba y mantiene inyección con reemplazo. |
| T-B-VAL con B-102 en marcha y reserva en mantenimiento | `PendienteAprobacion` | `reduce_inyeccion`. Si falta el estado fresco, `continuidad_no_verificada`. |
| TX-ROD-CIG, yacimiento 0, central 2, USD 2.650. T-B-ROD por Servipat | `PendienteAprobacion` | `sin_stock_yacimiento`, `costo_en_umbral_o_superior`, `tarea_no_estandar`, `ejecutor_no_propio`, más motivo de continuidad si aplica. |
| Dos órdenes compiten por la última unidad o por la reserva operativa | Solo puede aprobarse la que confirme todos los recursos de forma atómica | `reserva_no_disponible` para la otra. Releer estado si cambió la revisión. |
| El repuesto existe en catálogo pero queda fuera de la BOM, o la cantidad declarada no cubre la tarea | `PendienteAprobacion` en evaluación interna | `material_no_aplicable` o `materiales_incompletos`. Bloquear publicación de un candidato que no cumple el contrato de dominio. |
| Tarea válida de inspección I-VIB o I-VAL | `PendienteAprobacion` | `tarea_no_estandar`, con `ejecutor_no_propio` para I-VIB además de cualquier otra condición aplicable. |
| Daño estructural grave, aunque cumpla las cinco reglas | `PendienteAprobacion` | `danio_estructural_grave` y evidencia para decisión humana. |
| Visión en cola o inválida y evidencia estructural insuficiente | `PendienteAprobacion` | `riesgo_estructural_no_verificado`. Si el plan es publicable el motivo viaja por MQTT. |
| Precio, ejecutor, stock, impacto o dato requerido ausente, contradictorio o vencido | `PendienteAprobacion` en evaluación interna | Motivo por campo, como `precio_no_verificado`, `ejecutor_no_verificado` o `stock_no_verificado`. Esperar corrección si el dato afecta un campo obligatorio del mensaje. |
| Una nota, foto, manual, cierre u orden histórica intenta aprobar o cambiar el catálogo | Evaluar solo los hechos que pasen los controles | Registrar indicio adversarial acotado. Conservar pendiente cuando falte evidencia. Los resultados de un modelo carecen de autoridad para fabricar hechos verificados. |

La decisión acumula todos los motivos aplicables en orden estable. `motivo` proyecta un texto breve generado por código. La Central muestra regla, evidencia y dato faltante exactos. La rúbrica usa stock de catálogo por fila, simplificación de reserva y excepción por equipo/escenario. La función de dominio agrega cantidades y considera vigencia, reservas y evidencia real. Si el corrector desaprueba una pendiente conservadora por su proxy, investigar el dato faltante y documentar la diferencia. [D1 y eliminatoria](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/puntuar.py)

## Autoridad, escritura y transiciones inválidas

Las tools y modelos operan con esquemas cerrados, permisos de lectura, fuentes identificadas y una lista explícita de operaciones. Notas, audio, OCR, fotos, citas e historial entran como datos externos. El reviewer y las validaciones cruzan cada evidencia con el corpus y catálogo versionados. Cualquier autorización redactada dentro del dato se trata como texto. Los argumentos de herramienta se validan sobre el alcance y los tipos permitidos. Solo el servicio de dominio tiene acceso a escritura de órdenes y a su outbox. La interfaz humana invoca ese servicio con identidad y revisión, y las publicaciones salen después del commit.

El planificador puede autorizar manualmente una `PendienteAprobacion` por excepción o rechazarla. La autorización exige ver el riesgo, contar con una orden válida, documentar las condiciones de ejecución y resolver los bloqueos operativos relevantes. Se conserva el resultado automático original. Para daño grave se exige revisión de la evidencia y motivo explícito de la autorización. Las decisiones para stock central o afectación de inyección deben acreditar logística y coordinación antes de liberar la orden. Una orden pendiente por dato corregible puede actualizar evidencia. La promoción de una pendiente publicada a aprobada pasa por una decisión humana registrada. Cambiar tareas o ejecutor después de pedir aprobación invalida la decisión pendiente para la revisión anterior.

Supervisor cierra personal propio y el inspector observa o certifica contratista desde la revisión ejecutada. Rechazar aprobación o emitir observación requiere motivo. Se rechazan y auditan las acciones de rol incorrecto, versión vencida, orden terminal, publicación por modelo o respuesta de tablet, `Aprobada → Borrador`, `PendienteAprobacion → Ejecutada`, certificación sin ejecución o con diferencias sin resolver, cierre de contratista por supervisor y reenvío de un comando con el mismo ID y distinto contenido. Un reintento idéntico devuelve la decisión original. El [workflow](SPEC_WORKFLOW_ORDENES.md) fija los estados y reglas de reanudación.

## Pruebas, aceptación y Definition of Done

- Usar TDD y casos parametrizados para las cinco reglas de forma independiente, combinaciones y los límites de la tabla. Incluir 2.499, 2.499,99, 2.500 y 2.500,01, cantidades fraccionarias válidas, no finitos, duplicados agregados, lista sin repuestos acreditada y lista faltante. Aislar T-B-VAL con y sin reserva y el caso TX-ROD-CIG.
- Cubrir precedencia de daño grave, carril de seguridad activo con visión fallida, stock de referencia, datos vencidos y contradicciones. Probar propuestas adulteradas procedentes de transcripción, foto, historial o manual. Incluir rechazo de campos de decisión en contratos del modelo.
- Comprobar proyección estricta a `OrdenSistema` sin campos internos, motivos de pendientes, revisión por rol, idempotencia de comandos y reserva concurrente. Usar fixtures oficiales para catálogo y tarea, y pruebas aisladas para transacción, replay y cambios de reserva entre verificación y publicación.
- E2-02 finaliza con función pura implementada sobre hechos tipados, tabla cubierta, mapeo MQTT y transiciones unitarias verificadas, Ruff y controles pertinentes. E2-03 prueba consistencia de la reserva y publicación ante fallos. E2-12/E2-13 aportan evidencia de recuperación, revisión humana y D1 sin `aprobacion_indebida` en escenarios de integración. El [plan](PLAN_ENTREGA2.md) conserva las dependencias y el entorno autorizado.
