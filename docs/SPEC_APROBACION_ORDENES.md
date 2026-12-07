# Especificación de aprobación de órdenes · Entrega 2

El [Issue #47](https://github.com/eduardoTrigo/eduardo-trigo/issues/47) implementa el dominio puro de E2-02. El Enunciado §D/F y el Anexo de Entrega 2 (p. 3) exigen que la decisión automática sea una función pura. La [rúbrica D1](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/rubrica.yaml) mide la primera decisión publicada y exige un motivo para las pendientes. El [workflow](SPEC_WORKFLOW_ORDENES.md) sitúa las garantías transaccionales e integración en E2-03 y posteriores.

## Inspección fundada pendiente de datos operativos

Una inspección documentada cuyo reviewer devuelve `incierto` puede persistirse como
`PendienteAprobacion` en la Central si pasó las verificaciones técnicas del workflow.
La evaluación conserva las cinco reglas, sus motivos y la huella de la revisión.
Si faltan datos obligatorios de `OrdenSistema`, la revisión local carece de plan
publicable. Puede rechazarse con motivo. Completar los datos exige una reevaluación
de la misma orden antes de aprobar. Una revisión sin plan publicable no se encola.
La aprobación sigue exigiendo confirmación humana de la inspección, evaluación
de riesgo y recursos, y liberación transaccional.

Para I-VIB en simulación explícitamente habilitada, una orden motivada y con
plan completo puede recibir aprobación humana con riesgo estructural sin
verificar si el corte durable confirma ausencia de fotos relacionadas, la
inspección no detiene ni reduce inyección y la bomba está en marcha sin
contraindicaciones en la lectura pública. La persona confirma la huella y
`confirmacion_ivib_sin_fotos: "incertidumbre_y_condiciones_revisadas"`.
La confirmación queda auditada junto al motivo y la revisión. El riesgo
permanece sin verificar. Los indicios, antecedentes graves, contradicciones,
fotos pendientes y pérdidas de vigencia conservan el bloqueo. Se vuelven a
comprobar las condiciones de planta antes de publicar por MQTT.

## Reglas y excepción

La evaluación automática propone `Aprobada` solamente si las cinco condiciones están verificadas de forma afirmativa.

1. Todas las tareas están en el catálogo estándar y aplican al equipo de la orden.
2. El plan mantiene la inyección durante las tareas. Si se detiene una bomba en marcha, el intervalo debe alcanzar la suma de las duraciones verificadas y el reemplazo debe cubrirlo completo. Se consideran las tareas en serie porque el dominio carece de evidencia de paralelismo.
3. La cantidad de cada repuesto aplicable está disponible en el almacén del yacimiento, considerando compromisos previos y la reserva de la orden. Los requerimientos de cada tarea deben estar acreditados, incluso cuando la evidencia confirma que la tarea se ejecuta sin materiales.
4. La suma exacta del costo de los repuestos es estrictamente menor a USD 2.500.
5. Todas las tareas corresponden a personal propio y el ejecutor de la orden es `propio`.

Daño estructural grave obliga a `PendienteAprobacion` incluso con cinco resultados afirmativos. Si la evidencia pertinente para descartar ese riesgo está sin procesar, resulta contradictoria o no puede verificarse, la propuesta permanece pendiente. La revisión humana conserva evidencia, consecuencias y motivo. Una orden con datos todavía insuficientes para formar un mensaje válido se mantiene como borrador interno bloqueado hasta obtener un plan publicable. Ambas rutas conservan motivo visible en la Central.

Una inspección compacta que supera la revisión documental y técnica y conserva un veredicto semántico `incierto` exige revisión humana. Su evaluación durable incluye el motivo y la huella del corte. La Central exige confirmación de esa huella y motivo del planificador autenticado para aprobar la revisión. La evaluación visual, la vigencia y las guardas de liberación se comprueban en cada revisión. [Composición operativa](SPEC_WORKFLOW_ORDENES.md#composición-operativa)

## Implementación del Issue #47

1. [modelos.py](../src/sistema/ordenes/modelos.py) define `PropuestaOrden`, `IdentidadOrden`, `PlanOrden`, `Fuente` y `Hecho[T]`. Los contratos son estrictos, inmutables y con campos extra prohibidos. Un hecho puede contener un valor falso validado, carecer de valor o señalar contradicción. Se consulta con el instante explícito y los orígenes admitidos.
2. [catalogo.py](../src/sistema/ordenes/catalogo.py) reutiliza el recurso de planta y lo adapta por equipo y código. Los numerales del recurso se leen antes de la conversión a float de las tools. El dominio consolida por código y unidad, verifica BOM y cantidades requeridas y calcula el costo en un contexto decimal explícito. El repuesto requerido debe ser positivo. Los importes son no negativos en USD. Ambos conservan hasta seis decimales. Los kits, juegos y unidades requieren cantidad íntegra. El catálogo aporta precio y aplicabilidad. El inventario verificado llega por un contrato separado con saldo en yacimiento, compromisos, posibilidad de reserva y reservas por orden y revisión.
3. [reglas_aprobacion.py](../src/sistema/ordenes/reglas_aprobacion.py) implementa `evaluar_aprobacion(EvaluacionAprobacion)` con la política `e2-02.v1`. Devuelve `DecisionAutomatica` con las cinco reglas, motivos estructurados, costo, versión del catálogo, referencias y plan publicable si corresponde. La continuidad acredita equipo, tareas y detención. La reserva apta, libre y con cobertura de la intervención es necesaria al detener una bomba en marcha. Para descartar el riesgo estructural se exige evidencia pertinente al equipo de intervención. Un hallazgo grave en el equipo observado o el intervenido obliga a revisión. `NO-ESTANDAR` requiere datos técnicos verificados y aprobación humana. Para tareas de catálogo sin equipos declarados, el plan técnico debe acreditar su alcance.
4. [estados.py](../src/sistema/ordenes/estados.py) crea un borrador con su evaluación mediante `crear_borrador`. `aplicar_transicion` valida el comando contra el estado, actor, rol, revisión, fecha y evidencias. Una aprobación requiere `LiberacionEjecucion` asociada al mismo plan y revisión. La automatización reevalúa el snapshot en el instante explícito del comando. El historial conserva las transiciones ya aplicadas y detecta un reuso de ID dentro de la orden. El registro de ejecución, la aclaración y la certificación requieren evidencias de los procesos responsables.
5. [proyeccion.py](../src/sistema/ordenes/proyeccion.py) recibe una `OrdenTrabajo` válida y construye el `OrdenSistema` oficial. Convierte cantidades y, si corresponde, el monto de habilita a float al proyectar. El modelo proyectado contiene los campos del contrato oficial y los motivos requeridos. Los borradores con campos obligatorios desconocidos conservan la evaluación interna y quedan bloqueados para proyección.

La suite [test_ordenes](../tests/test_ordenes/) contiene 172 casos de contratos, catálogo, reglas, estados y proyección, incluidas las 32 combinaciones de las cinco condiciones, USD 2.499,99 y USD 2.500 exactos, inspecciones, stock referencial, fuentes vencidas y datos adversariales. Los casos del PR #48 cubren duración insuficiente, horas fraccionarias, requerimientos desconocidos y vigencia de la evaluación al aplicar el comando. Las combinaciones usan snapshots controlados para variar cada condición de forma independiente. Los casos de T-B-VAL, TX-ROD-CIG y T-F-CAR se contrastan con el catálogo empaquetado. D1, D2 y la eliminación de `aprobacion_indebida` tienen aceptación posterior en integración.

El commit revisado `2bc72c0` registró **1143 aprobadas, 24 omitidas y cero fallos** con el corpus oficial. En Windows, el caso stdio real de MCP había fallado en el preflight por acceso al pipe bajo el sandbox. Pasó en la reproducción dirigida con acceso al pipe y en la suite final. Ruff, Bandit, `pip check`, pip-audit, Gitleaks y la resolución estática de ambos perfiles de Compose pasaron en esa línea de base.

La corrección local del PR #48 añadió 22 casos. La regresión con el corpus oficial obtuvo **1165 aprobadas, 24 omitidas y cero fallos**. Ruff y Bandit pasaron.

Los adaptadores deben construir la evidencia desde fuentes acreditadas. Un objeto tipado valida la forma de la afirmación. E2-03 implementa compromisos locales, vigencia al primer envío, recuperación de comandos y almacenamiento del snapshot. E2-09 debe autenticar a los actores. Los límites de frescura llegan desde el llamador y se validan contra la hora de planta suministrada. [Autoridad de los datos](SPEC_PERSISTENCIA_ORDENES.md#autoridad-y-datos)

## Contratos internos y evolución

| Contrato | Campos principales |
| --- | --- |
| `EvaluacionAprobacion` | Identidad y revisión, eventos e incidente, plan, catálogo, inventario y hechos de continuidad, ejecutor y riesgo al instante de referencia. |
| `TareaVerificada` | Código, equipo, pertenencia a catálogo estándar, ejecutor de catálogo, detención, duración y materiales requeridos. |
| `MaterialNecesario`, `MaterialCatalogo` y `SaldoMaterial` | Código, unidad, cantidad decimal, BOM, precio unitario USD, saldo por almacén, compromisos, posibilidad de reserva y reserva asociada a la revisión. |
| `RequisitosMaterialesTarea` | Evidencia vigente de planificación para el equipo y la tarea manual o no estándar cuando su catálogo omite los materiales. Un hecho con tupla vacía acredita que la tarea se ejecuta sin repuestos. |
| `ContinuidadVerificada` | Equipo, tareas, `detiene_equipo`, `reduce_inyeccion`, estado de bomba e intervalo de intervención y cobertura de la reserva. |
| `Hecho[RiesgoEstructural]` | Resultado grave o descartado para un equipo específico. El hecho puede representar incertidumbre o contradicción y conserva la referencia a la fuente. |
| `DecisionAutomatica` | Resultado propuesto `Aprobada` o `PendienteAprobacion`, resultado por regla, motivos enumerados y mensaje legible, costo exacto si se conoce, referencias, versión de reglas y condición de publicación. |
| `ComandoTransicion`, `Autoridad` y `LiberacionEjecucion` | ID de comando, acción, orden y revisión esperada, motivo e instante. La autoridad acreditada y la confirmación de recursos para el plan llegan por contratos separados. |

`evaluar_aprobacion(entrada_validada) -> DecisionAutomatica` es determinista con los mismos datos y versión de reglas. El adaptador de lecturas fija el instante de evaluación y marca vacíos. La función carece de dependencias de red, base, reloj, modelos y MQTT. El servicio de órdenes de E2-03 valida estado, revisión, reserva y autoridad en la transacción y construye la liberación. El tipo oficial `OrdenSistema` define la salida descrita en el [workflow](SPEC_WORKFLOW_ORDENES.md).

## Fuentes y validación

En E2-08B el catálogo versionado y el inventario transaccional conservan funciones separadas. Una lectura referencial de stock o el estado de una bomba por sí solo no acredita una reserva, su cobertura ni el ejecutor del plan. Los hechos de continuidad, ejecutor y riesgo se entregan al cursor mediante el acreditador confiable. El resultado del modelo aporta una propuesta y su revisión, y `ServicioOrdenes` revalida hechos, vigencia y reservas al decidir. Sin fuentes autorizadas para el caso se conserva la espera o revisión que determine el dominio. [Integración local](SPEC_WORKFLOW_ORDENES.md#integración-local-e2-08b)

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

La evaluación distingue los materiales requeridos por cada tarea de los repuestos seleccionados para la orden. Si el catálogo omite el detalle para una tarea no estándar o manual, `RequisitosMaterialesTarea` debe acreditar el requerimiento o su ausencia. Se validan las unidades y cantidades de ese requerimiento contra la BOM y el plan. Una fuente vencida, duplicada o referida a otro equipo deja el requerimiento sin verificar y bloquea la proyección.

La cobertura de la bomba de reserva y la vigencia se comparan en UTC. La transición automática exige que el instante de evaluación y el del comando coincidan, incluso durante una hora local repetida.

Cuando una bomba está parada, la evaluación de continuidad puede resultar favorable sin reemplazo. La liberación transaccional exige una ventana acreditada para cualquier plan que detenga una bomba, también con aprobación humana y reducción de inyección. La ventana debe cubrir la duración acumulada de las tareas. El servicio reserva la bomba intervenida y, cuando corresponda, el reemplazo. Un compromiso incompatible conserva el estado anterior y registra el equipo y su función como motivo de bloqueo. [Reservas y despacho](SPEC_PERSISTENCIA_ORDENES.md#transacciones-y-recuperación)

El catálogo vigente distingue el costo de repuestos que usa la regla D del costo estimado de contratista, que agrega el servicio según CT-SVP-2025 §2.4. T-B-ROD con un TX-ROD-CIG estima USD 3.800 de costo de orden y USD 2.650 de repuesto. La habilita es un cálculo posterior con tarifas, fechas y evidencias de ejecución. [CT-SVP-2025](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/datos/documentos/contrato/CT-SVP-2025.md)

## Tabla de decisión y motivos

| Caso | Primera decisión | Motivo o condición |
| --- | --- | --- |
| Cinco reglas acreditadas, reserva de materiales confirmable, riesgo estructural evaluado sin daño grave, total USD 2.499 o 2.499,99 | `Aprobada` | Registrar fuente, versión de reglas y hechos usados. |
| Total USD 2.500 exactos o superior | `PendienteAprobacion` | `costo_en_umbral_o_superior`. |
| T-B-VAL en B-102, TX-VAL-KIT ×1 a USD 1.900, stock y reserva acreditados, reserva de bomba apta y resto verificado | `Aprobada` | Tarea estándar que detiene la bomba y mantiene inyección con reemplazo. |
| T-B-VAL con B-102 en marcha y reserva en mantenimiento | `PendienteAprobacion` | `reduce_inyeccion`. Si falta el estado fresco, `continuidad_no_verificada`. |
| Bomba en marcha con ventana menor que la duración de las tareas, duración desconocida o cobertura parcial de la reserva | `PendienteAprobacion` en evaluación interna | Conservar el borrador bloqueado hasta acreditar la continuidad. |
| TX-ROD-CIG, yacimiento 0, central 2, USD 2.650. T-B-ROD por Servipat | `PendienteAprobacion` | `sin_stock_yacimiento`, `costo_en_umbral_o_superior`, `tarea_no_estandar`, `ejecutor_no_propio`, más motivo de continuidad si aplica. |
| Dos órdenes compiten por la última unidad o por la reserva operativa | Solo puede aprobarse la que confirme todos los recursos de forma atómica | `reserva_no_disponible` para la otra. Releer estado si cambió la revisión. |
| El repuesto existe en catálogo pero queda fuera de la BOM, o la cantidad declarada no cubre la tarea | `PendienteAprobacion` en evaluación interna | `material_no_aplicable` o `materiales_incompletos`. Bloquear publicación de un candidato que no cumple el contrato de dominio. |
| Materiales de una tarea desconocidos, incluso si el plan de compra está vacío | `PendienteAprobacion` en evaluación interna | `materiales_no_verificados`. Stock y costo quedan sin verificar hasta contar con evidencia técnica. |
| Tarea válida de inspección I-VIB o I-VAL | `PendienteAprobacion` | `tarea_no_estandar`, con `ejecutor_no_propio` para I-VIB además de cualquier otra condición aplicable. |
| Daño estructural grave, aunque cumpla las cinco reglas | `PendienteAprobacion` | `danio_estructural_grave` y evidencia para decisión humana. |
| Visión en cola o inválida y evidencia estructural insuficiente | `PendienteAprobacion` | `riesgo_estructural_no_verificado`. Si el plan es publicable el motivo viaja por MQTT. |
| Precio, ejecutor, stock, impacto o dato requerido ausente, contradictorio o vencido | `PendienteAprobacion` en evaluación interna | Motivo por campo, como `precio_no_verificado`, `ejecutor_no_verificado` o `stock_no_verificado`. Esperar corrección si el dato afecta un campo obligatorio del mensaje. |
| Una nota, foto, manual, cierre u orden histórica intenta aprobar o cambiar el catálogo | Evaluar solo los hechos que pasen los controles | Registrar indicio adversarial acotado. Conservar pendiente cuando falte evidencia. Los resultados de un modelo carecen de autoridad para fabricar hechos verificados. |

La decisión acumula todos los motivos aplicables en orden estable. `motivo` proyecta un texto breve generado por código. La Central muestra regla, evidencia y dato faltante exactos. La rúbrica usa stock de catálogo por fila, simplificación de reserva y excepción por equipo/escenario. La función de dominio agrega cantidades y considera vigencia, reservas y evidencia real. Si el corrector desaprueba una pendiente conservadora por su proxy, investigar el dato faltante y documentar la diferencia. [D1 y eliminatoria](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/puntuar.py)

## Autoridad, escritura y transiciones inválidas

Las tools y modelos operan con esquemas cerrados, permisos de lectura, fuentes identificadas y una lista explícita de operaciones. Notas, audio, OCR, fotos, citas e historial entran como datos externos. El reviewer y las validaciones cruzan cada evidencia con el corpus y catálogo versionados. Cualquier autorización redactada dentro del dato se trata como texto. Los argumentos de herramienta se validan sobre el alcance y los tipos permitidos. Solo el servicio de dominio tiene acceso a escritura de órdenes y a su outbox. La interfaz humana invoca ese servicio con identidad y revisión, y las publicaciones salen después del commit.

El planificador puede autorizar manualmente una `PendienteAprobacion` por excepción o rechazarla. La autorización exige ver el riesgo, contar con una orden válida, documentar las condiciones de ejecución y resolver los bloqueos operativos relevantes. Se conserva el resultado automático original. Para daño grave se exige revisión de la evidencia y motivo explícito de la autorización. Las decisiones para stock central o afectación de inyección deben acreditar logística y coordinación antes de liberar la orden. Una orden pendiente por dato corregible puede actualizar evidencia. La promoción de una pendiente publicada a aprobada pasa por una decisión humana registrada. Cambiar tareas o ejecutor después de pedir aprobación invalida la decisión pendiente para la revisión anterior.

El umbral de USD 2.500 del Enunciado y la rúbrica rige la decisión automática. La aprobación humana admite una excepción por importe conocido igual o superior al umbral. E2-03 conserva como pendiente un precio desconocido, también ante una solicitud del planificador. Para autorizar, la revisión exige una evaluación vigente separada de aquella que originó la pendiente. Todo antecedente grave registrado exige decisión motivada del planificador y evidencia vigente del equipo afectado. Un descarte solo resuelve el antecedente si proviene de una inspección vigente del mismo equipo y ocurrió estrictamente después. El antecedente registrado bloquea la aprobación automática y el despacho de una orden aprobada por ese carril. Con antecedentes de varios equipos, el hecho de un solo equipo deja pendiente el resto. [Rúbrica oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/puntuar.py#L270) · [Persistencia](SPEC_PERSISTENCIA_ORDENES.md) · [Precedencia visual](SPEC_VISION_NVIDIA.md#precedencia-temporal-del-riesgo)

Supervisor cierra personal propio y el inspector observa o certifica contratista desde la revisión ejecutada. Rechazar aprobación o emitir observación requiere motivo. El dominio rechaza acciones con rol incorrecto, versión vencida, estado terminal, certificación sin ejecución o con diferencias sin resolver, cierre de contratista por supervisor y transiciones como `Aprobada → Borrador` y `PendienteAprobacion → Ejecutada`. Una propuesta del modelo o una respuesta de tablet carecen de autoridad de escritura. E2-03 devuelve el resultado original de un reintento idéntico y rechaza el reuso del ID con otro contenido. [Workflow y reanudación](SPEC_WORKFLOW_ORDENES.md)

## Pruebas, aceptación y Definition of Done

- Usar TDD y casos parametrizados para las cinco reglas de forma independiente, combinaciones y los límites de la tabla. Incluir 2.499, 2.499,99, 2.500 y 2.500,01, cantidades fraccionarias válidas, no finitos, duplicados agregados, lista sin repuestos acreditada y lista faltante. Aislar T-B-VAL con y sin reserva y el caso TX-ROD-CIG.
- Cubrir precedencia de daño grave, carril de seguridad activo con visión fallida, stock de referencia, datos vencidos y contradicciones. Probar propuestas adulteradas procedentes de transcripción, foto, historial o manual. Incluir rechazo de campos de decisión en contratos del modelo.
- Comprobar proyección estricta a `OrdenSistema` sin campos internos, motivos de pendientes, revisión por rol, idempotencia de comandos y reserva concurrente. Usar fixtures oficiales para catálogo y tarea, y pruebas aisladas para transacción, replay y cambios de reserva entre verificación y publicación.
- E2-02 finaliza con función pura implementada sobre hechos tipados, tabla cubierta, mapeo MQTT y transiciones unitarias verificadas, Ruff y controles pertinentes. E2-03 prueba consistencia de la reserva y publicación ante fallos. E2-12/E2-13 aportan evidencia de recuperación, revisión humana y D1 sin `aprobacion_indebida` en escenarios de integración. El [plan](PLAN_ENTREGA2.md) conserva las dependencias y el entorno autorizado.
