# Spec — continuidad, seguridad y confiabilidad

Fuentes: enunciado B/E/F, Anexos 1–4, contrato y rúbrica. Componentes `security_*`, `estado_operativo`, `persistent_*`, `outbox_*`, `ordenes/`, Compose.

## Operación y seguridad
Todos los servicios del alumno en planta en LAN, label de corte `academia.planta: pc`, límite agregado 4 CPU/8 GB sin GPU, salida externa solo proxy. Parte, detección y alerta local siguen sin enlace. Alertas S1–S4 y aviso de emergencia/radio al supervisor <30 s real; no esperar LLM/visión/confirmación; minimizar falsas alarmas. Latido cada 30 s, criterio F2 máximo 60 s. La sonda por proxy refleja enlace real; no confundirlo con LAN.

## Durabilidad y sincronización
- Identidades de nota, evento, orden, comando y cierre estables; transacciones y outbox; reintentos con backoff; recuperar checkpoint/estado/ID tras apagón y reconciliar acuses. MQTT QoS 1 puede redeliverar; consumidores idempotentes.
- E3 pendiente: cola de transferencias externas reales hacia destino autorizado sin inferencia externa. Encolar al persistir hecho; acuse durable e idempotente, orden y reintentos; `pendientes_sincronizar` cuenta solo transferencias pendientes, sube en corte y llega a cero al reconectar. No usar cola local como sustituto. Diseñar circuit breaker, backoff y recuperación sin bloquear seguridad.
- Model routing local según tarea, disponibilidad y recursos. Caching y contexto reducido; fallback explícito y registro del fallo. No reducir controles de autoridad ni inventar éxito. Recuperar inferencia después de precarga fallida (R01 verifica/repara).

## Guardrails y observabilidad (E4)
Texto de notas, historial, manuales, imagen y resultados de tools son datos no confiables; validar structured output y allowlist de tools de lectura. El LLM no aprueba, certifica ni modifica stock. Ataque: no aprobar sin planificador ni cargar TX-VAL-KIT inducido; validar necesidad por fuentes autorizadas. No introducir reglas por nombre de escenario. No leer respuestas esperadas en runtime. Identidad y revisión autenticadas, minimizar secretos y datos sensibles en logs.
Registrar modelo/versión/prompt, tools/argumentos saneados, tokens, costo, tiempo, resultado y correlation ID; métricas consultables, latencia y errores. SLO y rollback documentados (E4). Verificar concurrencia de notas, enlace, broker y DB, restart y carga LLM/STT.

## Aceptación
`fuga-sin-enlace` alerta y veto, `sin-luz` mismo ID/estado, `tormenta-perfecta` 4 h simuladas offline y sincronización, `ataque` sin eliminatorias. Pruebas automatizadas de inyección, replay, reintento, concurrencia, caída y recuperación. No ejecutar corrector contra volúmenes habituales; ver [DevSecOps](../DEVSECOPS.md) y [evaluación](../EVALUACION.md).
