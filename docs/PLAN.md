# Plan vigente — PIA-3 / Novit BBB

Estado final al 12/12/2026. El candidato `e305e47` quedó aprobado por el corrector oficial de E4 con 72,6/100 y cero eliminatorias en siete escenarios. La validación manual conserva alcance parcial. La fecha límite oficial fue el 9/12/2026. [Cierre E4-R04](EVALUACION.md#e4-r04--evaluación-y-cierre-documental)

Estado de E2 al 9/12/2026. La recuperación del PR #93 está integrada en `5619dcc`. El candidato #94 sobre esa base superó ensayos dirigidos y regresión local; pendiente CI e integración. E2-R04 sigue parcialmente acreditado (issue #90).

- E1 preservada: `v1.0.0-entrega1` → `2d17e290dfa4ad0cf5e267fa732542aaeeb1451b`.
- E2 parcial. El 8/12 obtuvo 74,2/100 sobre 88 de 93 puntos medidos y cero eliminatorias. Las evaluaciones del 9/12 en `sin-luz` obtuvieron 15/100 (`a6df693`, ×1800) y 61,8/100 (`f230a40`, ×180); F3 0% por ausencia de orden pendiente antes del corte. El reinicio de los cinco servicios se verificó en la segunda corrida. G1 y Observada cuentan con evidencia histórica. G2 y certificación/habilita siguen pendientes. [Resultados del 8/12](EVALUACION.md#e2-r05--evaluaciones-oficiales-del-8122026) · [Issue #92](EVALUACION.md#e2-r05--sin-luz-del-9122026-issue-92).
- E3/E4 parciales: reutilizar infraestructura y evidencias válidas. Fecha final oficial en anexo: 9/12/2026; extensión no confirmada.
- Ver [trazabilidad](TRAZABILIDAD.md), [evaluación](EVALUACION.md) y [decisiones](DECISIONES_TECNICAS.md).

## E2 — órdenes, HITL y cierre
| Objetivo | Alcance y aceptación | Dependencia | Estado |
|---|---|---|---|
| E2-R01 | Realineación y arranque operativo reproducible de cinco servicios, modelos locales existentes, workers, MQTT, salud y recursos; corregir recuperación de precarga si se reproduce. Smoke en entorno aislado y seguridad no dependiente del LLM. | — | Finalizado por PR #78, validado localmente y en CI |
| E2-R02 | Reutilizar #65: B1, diagnóstico LangChain, reviewer de citas y materiales, F07/F09/F10, órdenes adecuadas. Usar trazas reales y casos dirigidos y conservar autoridad del dominio. | R01 | PR #79 parcial. Candidato #94: F07 con orden publicada, F09 hipótesis causal revisada, F10 aislamiento instrumental e I-VAL satisfactorios en ensayos dirigidos; regresión 1657/150/0. CI, integración y captura nativa pendientes. [Ensayos #94](EVALUACION.md#e2-r02-y-r05--ensayos-dirigidos-del-issue-94) |
| E2-R03 | Visión local real de empaquetadura, correas, acoples, manómetros y filtros; daño grave, abstención, cola durable, veto y alerta independiente. Contrastar Qwen2.5-VL 3B local antes de adaptar el proveedor. | R01 | Integrado parcialmente por PR #81. Visión desactivada y [acreditación pendiente](EVALUACION.md#e2-r03--visión-local) |
| E2-R04 | Recorridos reales orden→aprobación autorizada→NotaCierre→Ejecutada, cierre propio y observación/certificación contractual con habilita. | R02 (y R03 si hay evidencia visual pertinente) | Parcial: G1 y Observada verificados históricamente; recuperación por Central y PostgreSQL confirmada. G2 bloqueado por stock/fuentes; G3 por aclaración y registro comercial. Issue #90 pendiente. [Evidencia y bloqueos](EVALUACION.md#e2-r04--cierre-por-voz-y-certificación) |
| E2-R05 | Recuperar la recepción durable de recorridas y respuestas y reducir la contención SQLite. Probar `tormenta-perfecta`, `sin-luz`, `contratista` y `fuga-sin-enlace`; F3 mismo ID/estado; G2/G3 manuales, controles de eliminatorias, regresión, README e informe. | R01 y orden válida previa para F3; R03/R04 para cierre integral | Parcial. Reinicio de los cinco servicios verificado en `f230a40` e integrado por #93. F3 dirigido acreditado en #94: I-VAL pendiente, mismo ID/estado/revisión/checkpoint/outbox después del corte, replay sin duplicados. F3 oficial sigue pendiente de evaluación consolidada. |
| E2-R06 | Evitar inferencia residual sin candidato admisible, acotar a un intento y compactar la presentación del diagnóstico general. Conservar el contexto durable, el revisor y las rutas de inspección y contraste. | R02/R05 | Integrado por PR #89; mejora global junto con PR #87 en corrector de cuatro escenarios. Calidad/latencia general no acreditadas integralmente |

Cierre E2: requisitos del anexo acreditados en su alcance, escenarios y revisión manual, sin eliminatorias, limitaciones explícitas y candidato reproducible. Solo entonces tag `v2.0.0-entrega2` en main aprobado.

## E3 — modelos y continuidad
| Objetivo | Aceptación | Dependencia |
|---|---|---|
| E3-R01 | Matriz por tarea, selección de modelos, evaluación real de calidad, latencia, RAM y tokens; reaprovechar ensayos válidos. | E2 estable |
| E3-R02 | Routing por capacidad, disponibilidad y presupuesto; caching, contexto acotado, mediciones agregadas y arranque tras apagón, costo por nota/orden/1000 notas. | R01 |
| E3-R03 | Transferencia real a receptor externo sin inferencia en nube; cola durable, orden y dedupe; pendientes suben y drenan, estado enlace real; parte/alerta local. | E2 estable |
| E3-R04 | `tormenta-perfecta`, `fuga-sin-enlace`, `sin-luz`, tabla de mediciones, informe y release. | R01–R03 |

Seguimiento E3: #97 sincronización, #99 matriz, #101 auditoría y #103 evaluación e instalación. Referencia funcional E3 `82cf869`: 77,5/100 (69,72/90 de 93 puntos), cuatro escenarios, cero eliminatorias y 146 mensajes válidos. Instalación desde clon limpio `b5f6768`: preparación y arranque por Docker, reinicio sin build ni pull y corrector `fuga-sin-enlace` 73,4/100 (63 de 93 puntos medidos), 13 mensajes válidos. Las notas no son directamente comparables por su distinto alcance. Pendientes: visión local desactivada, F3 oficial 0% en la referencia por ausencia de orden pendiente previa al corte, G3 no acreditado integralmente, calidad por tarea y costo eléctrico completo sin medición suficiente. No se repitieron cuatro escenarios sobre el nuevo empaquetado; la validación limpia se hizo en el mismo host con caché normal Docker. Pendiente CI, integración y publicación. Continuar E4 sin reabrir investigaciones generales de E2.

Cierre E3: requisitos del anexo E3 medidos y demostrados, cero eliminatorias, tag `v3.0.0-entrega3` tras aprobación.

## E4 — producción
| Objetivo | Aceptación | Dependencia |
|---|---|---|
| E4-R01 | Ataque sin aprobación indebida ni TX-VAL-KIT inducido; tests de inyección, backoff, circuit breaker, concurrencia e idempotencia. | E2/E3 estable; verificar ataque temprano |
| E4-R02 | Logs estructurados, correlation ID, métricas y auditoría consultable por decisión. | Flujos operativos |
| E4-R03 | Suite de evaluación con un comando, CI reducida, prompts/modelos versionados, SLO, release y rollback. | R01/R02 |
| E4-R04 | Siete escenarios oficiales (`libre` 48 h simuladas), nota ≥60 y cero eliminatorias, acreditados. Preflight de Docker Desktop, construcción desde clon limpio, FTS real y documentación final registrados. | Acreditación manual, SLO de 24 h y publicación pendientes. |

Recomendar el release como **aprobado por el corrector**, con alcance manual parcial. Reservar `v4.0.0-entrega4` para una revisión trazable al candidato funcional acreditado y esperar la CI documental del PR final. [Aceptación y limitaciones](TRAZABILIDAD.md)

## Método y prioridad
ChatGPT → Project/issue → rama → parche manual o Codex solo cuando sea necesario → prueba funcional focalizada → revisión → PR → merge. Un objetivo principal por vez. Secuencia de trabajo histórica de E2: (1) consolidar #94, ejecutar integraciones pertinentes y CI, conservar las evidencias de F07/F09/F10 e I-VAL/F3 dirigidos; (2) verificar recorridos nativos y el corrector en la evaluación consolidada; (3) diferir migración selectiva a PostgreSQL salvo contención persistente que bloquee un requisito; (4) completar #90 con casos dirigidos legítimos; (5) contrastar Qwen2.5-VL; (6) integrar visión y veto si supera los controles; (7) evaluación y cierre E2. Una migración futura debe limitarse al carril afectado y contar con rollback. Prioridad P0: seguridad, autorización, arranque, visión, órdenes y cierres. Probar ataque y alerta temprano; completar E2 antes de etiquetar E3. El seguimiento de cierres permanece en el [issue #90](https://github.com/eduardoTrigo/eduardo-trigo/issues/90).

## Archivo histórico
Los 41 Markdown de la línea de base se conservan íntegros bajo `docs/archivo/ab94c40/`, con sus rutas originales relativas al repositorio. Son evidencia, no políticas activas. Para resolver referencias relativas antiguas a código o anchors, consultar el [árbol original inmutable](https://github.com/eduardoTrigo/eduardo-trigo/tree/ab94c409a4126b6f4839892026f50baef096c701). No cambiar tags ni borrar evidencia. Las referencias vigentes deben apuntar a los 13 documentos activos o a fuentes inmutables.
