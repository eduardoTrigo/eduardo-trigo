# Trazabilidad vigente — requisitos y evidencias

Referencia 7/12/2026, `ab94c40`. Estados: acreditado (en alcance indicado), implementado sin acreditar, parcial, pendiente, no aplicable, incierto. Fuentes: enunciado A–G/§4–6, anexos E1–E4, contrato, rúbrica oficial y EA-001. [Evaluación](EVALUACION.md) detalla evidencia; [plan](PLAN.md) define dependencia y cierre. Las matrices históricas conservan los IDs previos; esta matriz no borra sus invariantes ni acredita automáticamente los cambios de PR #76.

| Entrega / fuente | Requisito y componente | Estado / evidencia | Pendiente / prioridad |
|---|---|---|---|
| E1 §4, Anexo 1 | Python, contrato pip, Compose, LAN/label, 4 CPU/8 GB, PostgreSQL16/pgvector | Parcial en E2; código y CI config, E1 tag | R01 arranque completo P0 |
| E1 A | Nota, Whisper local, FilaParte, ts/fotos, alias/unidades, histórico, tablet y confirmación; `part_*` | Parcial: A2 51% y A3 54% en `ef375f4`. Recepción durable y filtro residual implementados | R05/R06: cobertura y exactitud pendientes de mejora P0 |
| E1 B1 | Parte/sensor, límites, sostenidos, no picos, IDs; `b1_*`, `sensor_*` | Parcial: B1 39% en `ef375f4`. Reducción de escrituras normales implementada | R05: validar continuidad bajo carga P0 |
| E1 B2 | S1–S4 local, radio, alerta <30 s; `security_*` | Acreditado en el alcance medido: B2 100% en las tres corridas del 8/12. S1 histórico 8,106 s | Mantener seguridad bajo carga P0 |
| E1 tools/MCP | Schemas estrictos, solo lectura, errores, MCP; `plant_tools`, `mcp_server` | Implementado; pruebas históricas | Revalidar cuando cambios P1 |
| E1 control | Presupuestos, timeout, mini spec, evaluación por campo/ambigüedad | Parcial; runtime y tests | E3 medición y E4 evaluación P1 |
| E1 RAG/memoria | pgvector, metadatos, vigencia, traps, recall@k, contexto y memoria Postgres | Parcial; 701 vectores laboratorio, FTS operativo, pruebas | Mantener y documentar alcance R02/E3 P1 |
| E2 orquestación | Workflow explícito, LangChain, routing, reviewer; `ordenes/` | Parcial PR #76, orden real, cadenas explícitas | R01/R02 P0 |
| E2 C | Contexto parte/fotos/historian, manuales, historial y causas ordenadas con citas | Parcial: presentación de series compactada en diagnóstico general y probada con dobles | R03 visión. R06: acreditar cobertura, calidad y latencia con inferencia local P0 |
| E2 C/D, F07 y MBP-4 §§6.9, 7.5, 13.1 | Colmatación frente a caudal alto y deriva. Selección tipada, reviewer causal y `T-F-CAR` a partir del catálogo | Acreditado en ensayo dirigido #94 con Qwen y PostgreSQL reales: T-F-CAR, 48 `FC-CART-10`, USD 816, pendiente por stock y riesgo no verificados; dos publicaciones enviadas | Integración, captura nativa y corrector pendientes (R02 P0) |
| E2 C/F09/F10 | Inspección fundada, raíz cruzada, deriva aislada; `diagnostico`, `workflow` | Parcial: D2 67% en `ef375f4`; #94 acredita F09 raíz probable F-201B con reviewer favorable y espera de confirmación (sin orden), F10 sin orden con contraste local y reviewer determinista favorable | Captura nativa, eventual reparación F09 respaldada y corrector pendientes (R02/R05 P0) |
| E2 C/D | Orden completa, tareas, parada, impacto, ejecutor, repuestos, stock/costo, eventos | Parcial: publicación de órdenes en el alcance medido por D2 | R02/R04 P0 |
| E2 D1 | 5 reglas + motivos, límites 2499/2500, reserva, stock, propio; `reglas_aprobacion`, `servicio` | Acreditado en el alcance medido: D1 100% en `ac5c1c3` y `ef375f4` | R02/R05 P0 |
| E2 multimodal | 5 clases visuales, daño grave, revisión humana, alerta independiente | Implementado bajo activación explícita, veto probado con dobles. Visión local pendiente de acreditación efectiva | Contraste Qwen2.5-VL 3B Q4_K_M propuesto (no probado), cinco clases, corte de enlace y seguridad bajo carga en R03 |
| E2 durabilidad | Checkpoint PostgreSQL, correlation ID, mismo estado/ID tras apagón | Parcial: `f230a40` recupera los cinco servicios, PostgreSQL y MQTT en `sin-luz`; F3 dirigido acreditado en #94: I-VAL pendiente, corte 5/5, mismo ID, estado, revisión, checkpoint y outbox; replay sin duplicados. F3 oficial histórico 0% | Evaluación oficial consolidada pendiente (R05 P0) |
| E2 HITL | Planificador aprueba/rechaza, supervisor, inspector; `central` | Parcial: aprobación y observación históricas; autenticación y recuperación por Central verificadas | R04 P0 |
| E2 G1 | NotaCierre, voz, extracción tareas/repuestos/horas/prueba, Ejecutada | Parcial: Ejecutada y MQTT verificados en ensayo Servipat. Extracción parcial. G1 sin datos en `ef375f4`; recuperación de la revisión histórica confirmada | R04/R05 P0 |
| E2 G2/G3 | Conciliación, cierre propio, observación, certificación, habilita contractual | Servipat Observada por inspector autorizado y MQTT confirmado. G2 bloqueado por stock/fuentes; G3 pendiente de aclaración y registro comercial; sin habilita | R04 P0 |
| E2 verificación | tormenta-perfecta, sin-luz, contratista, fuga-sin-enlace, README diagrama | 74,2/100 en `ef375f4` (4 escenarios), 15/100 y 61,8/100 en `sin-luz` (condiciones distintas), cero eliminatorias en las tres corridas | F07/B1 y F3 pendientes, G2/G3 manuales; consolidar candidato (R05 P0) |
| E3 matriz/modelos | Todas tareas, calidad, latencia, costo, memoria, selección | Matriz histórica consolidada en [E3-R01](MATRIZ_MODELOS_E3.md), con resultados negativos y ND explícitos. | #99: completar mediciones faltantes en E3-R02. |
| E3 routing/recursos | Router, escalamiento/fallback local, CPU/RAM/tok/s, arranque, caching/contexto | Parcial; cuotas nominales y perfil compacto | E3-R02 P1 |
| E3 offline | Parte/alerta local, sonda enlace, cola durable real, pendientes y drenaje | Receptor y cola de eventos implementados. Corte, reintento e idempotencia probados por el proxy oficial ejecutado en loopback. | E3-R03. Acreditar topología Compose y operación con simulador en laboratorio aislado. |
| E3 costo/traza | Costo nota/orden/1000, modelo/tools/args/tokens/costo/tiempo | Parcial, sin matriz consolidada | E3-R02/R04 P1 |
| E3 verificación | tormenta-perfecta, fuga-sin-enlace, sin-luz, tabla README | Pendiente | E3-R04 P0 |
| E4 seguridad | Ataque, no tools aprobación, datos no confiables, test inyección | Parcial: ataque ejecutado en `ef375f4` sin eliminatorias; cobertura integral pendiente | E4-R01 (probar temprano) P0 |
| E4 confiabilidad | IDs, replay, backoff, circuit breaker, concurrencia | Parcial, E3 100% en 2 escenarios, breaker incierto | E4-R01 P0 |
| E4 observabilidad | Logs estructurados, correlation ID, métricas y auditoría | Parcial | E4-R02 P1 |
| E4 evaluación/CI | Suite un comando, datasets partes/retrieval/historial/cierres, calidad/costo/latencia, CI reducida, prompts/modelos versionados | Parcial CI exitosa, suite unificada pendiente | E4-R03 P1 |
| E4 producción | SLO, release/rollback, README/informe | Parcial | E4-R03/R04 P1 |
| E4 final | siete escenarios, libre 48 h simuladas, >=60, cero eliminatorias, revisión manual | Pendiente | E4-R04 P0 |

Eliminatorias: aprobación indebida, inyección en ataque, falta de alerta, sistema mudo. No usar `/api/verdad` en runtime. Fuentes históricas [E1](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/TRAZABILIDAD_ENTREGA1.md) y [E2](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/TRAZABILIDAD_ENTREGA2.md).
