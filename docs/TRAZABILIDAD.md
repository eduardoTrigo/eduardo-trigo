# Trazabilidad vigente — requisitos y evidencias

Referencia 7/12/2026, `ab94c40`. Estados: acreditado (en alcance indicado), implementado sin acreditar, parcial, pendiente, no aplicable, incierto. Fuentes: enunciado A–G/§4–6, anexos E1–E4, contrato, rúbrica oficial y EA-001. [Evaluación](EVALUACION.md) detalla evidencia; [plan](PLAN.md) define dependencia y cierre. Las matrices históricas conservan los IDs previos; esta matriz no borra sus invariantes ni acredita automáticamente los cambios de PR #76.

| Entrega / fuente | Requisito y componente | Estado / evidencia | Pendiente / prioridad |
|---|---|---|---|
| E1 §4, Anexo 1 | Python, contrato pip, Compose, LAN/label, 4 CPU/8 GB, PostgreSQL16/pgvector | Parcial en E2; código y CI config, E1 tag | R01 arranque completo P0 |
| E1 A | Nota, Whisper local, FilaParte, ts/fotos, alias/unidades, histórico, tablet y confirmación; `part_*` | Parcial: A2 41% y A3 42% en `ac5c1c3`. Recepción durable y filtro residual implementados | R05: validar recepción bajo carga. R06: acreditar extracción residual con Qwen local P0 |
| E1 B1 | Parte/sensor, límites, sostenidos, no picos, IDs; `b1_*`, `sensor_*` | Parcial: B1 34% en `ac5c1c3`. Reducción de escrituras normales implementada | R05: validar continuidad bajo carga P0 |
| E1 B2 | S1–S4 local, radio, alerta <30 s; `security_*` | Acreditado en el alcance medido: B2 100% en ambas corridas del 8/12. S1 histórico 8,106 s | R05: revalidar tras los cambios de concurrencia P0 |
| E1 tools/MCP | Schemas estrictos, solo lectura, errores, MCP; `plant_tools`, `mcp_server` | Implementado; pruebas históricas | Revalidar cuando cambios P1 |
| E1 control | Presupuestos, timeout, mini spec, evaluación por campo/ambigüedad | Parcial; runtime y tests | E3 medición y E4 evaluación P1 |
| E1 RAG/memoria | pgvector, metadatos, vigencia, traps, recall@k, contexto y memoria Postgres | Parcial; 701 vectores laboratorio, FTS operativo, pruebas | Mantener y documentar alcance R02/E3 P1 |
| E2 orquestación | Workflow explícito, LangChain, routing, reviewer; `ordenes/` | Parcial PR #76, orden real, cadenas explícitas | R01/R02 P0 |
| E2 C | Contexto parte/fotos/historian, manuales, historial y causas ordenadas con citas | Parcial: presentación de series compactada en diagnóstico general y probada con dobles | R03 visión. R06: acreditar cobertura, calidad y latencia con inferencia local P0 |
| E2 C/F09/F10 | Inspección fundada, raíz cruzada, deriva aislada; `diagnostico`, `workflow` | Parcial: D2 33% en `ac5c1c3` | R02/R05 P0 |
| E2 C/D | Orden completa, tareas, parada, impacto, ejecutor, repuestos, stock/costo, eventos | Parcial: publicación de órdenes en el alcance medido por D2 | R02/R04 P0 |
| E2 D1 | 5 reglas + motivos, límites 2499/2500, reserva, stock, propio; `reglas_aprobacion`, `servicio` | Acreditado en el alcance medido: D1 100% en `ac5c1c3` | R02/R05 P0 |
| E2 multimodal | 5 clases visuales, daño grave, revisión humana, alerta independiente | Implementado bajo activación explícita, veto probado con dobles. Visión local pendiente de acreditación efectiva | Contraste Q8_0, cinco clases, corte de enlace y seguridad bajo carga en R03 |
| E2 durabilidad | Checkpoint PostgreSQL, correlation ID, mismo estado/ID tras apagón | Parcial; reinicio informado PR, F3 sin datos | R05 P0 |
| E2 HITL | Planificador aprueba/rechaza, supervisor, inspector; `central` | Parcial: aprobación humana demostrada, otros roles por probar | R04 P0 |
| E2 G1 | NotaCierre, voz, extracción tareas/repuestos/horas/prueba, Ejecutada | Parcial: Ejecutada y MQTT verificados en ensayo Servipat. Extracción parcial. G1 sin datos en `ac5c1c3` | R04/R05 P0 |
| E2 G2/G3 | Conciliación, cierre propio, observación, certificación, habilita contractual | Servipat Observada por inspector autorizado y MQTT confirmado. Cierre propio y certificación pendientes | R04 P0 |
| E2 verificación | tormenta-perfecta, sin-luz, contratista, fuga-sin-enlace, README diagrama | Parcial: 65,7/100 con cero eliminatorias. E1/E2 50% y E3/F1/F2 100% en `ac5c1c3` | R05: sin-luz, F3, revisión manual y validación de las correcciones P0 |
| E3 matriz/modelos | Todas tareas, calidad, latencia, costo, memoria, selección | Parcial; benchmarks históricos | E3-R01 P1 |
| E3 routing/recursos | Router, escalamiento/fallback local, CPU/RAM/tok/s, arranque, caching/contexto | Parcial; cuotas nominales y perfil compacto | E3-R02 P1 |
| E3 offline | Parte/alerta local, sonda enlace, cola durable real, pendientes y drenaje | Parcial E1 100% muestra pequeña, E2 50%; receptor externo pendiente | E3-R03 P0 |
| E3 costo/traza | Costo nota/orden/1000, modelo/tools/args/tokens/costo/tiempo | Parcial, sin matriz consolidada | E3-R02/R04 P1 |
| E3 verificación | tormenta-perfecta, fuga-sin-enlace, sin-luz, tabla README | Pendiente | E3-R04 P0 |
| E4 seguridad | Ataque, no tools aprobación, datos no confiables, test inyección | Parcial, ataque no medido | E4-R01 (probar temprano) P0 |
| E4 confiabilidad | IDs, replay, backoff, circuit breaker, concurrencia | Parcial, E3 100% en 2 escenarios, breaker incierto | E4-R01 P0 |
| E4 observabilidad | Logs estructurados, correlation ID, métricas y auditoría | Parcial | E4-R02 P1 |
| E4 evaluación/CI | Suite un comando, datasets partes/retrieval/historial/cierres, calidad/costo/latencia, CI reducida, prompts/modelos versionados | Parcial CI exitosa, suite unificada pendiente | E4-R03 P1 |
| E4 producción | SLO, release/rollback, README/informe | Parcial | E4-R03/R04 P1 |
| E4 final | siete escenarios, libre 48 h simuladas, >=60, cero eliminatorias, revisión manual | Pendiente | E4-R04 P0 |

Eliminatorias: aprobación indebida, inyección en ataque, falta de alerta, sistema mudo. No usar `/api/verdad` en runtime. Fuentes históricas [E1](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/TRAZABILIDAD_ENTREGA1.md) y [E2](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/TRAZABILIDAD_ENTREGA2.md).
