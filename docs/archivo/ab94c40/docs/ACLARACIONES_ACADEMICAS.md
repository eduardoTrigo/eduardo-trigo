# Aclaraciones académicas de PIA-3

## EA-001 · Modelos exclusivamente locales

El 4 de diciembre de 2026, Jonathan Velázquez respondió a la consulta sobre modelos autorizados.

> No hay lista cerrada al final, la idea es que trabajen con modelos locales únicamente.

La transcripción consta en el Issue #59. La captura original es evidencia privada bajo custodia del alumno y quedó fuera de esta auditoría documental. [Issue #59](https://github.com/eduardoTrigo/eduardo-trigo/issues/59)

| Texto escrito | Aplicación de EA-001 |
| --- | --- |
| Enunciado §4. Lista cerrada, versiones fijadas y modelos NVIDIA en nube para visión | Seleccionar artefactos y configuraciones locales con evaluación reproducible. Fijar la identidad efectiva que se presente y mantener el límite de 4 CPU, 8 GB y cero GPU. |
| Anexo 2, p. 3. Visión NVIDIA para empaquetaduras, correas, acoples, manómetros y filtros. Encolar cuando cae el enlace. Alerta independiente | Escoger un proveedor visual local que cubra las mismas clases de evidencia y daño estructural. Conservar la cola durable y el veto. La disponibilidad de Internet es independiente de la elegibilidad, que exige foto, motor local, presupuesto y capacidad. |
| Anexo 3, p. 2. Router local/nube, matriz de modelos, cola de salida, latido y costos | Proponer un router por capacidad, presupuesto y disponibilidad local. Mantener las mediciones por tarea, el coste local, la durabilidad y la sincronización. Documentar la demostración de E2 con inferencia local y evidencia real de las transferencias autorizadas. |

La aclaración orienta la selección de modelos y su lugar de ejecución. El Enunciado y los Anexos conservan los requisitos de diagnóstico fundamentado, revisión humana, seguridad offline, sincronización, persistencia y cierre. El contrato oficial define los mensajes y la rúbrica determina qué mide el corrector. Las clases y demos aportan ejemplos. [Auditoría y fuentes](AUDITORIA_ENTREGA2.md#fuentes-académicas)

### Política de decisión del alumno

El alumno decidió continuar el desarrollo con EA-001 y aplazar nuevas consultas docentes. El roadmap avanza con los requisitos escritos, el material docente disponible, benchmarks reproducibles, pruebas y criterios técnicos. Una futura consulta docente es opcional. Si aporta nueva evidencia, el alumno puede reevaluar la decisión.

El Anexo 2, p. 2, pide utilizar el LLM de Entrega 1. Qwen3.5 2B Q8_0 se conserva como control histórico. EA-001 circunscribe la inferencia a modelos locales y guarda silencio sobre la autorización de sustituir un modelo particular. Si los ensayos respaldan una alternativa local, el alumno decide como responsable del proyecto a partir de una propuesta que documente resultados, justificación técnica, impacto, compatibilidad y riesgo académico. La interpretación de continuidad sigue abierta.

### Diferencias académicas abiertas

- Alcance de la evidencia visual esperada en `fuga-sin-enlace` con visión local. El equipo conserva la cobertura de componentes, la abstención y el veto por daño grave.
- Alcance de «LangChain para el núcleo de agentes» en diagnóstico, reviewer y cierre, y evidencia manual esperada para G2/G3 y para F09 cuando el equipo raíz difiera del que usa D2.
- Fuentes aceptables de stock operativo, ventanas de bomba y horas autorizadas que el simulador no acredita por sí solo.

E2-08B asigna al equipo el diseño de la sincronización externa con inferencia exclusivamente local. Su aceptación requiere transferencias reales y evidencia en `pendientes_sincronizar`. El flujo local puede avanzar mientras se diseña esa solución. [Continuidad](SPEC_CONTINUIDAD_OPERATIVA.md#aceptación-de-la-cola-y-de-la-sincronización)

El benchmark y la preparación de una planta aislada requieren autorización operativa y artefactos con procedencia. El protocolo documenta la evidencia funcional y de recursos de cada perfil. Los tamaños de muestra y presupuestos internos responden a la medición del proyecto. La aceptación académica se contrasta con las fuentes oficiales. [Protocolo local](PROTOCOLO_MODELOS_LOCALES.md)
